"""A vacancy that was applied to, maybe sent, is on hold or was skipped by the owner is never opened again, whatever address,
number form or employer name another listing of it carries."""
import json
from datetime import timedelta

import pytest

import career_discovery as cd
import core
import durable
import posting_identity as pi
import selected_apply
import server_apply
from posting_identity import same_vacancy, vacancy_parts
from found_jobs_kit import lookups  # noqa: F401 - pytest fixture
from test_r9_dupes import add_job, add_task

GLUED = "https://careers.quillmoordata.com/global/en/job/QMD1GLOBALR904417EXTERNALENGLOBAL"
WORKDAY = "https://quillmoorlimited.wd3.myworkdayjobs.com/QM_Careers/job/pune/Site-Reliability-Engineer_R-904417"
PORTAL = "https://quillmoor.phenompeople.com/global/en/job/QMD1GLOBALR904417EXTERNALENGLOBAL"
UNSENT = {"status": "manual", "reason_code": "account_required", "submission_attempted": False, "submission_confirmed": False}
SENT = {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False}
TITLE = "Site Reliability Engineer"


@pytest.mark.parametrize("url,numbers", [
    (GLUED, {"904417"}), (GLUED + "/Site-Reliability-Engineer?utm_source=x", {"904417"}), (PORTAL, {"904417"}), (WORKDAY, {"904417"}),
    (WORKDAY + "-1", {"904417"}), (WORKDAY + "/apply/applyManually", {"904417"}),
    ("https://careers.quillmoordata.com/global/en/job/904417/Site-Reliability-Engineer", {"904417"}),
    ("https://careers.quillmoordata.com/global/en/apply?jobSeqNo=QMD1GLOBALR904417EXTERNALENGLOBAL", {"904417"}),
    ("https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_R-0904417", {"904417"}),
    ("https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_R-2026-51382", {"2026-51382"}),
    ("https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_R-2025-51382", {"2025-51382"}),
    ("https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_ENG-4711", {"eng-4711"}),
    ("https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_FIN-4711", {"fin-4711"}),
    ("https://jobs.quillmoor.com/jobs/r-88120-devops", {"88120"}),
    ("https://jobs.quillmoor.com/jobs/R-2025-51382", {"2025-51382"}),
    ("https://jobs.quillmoor.com/jobs/R-2025-99999", {"2025-99999"}),
    ("https://jobs.quillmoor.com/jobs/R-2025-51382-sre", {"2025-51382"}),
    ("https://jobs.quillmoor.com/jobs/JR-2026-10001", {"2026-10001"}),
    ("https://jobs.quillmoor.com/jobs/REQ-2026-20002", {"2026-20002"}),
    ("https://careers.quillmoor.com/apply?jobSeqNo=ABC1234567EXT", {"1234567"}),
    ("https://jobs.quillmoor.com/firm/90210/jobs/engineer-4711", {"4711"}),
    # The postcode in the words of an address is no vacancy number.
    ("https://jobs.quillmoor.com/job/Pune-Platform-Engineer-MH-411045/1380021457/", {"1380021457"}),
    ("https://jobs.quillmoor.com/jobs/platform-engineer-31093", {"31093"}),
    ("https://jobs.quillmoor.com/careers", set()), ("https://jobs.quillmoor.com/jobs/platform-engineer", set()),
    ("https://jobs.quillmoor.com/news/2026/jobs/platform-engineer", set()), ("", set()), ("http://[bad", set()),
])
def test_the_number_is_found_whatever_is_glued_to_it(url, numbers):
    assert set(pi.vacancy_numbers(url)) == numbers


def row(company, url, title=TITLE, location="Pune, India", **more):
    return {"company": company, "url": url, "apply_url": "", "title": title, "location": location, "description": "", **more}


