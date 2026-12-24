"""Build 40 isolated diagnostics. No browser, network, applications or email."""
import autopilot
import career_apply
import core
import pytest
import selected_apply
import session_check
from test_selected_apply import (
    add_job,
    candidate,  # noqa: F401
    tasks,
)


def test_respect_current_preference_at_dispatch(candidate, monkeypatch):  # noqa: F811
    job_id = add_job()
    with core.db() as db:
        db.execute("UPDATE jobs SET location = 'London, UK' WHERE id=?", (job_id,))
    candidate['search'] = {'locations': ['Pune']}
    assert autopilot.location_mismatch(candidate, {'location': 'London, UK'})
    sent_to_worker = []
    monkeypatch.setattr(session_check, "gate", lambda *args: True)
    def capture(profile, ids, dry):
        sent_to_worker.extend(ids)
        return {'error': 'QA stopped at worker boundary'}
    monkeypatch.setattr(selected_apply, 'enqueue', capture)
    result = autopilot.apply_platform(candidate, {'apply_limits': {'linkedin': 5}}, 'linkedin', True)
    assert result['held_jobs'][0]['reason'] == 'location outside search preferences'
    assert sent_to_worker == [], 'London posting reached dispatch under Pune-only preferences'


@pytest.mark.parametrize("description", ["no work from home", "WFH not available", "no WFH", "not remote",
                                         "work-from-home: unavailable"])
def test_remote_negation(description):
    assert autopilot.location_mismatch({'search': {'locations': ['Pune', 'Remote']}},
                                       {'location': f'London, UK ({description})'})


def test_remote_allowed_unless_onsite_required():
    profile = {'search': {'locations': ['Pune', 'Remote']}}
    job = {'location': 'London, UK (work-from-home)'}
    assert not autopilot.location_mismatch(profile, job)
    assert autopilot.location_mismatch(profile, {**job, 'work_mode': 'hybrid'})


def test_changed_preference_stops_queued_worker(candidate):  # noqa: F811
    jid = add_job()
    with core.db() as db:
        db.execute("UPDATE jobs SET location = 'London, UK' WHERE id=?", (jid,))
    queued = selected_apply.enqueue(candidate, [jid], True)
    candidate['search'] = {'locations': ['Pune']}
    selected_apply.run(queued["task_id"], profile=candidate, emit=lambda *a, **kw: None,
                       execute=lambda *a: pytest.fail("should not execute"))
    assert tasks()[0]["state"] == "cancelled"
    assert "location outside" in tasks()[0]["result"]


def test_other_automatic_routes_recheck_before_work(candidate):  # noqa: F811
    jid = add_job(apply_url="https://example.com/careers/engineer")
    with core.db() as db:
        db.execute("UPDATE jobs SET location = 'London, UK' WHERE id=?", (jid,))
    candidate['search'] = {'locations': ['Pune']}
    candidate['hr_outreach'] = {'max_emails_per_day': 5}
    assert not career_apply.eligible(candidate)[0]
    assert career_apply.eligible(candidate, [jid]) == ([], f"Job {jid}: location outside search preferences")
    result = autopilot.email_phase(candidate, {'max_emails_per_run': 5, 'max_lookups': 5}, True)
    assert result['reasons'] == {'skipped:location outside search preferences': 1}
    candidate['search'] = {'locations': ['London']}
    assert [j["id"] for j in career_apply.eligible(candidate)[0]] == [jid]


def test_rescore_only_newly_allowed_location_skips(candidate, monkeypatch):  # noqa: F811
    jid = add_job(status='skip')
    other = add_job(url="https://www.linkedin.com/jobs/view/123456780", company="Other", status='skip')
    with core.db() as db:
        db.execute("UPDATE jobs SET location='London, UK', reason='location outside search preferences' WHERE id=?", (jid,))
        db.execute("UPDATE jobs SET location='London, UK', reason='owner skipped' WHERE id=?", (other,))
    monkeypatch.setattr(autopilot.composer, 'resume_profile', lambda _: {})
    monkeypatch.setattr(autopilot, 'score_job', lambda *args: (80, [], ''))
    candidate['search'] = {'locations': ['Pune']}
    assert autopilot.score_new(candidate, {'min_score': 50})['scored'] == 0
    candidate['search'] = {'locations': ['London']}
    assert autopilot.score_new(candidate, {'min_score': 50})['scored'] == 1
    with core.db() as db:
        assert db.execute("SELECT id FROM jobs WHERE status='scored'").fetchone()[0] == jid


