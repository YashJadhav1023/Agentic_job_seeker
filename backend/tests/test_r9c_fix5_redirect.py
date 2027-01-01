"""Round 9 part 3, fix round 5 tests for P1, P2, P16, P17 (redirects and submit controls).

All pages are served locally via ctx.route (nothing leaves the machine). Synthetic profile and DB only.
"""
import json
from urllib.parse import urlsplit

import pytest

import ats
import ats_preflight
import career_apply as ca
import career_apply_browser as cb
import core
import selected_apply
from test_r9_redirect import F, PROFILE, _form, _redirect_html, _run, browser, isolated  # noqa: F401 - pytest fixtures


def _add_job(url, *, title="DevOps Engineer", company="Acme Corp", status="scored", location="", description=""):
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,url,title,company,location,description,status,score,matched) "
            "VALUES('career',?,?,?,?,?,?,80,'[]')",
            (url, title, company, location, description, status),
        ).lastrowid


# ---------------------------------------------------------------- P1: redirect duplicate guard & ledger persistence

@pytest.mark.parametrize(("prior_status", "expected_status"), [
    ("applied", "already_applied"),
    ("already_applied", "already_applied"),
    ("unconfirmed", "unresolved"),
])
def test_p1_redirect_to_existing_application_refused_before_filling(browser, F, tmp_path, prior_status, expected_status):
    start = "https://careers.acme.example/jobs/devops-2"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    with core.db() as db:
        db.execute(
            "INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
            ("career", "DevOps Engineer", "Acme Corp", "", target, prior_status, core.now_iso()),
        )
    jid = _add_job(start)
    res, events = _run(
        browser, F, tmp_path, start,
        {start: _redirect_html(target + "?utm_source=test"), target + "?utm_source=test": _form()},
        dry=False,
        job={"id": jid, "url": start, "title": "DevOps Engineer", "company": "Acme Corp"},
    )
    assert res["status"] == expected_status, res
    assert res["filled"] == 0 and res["submission_attempted"] is False, res
    assert res.get("verified_url") == target, res
    assert events == []


def test_p1_redirect_to_active_task_under_another_job_refused_before_filling(browser, F, tmp_path):
    start = "https://careers.acme.example/jobs/devops-2"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    other_jid = _add_job("https://careers.acme.example/jobs/devops-1")
    with core.db() as db:
        now = core.now_iso()
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) "
            "VALUES('b-other',?,'r-other','career',?,0,'running','scored',?,?)",
            (other_jid, target, now, now),
        )
    jid = _add_job(start)
    res, events = _run(
        browser, F, tmp_path, start,
        {start: _redirect_html(target), target: _form()},
        dry=False,
        job={"id": jid, "url": start, "title": "DevOps Engineer", "company": "Acme Corp"},
    )
    assert res["status"] not in ("applied", "dry_filled", "unconfirmed"), res
    assert res["filled"] == 0 and res["submission_attempted"] is False, res
    assert res.get("verified_url") == target, res
    assert events == []


