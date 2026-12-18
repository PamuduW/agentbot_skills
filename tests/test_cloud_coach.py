import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/cloud-coach/scripts/review.py"
SPEC = importlib.util.spec_from_file_location("review", SCRIPT)
review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)
DAY = dt.date(2028, 2, 28)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "cloud-coach/progress.json"

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), *args],
            env={**os.environ, "HOME": str(self.root), "XDG_STATE_HOME": str(self.root)},
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )

    def rows(self, day):
        return review.schedule(review.load(self.path), day)

    def test_new_session_and_status_are_read_only(self):
        self.assertEqual(json.loads(self.cli("next").stdout)["topic"], "ports")
        self.assertEqual(len(json.loads(self.cli("status").stdout)), 5)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_chat_prompt_excludes_progress(self):
        exported = self.cli("next", "eks", "--chat")
        self.assertEqual(exported.returncode, 0)
        self.assertIn(review.CASES["eks"][0], exported.stdout)
        self.assertNotIn("attempts", exported.stdout)
        self.assertNotIn(review.CASES["eks"][1], exported.stdout)
        self.assertFalse(self.path.exists())

    def test_independent_recall_advances_and_caps(self):
        day = DAY
        for count, delay in enumerate((1, 3, 7, 14, 30, 30)):
            row = review.choose(self.rows(day))
            self.assertEqual(row["topic"], "ports")
            self.assertEqual(row["level"], min(3, count + 1))
            saved = review.record(self.path, "ports", "independent", count, day)
            day += dt.timedelta(days=delay)
            self.assertEqual(saved["due"], day.isoformat())

    def test_hints_preserve_level_and_misses_reset_it(self):
        day = DAY
        for count, (grade, level) in enumerate([("independent", 2), ("hinted", 2), ("missed", 1)]):
            review.record(self.path, "eks", grade, count, day)
            day += dt.timedelta(days=1)
            row = review.choose(self.rows(day), "eks")
            self.assertEqual(row["level"], level)
            self.assertTrue(row["ready"])

    def test_due_before_unseen_and_gke_opt_in(self):
        for name in ("ports", "selectors", "readiness", "eks"):
            review.record(self.path, name, "missed", 0, DAY)
        rows = self.rows(DAY)
        self.assertEqual(review.choose(rows), {"caught_up": True, "next_due": "2028-02-29"})
        self.assertEqual(review.choose(rows, include_gke=True)["topic"], "gke")
        overdue = self.rows(dt.date(2028, 3, 1))
        self.assertEqual(review.choose(overdue, include_gke=True)["topic"], "ports")

    def test_two_chats_cannot_score_same_attempt(self):
        args = ("record", "ports", "independent", "--attempts", "0")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.cli(*args), range(2)))
        self.assertEqual(sorted(r.returncode for r in results), [0, 1])
        self.assertIn("Stale attempt", next(r.stderr for r in results if r.returncode))
        data = json.loads(self.path.read_text())
        self.assertEqual(set(data["topics"]["ports"]), {"attempts", "streak", "last", "due"})
        self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        self.assertEqual(json.loads(self.cli("next").stdout)["topic"], "selectors")

    def test_early_practice_does_not_change_progress(self):
        review.record(self.path, "gke", "independent", 0, DAY)
        before = self.path.read_bytes()
        self.assertFalse(review.choose(self.rows(DAY), "gke")["ready"])
        with self.assertRaisesRegex(ValueError, "Early"):
            review.record(self.path, "gke", "missed", 1, DAY)
        self.assertEqual(before, self.path.read_bytes())

    def test_failed_replace_keeps_previous_score(self):
        review.record(self.path, "ports", "missed", 0, DAY)
        before = self.path.read_bytes()
        with patch.object(os, "replace", side_effect=OSError), self.assertRaises(OSError):
            review.record(self.path, "selectors", "hinted", 0, DAY)
        self.assertEqual(before, self.path.read_bytes())

    def test_invalid_or_unknown_state_is_never_replaced(self):
        self.path.parent.mkdir()
        for value in ("{", '{"version":2,"topics":{}}', '{"version":1,"topics":{"other":{}}}'):
            self.path.write_text(value)
            self.assertNotEqual(
                self.cli("record", "ports", "missed", "--attempts", "0").returncode, 0
            )
            self.assertEqual(self.path.read_text(), value)

    def test_redirected_state_is_rejected(self):
        self.path.parent.mkdir()
        target = self.root / "unrelated"
        self.path.symlink_to(target)
        with self.assertRaises(ValueError):
            review.record(self.path, "ports", "missed", 0, DAY)
        self.assertFalse(target.exists())

    def test_all_levels_have_distinct_cases(self):
        for cases in review.CASES.values():
            self.assertEqual(len(set(cases)), 3)