@pytest.mark.parametrize("left,right,same", [
    (row("careers.quillmoordata.com", GLUED), row("quillmoorlimited", WORKDAY), True),
    (row("careers.quillmoordata.com", GLUED), row("Quillmoor Data, Inc.", "https://www.linkedin.com/jobs/view/4000000001", apply_url=PORTAL), True),
    # Another wording of the title is still the same number at the same employer.
    (row("Quillmoor Data", GLUED), row("Quillmoor", WORKDAY, title="SRE II"), True),
    # The same company, title and place, without any number in common.
    (row("careers.quillmoordata.com", GLUED), row("Quillmoor Data, Inc.", "https://www.linkedin.com/jobs/view/4000000001"), True),
    (row("careers.quillmoordata.com", GLUED, location="Hyderabad, Telang\u0101na"),
     row("Quillmoor Data", "https://www.linkedin.com/jobs/view/4000000001", location="Hyderabad, Telangana, India"), True),
    # A stranger with the same number, another city, another role: all different vacancies.
    (row("Quillmoor Data", GLUED), row("Brackenfold", "https://brackenfold.wd1.myworkdayjobs.com/Ext/job/Oslo/Chef_R-904417", title="Chef"), False),
    (row("Alderwick", "https://jobs.alderwick.com/jobs/4711"), row("Brackenfold", "https://jobs.brackenfold.com/jobs/4711"), False),
    (row("Quillmoor Data", GLUED), row("Quillmoor Data", "https://www.linkedin.com/jobs/view/4000000001", location="Oslo, Norway"), False),
    (row("Quillmoor Data", GLUED), row("Quillmoor Data", "https://www.linkedin.com/jobs/view/4000000001", title="Data Analyst"), False),
    # One of them names a country only: in doubt it is the same.
    (row("Quillmoor", "https://quillmoor.bamboohr.com/careers/201", location="Austin, TX"), row("Quillmoor", "https://quillmoor.bamboohr.com/careers/202", location="United States"), True),
    (row("Quillmoor", "https://quillmoor.bamboohr.com/careers/201", location="Remote"), row("Quillmoor", "https://quillmoor.bamboohr.com/careers/202", location="Remote, India"), True),
])
def test_one_opening_under_several_names(left, right, same):
    assert pi.same_opening(left, right) is same and pi.same_opening(right, left) is same


def guard(job_id):
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
        target = job["apply_url"] or job["url"]
        found = selected_apply._submission_guard(db, job, target)
        assert selected_apply._submission_guard(db, job, target, near=selected_apply._Near(db)) == found  # the quick way agrees
        snapshot = server_apply._submission_guard_snapshot(db, selected_apply, vacancy_parts)
        assert server_apply._guard_blocked(snapshot, job, target, same_vacancy, vacancy_parts) == found  # and the list
    return found


@pytest.mark.parametrize("state,result,status", [("form_unconfirmed", SENT, "unresolved"), ("applied", {"status": "applied"}, "already_applied")])
def test_an_application_sent_later_still_blocks_the_other_address(state, result, status):
    """The copy was let in while nothing had been sent; then the other listing is applied to."""
    copy = add_job(GLUED, company="Quillmoor Data", title=TITLE, location="Pune")
    other = add_job(WORKDAY, company="quillmoorlimited", title=TITLE + " II", location="pune")
    stranger = add_job("https://brackenfold.wd1.myworkdayjobs.com/Ext/job/Oslo/Chef_R-904417", company="Brackenfold", title="Chef", location="Oslo")
    assert guard(copy) is None
    task = add_task(other, state, result, method="career", target=WORKDAY)
    found = guard(copy)
    assert found["status"] == status and found["blocking_job_id"] == other and found["blocking_task_id"] == task
    assert guard(stranger) is None


