"""Question memory is exercised only against the per-test SQLite database."""
import core
import form_qa
import pytest


@pytest.fixture(autouse=True)
def no_notifications(monkeypatch):
    import notify
    monkeypatch.setattr(core, "load_profile", lambda: {})
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


def test_candidate_fact_is_reused_but_company_answers_are_separate():
    form_qa.remember("Notice period (days)", "30", "Acme")
    form_qa.remember("Why do you want to join us?", "Acme's engineering work", "Acme")
    form_qa.remember("Why do you want to join us?", "Beta's products", "Beta")
    assert form_qa.answers() == {form_qa.key("Notice period (days)"): "30"}
    assert form_qa.answers("Acme")[form_qa.key("Why do you want to join us?")] == "Acme's engineering work"
    assert form_qa.answers("Beta")[form_qa.key("Why do you want to join us?")] == "Beta's products"
    assert form_qa.key("Why do you want to join us?") not in form_qa.answers("Gamma")


@pytest.mark.parametrize("question", [
    "Are you authorized to work in the US?", "Do you require sponsorship?", "I agree to the privacy policy",
    "Are you willing to relocate?", "Do you have a conflict of interest?", "Unusual screening question?",
])
def test_sensitive_and_unknown_answers_do_not_cross_employers(question):
    form_qa.remember(question, "Yes", "Acme", "Pune, India")
    assert form_qa.answers("Acme", location="Pune, India")[form_qa.key(question)] == "Yes"
    assert form_qa.key(question) not in form_qa.answers("Beta", location="Pune, India")
    assert form_qa.key(question) not in form_qa.answers()


def test_unknown_company_does_not_create_a_global_sensitive_answer():
    form_qa.remember("Why this company?", "An answer", "")
    assert form_qa.answers() == form_qa.answers("Acme") == {}


def test_passport_possession_is_reusable_but_country_eligibility_is_not():
    form_qa.remember("Do you have a valid passport? *", "Yes", "Acme")
    form_qa.remember("Does your passport authorize work in the US?", "No", "Acme")
    assert form_qa.answers("Beta") == {"do you have a valid passport": "Yes"}


def test_unanswered_questions_and_answers_keep_company_context():
    form_qa.record_unanswered("Would you work nights for our company?", ["Yes", "No"], "Acme")
    form_qa.record_unanswered("Would you work nights for our company?", ["Yes", "No"], "Beta")
    rows = form_qa.pending()
    assert {r["company"] for r in rows} == {"Acme", "Beta"}
    acme = next(r for r in rows if r["company"] == "Acme")
    assert form_qa.save_answer(acme["id"], "No")
    assert form_qa.answers("Acme")[form_qa.key(acme["question"])] == "No"
    assert form_qa.answers("Beta") == {}
    # A question about the candidate alone is one pending question, whoever asks it (question_guard).
    form_qa.record_unanswered("Would you work nights?", ["Yes", "No"], "Acme")
    form_qa.record_unanswered("Would you work nights?", ["Yes", "No"], "Beta")
    [shared] = [r for r in form_qa.pending() if r["question"] == "Would you work nights?"]
    assert shared["company"] == "Acme" and shared["also_for"] == ["beta"]


def test_legacy_table_migration_preserves_answer_ids_and_adds_context():
    with core.db() as db:
        db.execute("CREATE TABLE form_qa(id INTEGER PRIMARY KEY,qkey TEXT UNIQUE,question TEXT,options TEXT,answer TEXT,"
                   "company TEXT,seen INTEGER DEFAULT 1,asked_at TEXT,answered_at TEXT)")
        for qid, question, answer in [(21, "Why this company?", "Their product"), (22, "Notice period (days)", "45")]:
            db.execute("INSERT INTO form_qa(id,qkey,question,options,answer,company) VALUES(?,?,?,'[]',?,'Acme')",
                       (qid, form_qa.key(question), question, answer))
    assert form_qa.answers("Acme")["why this company"] == "Their product"
    assert form_qa.answers("Beta") == {"notice period days": "45"}
    assert {r["id"] for r in form_qa.all_questions()} == {21, 22}
    form_qa.remember("Why this company?", "A different reason", "Beta")
    assert len(form_qa.all_questions()) == 3


