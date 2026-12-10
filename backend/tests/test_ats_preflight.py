import pytest
import requests

import ats_preflight


@pytest.mark.parametrize(("url", "expected"), [
    ("https://boards.greenhouse.io/acme/jobs/123?gh_src=x", "https://boards-api.greenhouse.io/v1/boards/acme/jobs/123"),
    ("https://job-boards.greenhouse.io/acme/jobs/123", "https://boards-api.greenhouse.io/v1/boards/acme/jobs/123"),
    ("https://jobs.lever.co/acme/12345678-1234-1234-1234-123456789012/apply", "https://api.lever.co/v0/postings/acme/12345678-1234-1234-1234-123456789012?mode=json"),
    ("https://boards.greenhouse.io.evil.example/acme/jobs/123", None),
    ("https://boards.greenhouse.io@evil.example/acme/jobs/123", None),
    ("https://boards.greenhouse.io:123/acme/jobs/123", None),
    ("https://careers.example.com/role", None),
])
def test_exact_public_endpoint(url, expected):
    assert ats_preflight.endpoint(url) == expected


class Response:
    def __init__(self, status, body=None):
        self.status_code = status
        self.body = body

    def json(self):
        return self.body


@pytest.mark.parametrize(("status", "body", "state"), [
    (200, {"id": 123}, "published"),
    (200, {"id": 456}, "unknown"),
    (404, {}, "unavailable"),
    (410, {}, "unavailable"),
    (429, {}, "unknown"),
    (503, {}, "unknown"),
    (302, {}, "unknown"),
])
def test_only_explicit_ats_result_changes_state(status, body, state):
    def get(url, **kwargs):
        assert kwargs["allow_redirects"] is False
        assert kwargs["timeout"] == (2, 3)
        return Response(status, body)
    assert ats_preflight.check("https://boards.greenhouse.io/acme/jobs/123", get)["state"] == state


def test_failure_falls_back_to_browser():
    def get(*args, **kwargs):
        raise requests.Timeout()
    assert ats_preflight.check("https://boards.greenhouse.io/acme/jobs/123", get)["state"] == "unknown"
