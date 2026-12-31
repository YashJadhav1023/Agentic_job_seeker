"""One employer requisition reached from several job rows shares one application, and the owner sees why and where."""
import json
from types import SimpleNamespace

import pytest

import attention
import career_resolve
import copilot
import core
import form_qa
import phone_alerts
import review_inbox
import selected_apply
import server_apply
from posting_identity import requisition, same_vacancy, vacancy_parts
from test_r7_routes import linkedin_external
from test_r9_dupes import add_job, add_task
from test_selected_apply import candidate  # noqa: F401 - pytest fixture

PAGE = "https://job-boards.eu.greenhouse.io/examplecorp/jobs/4700000101"
SHORT = "https://grnh.se/ab12cd34"
UNSENT = {"status": "unresolved", "reason_code": "input_required", "submission_attempted": False, "submission_confirmed": False}
SENT = {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False}
UUID = "0f8fad5b-d9cb-469f-a165-70867728950e"


def linkedin(n):
    return f"https://www.linkedin.com/jobs/view/40000000{n:02d}"


def guard(job_id):
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())
        target = job["apply_url"] or job["url"]
        found = selected_apply._submission_guard(db, job, target)
        snapshot = server_apply._submission_guard_snapshot(db, selected_apply, vacancy_parts)
        assert server_apply._guard_blocked(snapshot, job, target, same_vacancy, vacancy_parts) == found  # the list agrees
    return found


@pytest.mark.parametrize("url", [
    PAGE + "?gh_src=abc&utm_source=x",
    "https://boards.eu.greenhouse.io/examplecorp/jobs/4700000101",
    "https://boards.greenhouse.io/embed/job_app?for=examplecorp&token=4700000101",
    "https://boards.greenhouse.io/embed/job_app?token=4700000101",
    "https://careers.example.org/openings/devops?gh_jid=4700000101",
])
def test_every_address_of_a_greenhouse_vacancy_is_the_same_requisition(url):
    assert requisition(url) == requisition(PAGE) == ("greenhouse", "", "4700000101")


@pytest.mark.parametrize("left,right,same", [
    (f"https://jobs.lever.co/acme/{UUID}", f"https://jobs.lever.co/acme/{UUID}/apply?lever-source=x", True),
    (f"https://jobs.ashbyhq.com/acme/{UUID}/application", f"https://acme.example.org/jobs?ashby_jid={UUID}", True),
    ("https://acme.wd3.myworkdayjobs.com/en-US/Ext/job/Pune/Dev_JR-1234",
     "https://wd3.myworkdaysite.com/recruiting/acme/Other/job/Pune/Dev_JR-1234/apply/applyManually", True),
    ("https://acme.wd3.myworkdayjobs.com/Ext/job/Pune/Dev_JR-1234", "https://beta.wd3.myworkdayjobs.com/Ext/job/Pune/Dev_JR-1234", False),
    ("https://boards.greenhouse.io/acme/jobs/123", "https://boards.greenhouse.io/beta/jobs/123", False),
    (PAGE, PAGE.replace("0101", "0102"), False),
])
def test_requisitions_of_other_systems(left, right, same):
    assert requisition(left) and requisition(right)
    assert (requisition(left) == requisition(right)) is same


@pytest.mark.parametrize("url", ["https://careers.example.org/jobs", "https://www.linkedin.com/jobs/view/4000000001",
                                 "https://x.example.org/?gh_jid=12", "https://x.example.org/?gh_jid=4700000101&gh_jid=4700000102",
                                 "https://boards.greenhouse.io/examplecorp", "", None, "http://[bad"])
def test_a_link_without_a_requisition_proves_nothing(url):
    assert requisition(url) is None