def test_p1_selected_apply_records_redirect_destination_and_blocks_second_job(browser, F, tmp_path, monkeypatch):
    import autopilot
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(core, "real_actions_allowed", lambda p: (True, ""))
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": True, "state": "running"})
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: {"run_id": "sel-p1", "dry_run": False})

    profile = {
        **PROFILE,
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 10, "max_applies_per_run_per_platform": 5},
        "autopilot": {"career_apply_max_per_run": 5, "career_apply_max_per_day": 10},
    }
    profile["applicant"] = {**PROFILE["applicant"], "resume_path": F["resume_path"]}

    start1 = "https://careers.acme.example/jobs/devops-1"
    start2 = "https://careers.acme.example/jobs/devops-2"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    # Two places and no description, so only the address that both links reach tells that they are one posting.
    j1 = _add_job(start1, location="Pune", description="")
    j2 = _add_job(start2, location="Mumbai", description="")

    routes = {
        start1: _redirect_html(target),
        start2: _redirect_html(target),
        target: _form(),
    }
    events = []

    def make_execute():
        def execute(job, method, dry):
            ctx = browser.new_context(viewport={"width": 1280, "height": 900})
            ctx.set_default_timeout(8000)

            def handle(route):
                u = route.request.url
                if "/__event/" in u:
                    events.append(u.rsplit("/__event/", 1)[1])
                    return route.fulfill(status=204, body="")
                spec = routes.get(u.split("?")[0].split("#")[0])
                return route.fulfill(status=200, content_type="text/html", body=spec) if spec else route.abort()

            ctx.route("**/*", handle)
            try:
                return ca.apply_one(ctx, job, F, dry, shot_dir=tmp_path / "shots", step_pause_ms=20)
            finally:
                ctx.close()
        return execute

    q1 = selected_apply.enqueue(profile, [j1], False)
    out1 = selected_apply.run(q1["task_id"], profile=profile, execute=make_execute(), emit=lambda *a, **k: None)
    assert out1["applied"] == 1, out1
    assert out1["results"][0].get("verified_url") == target, out1["results"][0]
    assert events == ["form_submit", "submitted"]

    with core.db() as db:
        app_urls = {r["url"]: r["status"] for r in db.execute("SELECT url, status FROM applications")}
        task1 = db.execute("SELECT target_url, state FROM application_tasks WHERE job_id=?", (j1,)).fetchone()
    assert target in app_urls and start1 in app_urls, app_urls
    assert core.applied_today() == 1
    assert task1["target_url"] == target and task1["state"] == "applied"

    events.clear()
    q2 = selected_apply.enqueue(profile, [j2], False)
    out2 = selected_apply.run(q2["task_id"], profile=profile, execute=make_execute(), emit=lambda *a, **k: None)
    assert out2["already_applied"] == 1 and out2["applied"] == 0, out2
    assert out2["results"][0]["filled"] == 0 and out2["results"][0]["submission_attempted"] is False
    assert out2["results"][0].get("verified_url") == target
    assert events == []


def test_p1_unconfirmed_redirect_attempt_holds_one_uncertain_record(F, monkeypatch):
    # One uncertain send is one 'unconfirmed' row (the destination): a second row for the starting URL would take a
    # second daily slot. The starting URL stays blocked through the task row, which keeps the job's own URL.
    import autopilot
    from posting_identity import canonical_posting_url
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": True, "state": "running"})
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: {"run_id": "sel-p1u", "dry_run": False})
    profile = {
        **PROFILE,
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 10, "max_applies_per_run_per_platform": 5},
        "autopilot": {"career_apply_max_per_run": 5, "career_apply_max_per_day": 10},
    }
    profile["applicant"] = {**PROFILE["applicant"], "resume_path": F["resume_path"]}
    start = "https://careers.acme.example/jobs/devops-1"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    jid = _add_job(start)

    def execute(job, method, dry):
        assert selected_apply.reserve_redirect(job, target) is None  # what _route_changed does for a verified redirect
        return {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False, "filled": 3,
                "verified_url": target, "reason": "No confirmation after Submit"}

    q = selected_apply.enqueue(profile, [jid], False)
    selected_apply.run(q["task_id"], profile=profile, execute=execute, emit=lambda *a, **k: None)
    with core.db() as db:
        rows = [(r["url"], r["status"]) for r in db.execute("SELECT url, status FROM applications")]
        task = db.execute("SELECT target_url, state FROM application_tasks WHERE job_id=?", (jid,)).fetchone()
        guard = selected_apply._submission_guard(db, {"id": jid + 1, "url": start}, start)
    assert rows == [(canonical_posting_url(target), "unconfirmed")]
    assert task["target_url"] == canonical_posting_url(target) and task["state"] == "form_unconfirmed"
    assert guard["status"] == "unresolved"