def test_a_running_application_blocks_the_other_address():
    copy = add_job(GLUED, company="Quillmoor Data", title=TITLE)
    other = add_job(WORKDAY, company="quillmoorlimited", title="SRE", location="pune")
    add_task(other, "running", {}, method="career", target=WORKDAY, run_id="r1")
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (copy,)).fetchone())
        for near in (None, selected_apply._Near(db)):
            assert selected_apply._active_vacancy_copy(db, job, near=near)["id"] == other


def test_a_job_he_holds_back_holds_the_other_address_too():
    copy = add_job(GLUED, company="Quillmoor Data", title=TITLE)
    other = add_job(WORKDAY, company="quillmoorlimited", title="SRE", location="pune")
    core.kv_set(f"owner_hold:{other}", {"at": core.now_iso()})
    assert guard_status(copy) == durable.HOLD_REASON


def guard_status(job_id):
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
        return (selected_apply._submission_guard(db, job, job["url"]) or {}).get("reason")


# ---------------------------------------------------------------- the jobs that were put aside
WRAPPER = "https://freehire.me/api/v1/go/site-reliability-engineer-quillmoor-1?src=web"


def put_aside(company="careers.quillmoordata.com", url=WRAPPER, title=TITLE, location="Pune, India", reason=cd.UNSAFE_SKIP_REASON, found="", ext="q1"):
    with core.db() as db:
        return db.execute(
            "INSERT INTO jobs(source,ext_id,url,apply_url,title,company,location,description,status,reason,jd_emails,found_at,updated_at)"
            " VALUES('career-freehire',?,?,?,?,?,?,'','skip',?,'[]',?,?)",
            (ext, url, url, title, company, location, reason, found or core.now_iso(), core.now_iso())).lastrowid


def touch(how):
    """Another listing of the vacancy, in every state that must keep this one shut."""
    other = add_job(WORKDAY, company="quillmoorlimited", title=TITLE, location="pune", status={
        "applied": "applied", "maybe sent": "form_unconfirmed", "submitted": "form_submitted", "emailed": "emailed",
        "skipped by him": "skip", "kept aside": "skip"}.get(how, "scored"))
    reasons = {"skipped by him": "Skipped by owner in review inbox", "kept aside": "Not sent (you confirmed it). Kept aside until the form fix is ready."}
    with core.db() as db:
        db.execute("UPDATE jobs SET reason=? WHERE id=?", (reasons.get(how, ""), other))
        if how == "sent by an old bot":
            db.execute("DELETE FROM jobs WHERE id=?", (other,))
            db.execute("INSERT INTO applications(platform,title,company,url,status) VALUES('career',?,'quillmoorlimited',?,'applied')", (TITLE, WORKDAY))
        if how == "opened on his phone":
            db.execute("INSERT INTO phone_handoffs(job_id,event,recorded_at) VALUES(?,'opened','')", (other,))
    if how == "on hold":
        add_task(other, "needs_review", UNSENT, method="career", target=WORKDAY)
    if how == "not sent, kept":
        add_task(other, "reviewed_not_submitted", UNSENT, method="career", target=WORKDAY)
    return other


@pytest.mark.parametrize("how", ["applied", "maybe sent", "submitted", "emailed", "skipped by him", "kept aside", "on hold", "not sent, kept",
                                 "sent by an old bot", "opened on his phone"])
@pytest.mark.parametrize("target", [GLUED, PORTAL, GLUED + "/Site-Reliability-Engineer", "https://careers.quillmoordata.com/jobs/sre"])
def test_a_vacancy_he_or_the_app_already_dealt_with_stays_shut(how, target, lookups):
    other = touch(how)
    job = put_aside()
    lookups.answers[WRAPPER] = target
    lookups.pages[target] = {"says": "company", "name": "Quillmoor Data", "url": target}
    cd.look_again(lookups.profile, lookups.config)
    with core.db() as db:
        kept = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone())
        assert kept["status"] == "skip" and kept["url"] == WRAPPER
        assert "same vacancy" in kept["reason"].lower() and (how == "sent by an old bot" or f"#{other}" in kept["reason"])
        assert not db.execute("SELECT 1 FROM application_tasks WHERE job_id=?", (job,)).fetchone()
    assert lookups.opened == []  # its page was not even read
    cd.look_again(lookups.profile, lookups.config)
    assert len(lookups.asked) <= 1


