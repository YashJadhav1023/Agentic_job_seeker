"""PR #91: owner location rule, longer attention answers, readable form prompts, honest no-form / timeout states."""
import time

import pytest

import attention
import autopilot
import career_apply_decide as decide
import careerops
import core
import form_qa
import phone_alerts
import screening_answers
import selected_apply


def P(*locs):
    return {"search": {"locations": list(locs)}}


# ---------------------------------------------------------------- 1. location gate
@pytest.mark.parametrize("loc", ["Pune, India", "Bangalore", "Bengaluru", "Remote", "Argentina - Remote", "Mexico - Remote",
                                 "US Remote", "Global Remote", "Remote - UK", ""])
def test_chosen_cities_and_remote_anywhere_pass(loc):
    assert autopilot.location_mismatch(P("Pune", "Bangalore", "Hyderabad", "Remote"), {"location": loc}) == ""


@pytest.mark.parametrize("loc", ["San Jose, Costa Rica", "Dubai, UAE", "Prague, Czech Republic", "London, UK", "Chicago, USA"])
def test_foreign_hybrid_or_onsite_is_rejected(loc):
    assert autopilot.location_mismatch(P("Pune", "Bangalore", "Hyderabad", "Remote"), {"location": loc}) \
        == "location outside search preferences"


def test_remote_work_mode_passes_and_country_entry_matches_city():
    assert autopilot.location_mismatch(P("Pune", "Remote"), {"location": "Dubai", "work_mode": "remote"}) == ""
    assert autopilot.location_mismatch(P("India"), {"location": "Pune, India"}) == ""
    assert autopilot.location_mismatch(P("India"), {"location": "Dubai, UAE"})


@pytest.mark.parametrize("word", ["Global", "worldwide", "ANYWHERE"])
def test_global_and_empty_allow_everything(word):
    for loc in ("San Jose, Costa Rica", "London, UK"):
        assert autopilot.location_mismatch(P(word), {"location": loc}) == ""
    assert autopilot.location_mismatch(P(), {"location": "London, UK"}) == ""


def test_score_job_uses_the_gate():
    prof = {"search": {"locations": ["Pune"], "keywords": [], "title_include": ".", "title_exclude": "^$"}}
    job = {"title": "SRE", "company": "Acme", "location": "London, UK"}
    assert autopilot.score_job(prof, {"company_blocklist": []}, {"skills": []}, job)[2] == "location outside search preferences"


def test_save_results_skips_foreign_onsite_but_keeps_remote(monkeypatch):
    saved = []
    monkeypatch.setattr(autopilot, "save_job", lambda j: saved.append(j["location"]) or True)
    monkeypatch.setattr(careerops, "is_live", lambda *a, **k: True)
    monkeypatch.setattr(careerops, "title_matches", lambda *a: True)
    prof = P("Pune", "Remote")
    res = [{"name": "Acme", "provider": "x", "jobs": [
        {"url": "https://a/1", "title": "SRE", "location": "London, UK"},
        {"url": "https://a/2", "title": "SRE", "location": "Pune, India"},
        {"url": "https://a/3", "title": "SRE", "location": "Argentina - Remote"}]}]
    careerops.save_results(prof, res, {}, log=lambda *_: None)
    assert saved == ["Pune, India", "Argentina - Remote"]


def test_career_scan_respects_the_gate(monkeypatch):
    import career_scan
    saved = []
    monkeypatch.setattr(career_scan.contacts, "resolve_domain", lambda c: "acme.com")
    monkeypatch.setattr(career_scan, "find_career_url", lambda d: "https://acme.com/careers")
    monkeypatch.setattr(career_scan, "extract_jobs", lambda p: [
        {"title": "SRE", "url": "/1", "location": "London, UK"}, {"title": "SRE", "url": "/2", "location": "Pune, India"}])
    monkeypatch.setattr(autopilot, "title_ok", lambda *a: True)
    monkeypatch.setattr(autopilot, "save_job", lambda j: saved.append(j["location"]) or True)
    assert career_scan.scan_company(P("Pune"), "acme") == 1 and saved == ["Pune, India"]


