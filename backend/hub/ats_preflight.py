"""Fast, read-only check of exact postings on documented public ATS endpoints."""
from __future__ import annotations

import re
from urllib.parse import urlsplit

import requests


def endpoint(url: str) -> str | None:
    try:
        parsed = urlsplit(url or "")
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443):
            return None
        host = parsed.hostname
    except ValueError:
        return None
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io"):
        match = re.fullmatch(r"/([A-Za-z0-9_.-]+)/jobs/(\d+)/?", parsed.path)
        if match:
            return f"https://boards-api.greenhouse.io/v1/boards/{match[1]}/jobs/{match[2]}"
    if host in ("jobs.lever.co", "jobs.eu.lever.co"):
        match = re.fullmatch(r"/([A-Za-z0-9_.-]+)/([0-9a-fA-F-]{36})(?:/apply)?/?", parsed.path)
        if match:
            api = "api.eu.lever.co" if host == "jobs.eu.lever.co" else "api.lever.co"
            return f"https://{api}/v0/postings/{match[1]}/{match[2]}?mode=json"
    return None


def check(url: str, get=None) -> dict:
    target = endpoint(url)
    if not target:
        return {"state": "unknown"}
    try:
        response = (get or requests.get)(target, timeout=(2, 3), allow_redirects=False,
                                         headers={"Accept": "application/json"})
    except requests.RequestException:
        return {"state": "unknown"}
    if response.status_code in (404, 410):
        # A public API may stop exposing a role before or after the hosted page.
        # Do not permanently mark the posting closed from this alone.
        return {"state": "unavailable", "http_status": response.status_code}
    if response.status_code == 200:
        try:
            body = response.json()
            expected = target.split("?")[0].rsplit("/", 1)[-1]
            if isinstance(body, dict) and str(body.get("id")) == expected:
                return {"state": "published"}
        except ValueError:
            pass
    return {"state": "unknown"}