def test_a_new_find_of_such_a_vacancy_is_not_let_in_either(lookups):
    other = touch("maybe sent")
    lookups.answers[WRAPPER] = GLUED
    lookups.pages[GLUED] = {"says": "company", "name": "Quillmoor Data", "url": GLUED}
    got = cd._record_job(lookups.profile, lookups.profile, TITLE, {"company": "careers.quillmoordata.com", "title": TITLE, "location": "Pune",
                         "external_id": "q1", "url": "", "apply_url": WRAPPER}, "career-freehire", cd.new_state())
    assert not got["saved"]
    with core.db() as db:
        kept = dict(db.execute("SELECT * FROM jobs WHERE ext_id='q1'").fetchone())
    assert kept["status"] == "skip" and f"#{other}" in kept["reason"]


def test_a_listing_the_app_itself_sorted_out_does_not_shut_the_employers_own_page(lookups):
    """A board copy that only failed a filter is no decision of his and no attempt."""
    board = add_job("https://www.linkedin.com/jobs/view/4000000009", company="Quillmoor Data", title=TITLE, location="Pune", status="skip")
    with core.db() as db:
        db.execute("UPDATE jobs SET reason='score 12 < 45' WHERE id=?", (board,))
    job = put_aside()
    lookups.answers[WRAPPER] = GLUED
    lookups.pages[GLUED] = {"says": "company", "name": "Quillmoor Data", "url": GLUED}
    cd.look_again(lookups.profile, lookups.config)
    with core.db() as db:
        assert dict(db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone())["status"] == "new"


def test_an_attempt_on_the_job_itself_is_never_undone(lookups):
    for n, event in enumerate(("task", "attempt", "phone", "his words")):
        url = WRAPPER.replace("-1?", f"-{n}?")
        job = put_aside(url=url, title=f"{TITLE} {'ABCD'[n]}", ext=f"q{n}", reason="Skipped by owner in review inbox" if event == "his words" else cd.UNSAFE_SKIP_REASON)
        if event == "task":
            add_task(job, "needs_review", UNSENT, method="career", target=url, ago=timedelta(hours=1))
        with core.db() as db:
            if event == "attempt":
                db.execute("INSERT INTO form_attempts(job_id,status) VALUES(?,'error')", (job,))
            if event == "phone":
                db.execute("INSERT INTO phone_handoffs(job_id,event,recorded_at) VALUES(?,'opened','')", (job,))
            before = json.dumps([dict(r) for r in db.execute("SELECT * FROM jobs WHERE id=?", (job,))])
        cd.look_again(lookups.profile, lookups.config)
        with core.db() as db:
            assert json.dumps([dict(r) for r in db.execute("SELECT * FROM jobs WHERE id=?", (job,))]) == before
    assert lookups.asked == []


# ---------------------------------------------------------------- follow-up safety traps
@pytest.mark.parametrize("left,right", [
    (row("Acme", "https://jobs.acme.com/jobs/4711", title="Engineer"), row("Acme Health", "https://jobs.acmehealth.com/jobs/4711", title="Analyst")),
    (row("Quillmoor", "https://jobs.quillmoor.com/jobs/123456", title=TITLE), row("Brackenfold", "https://jobs.brackenfold.com/jobs/123456", title=TITLE)),
    (row("Blue Tech", "https://bluetech.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_R-11111", title=TITLE),
     row("Blue Systems", "https://bluesystems.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_R-22222", title=TITLE)),
    (row("Quillmoor", "https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_R-2025-51382", title="SRE 2025"),
     row("Quillmoor", "https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_R-2026-51382", title="SRE 2026")),
    (row("Quillmoor", "https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_ENG-4711", title="Engineering Lead"),
     row("Quillmoor", "https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_FIN-4711", title="Finance Lead")),
])
def test_distinct_employers_and_requisitions_never_merge(left, right):
    assert pi.shared_number(left, right) is False
    assert pi.same_opening(left, right) is False


