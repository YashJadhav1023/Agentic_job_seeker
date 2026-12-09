"""The app reads each tool's `maximum` to cap its number fields. The owner's daily caps are 100, so a single run of
send_hr_emails or apply_jobs must be allowed to ask for up to 100 (the daily caps still apply on the server)."""
import server  # noqa: E402


def _limit(tool, field="limit"):
    return server.TOOLS[tool][1]["properties"][field]


def test_send_hr_emails_allows_100_per_run():
    assert _limit("send_hr_emails")["maximum"] == 100


def test_apply_jobs_allows_100_per_run():
    assert _limit("apply_jobs")["maximum"] == 100


def test_search_apply_limits_allow_100():
    assert _limit("search_jobs", "apply_limit")["maximum"] == 100
    assert _limit("global_search", "apply_limit")["maximum"] == 100
