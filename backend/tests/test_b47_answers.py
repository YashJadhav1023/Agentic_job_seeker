"""B47: saved answers the released Build 46 ignored (b46-emu-live.md bugs 1, 2, 4, 5).

1. Particle41 job 541 has TWO checkbox groups with the same six range labels (desired and current compensation).
   The per-option answers the owner saved for the desired group must tick his Yes range there and ask nothing for it.
2. The job box shows every saved option of the group the run waited on, labelled with the group.
3. HackerRank job 973: a years-in-DevOps question is answered from profile years when DevOps is the owner's only role.
4. Career finder: one DNS failure is retried once.
"""
from __future__ import annotations

import json
import socket

import attention as _attention
import career_apply as ca
import career_apply_decide as cad
import career_page_finder as cpf
import core
import form_qa
import review_inbox
from test_review_inbox import _add_job, _add_task, tmp_profile  # noqa: F401

DESIRED = ("Our compensation is based on experience, expertise, and skills. To offer a competitive package, "
           "what is your desired annual compensation range? *")
CURRENT = "What is your current total annual compensation? *"
RANGES = ["4,00,000 to 6,00,000 per year", "7,00,000 to 10,00,000 per year", "11,00,000 to 15,00,000 per year",
          "16,00,000 to 20,00,000 per year", "21,00,000 to 25,00,000 per year", "26,00,000 or more per year"]
JOB = {"company": "Particle41", "location": "India - Hybrid; Pune, Maharashtra, India",
       "url": "https://job-boards.greenhouse.io/particle41llc/jobs/4677708008", "id": 541}


def _group(prompt, name):
    return [{"kind": "checkbox", "type": "checkbox", "label": o, "group": prompt, "group_key": name, "name": name,
             "required": True, "checked": False, "options": []} for o in RANGES]


def _save_like_job_541():
    # Live rows 118-123: the first three carry the desired-group context, the last three were saved with none.
    for i, opt in enumerate(RANGES):
        form_qa.remember(opt, "Yes" if i == 0 else "No", "Particle41", location=JOB["location"],
                         group=DESIRED if i < 3 else "", job_id=541)


def _facts():
    return {"years": 1, "skills": "AWS, Azure", "qa": form_qa.answers("Particle41", location=JOB["location"]),
            "qa_context": form_qa.answer_contexts("Particle41", location=JOB["location"])}


def test_shared_range_labels_use_saved_yes_for_its_own_group():
    _save_like_job_541()
    descs = _group(DESIRED, "q1[]") + _group(CURRENT, "q2[]")
    plan = cad._with_group_saved_yes(_facts(), descs)
    desired = {d["label"]: ca.decide(d, plan, JOB)[0] for d in descs[:6]}
    assert desired == {o: ("check" if o == RANGES[0] else "uncheck") for o in RANGES}


def test_shared_range_labels_never_tick_the_other_group():
    _save_like_job_541()
    descs = _group(DESIRED, "q1[]") + _group(CURRENT, "q2[]")
    plan = cad._with_group_saved_yes(_facts(), descs)
    assert [ca.decide(d, plan, JOB)[0] for d in descs[6:]] == ["unresolved"] * 6


def test_job_541_asks_only_the_group_without_saved_answers():
    _save_like_job_541()
    descs = _group(DESIRED, "q1[]") + _group(CURRENT, "q2[]")
    asked = []
    ca._ask_missing(descs, _facts(), JOB, lambda q, o: asked.append(q), {"left": 3}, all_descs=descs)
    assert asked == [CURRENT]


def test_job_box_shows_all_saved_options_of_the_waiting_group(tmp_profile):
    _save_like_job_541()
    jid = _add_job(47, company="Particle41")
    _add_task(jid, state="requires_input", result={
        "status": "unresolved", "reason_code": "answer_pending", "submission_attempted": False,
        "reason": f'The form waited for your answer to "{DESIRED}" past the 360 s job limit.'})
    with _attention._db() as db:
        db.execute("INSERT INTO attention(kind,site,url,job,reason,status,created,expires,qkey,expect,run_id,qtype) "
                   "VALUES('question','','','',?, 'expired', 0, 0, ?, ?, 'run-1', 'checkbox_group')",
                   (DESIRED, DESIRED, json.dumps({"choices": RANGES, "multi": True})))
    item = next(i for i in review_inbox.items() if i["job_id"] == jid)
    shown = [(q["question"], q["answer"], q["context"]) for q in item["questions"]]
    assert shown == [(o, "Yes" if i == 0 else "No", DESIRED) for i, o in enumerate(RANGES)]


def test_years_in_devops_uses_profile_years_when_devops_is_the_only_role():
    d = {"kind": "select", "required": True,
         "label": "How many years of professional experience do you have in DevOps or Infrastructure Engineering? *",
         "options": [{"text": t} for t in ["0", "1", "2", "3", "4", "5", "6", "7+"]]}
    F = {"years": 1, "title": "DevOps Engineer", "headline": "DevOps & Cloud Engineer", "past_employers": [], "qa": {}}
    assert ca.decide(d, F, {"company": "HackerRank Careers"})[:2] == ("select", 1)


def test_years_in_devops_stays_unanswered_with_earlier_other_roles():
    d = {"kind": "select", "required": True,
         "label": "How many years of professional experience do you have in DevOps or Infrastructure Engineering? *",
         "options": [{"text": t} for t in ["0", "1", "2", "3"]]}
    F = {"years": 3, "title": "DevOps Engineer", "headline": "", "past_employers": ["Old Co"], "qa": {}}
    assert ca.decide(d, F, {"company": "HackerRank Careers"})[0] == "unresolved"


def test_dns_failure_is_retried_once(monkeypatch):
    calls = []

    def flaky(host, port, **kw):
        calls.append(host)
        if len(calls) == 1:
            raise socket.gaierror(-3, "Temporary failure in name resolution")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    monkeypatch.setattr(cpf.socket, "getaddrinfo", flaky)
    monkeypatch.setattr(cpf.time, "sleep", lambda s: None)
    assert cpf.validate_public_url("https://boards-api.greenhouse.io/v1/boards/x/jobs") == ("93.184.216.34", "")
    assert len(calls) == 2


def test_dns_failure_twice_still_reports_plainly(monkeypatch):
    def down(host, port, **kw):
        raise socket.gaierror(-3, "Temporary failure in name resolution")

    monkeypatch.setattr(cpf.socket, "getaddrinfo", down)
    monkeypatch.setattr(cpf.time, "sleep", lambda s: None)
    assert cpf.validate_public_url("https://boards-api.greenhouse.io/x") == (
        None, "Could not resolve host 'boards-api.greenhouse.io'.")



def test_years_in_a_narrower_devops_area_stays_unanswered():
    F = {"years": 1, "title": "DevOps Engineer", "past_employers": []}
    assert cad._own_role_years("How many years of experience do you have in DevOps consulting for banks?", F) is None
    assert cad._own_role_years("Years of experience in DevOps or Infrastructure Engineering?", F) == 1