def test_greenhouse_board_name_extracts_slug_caches_and_fails_closed():
    from types import SimpleNamespace
    import requests

    calls = []

    def http_ok(url, **kwargs):
        calls.append((url, kwargs.get("timeout")))
        return SimpleNamespace(status_code=200, json=lambda: {"name": "Madison Logic"})

    assert (
        form_qa.greenhouse_board_name(
            "https://job-boards.greenhouse.io/madisonlogicinc/jobs/4620042008",
            http=http_ok,
        )
        == "Madison Logic"
    )
    assert calls == [("https://boards-api.greenhouse.io/v1/boards/madisonlogicinc", 8)]
    assert core.kv_get("greenhouse:board_name:madisonlogicinc") == "Madison Logic"

    # Cached result avoids second HTTP call (boards.greenhouse.io shares slug cache).
    assert (
        form_qa.greenhouse_board_name(
            "https://boards.greenhouse.io/madisonlogicinc/jobs/999",
            http=lambda *a, **k: pytest.fail("expected KV cache hit"),
        )
        == "Madison Logic"
    )

    # Non-Greenhouse or spoofed domains fail closed without HTTP.
    for bad_url in (
        "https://evilgreenhouse.io/acme/jobs/1",
        "https://boards.greenhouse.io.evil.example/acme/jobs/1",
        "https://boards.greenhouse.io@evil.example/acme/jobs/1",
        "https://jobs.lever.co/acme/1",
        "",
    ):
        assert form_qa.greenhouse_board_name(bad_url, http=lambda *a, **k: pytest.fail(bad_url)) == ""

    # HTTP/network/parse errors fail closed returning "" and do not poison KV.
    def http_err(url, **kwargs):
        raise requests.Timeout("timed out")

    assert form_qa.greenhouse_board_name("https://job-boards.greenhouse.io/broken/jobs/1", http=http_err) == ""
    assert form_qa.greenhouse_board_name(
        "https://job-boards.greenhouse.io/broken/jobs/1",
        http=lambda u, **k: SimpleNamespace(status_code=500, json=lambda: {"name": "Ignored"}),
    ) == ""
    assert form_qa.greenhouse_board_name(
        "https://job-boards.greenhouse.io/broken/jobs/1",
        http=lambda u, **k: SimpleNamespace(status_code=200, json=lambda: (_ for _ in ()).throw(ValueError("bad json"))),
    ) == ""
    assert core.kv_get("greenhouse:board_name:broken") is None


