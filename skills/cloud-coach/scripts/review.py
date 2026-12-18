"""Schedule local practice. Only the record command can write progress."""

import argparse
import datetime as dt
import fcntl
import json
import os
import sys
import tempfile
from pathlib import Path

CASES = json.loads(
    (Path(__file__).resolve().parents[1] / "references/cases.json").read_text(encoding="utf-8")
)
INTERVALS = (1, 3, 7, 14, 30)
OUTCOMES = ("independent", "hinted", "missed")


def state_path():
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    if not base.is_absolute():
        raise ValueError("Use an absolute XDG_STATE_HOME")
    return base / "cloud-coach/progress.json"


def load(path):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("Refusing redirected progress")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or set(data) != {"version", "topics"} or data["version"] != 1:
        raise ValueError("Unsupported progress file")
    topics = data["topics"]
    if not isinstance(topics, dict) or not topics.keys() <= CASES.keys():
        raise ValueError("Invalid topics")
    for row in topics.values():
        if not isinstance(row, dict) or set(row) != {"attempts", "streak", "last", "due"}:
            raise ValueError("Invalid progress")
        if (
            type(row["attempts"]) is not int
            or row["attempts"] < 1
            or type(row["streak"]) is not int
            or not 0 <= row["streak"] <= row["attempts"]
            or row["last"] not in OUTCOMES
            or not isinstance(row["due"], str)
        ):
            raise ValueError("Invalid score")
        try:
            due = dt.date.fromisoformat(row["due"])
        except ValueError:
            raise ValueError("Invalid review date") from None
        if due.isoformat() != row["due"]:
            raise ValueError("Invalid review date")
    return topics


def schedule(topics, today):
    rows = []
    for name in CASES:
        row = topics.get(name, {})
        attempts = row.get("attempts", 0)
        due = row.get("due")
        rows.append(
            {
                "topic": name,
                "attempts": attempts,
                "last": row.get("last"),
                "level": min(3, 1 + row.get("streak", 0)),
                "due": due,
                "ready": due is None or dt.date.fromisoformat(due) <= today,
            }
        )
    return rows


def choose(rows, topic=None, include_gke=False):
    if topic:
        item = next(row for row in rows if row["topic"] == topic)
    else:
        pool = [row for row in rows if include_gke or row["topic"] != "gke"]
        item = min(pool, key=lambda row: (not row["ready"], row["due"] or "9999-12-31"))
        if not item["ready"]:
            return {"caught_up": True, "next_due": item["due"]}
    return {**item, "question": CASES[item["topic"]][item["level"] - 1]}


def record(path, topic, outcome, attempts, today):
    if path.parent.is_symlink() or (path.parent / ".lock").is_symlink():
        raise ValueError("Refusing redirected progress")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Lock a stable inode while replacing the score file atomically.
    with (path.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        topics = load(path)
        current = choose(schedule(topics, today), topic)
        if current["attempts"] != attempts:
            raise ValueError("Stale attempt. Refresh status")
        if not current["ready"]:
            raise ValueError("Early practice is unscored")
        streak = topics.get(topic, {}).get("streak", 0)
        if outcome == "independent":
            streak += 1
            days = INTERVALS[min(streak, len(INTERVALS)) - 1]
        else:
            if outcome == "missed":
                streak = 0
            days = 1
        topics[topic] = {
            "attempts": attempts + 1,
            "streak": streak,
            "last": outcome,
            "due": (today + dt.timedelta(days=days)).isoformat(),
        }
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
            try:
                json.dump({"version": 1, "topics": topics}, tmp)
                tmp.flush()
                os.replace(tmp.name, path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        return {"saved": topic, **topics[topic]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    commands.add_parser("status")
    prompt = commands.add_parser("next")
    prompt.add_argument("topic", nargs="?", choices=CASES)
    prompt.add_argument("--include-gke", action="store_true")
    prompt.add_argument("--chat", action="store_true", help="Print a copyable tutor prompt")
    grade = commands.add_parser("record")
    grade.add_argument("topic", choices=CASES)
    grade.add_argument("outcome", choices=OUTCOMES)
    grade.add_argument("--attempts", type=int, required=True)
    args = parser.parse_args()
    path = state_path()
    today = dt.date.today()
    if args.command == "record":
        return record(path, args.topic, args.outcome, args.attempts, today)
    rows = schedule(load(path), today)
    if args.command == "status":
        return rows
    item = choose(rows, args.topic, args.include_gke)
    if args.chat and "question" in item:
        return (
            f"Coach me on this synthetic {item['topic']} exercise at level {item['level']}. "
            "Ask one question, then wait for my attempt. Give hints only when needed. "
            "Use no tools or real systems. Ask me how I would verify my diagnosis. "
            "After my attempt, explain your assessment. Grade independent for an unaided "
            "correct answer with verification, hinted for success with help, or missed "
            "if I needed the solution. Skip grading if I did not try.\n\n" + item["question"]
        )
    return item


if __name__ == "__main__":
    try:
        result = main()
        print(result if isinstance(result, str) else json.dumps(result, indent=2))
    except json.JSONDecodeError:
        sys.exit("Unreadable progress. No score saved.")
    except ValueError as exc:
        sys.exit(str(exc))
    except OSError:
        sys.exit("Progress unavailable. Continue without saving.")
