import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/shell-yaml-check/scripts/check.py"
SPEC = importlib.util.spec_from_file_location("check", SCRIPT)
helper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(helper)


class CheckCase(unittest.TestCase):
    def run_check(self, mode, data, code, *flags, cwd=None):
        result = subprocess.run(
            [sys.executable, "-I", *flags, str(SCRIPT), mode],
            input=data,
            check=False,
            capture_output=True,
            cwd=cwd,
            timeout=15,
        )
        self.assertEqual(result.returncode, code, result.stdout)
        self.assertEqual(result.stderr, b"")
        self.assertNotIn(b"private_marker", result.stdout)
        output = json.loads(result.stdout)
        self.assertEqual(output["status"], ["clean", "findings", "blocked"][code])
        return output


class CheckTests(CheckCase):
    def test_input_limits(self):
        for data in (b"a" * (512 * 1024 + 1), b"\xff", b"\0"):
            self.run_check("yaml", data, 2)

    def test_missing_parser(self):
        result = self.run_check("yaml", b"foo: bar", 2, "-S")
        self.assertEqual(result["reason"], "pyyaml_missing")

    def test_shell_failures_never_pass(self):
        with patch.object(shutil, "which", return_value=None):
            self.assertEqual(helper.shell_check(b"")["reason"], "shellcheck_missing")
        with patch.object(shutil, "which", return_value="/usr/bin/shellcheck"):
            for code, data in ((2, b"[]"), (1, b"[]"), (0, b"invalid"), (0, b"{}")):
                with patch.object(
                    subprocess, "run", return_value=subprocess.CompletedProcess([], code, data)
                ):
                    self.assertEqual(helper.shell_check(b"")["status"], "blocked")
            with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired([], 10)):
                self.assertEqual(helper.shell_check(b"")["reason"], "shellcheck_timeout")

    @unittest.skipUnless(
        shutil.which("shellcheck", path=helper.TOOL_PATH), "no system ShellCheck"
    )
    def test_shell_ignores_project_settings_and_never_executes(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "executed"
            (Path(tmp) / ".shellcheckrc").write_text("disable=SC2154\n")
            script = f'#!/bin/bash\ntouch "{marker}"\necho "$private_marker"\n'
            with patch.dict(os.environ, SHELLCHECK_OPTS="--exclude=SC2154"):
                result = self.run_check("shell", script.encode(), 1, cwd=tmp)
            self.assertFalse(marker.exists())
            self.assertIn({"rule": "SC2154", "line": 3, "column": 7}, result["findings"])
            self.run_check("shell", b"#!/bin/sh\nexit 0\n", 0)
            accented = "#!/bin/sh\n# caf\u00e9 \u2713\necho $caf\n".encode()
            self.run_check("shell", accented, 1)

    def test_homebrew_is_searched_only_on_a_mac(self):
        def tool_path(platform):
            spec = importlib.util.spec_from_file_location("check_there", SCRIPT)
            there = importlib.util.module_from_spec(spec)
            with patch.object(sys, "platform", platform):
                spec.loader.exec_module(there)
            return there.TOOL_PATH.split(":")

        self.assertIn("/opt/homebrew/bin", tool_path("darwin"))
        self.assertNotIn("/opt/homebrew/bin", tool_path("linux"))


@unittest.skipUnless(importlib.util.find_spec("yaml"), "no PyYAML")
class YamlTests(CheckCase):
    def test_multi_document_nested_duplicates_and_alias_cycles(self):
        data = b"a: &a [*a]\n---\na: !reference [x]\nb:\n  private_marker: 1\n  'private_marker': 2"
        result = self.run_check("yaml", data, 1)
        self.assertEqual(
            result["findings"],
            [
                {"rule": "duplicate_key", "line": 6, "first_line": 5},
            ],
        )

    def test_parse_error_after_valid_document(self):
        result = self.run_check("yaml", b"a: b\n---\nprivate_marker: [}", 1)
        self.assertEqual(result["findings"][0]["rule"], "yaml_syntax")
        self.assertEqual(result["findings"][0]["line"], 3)

    def test_merges_and_separate_documents(self):
        self.run_check("yaml", b"a: &x {b: 1}\nc: {<<: *x, b: 2}\n---\na: 3", 0)

    def test_omitted_count(self):
        result = self.run_check("yaml", b"private_marker: 1\n" * 24, 1)
        self.assertEqual(len(result["findings"]), 20)
        self.assertEqual(result["omitted"], 3)