@pytest.mark.parametrize("state,result,status", [("form_unconfirmed", SENT, "unresolved"), ("applied", {"status": "applied"}, "already_applied")])
def test_the_second_listing_is_blocked_by_requisition_when_names_differ(state, result, status):
    first = add_job(SHORT, title="DevOps Engineer, Widgets", company="ExampleCorp")
    task = add_task(first, state, result, method="career", target=PAGE)
    second = add_job(linkedin(1), title="Devops engineer (Widgets)", company="Example Corp Group",
                     apply_url="https://careers.example.org/x?gh_jid=4700000101")
    found = guard(second)
    assert found["status"] == status and found["blocking_job_id"] == first and found["blocking_task_id"] == task
    assert guard(add_job(linkedin(2), apply_url=PAGE.replace("0101", "0102"))) is None


def test_the_link_an_earlier_attempt_found_identifies_the_board_listing():
    first = add_job(SHORT, title="DevOps Engineer, Widgets", company="ExampleCorp")
    second = add_job(linkedin(1), title="DevOps", company="EC")
    add_task(second, "needs_review", {**linkedin_external(SHORT), "reason_code": "route_unverified"}, target=linkedin(1))
    assert guard(second) is None
    add_task(first, "form_unconfirmed", SENT, method="career", target=PAGE)
    assert guard(second)["blocking_job_id"] == first  # the same short link
    third = add_job(linkedin(3), title="Ops", company="EC")
    add_task(third, "needs_review", {**linkedin_external("https://grnh.se/zz99zz99"), "employer_url": PAGE}, target=linkedin(3))
    assert guard(third)["blocking_job_id"] == first  # another short link that led to the same page


def test_a_route_that_sent_nothing_leaves_the_other_one_open():
    first = add_job(SHORT, apply_url=PAGE)
    add_task(first, "requires_input", UNSENT, method="career", target=PAGE)
    second = add_job(linkedin(1), title="Other words", company="EC", apply_url=PAGE)
    assert guard(second) is None
    with core.db() as db:
        assert selected_apply.elsewhere(db, [dict(db.execute("SELECT * FROM jobs WHERE id=?", (second,)).fetchone())]) == {}


def test_a_running_copy_blocks_by_requisition():
    first = add_job(SHORT, title="A", company="X")
    task = add_task(first, "running", {}, method="career", target=PAGE, run_id="r1")
    second = add_job(linkedin(1), title="B", company="Y", apply_url=PAGE + "?gh_src=1")
    with core.db() as db:
        job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (second,)).fetchone())
        assert selected_apply.active_task(db, job, job["apply_url"])["id"] == task
        assert selected_apply._active_vacancy_copy(db, job)["id"] == first
        assert selected_apply.elsewhere(db, [job])[second]["state"] == "in_progress"


