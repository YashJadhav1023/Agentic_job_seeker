"""Attacks on the repairs of the hunters' findings (test_fix_breaks, test_more_layouts, test_fill_repairs): cases that none of them
had. A word nobody knows costs a question, never a wrong answer. Invented people and firms only; no browser."""
import copy
import json

import pytest

import attention
import api
import autopilot
import career_apply_decide as cad
import core
import form_qa
import phone_alerts
import post_scanner
import profile_settings
import question_meaning as qm
import selected_apply as sa
from career_apply_decide import decide
from flow_world import _undo, job, prof, spawned, task, world  # noqa: F401
from test_career_apply import F, YESNO, field, isolated_form_environment  # noqa: F401
from test_hunt_breaks_settings import fresh  # noqa: F401

JOB = {"id": 91, "title": "DevOps Engineer", "company": "Acme", "location": "Pune, India"}


def said(F, label, hint="", kind="text", **k):  # noqa: F811
    return decide(field(label, kind, hint=hint, **k), F, JOB)[:2]


ASK = "unresolved"


# ---------------------------------------------------------------- help texts that change the question
@pytest.mark.parametrize("label, hint", [
    ("Current company", "Our team asks for this at your first company"), ("Current company", "This will be used for the company you want to join"),
    ("Current company", "We only need this for people who are unemployed."), ("Current company", "We ask this of internal candidates only."),
    ("Current company", "We need this for students."), ("Current company", "This is used for the end client you serve."),
    ("Notice period", "We use this as the last working day"), ("Notice period", "We ask for this from the day of the offer"),
    ("Email", "We need this from a company domain"), ("Email", "It is used as your login name"),
    ("Name", "Do not include your surname"), ("Full name", "Do not enter your first name."), ("Full name", "Never write your middle name"),
    ("Full name", "e.g. Acme Corp"), ("Full name", "e.g. Mr"), ("Full name", "e.g. Mrs, Dr"), ("Company", "e.g. The Company You Apply To"), ("Company", "Example: Three Last Employers"),
    ("Company", "e.g. Dream Employer"), ("Expected salary", "We use this in US dollars."),
    ("Current company", "1 Enter the client | 2 Enter the agency"),
])
def test_a_help_text_that_asks_something_else_is_asked(F, label, hint):  # noqa: F811
    assert said(F, label, hint)[0] == ASK


@pytest.mark.parametrize("label, hint, value", [
    ("Notice period", "We ask this to plan your start.", "30 days"), ("Phone", "The hiring team may use this number to contact you about this job.", "+919876543210"),
    ("Email", "We will never share your email.", "asha@example.com"), ("Current company", "Your data is processed confidentially.", "Beta Corp"),
    ("Full name", "e.g. John Smith", "Asha Rao"), ("Company", "e.g. Orbit Labs", "Beta Corp"), ("Email", "We never send you spam.", "asha@example.com"),
])
def test_a_help_text_that_only_explains_changes_nothing(F, label, hint, value):  # noqa: F811
    assert said(F, label, hint) == ("fill", value)


@pytest.mark.parametrize("hint", ["Please do not enter the country code.", "Do not add the country code.", "Never write your country code", "Do not include a country code", "Without country code",
                                  "Do not type the country code."])
def test_a_number_without_its_country_code_in_every_wording(F, hint):  # noqa: F811
    assert said(F, "Phone", hint) == ("fill", "9876543210")


# ---------------------------------------------------------------- what he wants is no consent, and a mother tongue is no mother
@pytest.mark.parametrize("q, shape", [
    ("Would you accept a contract that has an end date?", "question"), ("Would you accept a job with night work?", "question"), ("Would you accept our terms?", "consent"),
    ("Do you accept the contract terms?", "consent"), ("Do you accept a processing of my data?", "consent")])
def test_accepting_a_contract_is_no_consent_and_accepting_terms_is(q, shape):
    asked = qm.understand({"label": q, "kind": "radio", "options": YESNO}, JOB)
    assert (asked.shape == "consent") == (shape == "consent"), asked


@pytest.mark.parametrize("a, b, same", [("Mother tongue", "What is your native language?", True), ("Native language", "What is your mother tongue?", True), ("Mother tongue", "What languages do you speak?", False),
                                        ("Mother tongue", "What is your mother's name?", False), ("What is your native language?", "What is your second language?", False),
                                        ("What is your native language?", "What is your mother's native language?", False), ("Mother tongue", "Native language of your spouse", False), ("Mother tongue", "Do you teach your native language?", False)])
def test_his_own_language_has_two_names(a, b, same):
    said = form_qa._same(a, b, (), (), "text", "A", "B", "", "")
    assert said == "same" if same else said != "same" and not ("native language" in b and form_qa.guards_pass(a, b, "", ""))  # nor is the AI asked


