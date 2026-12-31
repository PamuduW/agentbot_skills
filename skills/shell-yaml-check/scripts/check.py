"""Check one UTF-8 input offline. Emit locations and rule IDs only."""

import json
import os
import shutil
import subprocess
import sys

MAX_BYTES = 512 * 1024
MAX_FINDINGS = 20
# Fixed folders, never the caller's PATH. Homebrew has its own on Apple Silicon.
TOOL_PATH = os.defpath + ":/usr/local/bin" + (
    ":/opt/homebrew/bin" if sys.platform == "darwin" else ""
)


def report(findings):
    return {
        "status": "findings" if findings else "clean",
        "findings": findings[:MAX_FINDINGS],
        "omitted": max(0, len(findings) - MAX_FINDINGS),
    }


def blocked(reason):
    return {"status": "blocked", "reason": reason}


def shell_check(data):
    tool = shutil.which("shellcheck", path=TOOL_PATH)
    if not tool:
        return blocked("shellcheck_missing")
    try:
        result = subprocess.run(
            [tool, "--norc", "--format=json", "--severity=warning", "-"],
            input=data,
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd="/",
            env={"LANG": "C.UTF-8"},
            timeout=10,
        )
        if result.returncode not in (0, 1):
            return blocked("shellcheck_failed")
        items = json.loads(result.stdout)
        if not isinstance(items, list) or (result.returncode and not items):
            return blocked("shellcheck_failed")
        findings = [
            {
                "line": int(item["line"]),
                "column": int(item["column"]),
                "rule": "SC" + str(int(item["code"])),
            }
            for item in items
        ]
        return report(findings)
    except subprocess.TimeoutExpired:
        return blocked("shellcheck_timeout")
    except (OSError, ValueError, TypeError, KeyError):
        return blocked("shellcheck_failed")


def yaml_check(data):
    try:
        import yaml
    except ImportError:
        return blocked("pyyaml_missing")

    findings = []
    try:
        for root in yaml.compose_all(data.decode("utf-8"), Loader=yaml.SafeLoader):
            # Aliases can point back to ancestors or share whole subtrees.
            stack = [root]
            visited = set()
            while stack:
                node = stack.pop()
                if node in visited:
                    continue
                visited.add(node)
                if isinstance(node, yaml.SequenceNode):
                    stack.extend(reversed(node.value))
                elif isinstance(node, yaml.MappingNode):
                    keys = {}
                    for key, value in node.value:
                        stack.extend((key, value))
                        if not isinstance(key, yaml.ScalarNode):
                            continue
                        identity = (key.tag, key.value)
                        if identity in keys:
                            findings.append(
                                {
                                    "rule": "duplicate_key",
                                    "line": key.start_mark.line + 1,
                                    "first_line": keys[identity],
                                }
                            )
                        else:
                            keys[identity] = key.start_mark.line + 1
    except yaml.YAMLError as exc:
        error = {"rule": "yaml_syntax"}
        mark = getattr(exc, "problem_mark", None)
        if mark:
            error.update(line=mark.line + 1, column=mark.column + 1)
        return report([error] + findings)
    except (RecursionError, ValueError):
        return blocked("yaml_parser_limit")
    return report(sorted(findings, key=lambda item: item["line"]))


def check(mode, data):
    if len(data) > MAX_BYTES:
        return blocked("over_512_kib")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return blocked("invalid_utf8")
    if b"\0" in data:
        return blocked("binary_input")
    return shell_check(data) if mode == "shell" else yaml_check(data)


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("shell", "yaml"):
        sys.exit("usage: check.py shell|yaml < input")
    output = check(sys.argv[1], sys.stdin.buffer.read(MAX_BYTES + 1))
    print(json.dumps(output))
    sys.exit({"clean": 0, "findings": 1, "blocked": 2}[output["status"]])
