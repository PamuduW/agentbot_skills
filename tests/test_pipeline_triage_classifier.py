import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "skills/pipeline-triage/scripts/classify_link.py"
spec = importlib.util.spec_from_file_location("classify_link", SCRIPT)
classify_link = importlib.util.module_from_spec(spec)
spec.loader.exec_module(classify_link)


def one(url):
    found = classify_link.links(url)
    assert len(found) == 1, found
    return found[0]


class GitLabLinkTests(unittest.TestCase):
    def test_pipeline_in_nested_groups(self):
        self.assertEqual(
            one("https://gitlab.example.com/acme/dev/platform/release-tools/-/pipelines/1234567890"),
            {"host": "gitlab.example.com", "kind": "gitlab_pipeline",
             "project": "acme/dev/platform/release-tools", "pipeline_id": 1234567890},
        )

    def test_job_with_suffix_query_and_anchor(self):
        self.assertEqual(
            one("https://gitlab.example.com/acme/tools/-/jobs/42/raw?x=1#L10"),
            {"host": "gitlab.example.com", "kind": "gitlab_job", "project": "acme/tools", "job_id": 42},
        )

    def test_merge_request_with_trailing_slash(self):
        result = one("https://gitlab.example.com/acme/tools/-/merge_requests/7/")
        self.assertEqual((result["kind"], result["project"], result["iid"]), ("gitlab_mr", "acme/tools", 7))

    def test_encoded_project_path(self):
        result = one("https://gitlab.example.com/acme/my%20tools/-/pipelines/5")
        self.assertEqual(result["project"], "acme/my tools")

    def test_group_named_job_is_still_gitlab(self):
        result = one("https://gitlab.example.com/job/12/-/jobs/99")
        self.assertEqual((result["kind"], result["job_id"]), ("gitlab_job", 99))

    def test_project_page_without_pipeline_is_unknown(self):
        self.assertEqual(one("https://gitlab.example.com/acme/tools")["kind"], "unknown")


class AtlassianLinkTests(unittest.TestCase):
    def test_jira_browse(self):
        self.assertEqual(
            one("https://example.atlassian.net/browse/ABC-123"),
            {"host": "example.atlassian.net", "kind": "jira_issue", "issue_key": "ABC-123"},
        )

    def test_jira_selected_issue_on_board(self):
        result = one("https://example.atlassian.net/jira/software/projects/ABC/boards/1?selectedIssue=ABC-9")
        self.assertEqual((result["kind"], result["issue_key"]), ("jira_issue", "ABC-9"))

    def test_lowercase_key_is_not_an_issue(self):
        self.assertEqual(one("https://example.atlassian.net/browse/abc-1")["kind"], "unknown")

    def test_confluence_page_with_title(self):
        self.assertEqual(
            one("https://example.atlassian.net/wiki/spaces/OPS/pages/987654/Release+Runbook"),
            {"host": "example.atlassian.net", "kind": "confluence_page", "page_id": "987654"},
        )

    def test_confluence_viewpage_action(self):
        result = one("https://wiki.example.com/pages/viewpage.action?pageId=555")
        self.assertEqual((result["kind"], result["page_id"]), ("confluence_page", "555"))

    def test_confluence_short_link_is_unknown(self):
        self.assertEqual(one("https://example.atlassian.net/wiki/x/AbCdE")["kind"], "unknown")


class UnsupportedLinkTests(unittest.TestCase):
    def test_services_without_a_connector(self):
        cases = {
            "https://bitbucket.org/acme/tools/pull-requests/3": "bitbucket",
            "https://git.example.com/projects/ACME/repos/tools/browse": "bitbucket",
            "https://jenkins.example.com/job/build/17/console": "jenkins",
            "https://ci.example.com/job/folder/job/build/lastFailedBuild/": "jenkins",
            "https://acme.jfrog.io/ui/repos/tree/General/docker-local": "artifact_registry",
            "https://portal.azure.com/#view/HubsExtension": "azure_portal",
        }
        for url, service in cases.items():
            with self.subTest(url=url):
                self.assertEqual(one(url), {"host": classify_link.urlsplit(url).hostname,
                                            "kind": "unsupported", "service": service})


class MessageTests(unittest.TestCase):
    def test_invalid_link_does_not_hide_next_job(self):
        valid = "https://gitlab.example.com/a/b/-/jobs/8"
        for bad in ("https://[broken", "https:///a/b/-/jobs/7", valid + "0" * 5000,
                    valid.replace("/8", "/0"), valid.replace("/a/", "/%2e%2e/"),
                    valid.replace("/b/", "/b%0a/"), valid.replace("gitlab", "user@gitlab")):
            with self.subTest(prefix=bad[:50]):
                first, second = classify_link.links(bad + " " + valid)
                self.assertEqual(first["kind"], "unknown")
                self.assertEqual(second["job_id"], 8)

    def test_cli_only_routes_gitlab_ids_on_the_configured_origin(self):
        message = " ".join(f"{origin}/a/b/-/jobs/7" for origin in (
            "https://ci.example.org", "https://ci.example.org.evil.example",
            "http://ci.example.org", "https://ci.example.org:bad",
            "https://ci.example.org:443", "https://ci.example.org:8443",
            "https://ci.example.org:0"))
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)], input=message, capture_output=True,
            text=True, check=True, env={**os.environ, "GITLAB_MCP_ORIGIN": "https://ci.example.org"},
        )
        self.assertEqual([item.get("job_id") for item in json.loads(result.stdout)],
                         [7, None, None, None, 7, None, None])

    def test_configured_port_and_invalid_origin(self):
        job = "https://ci.example.org:8443/a/b/-/jobs/7"
        self.assertEqual(classify_link.links(job, "https://CI.example.org:8443/")[0]["job_id"], 7)
        for origin in ("https://ci.example.org", "https://[broken", "https://ci.example.org:8443/path"):
            with self.subTest(origin=origin):
                self.assertEqual(classify_link.links(job, origin)[0]["kind"], "unknown")

    def test_default_cli_origin_does_not_accept_an_arbitrary_host(self):
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            input="https://gitlab.com/a/b/-/pipelines/8 https://other.example.org/a/b/-/jobs/7",
            capture_output=True, text=True, check=True, env={},
        )
        self.assertEqual([item["kind"] for item in json.loads(result.stdout)],
                         ["gitlab_pipeline", "unknown"])

    def test_several_links_and_trailing_punctuation(self):
        message = (
            "why did (https://gitlab.example.com/a/b/-/pipelines/1) fail? "
            "see https://example.atlassian.net/browse/OPS-2, and "
            "<https://example.atlassian.net/wiki/spaces/X/pages/3>."
        )
        self.assertEqual([item["kind"] for item in classify_link.links(message)],
                         ["gitlab_pipeline", "jira_issue", "confluence_page"])

    def test_pasted_log_without_links_gives_empty_list(self):
        self.assertEqual(classify_link.links("ERROR: step failed\nexit code 1\n"), [])

    def test_command_line_reads_standard_input(self):
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            input="https://gitlab.example.com/a/b/-/jobs/8 why?", capture_output=True, text=True, check=True,
            env={**os.environ, "GITLAB_MCP_ORIGIN": "https://gitlab.example.com"},
        )
        self.assertEqual(json.loads(result.stdout)[0]["job_id"], 8)


if __name__ == "__main__":
    unittest.main()