# ---------------------------------------------------------------- 2. attention
def test_answer_length_and_location_reach_form_qa(monkeypatch):
    assert attention.MAX_ANSWER == phone_alerts.MAX_ANSWER == 1000
    seen = {}
    monkeypatch.setattr(form_qa, "remember", lambda q, v, c="", **kw: seen.update(q=q, v=v, c=c, **kw))
    now = time.time()
    with attention._db() as c:
        rid = c.execute("INSERT INTO attention(kind,site,job,reason,status,created,expires,qkey,location) "
                        "VALUES('question','Acme','SRE @ Acme','Q?','expired',?,?,'Do you need a visa?','Pune, India')",
                        (now - 60, now - 30)).lastrowid
    out = attention.answer_or_remember(rid, "x" * 900)
    assert out["saved_for_next_time"] and seen["location"] == "Pune, India" and len(seen["v"]) == 900
    assert attention.get(rid)["location"] == "Pune, India"


def test_request_stores_location_and_defaults_empty(monkeypatch):
    monkeypatch.delenv("JOBHUB_API_TOKEN", raising=False)
    a = attention.request("question", "Acme", "u", "Q?", profile={}, location="Pune, India")
    b = attention.request("question", "Acme", "u", "Q?", profile={})
    assert attention.get(a)["location"] == "Pune, India" and attention.get(b)["location"] == ""


# ---------------------------------------------------------------- 3. prompts
def _desc(label, **kw):
    return {"kind": "text", "label": label, "required": True, **kw}


def test_raw_lever_uuid_label_is_not_asked(monkeypatch):
    asked = []
    monkeypatch.setattr(decide, "decide", lambda *a, **k: ("unresolved", None, ""))
    n = decide._ask_missing(
        [_desc("cards[693d1832-b14d-4d04-810a-34a4d6cd5df2][field0]"),
         _desc("cards[693d1832-b14d-4d04-810a-34a4d6cd5df2][field1]*")],
        {}, {"company": "A"}, lambda q, o: asked.append(q) or "x", {"left": 3},
    )
    assert n == 0 and asked == []
    assert form_qa.is_raw_field_key("cards[693d1832-b14d-4d04-810a-34a4d6cd5df2][field1] *")


def test_group_goes_into_prompt_and_form_qa(monkeypatch):
    asked, saved = [], {}
    monkeypatch.setattr(decide, "decide", lambda *a, **k: ("unresolved", None, ""))
    monkeypatch.setattr(form_qa, "remember", lambda q, v, c="", **kw: saved.update(q=q, **kw))
    d = {"kind": "checkbox", "label": "$100k-$120k", "required": True, "group": "Salary band"}
    assert decide._ask_missing([d], {}, {"company": "A", "location": "Pune"}, lambda q, o: asked.append(q) or "Yes",
                               {"left": 3}) == 1
    assert asked == ["Salary band — $100k-$120k"] and saved["group"] == "Salary band" and saved["q"] == "$100k-$120k"


def test_remember_fills_empty_context():
    form_qa.record_unanswered("Option A", ["Yes", "No"])
    form_qa.remember("Option A", "Yes", "Acme", group="Which apply?")
    with core.db() as c:
        assert c.execute("SELECT context FROM form_qa WHERE answer='Yes'").fetchone()[0] == "Which apply?"


def test_label_dedup_and_group_error_are_in_the_page_scripts():
    import career_apply_js
    src = "".join(v for v in vars(career_apply_js).values() if isinstance(v, str))
    assert ".slice(0, 300)" in src and "seenP" in src and "select at least one option for" in src


# ---------------------------------------------------------------- 4. states
def test_pre_click_navigation_timeout_is_retryable_not_unconfirmed():
    out = selected_apply.timeout_outcome({"_last_stage": "navigation"}, 60, dry=False)
    assert out["submission_attempted"] is False
    assert selected_apply.result_state(out) == "retryable"


