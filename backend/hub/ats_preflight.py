"""Fast, read-only check of exact postings on documented public ATS endpoints."""
from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

import requests


WORKDAY_HOST_RX = re.compile(r"([a-z0-9][a-z0-9-]*)\.wd\d+\.myworkdayjobs\.com")
WORKDAY_SITE_HOST_RX = re.compile(r"(?:[a-z0-9][a-z0-9-]*\.)?wd\d+\.myworkdaysite\.com")
WORKDAY_REQ_RX = re.compile(r"_([A-Za-z0-9-]*\d[A-Za-z0-9-]*)(?:/apply)?/?$", re.I)
ASHBY_HOST = "jobs.ashbyhq.com"
ASHBY_API_HOST = "api.ashbyhq.com"
ASHBY_PATH_RX = re.compile(r"/([A-Za-z0-9_.-]+)/([0-9a-fA-F-]{36})(?:/application)?/?")


def is_workday_host(host: str) -> bool:
    """True for Workday hosted career sites (*.myworkdayjobs.com and *.myworkdaysite.com)."""
    normalized = (host or "").lower().rstrip(".")
    return bool(WORKDAY_HOST_RX.fullmatch(normalized) or WORKDAY_SITE_HOST_RX.fullmatch(normalized))


def _safe_segments(path: str) -> bool:
    """Reject traversal and encoded separators in Workday path segments."""
    parts = [unquote(part) for part in path.split("/")]
    return all(part not in (".", "..") and not re.search(r"[/\\%\x00-\x20\x7f]", part) for part in parts)


def _ashby_url_parts(url: str) -> tuple[str, str] | None:
    try:
        parsed = urlsplit(url or "")
    except ValueError:
        return None
    if parsed.hostname != ASHBY_HOST:
        return None
    match = ASHBY_PATH_RX.fullmatch(parsed.path)
    return (match[1], match[2]) if match else None


def ashby_posting(url: str, body: dict) -> dict:
    """Return the exact Ashby posting from a public job-board JSON payload, or {} if not proven.

    Ashby Public Job Postings API (https://developers.ashbyhq.com/docs/public-job-posting-api):
      URL shape: GET https://api.ashbyhq.com/posting-api/job-board/{JOB_BOARD_NAME}
      Hosted job URL: https://jobs.ashbyhq.com/{JOB_BOARD_NAME}/{JOB_UUID}[/application]
    """
    expected = _ashby_url_parts(url)
    if not expected or not isinstance(body, dict) or not isinstance(body.get("jobs"), list):
        return {}
    board, job_id = expected
    for item in body["jobs"]:
        if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not item["title"].strip():
            continue
        item_id = item.get("id")
        if item_id is not None and str(item_id).strip():
            if str(item_id).strip().casefold() != job_id.casefold():
                continue
            for link_key in ("jobUrl", "applyUrl"):
                link_val = item.get(link_key)
                if isinstance(link_val, str) and link_val.strip():
                    link_parts = _ashby_url_parts(link_val)
                    if link_parts and (link_parts[0].casefold() != board.casefold() or link_parts[1].casefold() != job_id.casefold()):
                        link_parts = None
                        break
            else:
                return item
            if link_parts is None:
                continue
        else:
            matched = False
            for link_key in ("jobUrl", "applyUrl"):
                link_val = item.get(link_key)
                if isinstance(link_val, str) and link_val.strip():
                    link_parts = _ashby_url_parts(link_val)
                    if link_parts and link_parts[0].casefold() == board.casefold() and link_parts[1].casefold() == job_id.casefold():
                        matched = True
                        break
            if matched:
                return item
    return {}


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
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io",
                "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"):
        match = re.fullmatch(r"/([A-Za-z0-9_.-]+)/jobs/(\d+)/?", parsed.path)
        if match:
            return f"https://boards-api.greenhouse.io/v1/boards/{match[1]}/jobs/{match[2]}"
    if host in ("jobs.lever.co", "jobs.eu.lever.co"):
        match = re.fullmatch(r"/([A-Za-z0-9_.-]+)/([0-9a-fA-F-]{36})(?:/apply)?/?", parsed.path)
        if match:
            api = "api.eu.lever.co" if host == "jobs.eu.lever.co" else "api.lever.co"
            return f"https://{api}/v0/postings/{match[1]}/{match[2]}?mode=json"
    # Ashby Public Job Postings API (https://developers.ashbyhq.com/docs/public-job-posting-api):
    #   https://jobs.ashbyhq.com/{JOB_BOARD_NAME}/{JOB_UUID}[/application]
    #   -> https://api.ashbyhq.com/posting-api/job-board/{JOB_BOARD_NAME}
    if host == ASHBY_HOST:
        match = ASHBY_PATH_RX.fullmatch(parsed.path)
        if match:
            return f"https://{ASHBY_API_HOST}/posting-api/job-board/{match[1]}"
    tenant = WORKDAY_HOST_RX.fullmatch(host or "")
    if tenant:
        match = re.fullmatch(r"/(?:[a-zA-Z]{2,3}-[a-zA-Z]{2}/)?([A-Za-z0-9_.-]+)/job/([^/]+(?:/[^/]+)*)/?", parsed.path)
        if match and WORKDAY_REQ_RX.search(unquote(match[2])) and _safe_segments(match[1] + "/" + match[2]):
            job_path = re.sub(r"/apply/?$", "", match[2], flags=re.I)
            return f"https://{host}/wday/cxs/{tenant[1]}/{match[1]}/job/{job_path}"
    # Workday CXS frontend JSON API for *.myworkdaysite.com (no official vendor docs; same CXS schema as myworkdayjobs.com):
    #   https://wd{N}.myworkdaysite.com/[locale/]recruiting/{tenant}/{site}/job/{job_path}
    #   -> https://{host}/wday/cxs/{tenant}/{site}/job/{job_path}
    if WORKDAY_SITE_HOST_RX.fullmatch(host or ""):
        match = re.fullmatch(r"/(?:[a-zA-Z]{2,3}-[a-zA-Z]{2}/)?recruiting/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/job/([^/]+(?:/[^/]+)*)/?",
                             parsed.path)
        if match and WORKDAY_REQ_RX.search(unquote(match[3])) and _safe_segments(match[1] + "/" + match[2] + "/" + match[3]):
            job_path = re.sub(r"/apply/?$", "", match[3], flags=re.I)
            return f"https://{host}/wday/cxs/{match[1]}/{match[2]}/job/{job_path}"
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
            target_host = urlsplit(target).hostname or ""
            if is_workday_host(target_host):
                if workday_posting(url, body):
                    return {"state": "published"}
                return {"state": "unknown"}
            if target_host == ASHBY_API_HOST:
                if ashby_posting(url, body):
                    return {"state": "published"}
                if isinstance(body, dict) and isinstance(body.get("jobs"), list):
                    return {"state": "unavailable"}
                return {"state": "unknown"}
            expected = target.split("?")[0].rsplit("/", 1)[-1]
            if isinstance(body, dict) and str(body.get("id")) == expected:
                return {"state": "published"}
        except ValueError:
            pass
    return {"state": "unknown"}