# ---------------------------------------------------------------- two questions in one
@pytest.mark.parametrize("q", [
    "Are you based in Kochi? If not, is your spouse willing to relocate?", "Are you based in Kochi? If not, is there someone who can host you?",
    "Are you based in Kochi? If not, does your employer allow remote work?", "Are you based in Kochi? If not, are you unwilling to relocate?",
    "Are you based in Kochi? If not, would you not relocate?", "Is your spouse based in Kochi? If not, are you willing to relocate?",
    "Are you authorized to work in India? If not, do you need sponsorship?", "Do you need visa sponsorship? If not, are you willing to relocate?"])
def test_a_pair_without_one_honest_answer_is_asked(F, q):  # noqa: F811
    assert said(F, q, kind="radio", options=YESNO)[0] == ASK


@pytest.mark.parametrize("q", ["Are you based in Pune? If not, are you willing to relocate?", "Are you based in Kochi? If no, are you willing to relocate?", "4. Are you based in Kochi? If not, are you willing to relocate?"])
def test_a_pair_with_one_answer_is_answered(F, q):  # noqa: F811
    assert said(F, q, kind="radio", options=YESNO)[0] != ASK


# ---------------------------------------------------------------- printed starts of addresses
@pytest.mark.parametrize("saved, start, typed", [
    ("https://www.linkedin.com/in/asha-rao/", "linkedin.com/in/", "asha-rao"), ("linkedin.com/in/asha-rao", "https://", "linkedin.com/in/asha-rao"),
    ("https://www.linkedin.com/in/asha-rao", "HTTPS://WWW.LINKEDIN.COM/IN/", "asha-rao"),
    ("asha-rao", "https://", None), ("asha-rao", "http://", None), ("https://github.com/asharao", "linkedin.com/in/", None), ("https://linkedin.com.example.net/in/asha", "linkedin.com/in/", None),
    ("https://www.linkedin.com/company/acme", "linkedin.com/in/", None)])
def test_only_the_rest_of_an_address_is_typed(F, saved, start, typed):  # noqa: F811
    act, value = said(dict(F, linkedin=saved), "LinkedIn profile", unit=start)
    assert (value if act == "fill" else None) == typed


# ---------------------------------------------------------------- one answer, one question
@pytest.mark.parametrize("a, b", [
    ("C# years", "C years"), ("C++ years", "C years"), ("C# years", "C++ years"), ("F# level", "F level"), ("ชื่อ", "นามสกุล"), ("이름", "성"), ("નામ", "અટક"), ("Год", "Город"), ("ስም", "የአባት ስም"), ("အမည်", "မြို့"), ("სახელი", "გვარი"), ("Անուն", "Ազգանուն"),
    ("Notice (days)", "Notice (months)")])
def test_two_questions_of_any_alphabet_never_share_an_answer(a, b):
    assert cad._once_key(field(a)) != cad._once_key(field(b))
    assert cad._anywhere_key(field(a)) is None or cad._anywhere_key(field(a)) != cad._anywhere_key(field(b))  # None: shared with nobody


@pytest.mark.parametrize("number", ["Q3. ", "Q.1 ", "2) ", "(iv) ", "\uff11\uff0e", "Question 4: "])
def test_the_number_before_a_question_changes_nothing(F, number):  # noqa: F811
    assert said(F, number + "Current company") == ("fill", "Beta Corp")


# ---------------------------------------------------------------- switches and other settings
SWITCHES = [("autopilot", k) for k in ("career_apply", "career_resolve", "career_resolve_firecrawl", "scan_posts", "use_jobspy")] + [("post_scan", "include_feed"), ("post_scan", "alert_telegram"), ("human_help", "enabled"), ("browser", "headless"), ("notifications", "alert_posts")]


@pytest.mark.parametrize("section, name", SWITCHES)
@pytest.mark.parametrize("value, want", [("false", False), ("No", False), ("off", False), (0, False), ("yes", True), ("true", True), (1, True)])
def test_a_switch_written_as_a_word_means_what_it_says(fresh, section, name, value, want):  # noqa: F811
    fresh.setdefault(section, {})[name] = value
    assert profile_settings.effective(fresh)[section][name] is want


@pytest.mark.parametrize("section, name", SWITCHES)
@pytest.mark.parametrize("value", ["maybe", [], {"a": 1}, 7])
def test_a_switch_nobody_can_read_is_refused(fresh, section, name, value):  # noqa: F811
    old = copy.deepcopy(fresh)
    fresh.setdefault(section, {})[name] = value
    with pytest.raises(api.HTTPException) as e:
        api._validate_profile(fresh, fresh["applicant"]["resume_path"], old)
    assert e.value.status_code == 422 and f"{section}.{name}" in e.value.detail
    assert profile_settings.effective(fresh)[section][name] is ((section, name) in {("post_scan", "alert_telegram"), ("human_help", "enabled"), ("browser", "headless")})