def test_no_application_form_found_is_needs_review(monkeypatch):
    import career_apply_browser as cab

    class _FakePage:
        url = "https://jobs.lever.co/acme/123"

        def on(self, *a):
            pass

        def wait_for_timeout(self, ms):
            pass

    page = _FakePage()
    monkeypatch.setattr(cab, "STEP_WAIT_MS", 0)
    monkeypatch.setattr(cab, "_navigate_initial", lambda p, url, res: True)
    monkeypatch.setattr(cab, "settle", lambda p: None)
    monkeypatch.setattr(cab, "_find_form", lambda p, **kw: (None, []))
    monkeypatch.setattr(cab, "_dismiss_cookies", lambda p: None)
    monkeypatch.setattr(cab, "_blocked", lambda p, res: False)
    monkeypatch.setattr(cab, "_blockers", lambda p: {"body": "SRE Role"})
    monkeypatch.setattr(cab, "_body_text", lambda p: "SRE Role")
    monkeypatch.setattr(cab, "_wait_render", lambda *a, **k: None)
    monkeypatch.setattr(cab, "title_matches", lambda title, body: True)
    monkeypatch.setattr(cab, "_buttons", lambda p: [])
    monkeypatch.setattr(cab, "_apply_link", lambda *a, **k: ("", ""))
    monkeypatch.setattr(cab, "_unique_apply", lambda cands: cands[0])
    calls = {"n": 0}

    def _cands(*a, **k):
        calls["n"] += 1
        return [{"text": "Apply", "href": "https://jobs.lever.co/acme/123/apply", "i": "b1"}] if calls["n"] == 1 else []

    monkeypatch.setattr(cab, "_apply_candidates", _cands)
    monkeypatch.setattr(cab, "_native_apply_target", lambda b, url: True)
    monkeypatch.setattr(cab, "_open_apply", lambda ctx, p, cands: page)
    monkeypatch.setattr(cab, "_route_changed", lambda *a, **k: False)
    res = {"submission_attempted": False, "platform": "career", "ats": "lever"}
    _, scope, _ = cab._reach_form(None, page, {"title": "SRE", "url": page.url}, res)
    assert scope is None and res["submission_attempted"] is False
    assert res["status"] == "no_form" and selected_apply.result_state(res) == "needs_review"


# ---------------------------------------------------------------- 5. company scope + skills
def test_greenhouse_slug_company_uses_board_name(monkeypatch):
    monkeypatch.setattr(form_qa, "greenhouse_board_name", lambda url, http=None: "Madison Logic")
    url = "https://boards.greenhouse.io/madisonlogicinc/jobs/1"
    assert form_qa.canonical_company("madisonlogicinc", url) == "Madison Logic"
    assert form_qa.canonical_company("", url) == "Madison Logic"
    assert form_qa.canonical_company("Other Co", url) == "Other Co"
    assert form_qa.canonical_company("x", "") == "x"


@pytest.mark.parametrize("q", ["How many years of experience with Terraform Developer?",
                               "Years of experience as a Cloud Engineer?", "Years of experience with DevOps Lead",
                               "Years of experience with Engineering Manager?"])
def test_title_like_phrases_are_not_skills(q):
    assert screening_answers.skill_question(q) is None


def test_real_skills_still_match():
    assert screening_answers.skill_question("How many years of experience with Terraform?") == "terraform"
    assert screening_answers.skill_question("Years of experience with Java/Spring Boot") == "java/spring boot"
    assert screening_answers.skill_question("How many years of experience with Google Tag Manager?") == "google tag manager"
    assert screening_answers.skill_question("Years of experience with AWS Secrets Manager") == "aws secrets manager"
    assert screening_answers.skill_question("Years of experience with Active Directory Admin") == "active directory admin"