def _run_linkedin(profile, job_id, link, monkeypatch, verify):
    entered = []

    def execute(job, method, dry):
        entered.append(method)
        return linkedin_external(link) if method == "linkedin" else {"status": "applied", "submission_attempted": True,
                                                                    "submission_confirmed": True}
    monkeypatch.setattr(career_resolve, "verify_explicit_route", verify)
    queued = selected_apply.enqueue(profile, [job_id], False)
    selected_apply.run(queued["task_id"], profile=profile, execute=execute, emit=lambda *a, **k: None)
    with core.db() as db:
        row = db.execute("SELECT state,result FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
        status = db.execute("SELECT status FROM jobs WHERE id=?", (job_id,)).fetchone()[0]
    return entered, row["state"], json.loads(row["result"]), status


def test_board_listing_that_leads_to_a_page_in_progress_is_left_alone(candidate, monkeypatch):  # noqa: F811
    first = add_job(SHORT, title="A", company="X")
    add_task(first, "running", {}, method="career", target=PAGE, run_id="r1")
    second = add_job(linkedin(1), title="B", company="Y")
    entered, state, result, status = _run_linkedin(candidate, second, PAGE, monkeypatch, lambda job, value, http=None, detail=None: value)
    assert entered == ["linkedin"] and state == "cancelled" and status == "scored"
    assert result["blocking_job_id"] == first and result["submission_attempted"] is False
    assert f"job #{first}" in result["reason"]


def _mismatch(job, value, http=None, detail=None):
    detail.update(why="location_mismatch", target=PAGE, listing="Pune, India", employer="Hyderabad, India")
    return ""


def _unverified(candidate, monkeypatch):  # noqa: F811
    job = add_job(linkedin(1), title="DevOps Engineer", company="ExampleCorp", location="Pune")
    _, state, result, _ = _run_linkedin(candidate, job, SHORT, monkeypatch, _mismatch)
    assert state == "needs_review" and result["reason_code"] == "route_unverified"
    return job, result


def test_unverified_route_names_the_page_and_the_detail_that_differs(candidate, monkeypatch):  # noqa: F811
    job, result = _unverified(candidate, monkeypatch)
    assert result["employer_url"] == PAGE and PAGE in result["reason"]
    item = review_inbox.items()[0]
    assert item["job_id"] == job and item["need"] == "company_site"
    assert item["employer_url"] == item["apply_url"] == item["display"]["url"] == PAGE
    assert item["board_url"] == item["url"] == linkedin(1)
    assert item["route_check"] == {"field": "location", "listing": "Pune, India", "employer": "Hyderabad, India"}
    assert '"Pune, India"' in item["reason"] and '"Hyderabad, India"' in item["reason"]
    assert item["copilot_eligible"] is True
    with core.db() as db:
        assert not db.execute("SELECT apply_url FROM jobs WHERE id=?", (job,)).fetchone()[0]  # only the owner trusts it
        listed = selected_apply.decorate([dict(db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone())])[0]
    assert listed["display"]["url"] == PAGE
    with core.db() as db:
        run_id = db.execute("SELECT run_id FROM application_tasks WHERE job_id=?", (job,)).fetchone()[0]
    assert core.application_outcomes(run_id)[0]["display"]["url"] == PAGE  # Runs opens the same page


def test_copilot_opens_and_fills_the_page_the_owner_checks(candidate, monkeypatch):  # noqa: F811
    job, _ = _unverified(candidate, monkeypatch)
    payload = copilot.payload(job, candidate)
    assert payload["url"] == PAGE and "duplicate_of" not in payload
    assert "https://job-boards.eu.greenhouse.io" in payload["allowed_origins"]
    assert not any("linkedin.com" in origin for origin in payload["allowed_origins"])


def test_copilot_expands_an_older_stored_short_link(candidate, monkeypatch):  # noqa: F811
    job = add_job(linkedin(1))
    add_task(job, "needs_review", {**linkedin_external(SHORT), "reason_code": "route_unverified"}, target=linkedin(1))
    import requests
    calls = []

    def get(url, **kw):
        calls.append((url, kw["allow_redirects"]))
        return SimpleNamespace(status_code=302, headers={"Location": PAGE})
    monkeypatch.setattr(requests, "get", get)
    assert copilot.payload(job, candidate)["url"] == PAGE
    assert calls == [(SHORT, False)]


@pytest.mark.parametrize("status,to", [(302, "https://evil.example.org/greenhouse.io"), (302, "http://boards.greenhouse.io/a/jobs/1"),
                                       (200, PAGE), (302, "https://greenhouse.io.example.org/x")])
def test_a_short_link_that_leads_elsewhere_is_not_expanded(monkeypatch, status, to):
    import requests
    monkeypatch.setattr(requests, "get", lambda *a, **k: SimpleNamespace(status_code=status, headers={"Location": to}))
    assert selected_apply.expand_short_link(SHORT) == SHORT


@pytest.mark.parametrize("link", ["https://127.0.0.1/jobs/1", "http://careers.example.org/jobs/1", "javascript:alert(1)",
                                  "https://user:pw@careers.example.org/jobs/1", linkedin(1)])
def test_an_unsafe_employer_address_is_never_offered(link):
    result = {**linkedin_external(link), "reason_code": "route_unverified", "employer_url": link}
    assert selected_apply.advertised_employer_page("linkedin", result, linkedin(1)) == ""


def test_review_card_of_the_second_listing_points_to_the_first():
    first = add_job(SHORT, title="DevOps Engineer, Widgets", company="ExampleCorp")
    second = add_job(linkedin(1), title="DevOps", company="EC")
    add_task(second, "needs_review", {**linkedin_external(SHORT), "reason_code": "route_unverified", "employer_url": PAGE}, target=linkedin(1))
    sent = add_task(first, "form_unconfirmed", SENT, method="career", target=PAGE)
    cards = {i["job_id"]: i for i in review_inbox.items()}
    copy = cards[second]["duplicate_of"]
    assert (copy["job_id"], copy["task_id"], copy["state"], copy["title"]) == (first, sent, "check_sent", "DevOps Engineer, Widgets")
    assert cards[second]["reason"] == copy["message"] and f"job #{first}" in copy["message"]
    assert cards[second]["copilot_eligible"] is False
    assert "duplicate_of" not in cards[first]
    assert copilot.payload(second, {"applicant": {}})["duplicate_of"]["job_id"] == first


def test_nothing_sent_lists_the_missing_answers():
    asked = ["Do you hold any other offers?", "Do any relatives work here?"]
    job = add_job(PAGE)
    add_task(job, "requires_input", {**UNSENT, "reason_code": "answers_not_accepted", "reason": "Nothing was sent: the form kept two fields empty.",
                                     "missing_fields": [{"label": q, "kind": "select", "options": ["Yes", "No"]} for q in asked]},
             method="career", target=PAGE)
    item = review_inbox.items()[0]
    assert item["need"] == "answer" and item["not_sent"] is True and item["missing"] == asked
    assert item["reason"] == "Not sent: 2 answers missing."
    assert review_inbox.missing_labels({"missing_questions": asked + asked[:1]}) == asked


@pytest.fixture
def late(monkeypatch):
    def make(state, result=None):
        job = add_job(PAGE, title="DevOps Engineer", company="ExampleCorp")
        add_task(job, state, result or {}, method="career", target=PAGE, run_id="run-late")
        monkeypatch.setattr(attention, "_notify", lambda *a, **k: False)
        with attention.question_meta("Do you hold any other offers?", choices=["Yes", "No"]):
            rid = attention.request("question", "ExampleCorp", PAGE, "Do you hold any other offers?",
                                    job="DevOps Engineer @ ExampleCorp", profile={}, run_id="run-late", location="Pune, India")
        attention.resolve(rid, "expired")
        return rid
    return make


@pytest.mark.parametrize("state,result,continues", [("running", None, True), ("requires_input", UNSENT, True),
                                                    ("form_unconfirmed", SENT, False), ("requires_input", SENT, False)])
def test_a_late_answer_says_whether_the_application_still_uses_it(late, state, result, continues):
    rid = late(state, result)
    answered = attention.answer_or_remember(rid, "No")
    assert answered["saved_for_next_time"] is True and answered.get("continues", False) is continues
    assert ("will continue" in phone_alerts.result_page(answered)) is continues
    assert form_qa.answers("ExampleCorp", location="Pune, India")
    assert attention.answer_or_remember(rid, "Yes") == {"closed": False, "saved_for_next_time": False, "already_answered": True}


def test_elsewhere_stays_fast_with_a_long_history():
    import time
    for n in range(1500):
        add_task(add_job(f"https://boards.greenhouse.io/c{n}/jobs/{5000000 + n}", title=f"T{n}", company=f"C{n}"), "applied",
                 {"status": "applied", "reason": "x" * 2000}, method="career", target=f"https://boards.greenhouse.io/c{n}/jobs/{5000000 + n}")
    with core.db() as db:
        jobs = [dict(r) for r in db.execute("SELECT * FROM jobs ORDER BY id LIMIT 50")]
        start = time.monotonic()
        assert selected_apply.elsewhere(db, jobs) == {}
        assert time.monotonic() - start < 2