@pytest.mark.parametrize("value", [-1, [None], {"a": 1}])
def test_a_resume_path_that_is_no_text_is_a_missing_resume(fresh, value):  # noqa: F811
    fresh["applicant"]["resume_path"] = value
    p = profile_settings.effective(fresh)
    assert p["applicant"]["resume_path"] == "" and core.missing_profile_fields(p)


def test_forms_switched_off_in_words_stay_off(fresh):  # noqa: F811
    fresh["autopilot"]["career_apply"] = "no"
    assert not autopilot.cfg(fresh)["career_apply"]
    assert not post_scanner.scan_cfg(profile_settings.effective({**fresh, "post_scan": {"include_feed": "false"}}))["include_feed"]


@pytest.mark.parametrize("section, name, value", [("post_scan", "scrolls", "many"), ("post_scan", "max_posts_per_query", -1), ("post_scan", "companies", {"a": 1}), ("llm", "timeout_sec", "60s"), ("llm", "batch_size", "big"),
                                                  ("llm", "timeout_sec", float("nan"))])
def test_a_number_nobody_can_read_is_refused_or_replaced(fresh, section, name, value):  # noqa: F811
    old = copy.deepcopy(fresh)
    fresh.setdefault(section, {})[name] = value
    with pytest.raises(api.HTTPException):
        api._validate_profile(fresh, fresh["applicant"]["resume_path"], old)
    good = profile_settings.effective(fresh)[section][name]
    assert good == profile_settings.TABLE[section][name][1]


@pytest.mark.parametrize("value", ["false", "no", 0, None, [], "real"])
def test_practice_mode_ends_only_by_a_real_false(fresh, value):  # noqa: F811
    fresh["safety"]["dry_run_default"] = value
    fresh["safety"]["confirmed_by_user"] = "true"
    p = profile_settings.effective(fresh)
    assert not core.real_actions_allowed(p)[0]
    with pytest.raises(api.HTTPException):
        api._validate_profile(fresh, fresh["applicant"]["resume_path"])


# ---------------------------------------------------------------- answers that are too long
def test_a_long_answer_is_refused_by_every_way_in(isolated_form_environment):  # noqa: F811
    form_qa.record_unanswered("Describe your biggest outage", [], company="Acme")
    qid = next(q["id"] for q in form_qa.all_questions() if "outage" in q["question"])
    with pytest.raises(ValueError, match="1001"):
        form_qa.save_answer(qid, "x" * 1001)
    assert not next(q for q in form_qa.all_questions() if q["id"] == qid).get("answer")
    assert form_qa.save_answer(qid, "x" * 1000)


def test_the_phone_page_says_why_an_answer_does_not_fit():
    page = phone_alerts.result_page({"invalid": True, "message": attention.too_long("<b>" * 400)})
    assert "1200" in page and "<b><b>" not in page
    assert "different kind of answer" in phone_alerts.result_page({"invalid": True})


# ---------------------------------------------------------------- stopped and restarted runs
def _batch(spawned):  # noqa: F811
    return json.loads(spawned[-1]["argv"][2])["task_id"]


@pytest.mark.parametrize("stage, attempted, sent", [
    ("form_scan", False, False), ("filling", False, False), ("sign_in", False, False), ("form_scan", None, True), ("apply_click", True, True), ("form_scan", True, True), ("confirmation", False, True), ("drawer", False, True), (None, False, True)])
def test_what_a_run_out_of_time_may_call_not_sent(prof, stage, attempted, sent):  # noqa: F811
    def j():
        return {"_last_stage": stage, "_apply_progress": {} if attempted is None else {"submission_attempted": attempted}}
    out = sa.normalize_outcome(sa.timeout_outcome(j(), 300, False, "career"), False)
    assert (out["status"] == "unconfirmed") == sent and (sa.broken_off(j(), OSError("x"), False)["status"] == "unconfirmed") == sent


def _in_line(rid):  # as core.spawn leaves a run that has to wait
    with core.db() as db:
        db.execute("DELETE FROM runs WHERE id=?", (rid,))
        db.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,'applications-selected','[]','','{}',0,'{}','',?)", (rid, core.now_iso()))