def test_non_remote_work_mode_negated_remote_and_prose_codes():
    p = P("Pune", "Remote")
    assert autopilot.location_mismatch(p, {"location": "London, UK (Hybrid / Remote options)", "work_mode": "hybrid"}) == "location outside search preferences"
    assert autopilot.location_mismatch(p, {"location": "San Jose, Costa Rica (not remote)", "work_mode": "onsite"}) == "location outside search preferences"
    assert autopilot.location_mismatch(p, {"location": "London, UK - Not Remote"}) == "location outside search preferences"
    assert autopilot.location_mismatch(P("US"), {"location": "Contact us - London, UK"}) == "location outside search preferences"
    assert autopilot.location_mismatch(P("IN"), {"location": "Office in London, UK"}) == "location outside search preferences"
    assert autopilot.location_mismatch(P("Delhi"), {"location": "Delhi, NY"}) == "location outside search preferences"
    assert autopilot.location_mismatch(P("US"), {"location": "Austin, TX, USA"}) == ""
    assert autopilot.location_mismatch(P("Bangalore"), {"location": "Bengaluru", "cities": ["Bengaluru"]}) == ""


def test_greenhouse_board_name_negative_cache(monkeypatch):
    form_qa._BOARD_NAME_MISSES.clear()
    calls = {"n": 0}

    def _boom(url, timeout=8):
        calls["n"] += 1
        raise OSError("network down")

    monkeypatch.setattr(form_qa.requests, "get", _boom)
    url = "https://boards.greenhouse.io/downboard/jobs/1"
    assert form_qa.greenhouse_board_name(url) == ""
    assert form_qa.greenhouse_board_name(url) == ""
    assert calls["n"] == 1
    form_qa._BOARD_NAME_MISSES.clear()


def test_server_alarms_decodes_expect_json(monkeypatch):
    import server_alarms
    monkeypatch.setattr(
        "attention.pending",
        lambda: [{"id": 1, "kind": "question", "expires": time.time() + 600, "expect": '{"choices": ["Yes", "No"]}'}],
    )
    monkeypatch.setattr("attention.available", lambda: True)
    out = server_alarms.attention_list({})
    assert out["requests"][0]["expect"] == {"choices": ["Yes", "No"]}


def test_city_with_country_does_not_match_other_city_same_country():
    assert autopilot.location_mismatch(P("London, UK"), {"location": "Manchester, UK"}) == "location outside search preferences"
    assert autopilot.location_mismatch(P("London UK"), {"location": "Manchester, UK"}) == "location outside search preferences"
    assert autopilot.location_mismatch(P("London, UK"), {"location": "London, UK"}) == ""
    assert autopilot.location_mismatch(P("UK"), {"location": "Manchester, UK"}) == ""
    assert autopilot.location_mismatch(P("U.K."), {"location": "Manchester, UK"}) == ""
    assert autopilot.location_mismatch(P("USA"), {"location": "Austin, USA"}) == ""


def test_record_unanswered_skips_raw_lever_uuid_and_normalizes_greenhouse_slug(monkeypatch):
    monkeypatch.setattr(form_qa, "greenhouse_board_name", lambda url, http=None: "Madison Logic")
    form_qa.record_unanswered("cards[693d1832-b14d-4d04-810a-34a4d6cd5df2][field0]", [], "Zimperium")
    form_qa.record_unanswered("How did you hear about us?", [], "madisonlogicinc",
                              job_url="https://boards.greenhouse.io/madisonlogicinc/jobs/1")
    with core.db() as c:
        rows = c.execute("SELECT question, company FROM form_qa").fetchall()
    assert [(r[0], r[1]) for r in rows] == [("How did you hear about us?", "Madison Logic")]


def test_late_attention_answer_forwards_job_url_for_canonical_company(monkeypatch):
    seen = {}
    monkeypatch.setattr(form_qa, "remember", lambda q, v, c="", **kw: seen.update(q=q, v=v, c=c, **kw))
    now = time.time()
    url = "https://boards.greenhouse.io/madisonlogicinc/jobs/42"
    with attention._db() as c:
        rid = c.execute("INSERT INTO attention(kind,site,url,job,reason,status,created,expires,qkey,location) "
                        "VALUES('question','madisonlogicinc',?,'SRE @ madisonlogicinc','Q?','expired',?,?,'Why us?','Pune, India')",
                        (url, now - 60, now - 30)).lastrowid
    out = attention.answer_or_remember(rid, "Great product")
    assert out["saved_for_next_time"] and seen["job_url"] == url and seen["location"] == "Pune, India"