def test_distinct_requisition_numbers_never_share_number_even_with_same_title():
    assert pi.shared_number(
        row("Quillmoor", "https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_R-2025-51382", title=TITLE),
        row("Quillmoor", "https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_R-2026-51382", title=TITLE),
    ) is False
    assert pi.shared_number(
        row("Quillmoor", "https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_ENG-4711", title=TITLE),
        row("Quillmoor", "https://quillmoor.wd1.myworkdayjobs.com/Ext/job/Pune/Dev_FIN-4711", title=TITLE),
    ) is False
    assert pi.same_opening(
        row("Quillmoor", "https://jobs.quillmoor.com/jobs/R-2025-51382", title="SRE", location="Pune"),
        row("Quillmoor", "https://jobs.quillmoor.com/jobs/R-2025-99999", title="Backend", location="Delhi"),
    ) is False
    assert pi.same_opening(
        row("Quillmoor", "https://jobs.quillmoor.com/jobs/JR-2026-10001", title="SRE", location="Pune"),
        row("Quillmoor", "https://jobs.quillmoor.com/jobs/JR-2026-20002", title="Backend", location="Delhi"),
    ) is False


def test_campus_and_otherhost_and_agency_code_stay_refused():
    import career_resolve as cr
    assert selected_apply._ats_tenant_owned("https://campus.bamboohr.com/careers/201", "Camp", cr) is False
    assert cd._company_matches_host("Quillmoor", "https://quillmoor.otherhost.com/jobs/1") is False
    assert cr._tenant_allows("https://alderwickstaffing123.bamboohr.com/careers/201", "Quillmoor") is False
    assert cr.address_tenant("https://jobs.smartrecruiters.com/oneclick-ui/company/alderwick/publication/12345") == "alderwick"
    assert cr.lists_jobs("https://jobs.lever.co/quillmoor?department=123") is True
    assert cr.lists_jobs("https://job-boards.greenhouse.io/quillmoor/jobs") is True
    assert cr.lists_jobs("https://quillmoor.wd3.myworkdayjobs.com/External") is True
    assert cr._title_names("Site Reliability Engineer at Quillmoor (via Alderwick Staffing)", TITLE, "Quillmoor") is False


def test_owner_hold_blocks_reopening_waiting_job_and_dedups_manual_tasks(lookups):
    jid = put_aside(ext="hold1", url=WRAPPER)
    core.kv_set(f"owner_hold:{jid}", {"at": core.now_iso()})
    lookups.answers[WRAPPER] = "https://jobs.lever.co/quillmoor/00000001-d9cb-469f-a165-70867728950e"
    cd.look_again(lookups.profile, lookups.config)
    with core.db() as db:
        assert dict(db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone())["status"] == "skip"
    assert lookups.asked == []

    # Two wrappers resolving to the same manual URL in one batch create only one needs_review task.
    w1, w2 = "https://freehire.me/api/v1/go/dup-a?src=web", "https://freehire.me/api/v1/go/dup-b?src=web"
    manual = "https://jobs.alderwick.com/jobs/9999"
    put_aside(company="Quillmoor", ext="d1", url=w1, title=TITLE)
    put_aside(company="Quillmoor", ext="d2", url=w2, title=TITLE + " II")
    lookups.answers[w1] = manual
    lookups.answers[w2] = manual
    cd.look_again(lookups.profile, lookups.config)
    with core.db() as db:
        count = db.execute("SELECT COUNT(*) FROM application_tasks WHERE state='needs_review' AND target_url=?", (manual,)).fetchone()[0]
    assert count == 1