def test_form_qa_answers_with_greenhouse_aliases_bidirectional_and_isolated(monkeypatch):
    from types import SimpleNamespace
    import requests

    def fake_get(url, **kwargs):
        if url == "https://boards-api.greenhouse.io/v1/boards/madisonlogicinc":
            return SimpleNamespace(status_code=200, json=lambda: {"name": "Madison Logic"})
        if url == "https://boards-api.greenhouse.io/v1/boards/alphalabs":
            return SimpleNamespace(status_code=200, json=lambda: {"name": "Alpha Labs"})
        return SimpleNamespace(status_code=404, json=lambda: {})

    monkeypatch.setattr(requests, "get", fake_get)

    form_qa.remember("Why do you want to join us?", "Madison slug reason", "madisonlogicinc")
    form_qa.remember("Are you authorized to work in the US?", "Yes", "madisonlogicinc")
    form_qa.remember("Would you relocate?", "No", "Madison Logic", "Pune, India")
    form_qa.remember("Why do you want to join us?", "Unrelated Beta reason", "Beta")
    form_qa.remember("Why do you want to join us?", "Alpha Labs reason", "Alpha Labs")

    # 1. Job stored with display name "Madison Logic" finds answers saved under "madisonlogicinc".
    gh_job_display = {
        "url": "https://job-boards.greenhouse.io/madisonlogicinc/jobs/4620042008",
        "company": "Madison Logic",
    }
    aliases_display = form_qa.greenhouse_company_aliases(gh_job_display)
    assert aliases_display == ("madisonlogicinc", "Madison Logic")
    ans_display = form_qa.answers("Madison Logic", aliases=aliases_display, location="Pune, India")
    assert ans_display[form_qa.key("Why do you want to join us?")] == "Madison slug reason"
    assert ans_display[form_qa.key("Are you authorized to work in the US?")] == "Yes"
    assert ans_display[form_qa.key("Would you relocate?")] == "No"

    # 2. Job stored with slug "madisonlogicinc" finds answers saved under "Madison Logic".
    gh_job_slug = {
        "url": "https://job-boards.greenhouse.io/madisonlogicinc/jobs/4620042008",
        "company": "madisonlogicinc",
    }
    aliases_slug = form_qa.greenhouse_company_aliases(gh_job_slug)
    assert aliases_slug == ("madisonlogicinc", "Madison Logic")
    ans_slug = form_qa.answers("madisonlogicinc", aliases=aliases_slug, location="Pune, India")
    assert ans_slug[form_qa.key("Would you relocate?")] == "No"
    assert ans_slug[form_qa.key("Why do you want to join us?")] == "Madison slug reason"

    # 3. Primary scope takes precedence over alias scopes when both have an answer for the same question.
    form_qa.remember("Why do you want to join us?", "Madison display reason", "Madison Logic")
    assert (
        form_qa.answers("Madison Logic", aliases=aliases_display)[form_qa.key("Why do you want to join us?")]
        == "Madison display reason"
    )
    assert (
        form_qa.answers("madisonlogicinc", aliases=aliases_slug)[form_qa.key("Why do you want to join us?")]
        == "Madison slug reason"
    )

    # 4. Unrelated companies never leak, and "Alpha" never aliases "Alpha Labs".
    assert form_qa.answers("Beta")[form_qa.key("Why do you want to join us?")] == "Unrelated Beta reason"
    assert form_qa.key("Are you authorized to work in the US?") not in form_qa.answers("Beta")
    assert form_qa.answers("Gamma") == {}
    assert form_qa.greenhouse_company_aliases(
        {"url": "https://job-boards.greenhouse.io/alphalabs/jobs/1", "company": "Alpha"}
    ) == ()
    assert form_qa.greenhouse_company_aliases(
        {"url": "https://job-boards.greenhouse.io/madisonlogicinc/jobs/1", "company": "Unrelated Corp"}
    ) == ()
    assert form_qa.greenhouse_company_aliases(
        {"url": "https://jobs.lever.co/madisonlogicinc/1", "company": "madisonlogicinc"}
    ) == ()


def test_freehire_run_resolves_greenhouse_slug_company_via_boards_api(monkeypatch):
    from types import SimpleNamespace
    import careerops

    prof = {
        "search": {
            "title_include": "devops|sre",
            "title_exclude": "senior",
            "keywords": ["DevOps Engineer"],
            "locations": ["Remote"],
        }
    }
    listings = [
        {
            "title": "DevOps Engineer",
            "company": "madisonlogicinc",
            "location": "Remote",
            "work_mode": "remote",
            "url": "https://job-boards.greenhouse.io/madisonlogicinc/jobs/4620042008?utm_source=freehire.me",
            "closed_at": None,
            "external_id": "4620042008",
        },
        {
            "title": "DevOps Engineer",
            "company": "",
            "location": "Remote",
            "work_mode": "remote",
            "url": "https://boards.greenhouse.io/acmeslug/jobs/555",
            "closed_at": None,
            "external_id": "555",
        },
        {
            "title": "DevOps Engineer",
            "company": "Custom Display Co",
            "location": "Remote",
            "work_mode": "remote",
            "url": "https://job-boards.greenhouse.io/customslug/jobs/777",
            "closed_at": None,
            "external_id": "777",
        },
    ]

    board_calls = []

    def fake_http(url, **kwargs):
        if url.startswith("https://boards-api.greenhouse.io/v1/boards/"):
            board_calls.append(url)
            if url.endswith("/madisonlogicinc"):
                return SimpleNamespace(status_code=200, json=lambda: {"name": "Madison Logic"})
            if url.endswith("/acmeslug"):
                return SimpleNamespace(status_code=200, json=lambda: {"name": "Acme Corp"})
            raise AssertionError(f"Unexpected board API call for {url}")
        return SimpleNamespace(status_code=200, url=url, close=lambda: None)

    monkeypatch.setattr(careerops, "freehire_search", lambda q, **k: listings)
    out = careerops.freehire_run(prof, http=fake_http, log=lambda m: None)
    assert out["saved"] == 3
    assert board_calls == [
        "https://boards-api.greenhouse.io/v1/boards/madisonlogicinc",
        "https://boards-api.greenhouse.io/v1/boards/acmeslug",
    ]
    with core.db() as db:
        rows = {
            r["ext_id"]: r["company"]
            for r in db.execute("SELECT ext_id, company FROM jobs").fetchall()
        }
    assert rows == {
        "4620042008": "Madison Logic",
        "555": "Acme Corp",
        "777": "Custom Display Co",
    }


