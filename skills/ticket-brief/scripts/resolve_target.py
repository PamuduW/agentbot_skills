"""Resolve one explicit Jira key or approved-site URL to read arguments offline."""

import json
import re
import sys
from urllib.parse import parse_qs, urlsplit


KEY = re.compile(r"[A-Za-z][A-Za-z0-9_]*-[1-9][0-9]*")
INVALID = {"error": "invalid_target"}
CHECK_SITE = {"error": "check_site"}


def issue(key):
    if len(key) <= 255 and KEY.fullmatch(key):
        return {"jira_issue": {"issue_id": key.upper()}}
    return INVALID


def page(number):
    if re.fullmatch(r"[1-9][0-9]{0,254}", number):
        return {"confluence_page": {"page_id": number}}
    return INVALID


def resolve(target, site):
    if not target.isprintable() or any(c.isspace() for c in target):
        return INVALID
    if "://" not in target:
        return issue(target)
    try:
        url = urlsplit(target)
        if (not site or url.scheme != "https" or url.hostname != site.lower()
                or url.username is not None or url.port not in (None, 443)):
            return CHECK_SITE
    except ValueError:
        return CHECK_SITE

    path = url.path.rstrip("/")
    query = parse_qs(url.query, keep_blank_values=True)
    selected = query.get("selectedIssue", [])
    if "pageId" in query:
        if selected or path not in ("/wiki/pages/viewpage.action", "/pages/viewpage.action"):
            return INVALID
        ids = query["pageId"]
        return page(ids[0]) if len(ids) == 1 else INVALID
    if selected:
        if len(selected) == 1 and path.startswith("/jira/") and "/boards/" in path:
            return issue(selected[0])
        return INVALID

    browse = re.fullmatch(r"/(?:jira/)?browse/([^/]+)", path)
    if browse:
        return issue(browse[1])
    if path.startswith("/wiki/x/"):
        return {"error": "full_link_required"}
    match = re.fullmatch(r"/wiki/spaces/[^/]+/pages/(?:edit-v2/)?([0-9]+)(?:/.*)?", path)
    return page(match[1]) if match else INVALID


if __name__ == "__main__":
    site = sys.argv[1] if len(sys.argv) == 2 else None
    print(json.dumps(resolve(sys.stdin.read().strip(), site)))
