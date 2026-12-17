#!/usr/bin/env python3
"""Classify CI, issue and wiki links found in a message.

Reads the message from standard input (or from the arguments) and prints a
JSON list with one object per link. The CLI checks GitLab links against
the configured origin. Classification never makes a network request.
"""

import json
import os
import re
import sys
from urllib.parse import parse_qs, unquote, urlsplit

URL = re.compile(r"https?://[^\s<>\"'`]+")
TRAILING = ".,;:!?)]}>'\""

GITLAB = re.compile(r"^/(?P<project>.+?)/-/(?P<kind>pipelines|jobs|merge_requests)/(?P<id>[1-9][0-9]{0,18})(?:/.*)?$")
GITLAB_KINDS = {
    "pipelines": ("gitlab_pipeline", "pipeline_id"),
    "jobs": ("gitlab_job", "job_id"),
    "merge_requests": ("gitlab_mr", "iid"),
}
JIRA_KEY = re.compile(r"^[A-Z][A-Z0-9_]+-\d+$")
JIRA_BROWSE = re.compile(r"^(?:/jira)?/browse/(?P<key>[A-Z][A-Z0-9_]+-\d+)/?$")
CONFLUENCE_PAGE = re.compile(r"^/wiki/spaces/[^/]+/pages/(?:edit-v2/)?(?P<id>\d+)(?:/.*)?$")
JENKINS_JOB = re.compile(r"(?:^|/)job/[^/]+(?:/job/[^/]+)*/(?:\d+|last\w*Build)(?:/.*)?$")


def _unsupported(host, path):
    host = host.lower()
    if host == "bitbucket.org" or host.endswith(".bitbucket.org") or re.search(r"/projects/[^/]+/repos/", path):
        return "bitbucket"
    if "jenkins" in host or JENKINS_JOB.search(path):
        return "jenkins"
    if "jfrog" in host or "artifactory" in host or path.startswith("/artifactory/") or path.startswith("/ui/repos/"):
        return "artifact_registry"
    if host == "portal.azure.com" or host.endswith(".portal.azure.com"):
        return "azure_portal"
    return None


def _matches_origin(parts, configured):
    try:
        origin = urlsplit(configured)
        return (
            parts.scheme == origin.scheme == "https"
            and parts.hostname == origin.hostname
            and origin.username is None
            and origin.path in ("", "/")
            and not origin.query
            and not origin.fragment
            and (origin.port if origin.port is not None else 443)
            == (parts.port if parts.port is not None else 443)
        )
    except ValueError:
        return False


def classify(url, gitlab_origin=None):
    try:
        parts = urlsplit(url)
        if parts.port == 0 or not parts.hostname or parts.username is not None:
            return {"host": "", "kind": "unknown"}
    except ValueError:
        return {"host": "", "kind": "unknown"}
    host = parts.hostname
    path = unquote(parts.path)
    query = parse_qs(parts.query)
    result = {"host": host}

    match = GITLAB.match(path)
    if match and "bitbucket" not in host.lower():
        project = match["project"]
        if (
            not project.isprintable()
            or "/" not in project
            or any(part in {"", ".", ".."} for part in project.split("/"))
            or (gitlab_origin is not None and not _matches_origin(parts, gitlab_origin))
        ):
            return {**result, "kind": "unknown"}
        kind, field = GITLAB_KINDS[match["kind"]]
        return {**result, "kind": kind, "project": project, field: int(match["id"])}

    service = _unsupported(host, path)
    if service:
        return {**result, "kind": "unsupported", "service": service}

    match = JIRA_BROWSE.match(path)
    if match:
        return {**result, "kind": "jira_issue", "issue_key": match["key"]}
    for key in query.get("selectedIssue", []):
        if JIRA_KEY.match(key):
            return {**result, "kind": "jira_issue", "issue_key": key}

    match = CONFLUENCE_PAGE.match(path)
    if match:
        return {**result, "kind": "confluence_page", "page_id": match["id"]}
    if path.endswith("/pages/viewpage.action"):
        for page_id in query.get("pageId", []):
            if page_id.isdigit():
                return {**result, "kind": "confluence_page", "page_id": page_id}

    return {**result, "kind": "unknown"}


def links(text, gitlab_origin=None):
    return [classify(found.rstrip(TRAILING), gitlab_origin) for found in URL.findall(text)]


def main(argv):
    text = " ".join(argv[1:]) if len(argv) > 1 else sys.stdin.read()
    origin = os.environ.get("GITLAB_MCP_ORIGIN", "https://gitlab.com")
    json.dump(links(text, origin), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