def test_p1_hold_after_a_redirect_stays_on_the_queued_url(F, monkeypatch):
    # OpenQodex v9 #1: a redirected form that stops on missing information is held once, under the URL the task was
    # queued with, because the next enqueue looks the hold up by that URL.
    import autopilot
    from posting_identity import canonical_posting_url
    profile = {
        **PROFILE,
        "safety": {"dry_run_default": False, "confirmed_by_user": True},
        "limits": {"max_applies_per_day_total": 10, "max_applies_per_run_per_platform": 5},
        "autopilot": {"career_apply_max_per_run": 5, "career_apply_max_per_day": 10},
    }
    profile["applicant"] = {**PROFILE["applicant"], "resume_path": F["resume_path"]}
    monkeypatch.setattr(core, "load_profile", lambda: profile)
    monkeypatch.setattr(autopilot, "stopped", lambda: False)
    monkeypatch.setattr(core, "run_status", lambda *a, **kw: {"running": True, "state": "running"})
    monkeypatch.setattr(core, "spawn", lambda *a, **kw: {"run_id": "sel-p1h", "dry_run": False})
    start = "https://careers.acme.example/jobs/devops-1"
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    jid = _add_job(start)

    def execute(job, method, dry):
        assert selected_apply.reserve_redirect(job, target) is None
        return {"status": "unresolved", "submission_attempted": False, "submission_confirmed": False, "filled": 2,
                "verified_url": target, "reason": "Required question not in the profile: Expected salary"}

    q = selected_apply.enqueue(profile, [jid], False)
    selected_apply.run(q["task_id"], profile=profile, execute=execute, emit=lambda *a, **k: None)
    held = selected_apply.held_jobs(profile=profile)
    assert [(h["job_id"], h["target_url"]) for h in held] == [(jid, canonical_posting_url(start))]
    with core.db() as db:
        assert selected_apply.hold_reason(db, "career", start, False, profile=profile)


def test_p1_reserve_finds_its_own_run_batch_task_by_job():
    # OpenQodex v9 #2: career_apply.run_batch stores the raw posting URL on its task and passes no _task_id; the
    # reservation must still find that task instead of reading it as another active run.
    from posting_identity import canonical_posting_url
    raw = "https://careers.acme.example/jobs/devops-1?utm_source=newsletter"
    assert canonical_posting_url(raw) != raw
    target = "https://job-boards.greenhouse.io/acme/jobs/123"
    jid = _add_job(raw)
    now = core.now_iso()
    with core.db() as db:
        tid = db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,"
            "created_at,updated_at) VALUES('b1',?,'r1','career',?,0,'running','scored',?,?)", (jid, raw, now, now)).lastrowid
    assert selected_apply.reserve_redirect({"id": jid, "url": raw}, target) is None
    with core.db() as db:
        assert db.execute("SELECT target_url FROM application_tasks WHERE id=?", (tid,)).fetchone()[0] == \
            canonical_posting_url(target)


# ---------------------------------------------------------------- P2: exact tenant & exact title verification

@pytest.mark.parametrize("target", [
    "https://job-boards.greenhouse.io/acme-other/jobs/999",
    "https://job-boards.greenhouse.io/otherco/jobs/999?ref=acme",
    "https://jobs.lever.co/acme-other/12345678-1234-1234-1234-123456789012/apply",
    "https://jobs.ashbyhq.com/acme-other/12345678-1234-1234-1234-123456789012/application",
    "https://apply.workable.com/acme-other/j/123",
    "https://acme-other.wd5.myworkdayjobs.com/Careers/job/Pune/DevOps-Engineer_R1",
    "https://wd3.myworkdaysite.com/recruiting/acme-other/External/job/Pune/DevOps-Engineer_R1",
])
def test_p2_redirect_rejects_substring_or_nonexact_tenant(browser, F, tmp_path, target):
    start = "https://careers.acme.example/jobs/devops"
    res, events = _run(
        browser, F, tmp_path, start,
        {start: _redirect_html(target), target: _form()},
        dry=False,
    )
    assert res["status"] == "no_form" and res["reason_code"] == "unverified_redirect", res
    assert res["filled"] == 0 and res["submission_attempted"] is False
    assert "verified_url" not in res
    assert events == []


@pytest.mark.parametrize("bad_title", [
    "Marketing Engineer",
    "Senior DevOps Engineer",
    "DevOps & Platform Engineer",
])
def test_p2_redirect_rejects_inexact_job_title(browser, F, tmp_path, bad_title):
    start = "https://careers.acme.example/jobs/devops"
    target = "https://job-boards.greenhouse.io/acme/jobs/999"
    res, events = _run(
        browser, F, tmp_path, start,
        {
            start: _redirect_html(target),
            target: _form(page_title=f"{bad_title} - Acme Corp", heading=bad_title),
        },
        dry=False,
    )
    assert res["status"] == "no_form" and res["reason_code"] == "unverified_redirect", res
    assert res["filled"] == 0 and res["submission_attempted"] is False
    assert events == []