def test_decide_ask_missing_wires_greenhouse_aliases(monkeypatch):
    from types import SimpleNamespace
    import requests
    import career_apply_decide

    monkeypatch.setattr(
        requests,
        "get",
        lambda url, **kw: SimpleNamespace(status_code=200, json=lambda: {"name": "Madison Logic"}),
    )
    form_qa.remember("Why do you want to join us?", "Madison slug reason", "madisonlogicinc")
    form_qa.claim_skill_question("Years of experience with Python?")
    F = {"qa": {}}
    job = {
        "url": "https://job-boards.greenhouse.io/madisonlogicinc/jobs/4620042008",
        "company": "Madison Logic",
    }
    d = {"kind": "text", "label": "Years of experience with Python?", "required": True, "options": []}
    assert career_apply_decide._ask_missing([d], F, job, lambda *a: None, {"left": 3}) == 0
    assert F["qa"][form_qa.key("Why do you want to join us?")] == "Madison slug reason"


def test_greenhouse_empty_company_aliases_and_initial_apply_loads(monkeypatch):
    from types import SimpleNamespace
    import requests
    import career_apply
    import selected_apply

    monkeypatch.setattr(
        requests,
        "get",
        lambda url, **kw: SimpleNamespace(status_code=200, json=lambda: {"name": "Madison Logic"}),
    )
    form_qa.remember("Why do you want to join us?", "Madison slug reason", "madisonlogicinc")

    empty_job = {"url": "https://job-boards.greenhouse.io/madisonlogicinc/jobs/4620042008", "company": ""}
    assert form_qa.greenhouse_company_aliases(empty_job) == ("madisonlogicinc", "Madison Logic")

    display_job = {
        "id": "mem-1",
        "url": "https://job-boards.greenhouse.io/madisonlogicinc/jobs/4620042008",
        "company": "Madison Logic",
    }
    seen_qa = []

    class _FakeCtx:
        pages = []

        def set_default_timeout(self, _ms):
            pass

        def set_default_navigation_timeout(self, _ms):
            pass

        def close(self):
            pass

    class _FakeBrowser:
        def new_context(self, **kw):
            return _FakeCtx()

        def close(self):
            pass

    class _FakePW:
        def __enter__(self):
            return object()

        def __exit__(self, *exc):
            return False

    import sys
    import types
    fake_pw_mod = types.ModuleType("playwright.sync_api")
    fake_pw_mod.sync_playwright = lambda: _FakePW()
    monkeypatch.setitem(sys.modules, "playwright.sync_api", fake_pw_mod)
    monkeypatch.setattr(career_apply, "make_human", lambda p, j: None)
    monkeypatch.setattr(career_apply, "make_asker", lambda f, j: None)
    monkeypatch.setattr(career_apply, "make_account", lambda p, f, j: None)
    monkeypatch.setattr(career_apply, "make_user_asker", lambda p, j: None)
    monkeypatch.setattr(career_apply, "tailored_cover", lambda f, j: "")
    monkeypatch.setattr(career_apply, "facts", lambda p, r: {"qa": {}})
    monkeypatch.setattr(career_apply, "apply_one", lambda ctx, j, f, *a, **k: seen_qa.append(dict(f.get("qa") or {})) or {"status": "unresolved"})

    career_apply.run_batch(
        {},
        [display_job],
        dry=True,
        emit=lambda m: None,
        pause=(0, 0),
        launch_fn=lambda p, headless=True: _FakeBrowser(),
    )
    assert seen_qa[-1][form_qa.key("Why do you want to join us?")] == "Madison slug reason"

    import ats_preflight
    import composer
    monkeypatch.setattr(ats_preflight, "check", lambda url: {"state": "ok"})
    monkeypatch.setattr(composer, "resume_text", lambda path: "")
    ex = selected_apply.BrowserExecutor(profile={})
    ex.context = _FakeCtx()
    ex.method = "career"
    ex._retire_if_tab_left = lambda before: None
    ex(display_job, method="career", dry=True)
    assert len(seen_qa) == 2
    assert seen_qa[-1][form_qa.key("Why do you want to join us?")] == "Madison slug reason"