def test_job_list_includes_the_reason_when_an_employer_link_is_missing():
    job = {"id": 89, "url": "https://www.indeed.com/viewjob?jk=123"}
    decorated = selected_apply.decorate([job])[0]
    assert decorated["application_method"] is None
    assert "employer application link" in decorated["route_issue"]


def test_bangalore_alias_in_both_directions():
    assert not autopilot.location_mismatch({'search': {'locations': ['Bengaluru']}}, {'location': 'Bangalore, India'})


# ---- compound remote negations ----
@pytest.mark.parametrize("loc", ["London, UK (no remote/WFH)", "London, UK - not remote or work from home",
                                 "London, UK (remote/WFH unavailable)", "London, UK (not remote or WFH)",
                                 "London, UK (no remote nor WFH)"])
def test_compound_remote_negation_rejected(loc):
    assert autopilot.location_mismatch({'search': {'locations': ['Pune', 'Remote']}}, {'location': loc})


@pytest.mark.parametrize("loc", ["London, UK - Remote", "Remote / WFH"])
def test_compound_remote_positive_still_passes(loc):
    assert not autopilot.location_mismatch({'search': {'locations': ['Pune', 'Remote']}}, {'location': loc})


def test_not_remote_rx_no_backtracking():
    import time
    start = time.time()
    autopilot._NOT_REMOTE_RX.sub(" ", "remote/" * 5000 + "x")
    assert time.time() - start < 1


# ---- form_qa: source job refs, country, conflicts ----
import form_qa  # noqa: E402
import server_alarms  # noqa: E402

Q = "Why do you want to work here?"
VISA_Q = "Do you require visa sponsorship or a work permit to work in the country where this role is located?"


def _row(qkey_q=Q):
    with form_qa._db() as c:
        return c.execute("SELECT * FROM form_qa WHERE question=?", (qkey_q,)).fetchone()


def test_source_columns_migrate_idempotently():
    with core.db() as c:
        c.execute("CREATE TABLE form_qa(id INTEGER PRIMARY KEY, qkey TEXT UNIQUE, question TEXT, options TEXT, "
                  "answer TEXT, company TEXT, seen INTEGER DEFAULT 1, asked_at TEXT, answered_at TEXT)")
    for _ in range(2):
        with form_qa._db() as c:
            cols = {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}
    assert {"source_job_id", "source_job_title", "source_job_url"} <= cols


def test_record_unanswered_stores_source_and_backward_compatible():
    form_qa.record_unanswered(Q, [], "Acme", job_url="https://acme.com/j/1", job_id=7, job_title="  SRE  ")
    r = _row()
    assert (r["source_job_id"], r["source_job_title"], r["source_job_url"]) == (7, "SRE", "https://acme.com/j/1")
    form_qa.record_unanswered("Tell us about a project?", [], "Acme")
    r2 = _row("Tell us about a project?")
    assert (r2["source_job_id"], r2["source_job_title"], r2["source_job_url"]) == (None, "", "")


@pytest.mark.parametrize("jid", [True, 0, -3, "5", 2.0, None])
def test_invalid_job_id_becomes_none(jid):
    form_qa.record_unanswered(Q, [], "Acme", job_id=jid)
    assert _row()["source_job_id"] is None


@pytest.mark.parametrize("url", ["ftp://x.com/a", "javascript:alert(1)", "https://", "https://a.com/a b", "not a url"])
def test_invalid_job_url_becomes_blank(url):
    form_qa.record_unanswered(Q, [], "Acme", job_url=url, job_id=1)
    assert _row()["source_job_url"] == ""


