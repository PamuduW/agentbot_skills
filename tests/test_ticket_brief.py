import json
from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/ticket-brief/scripts/resolve_target.py"
SITE = "team.example.org"
BASE = "https://" + SITE


def resolve(target, site=SITE):
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), *([site] if site else [])],
        input=target, text=True, capture_output=True, check=True,
    )
    return json.loads(result.stdout)


class TicketBriefTests(unittest.TestCase):
    def test_bare_key_uses_issue_id(self):
        self.assertEqual(resolve("ops-9\n", None), {"jira_issue": {"issue_id": "OPS-9"}})

    def test_issue_and_board_links(self):
        for path in ("/browse/OPS-9?source=ignored#comment", "/jira/browse/OPS-9/",
                     "/jira/software/projects/OPS/boards/3?selectedIssue=OPS-9"):
            with self.subTest(path=path):
                self.assertEqual(resolve(BASE + path), {"jira_issue": {"issue_id": "OPS-9"}})

    def test_page_ids_stay_strings(self):
        for path in ("/wiki/spaces/T/pages/123/Guide", "/wiki/spaces/T/pages/edit-v2/123",
                     "/wiki/pages/viewpage.action?pageId=123"):
            with self.subTest(path=path):
                self.assertEqual(resolve(BASE + path), {"confluence_page": {"page_id": "123"}})

    def test_short_link_needs_full_url(self):
        self.assertEqual(resolve(BASE + "/wiki/x/abc"), {"error": "full_link_required"})

    def test_origin_must_be_known_and_match(self):
        self.assertEqual(resolve(BASE + "/browse/OPS-9", None), {"error": "check_site"})
        for base in (BASE + ".invalid", "http://" + SITE, BASE + ":8443",
                     "https://other@" + SITE, "https://[broken"):
            with self.subTest(base=base):
                self.assertEqual(resolve(base + "/browse/OPS-9"), {"error": "check_site"})

    def test_no_guessing_or_echoing_ambiguous_targets(self):
        for target in ("123", "OPS-0", "OPS-9\nOPS-10", "OPS-9 and OPS-10",
                       BASE + "/wiki/spaces/T/pages/0", BASE + "/browse/OPS-9?selectedIssue=OPS-3",
                       BASE + "/jira/boards/1?selectedIssue=OPS-9&selectedIssue=OPS-3",
                       BASE + "/wiki/pages/viewpage.action?pageId=1&pageId=2",
                       BASE + "/wiki/spaces/T/pages/1?pageId=2",
                       BASE + "/jira/boards/3?selectedIssue=OPS-9&pageId=2",
                       BASE + "/other?selectedIssue=OPS-9", "A" * 255 + "-1"):
            with self.subTest(target=target):
                self.assertEqual(resolve(target), {"error": "invalid_target"})