def test_a_cancelled_waiting_run_can_be_chosen_again_and_only_by_him(prof, spawned, monkeypatch):  # noqa: F811
    monkeypatch.setattr(core, "dispatch_queue", lambda: [])
    ids = [job(1), job(2)]
    sa.enqueue(prof, ids, False)
    rid = spawned[-1]["rid"]
    _in_line(rid)
    assert core.cancel_run(rid)["cancelled"]
    core.cancel_run(rid)  # a second tap changes nothing
    assert sa.continue_selected(prof) == {} and len(spawned) == 1
    assert [task(i)["state"] for i in ids] == ["cancelled"] * 2
    out = sa.enqueue(prof, ids[:1], False, by_owner=True)
    assert len(spawned) == 2 and task(ids[0])["state"] == "queued" and task(ids[1])["state"] == "cancelled", out


def test_a_run_that_sent_one_job_before_it_was_cancelled_never_sends_it_twice(prof, spawned, monkeypatch):  # noqa: F811
    ids = [job(1), job(2)]
    sa.enqueue(prof, ids, False)
    done = []

    def execute(j, m, d):
        done.append(j["id"])
        return {"status": "applied", "submission_attempted": True, "submission_confirmed": True}
    sa.run(_batch(spawned), profile=prof, emit=lambda *a, **k: None, execute=execute)
    monkeypatch.undo_status()
    n = len(spawned)
    sa.enqueue(prof, ids, False, by_owner=True)
    if len(spawned) > n:
        sa.run(_batch(spawned), profile=prof, emit=lambda *a, **k: None, execute=execute)
    assert sorted(done) == ids


def test_a_job_that_may_have_been_sent_is_not_continued_after_a_restart(prof, spawned, monkeypatch):  # noqa: F811
    ids = [job(1), job(2)]
    sa.enqueue(prof, ids, False)
    done = []

    def execute(j, m, d):
        done.append(j["id"])
        sa.report_stage(j, "apply_click")
        j["_apply_progress"] = {"submission_attempted": True}
        raise RuntimeError("the page broke")
    sa.run(_batch(spawned), profile=prof, emit=lambda *a, **k: None, execute=execute)
    monkeypatch.undo_status()
    assert ids[0] not in sa.continue_selected(prof).get("continued", [])
    assert done.count(ids[0]) == 1 and task(ids[0])["state"] in ("needs_review", "unconfirmed", "form_unconfirmed"), task(ids[0])


# ---------------------------------------------------------------- the posting's own Apply between those of similar jobs
@pytest.mark.parametrize("page, target, own", [
    ("https://a.example/jobs/4711/platform-engineer", "https://a.example/apply/4711", True), ("https://a.example/jobs/4711/platform-engineer", "https://a.example/apply/4712", False),
    ("https://a.example/jobs/4711/platform-engineer", "https://a.example/apply?job=4711", True), ("https://a.example/jobs/4711/platform-engineer", "https://a.example/apply?job=4711&next=4712", False),
    ("https://a.example/2026/jobs/4711", "https://a.example/2026/apply/4712", False), ("https://a.example/2026/jobs/4711", "https://a.example/2026/apply/now", False),
    ("https://a.example/jobs/4711", "https://a.example/apply/47110", False), ("https://a.example/careers/platform-engineer", "https://a.example/careers/data-engineer/apply", False),
    ("https://a.example/firm/90210/jobs/4711", "https://a.example/firm/90210/apply/4712", False), ("https://a.example/firm/90210/jobs/4711", "https://a.example/firm/90210/apply", False),
    ("https://a.example/firm/90210/jobs/12", "https://a.example/firm/90210/apply/13", False), ("https://a.example/jobs/platform-engineer-4711", "https://a.example/apply/4711", True),
    ("https://a.example/jobs/r-88120-devops", "https://a.example/apply/R-88120-devops", True), ("https://a.example/jobs/4711", "https://a.example/apply/4711?utm_source=77812", True)])
def test_an_address_with_the_number_of_the_posting_is_its_own(page, target, own):
    import career_apply_browser as cb
    assert cb._same_number(page, target) is own


# ---------------------------------------------------------------- what the site says about an account
@pytest.mark.parametrize("said, words", [
    ("We could not create your account right now.", "We could not create your account right now."), ("Password\nDas Konto konnte nicht angelegt werden.", "Das Konto konnte nicht angelegt werden."),
    ("Already have an account with us?", ""), ("Your password Wolken7-Regen! is too common.", ""), ("Email\nPhone", ""), ("", "")])
def test_the_words_of_the_site_about_an_account(said, words):
    import account_step
    assert account_step._first_sentence(said, "Wolken7-Regen!") == words


@pytest.mark.parametrize("progress, sent", [({"submission_attempted": False}, False), ({"submission_attempted": True}, True), ({}, True)])
def test_an_error_before_the_form_is_judged_like_a_run_out_of_time(progress, sent):
    import selected_apply as sa
    assert (sa.broken_off({"_last_stage": "form_scan", "_apply_progress": progress}, RuntimeError("x"), False)["status"] == "unconfirmed") == sent