def test_title_and_url_truncated():
    form_qa.record_unanswered(Q, [], "Acme", job_url="https://a.com/" + "x" * 600, job_id=1, job_title="t" * 300)
    r = _row()
    assert len(r["source_job_title"]) == 200 and r["source_job_url"] == ""


def test_existing_row_fills_only_blank_source_never_overwrites():
    form_qa.record_unanswered(Q, [], "Acme")
    form_qa.record_unanswered(Q, [], "Acme", job_url="https://a.com/1", job_id=1, job_title="First")
    form_qa.record_unanswered(Q, [], "Acme", job_url="https://a.com/2", job_id=2, job_title="Second")
    r = _row()
    assert (r["source_job_id"], r["source_job_title"], r["source_job_url"]) == (1, "First", "https://a.com/1")
    assert r["seen"] == 3


def test_skill_question_stays_candidate_global():
    form_qa.record_unanswered("How many years of experience do you have with Python?", [], "Acme",
                              job_url="https://a.com/1", job_id=9, job_title="Dev")
    with form_qa._db() as c:
        r = c.execute("SELECT * FROM form_qa WHERE question LIKE 'Skill experience%'").fetchone()
    assert r is not None and (r["source_job_id"], r["source_job_title"], r["source_job_url"]) == (None, "", "")


def test_callers_forward_job_id_and_title(monkeypatch):
    import naukri_questions
    seen = {}
    monkeypatch.setattr(form_qa, "record_unanswered", lambda *a, **k: seen.update(k))
    naukri_questions._record_unanswered({"label": "Q?", "options": []},
                                        {"id": 5, "title": "SRE", "company": "A", "url": "https://a.com"})
    assert seen["job_id"] == 5 and seen["job_title"] == "SRE"


def test_save_answer_conflict_message_names_duplicate():
    form_qa.record_unanswered(VISA_Q, [], "Veeam", location="Costa Rica")
    form_qa.record_unanswered(VISA_Q, [], "Veeam")
    with form_qa._db() as c:
        rows = c.execute("SELECT id, qkey FROM form_qa ORDER BY id").fetchall()
    unscoped = [r for r in rows if "@" not in r["qkey"] or "unknown" in r["qkey"]]
    scoped = [r for r in rows if r not in unscoped]
    if not (unscoped and scoped):
        pytest.skip("scoping did not yield two rows")
    with pytest.raises(ValueError, match=rf"already exists for that country \(#{scoped[0]['id']}\)"):
        form_qa.save_answer(unscoped[0]["id"], "No", country="Costa Rica")


def test_mcp_form_answer_country_and_release(monkeypatch):
    form_qa.record_unanswered(VISA_Q, [], "Veeam")
    qid = form_qa.pending()[0]["id"]
    released = []
    monkeypatch.setattr(selected_apply, "release_qa_holds", lambda **k: released.append(k) or 0)
    assert server_alarms.form_answer({"id": qid, "answer": "No", "country": "Costa Rica"}) == {"saved": True}
    assert released == [{"company": "Veeam", "scope": "veeam@costa rica"}]
    assert server_alarms.form_answer({"id": qid, "answer": "Yes", "country": None}) == {"saved": True}


def test_mcp_form_answer_needs_country_error():
    form_qa.record_unanswered(VISA_Q, [], "Veeam")
    out = server_alarms.form_answer({"id": form_qa.pending()[0]["id"], "answer": "No"})
    assert "country" in out["error"]


def test_schema_has_country():
    import server_tools_schema as s
    assert s.TOOLS["form_answer"][1]["properties"]["country"] == {"type": "string", "maxLength": 100}


def test_source_job_url_rejects_malformed_ipv6_and_overlong():
    form_qa.record_unanswered("Preferred interview slot?", [], "Acme", job_url="http://[::1", job_id=10, job_title="Role")
    form_qa.record_unanswered("Preferred interview slot?", [], "Acme",
                              job_url="https://example.com/" + "a" * 500, job_id=11, job_title="Role")
    with form_qa._db() as c:
        r = c.execute("SELECT source_job_id, source_job_url FROM form_qa WHERE question='Preferred interview slot?'").fetchone()
    assert r["source_job_id"] == 10 and r["source_job_url"] == ""
