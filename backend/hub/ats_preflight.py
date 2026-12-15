"""Fast, read-only check of exact postings on documented public ATS endpoints."""
from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

import requests


WORKDAY_HOST_RX = re.compile(r"([a-z0-9][a-z0-9-]*)\.wd\d+\.myworkdayjobs\.com")
WORKDAY_REQ_RX = re.compile(r"_([A-Za-z0-9-]*\d[A-Za-z0-9-]*)/?$")


def workday_posting(url: str, body: dict) -> dict:
    """Return the exact Workday posting, or nothing if identity is not proven."""
    if not isinstance(body, dict):
        return {}
    info = body.get("jobPostingInfo")
    if not isinstance(info, dict) or not isinstance(info.get("title"), str) or not info["title"].strip():
        return {}
    expected = WORKDAY_REQ_RX.search(unquote(urlsplit(url).path))
    if not expected:
        return {}
    req_id = info.get("jobReqId")
    external_path = info.get("externalPath")
    external_id = WORKDAY_REQ_RX.search(unquote(external_path)) if isinstance(external_path, str) else None
    if req_id and str(req_id) != expected[1]:
        return {}
    if external_id and external_id[1] != expected[1]:
        return {}
    if not req_id and not external_id:
        return {}
    return info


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
    tenant = WORKDAY_HOST_RX.fullmatch(host or "")
    if tenant:
        match = re.fullmatch(r"/(?:[a-zA-Z]{2,3}-[a-zA-Z]{2}/)?([A-Za-z0-9_.-]+)/job/([^/]+(?:/[^/]+)*)/?", parsed.path)
        if match and WORKDAY_REQ_RX.search(unquote(match[2])):
            segments = [unquote(part) for part in (match[1] + "/" + match[2]).split("/")]
            if all(part not in (".", "..") and not re.search(r"[/\\%\x00-\x20\x7f]", part) for part in segments):
                return f"https://{host}/wday/cxs/{tenant[1]}/{match[1]}/job/{match[2]}"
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
            if WORKDAY_HOST_RX.fullmatch(urlsplit(target).hostname or ""):
                if workday_posting(url, body):
                    return {"state": "published"}
                return {"state": "unknown"}
            expected = target.split("?")[0].rsplit("/", 1)[-1]
            if isinstance(body, dict) and str(body.get("id")) == expected:
                return {"state": "published"}
        except ValueError:
            pass
    return {"state": "unknown"}