def test_p2_cross_origin_iframe_with_wrong_title_is_rejected(browser, F, tmp_path):
    start = "https://careers.acme.example/jobs/devops"
    frame_url = "https://job-boards.greenhouse.io/acme/jobs/999"
    outer = (
        "<!doctype html><html><head><title>DevOps Engineer - Acme Corp</title></head>"
        f"<body><h1>DevOps Engineer</h1><iframe src='{frame_url}' width='900' height='900'></iframe></body></html>"
    )
    inner = _form(page_title="Marketing Engineer - Acme Corp", heading="Marketing Engineer")
    res, events = _run(browser, F, tmp_path, start, {start: outer, frame_url: inner}, dry=False)
    assert res["status"] == "no_form" and res["reason_code"] == "unverified_redirect", res
    assert res["filled"] == 0 and res["submission_attempted"] is False
    assert events == []


def test_p2_redirect_to_exact_workday_tenant_and_title_accepted(browser, F, tmp_path):
    start = "https://careers.acme.example/jobs/devops"
    target = "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/DevOps-Engineer_R1"
    res, events = _run(browser, F, tmp_path, start, {start: _redirect_html(target), target: _form()}, dry=True)
    assert res["status"] == "dry_filled" and res.get("ats") == "workday", res
    assert res.get("verified_url") == target
    assert events == []


# ---------------------------------------------------------------- P16: shared Workday host predicate

@pytest.mark.parametrize("url", [
    "https://acme.wd3.myworkdaysite.com/recruiting/acme/External/job/Pune/DevOps_R1",
    "https://wd3.myworkdaysite.com/recruiting/acme/External/job/Pune/DevOps_R1",
    "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/DevOps_R1",
    "https://wd3.myworkdaysite.com.evil.example/recruiting/acme/External/job/Pune/DevOps_R1",
    "https://myworkdayjobs.com/job/1",
])
def test_p16_workday_host_predicate_consistent(url):
    host = urlsplit(url).hostname or ""
    assert (ats.detect(url) == "workday") is ats_preflight.is_workday_host(host)


def test_p16_tenant_prefixed_myworkdaysite_accepted_by_both():
    url = "https://acme.wd3.myworkdaysite.com/recruiting/acme/External/job/Pune/DevOps_R1"
    assert ats.detect(url) == "workday"
    assert ats_preflight.is_workday_host("acme.wd3.myworkdaysite.com") is True
    assert ats_preflight.endpoint(url) == "https://acme.wd3.myworkdaysite.com/wday/cxs/acme/External/job/Pune/DevOps_R1"


# ---------------------------------------------------------------- P17: duplicate submit ownership

def test_p17_duplicate_submit_with_real_submit_outside_form_and_promo_form_stops(browser, F, tmp_path):
    url = "https://careers.acme.example/jobs/devops"
    html = """<!doctype html><html><head><title>DevOps Engineer</title></head><body>
    <h1>DevOps Engineer</h1>
    <div role="dialog" aria-label="Job application">
      <label for="em">Email *</label><input id="em" type="email" required>
      <label for="ph">Phone *</label><input id="ph" type="tel" required>
      <button type="button" onclick="fetch('/__event/real_submit')">Submit application</button>
      <form id="promo-form" onsubmit="event.preventDefault();fetch('/__event/promo_submit')">
        <button type="submit">Apply</button>
      </form>
    </div></body></html>"""
    res, events = _run(browser, F, tmp_path, url, {url: html}, dry=False)
    assert res["status"] == "unresolved", res
    assert "Multiple active navigation controls" in res["reason"], res
    assert res["submission_attempted"] is False
    assert events == []


def test_p17_duplicate_submit_prefers_form_owning_collected_fields(browser, F, tmp_path):
    url = "https://apply.workable.com/acme/j/123/apply/"
    promo = '<form id="promo-form" onsubmit="event.preventDefault();fetch(\'/__event/promo_apply\')"><button type="submit">Apply</button></form>'
    res, events = _run(
        browser, F, tmp_path, url,
        {url: _form(outside_header=promo)},
        dry=False,
    )
    assert res["status"] == "applied", res
    assert events == ["form_submit", "submitted"]
