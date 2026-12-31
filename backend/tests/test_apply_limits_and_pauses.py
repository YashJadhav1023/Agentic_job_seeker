"""No app-imposed application limits (null = unlimited), pauses that fit the reason, and the board bots' shared answers.
Synthetic data only; no site is contacted."""
from datetime import datetime, timedelta
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

import autopilot
import core
import selected_apply
from test_selected_apply import add_job, candidate  # noqa: F401 - pytest fixture reused

BOTS = Path(__file__).resolve().parent.parent / "tools" / "multi-platform-job-apply-bot"


def pause_hours(name):
    with core.db() as c:
        row = c.execute("SELECT blocked_until FROM platform_state WHERE platform=?", (name,)).fetchone()
    return (datetime.fromisoformat(row[0]) - datetime.now()).total_seconds() / 3600 if row else 0


def expire(name):
    with core.db() as c:
        c.execute("UPDATE platform_state SET blocked_until='' WHERE platform=?", (name,))


# ---------------------------------------------------------------- limits
def test_null_is_unlimited_zero_is_none_and_missing_still_blocks():
    p = {"limits": {"max_applies_per_day_total": None}, "autopilot": {"career_apply_max_per_day": None}}
    assert core.apply_limits(p) == (core.UNLIMITED, core.UNLIMITED)
    assert core.apply_limits({**p, "limits": {"max_applies_per_day_total": 7}}) == (7, core.UNLIMITED)
    assert core.apply_limits({**p, "limits": {}}) is None
    assert core.apply_limits({**p, "limits": {"max_applies_per_day_total": 0}}) is None
    assert core.run_limit(None) == core.UNLIMITED and core.run_limit(0) == 0 and core.run_limit("x", 5) == 5


def test_board_limits_are_unlimited_by_default_and_old_values_still_work():
    assert autopilot.cfg({})["apply_limits"] == {"naukri": core.UNLIMITED, "linkedin": core.UNLIMITED}
    c = autopilot.cfg({"autopilot": {"apply_limits": {"linkedin": 5}, "career_apply_max_per_run": None}})
    assert c["apply_limits"] == {"naukri": core.UNLIMITED, "linkedin": 5}
    assert c["career_apply_max_per_run"] == core.UNLIMITED


def test_unlimited_day_never_sends_a_cap_notice(monkeypatch):
    import notify
    monkeypatch.setattr(notify, "push", lambda *a, **k: pytest.fail("no cap, no notice"))
    p = {"limits": {"max_applies_per_day_total": None}, "autopilot": {"career_apply_max_per_day": 40}}
    assert core.notify_daily_cap(p) == "" and core.notify_daily_cap_if_reached(p) == ""


def test_unlimited_profile_allows_a_live_selection(candidate):  # noqa: F811
    candidate["limits"]["max_applies_per_day_total"] = None
    candidate["autopilot"]["career_apply_max_per_day"] = None
    assert core.live_apply_allowed(candidate) == (True, "")
    assert selected_apply.enqueue(candidate, [add_job()], False)["jobs"] == 1


def test_api_validates_autopilot_limits():
    import api
    from fastapi import HTTPException
    api._validate_autopilot_limits({"apply_limits": {"linkedin": None, "naukri": 0}, "career_apply_max_per_day": None})
    for bad in ({"apply_limits": {"linkedin": -1}}, {"apply_limits": 5}, {"career_apply_max_per_run": 2.5},
                {"career_apply_max_per_day": True}, {"platform_apply_minutes": 0}, {"platform_cooldown_hours": "x"}):
        with pytest.raises(HTTPException):
            api._validate_autopilot_limits(bad)


@pytest.fixture
def board(candidate, monkeypatch):  # noqa: F811
    """Twelve ready LinkedIn jobs; batches are recorded instead of run."""
    import session_check
    ids = [add_job(url=f"https://www.linkedin.com/jobs/view/90000{n:02d}/", source="linkedin", company=f"Example {n}")
           for n in range(12)]
    monkeypatch.setattr(session_check, "gate", lambda *a, **k: True)
    batches = []

    def batch(profile, c, platform, dry, batch_ids, *, queue=None):
        batches.append(list(batch_ids))
        return {"platform": platform, "state": "done", "restriction": "", "run_id": f"r{len(batches)}",
                "jobs": len(batch_ids), "application_outcomes": [{"job_id": i, "status": "applied"} for i in batch_ids]}
    monkeypatch.setattr(autopilot, "_apply_batch", batch)
    return SimpleNamespace(ids=ids, batches=batches, profile=candidate)


def test_every_ready_board_job_is_tried_in_small_batches(board):
    out = autopilot.apply_platform(board.profile, autopilot.cfg({}), "linkedin", False)
    assert sorted(i for b in board.batches for i in b) == sorted(board.ids)
    assert max(map(len, board.batches)) == autopilot.APPLY_BATCH
    assert len(out["application_outcomes"]) == 12 and "left_for_next_run" not in out


def test_time_budget_leaves_the_rest_for_the_next_run(board, monkeypatch):
    clock = iter(range(0, 100_000, 21 * 60))  # every look at the clock is 21 minutes later
    monkeypatch.setattr(autopilot, "time", SimpleNamespace(monotonic=lambda: next(clock), time=autopilot.time.time))
    out = autopilot.apply_platform(board.profile, autopilot.cfg({}), "linkedin", False)
    assert len(board.batches) == 1 and out["left_for_next_run"] == 12 - autopilot.APPLY_BATCH


def test_a_saved_positive_limit_still_applies(board):
    c = autopilot.cfg({"autopilot": {"apply_limits": {"linkedin": 3}}})
    autopilot.apply_platform(board.profile, c, "linkedin", False)
    assert [len(b) for b in board.batches] == [3]


# ---------------------------------------------------------------- pauses
@pytest.mark.parametrize("reason", ["BLOCKED naukri navigation timeout", "Naukri discovery timed out",
                                    "BLOCKED naukri HTTP/2 transport failure", "ERR_CONNECTION_REFUSED"])
def test_a_timeout_or_network_error_never_pauses(reason):
    autopilot.block_platform("naukri_search", 24, reason)
    assert not autopilot.platform_blocked("naukri_search")


def test_network_handoff_does_not_pause_but_a_refusal_does():
    import naukri_routes
    autopilot.block_platform("naukri", 24, naukri_routes.NETWORK_FAILURE)
    assert not autopilot.platform_blocked("naukri")
    for reason in (naukri_routes.DENIED, naukri_routes.LOGIN_BLOCKED):
        assert autopilot.pause_kind(reason) == "denied"


def test_rate_limit_waits_retry_after_or_a_short_growing_delay():
    autopilot.block_platform("linkedin", 24, "HTTP 429 Too Many Requests, retry-after 600")
    assert pause_hours("linkedin") == pytest.approx(1 / 6, abs=.01)
    waits = []
    for _ in range(3):
        autopilot.block_platform("indeed_search", 24, "HTTP 429 rate limited")
        waits.append(pause_hours("indeed_search"))
        autopilot.block_platform("indeed_search", 24, "HTTP 429 rate limited")  # same incident, same pause
        assert pause_hours("indeed_search") == pytest.approx(waits[-1], abs=.01)
        expire("indeed_search")
    assert waits == pytest.approx([.25, .5, 1], abs=.01)


def test_the_configured_hours_stay_the_longest_pause():
    for _ in range(6):
        autopilot.block_platform("naukri", 5, "captcha")
        assert pause_hours("naukri") <= 5.01
        expire("naukri")


def test_easy_apply_daily_limit_resumes_the_next_day():
    autopilot.block_platform("linkedin", 24, "You've reached today's Easy Apply limit")
    with core.db() as c:
        until = datetime.fromisoformat(c.execute("SELECT blocked_until FROM platform_state").fetchone()[0])
    assert until.date() == (datetime.now() + timedelta(days=1)).date() and until.hour == 0


def test_owner_completing_the_check_or_sign_in_resumes_only_that_site():
    import attention
    autopilot.block_platform("linkedin", 24, "LinkedIn wants to check you are human")
    autopilot.block_platform("naukri", 24, "Your Naukri sign-in has expired. Sign in again")
    rid = attention.request("human_check", "LinkedIn", "https://www.linkedin.com/", "check", profile={})
    assert attention.resolve(rid, "skipped") and autopilot.platform_blocked("linkedin")
    rid = attention.request("human_check", "LinkedIn", "https://www.linkedin.com/", "check again", profile={})
    attention.resolve(rid, "done")
    assert not autopilot.platform_blocked("linkedin") and autopilot.platform_blocked("naukri")


def test_signing_in_does_not_lift_a_rate_limit():
    autopilot.block_platform("linkedin", 24, "429 Too Many Requests")
    assert not autopilot.clear_pause("linkedin") and autopilot.platform_blocked("linkedin")


def test_login_pause_ends_as_soon_as_the_session_works(board, monkeypatch):
    import session_check
    autopilot.block_platform("linkedin", 24, "Your Linkedin sign-in has expired. Sign in again")
    state = {"state": "expired"}
    monkeypatch.setattr(autopilot, "platform_blocked", REAL_BLOCKED)
    monkeypatch.setattr(session_check, "check", lambda *a, **k: state)
    monkeypatch.setattr(session_check, "ensure", lambda *a, **k: False)
    assert "cooldown" in autopilot.apply_platform(board.profile, autopilot.cfg({}), "linkedin", False)["skipped"]
    state["state"] = "ok"
    autopilot.apply_platform(board.profile, autopilot.cfg({}), "linkedin", False)
    assert board.batches and not autopilot.platform_blocked("linkedin")


REAL_BLOCKED = autopilot.platform_blocked


def test_indeed_handoffs_are_not_limited(monkeypatch):
    import indeed_runner
    monkeypatch.setattr(core, "rotate", lambda key, items, n: items)
    monkeypatch.setattr(indeed_runner.indeed_routes, "save_job_or_review", lambda row, p: "phone")
    asked = []

    def scrape(**kw):
        asked.append(kw["results_wanted"])
        return [{"site": "indeed", "title": "Engineer"}] * 80
    profile = {"search": {"keywords": ["a", "b", "c"], "locations": ["Pune"]}}
    out = indeed_runner.run(profile, limit=core.UNLIMITED, scrape=scrape, emit=lambda *a: None)
    assert out["saved_phone"] == 240 and asked == [100, 100, 100]


# ---------------------------------------------------------------- the LinkedIn bot
@pytest.fixture
def bot(monkeypatch, tmp_path):
    pytest.importorskip("selenium")
    config = SimpleNamespace(PERSONAL={"resume_path": str(tmp_path / "cv.pdf")}, WORK_AUTH={}, EDUCATION={},
                             EXPERIENCE={}, SAVED_ANSWERS={}, SEARCH={"location": "India", "keywords": []})
    (tmp_path / "cv.pdf").write_bytes(b"%PDF-1.4 fixture")
    monkeypatch.setitem(sys.modules, "config", config)
    monkeypatch.setitem(sys.modules, "webdriver_manager", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "webdriver_manager.chrome", SimpleNamespace(ChromeDriverManager=None))
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(BOTS))
    spec = importlib.util.spec_from_file_location("limits_linkedin_bot", BOTS / "linkedin_bot.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "sleep", lambda *a, **k: None)
    monkeypatch.setattr(mod.time, "sleep", lambda *a: None)
    monkeypatch.setattr(mod, "report_for_review", lambda job, qs: mod.reviews.append(qs))
    monkeypatch.setattr(mod.hub_answers, "ask_owner", lambda fields, *a: mod.asked.extend(f["label"] for f in fields))
    monkeypatch.setattr(mod.hub_answers, "answer", lambda *a: "")
    monkeypatch.setenv("JOBHUB_STOP_FILE", str(tmp_path / "no-stop"))
    monkeypatch.delenv("JOBHUB_DAILY_CAP", raising=False)
    monkeypatch.delenv("JOBHUB_APPLY_REMAINING", raising=False)
    mod.reviews, mod.asked = [], []
    return mod


class Form:
    """A fake Easy Apply dialog: `steps` are (fields, button name); pressing the button moves on `advance` times."""
    window_handles = ["main"]

    def __init__(self, bot, steps, stuck=False, resume=False):
        self.bot, self.steps, self.at, self.stuck, self.resume = bot, steps, 0, stuck, resume
        self.pressed, self.uploads, self.filled, self.sent = [], 0, [], False
        self.ignores = ()  # labels of fields the page does not keep an answer in

    def execute_script(self, script, *args):
        if script == self.bot._LABELS_JS:
            return self.steps[self.at][0]
        if script == self.bot._STEP_JS:
            return {"text": f"step {self.at}{' sent' if self.sent else ''} cv.pdf", "errors": [], "resume": self.resume}
        if script == self.bot._FILL_JS:
            self.filled.append(args[1])
            for f, a in zip(self.steps[self.at][0], args[1]):
                f["filled"] = f["filled"] or bool(str(a).strip()) and f["label"] not in self.ignores
        return 0

    def find_element(self, by, selector):
        missing = self.bot.NoSuchElementException("missing")
        name = self.steps[self.at][1]
        if "type='file'" in selector:
            return SimpleNamespace(send_keys=lambda p: setattr(self, "uploads", self.uploads + 1))
        if "Dismiss" in selector:
            return SimpleNamespace(click=lambda: self.pressed.append("dismiss"))
        if by != self.bot.By.XPATH or f"='{name.lower()}'" not in selector:
            raise missing  # no known aria-label: only the visible button text identifies it
        return SimpleNamespace(click=self.press)

    def press(self):
        self.pressed.append(self.steps[self.at][1])
        if not self.stuck and self.at < len(self.steps) - 1:
            self.at += 1
        elif not self.stuck:
            self.sent = True


def field(label, filled=False, **kw):
    return {"label": label, "kind": "text", "options": [], "filled": filled, **kw}


def test_bot_recognises_buttons_by_text_and_uploads_the_resume_once(bot):
    form = Form(bot, [([], "Next"), ([], "Review"), ([], "Submit")])
    assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is True
    assert form.pressed == ["Next", "Review", "Submit"] and form.uploads == 1


def test_bot_never_submits_a_field_that_did_not_take_its_answer(bot, monkeypatch):
    monkeypatch.setattr(bot.hub_answers, "answer", lambda *a: "No")
    form = Form(bot, [([field("Do you hold any other offers?"), field("Nickname (optional)")], "Submit")])
    form.ignores = ("Do you hold any other offers?", "Nickname (optional)")
    assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is False
    assert form.pressed == ["dismiss"] and bot.reviews == [["Do you hold any other offers?"]]


def test_bot_keeps_the_resume_linkedin_already_selected(bot):
    form = Form(bot, [([], "Submit")], resume=True)
    assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is True
    assert form.uploads == 0


def test_a_submit_button_found_by_text_still_passes_the_stop_check(bot, monkeypatch):
    monkeypatch.setattr(bot, "_hub_submit_block", lambda: "STOP is on")
    form = Form(bot, [([], "Submit")])
    assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is False
    assert "Submit" not in form.pressed


def test_a_prefilled_value_nobody_confirmed_is_asked_and_optional_questions_do_not_stop_the_application(bot, monkeypatch):
    # changed on purpose (contract 4.4): what LinkedIn put into a required field is compared, never trusted
    form = Form(bot, [([field("Employee badge colour", filled=True, value="Blue"), field("Nickname (optional)")], "Submit")])
    assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is False
    assert bot.asked == ["Employee badge colour"] and "Submit" not in form.pressed
    bot.asked.clear()
    monkeypatch.setattr(bot.hub_answers, "answer", lambda f, *a: "Blue" if "badge" in f["label"] else "")
    form = Form(bot, [([field("Employee badge colour", filled=True, value="Blue"), field("Nickname (optional)")], "Submit")])
    assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is True
    assert not bot.asked


def test_bot_uses_the_shared_answer_and_asks_the_owner_only_when_there_is_none(bot, monkeypatch):
    seen = []
    monkeypatch.setattr(bot.hub_answers, "answer",
                        lambda f, company, location, title: seen.append((company, title)) or ("Two" if "known" in f["label"] else ""))
    form = Form(bot, [([field("A known one", options=["One", "Two"], kind="radio")], "Submit")])
    assert bot.handle_easy_apply_modal(form, "Engineer @ Example", "Pune") is True
    assert form.filled == [["Two"]] and seen == [("Example", "Engineer")]
    form = Form(bot, [([field("Something else")], "Submit")])
    assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is False
    assert bot.asked == ["Something else"] and "Submit" not in form.pressed


def test_a_stuck_step_is_pressed_once_more_then_reported(bot):
    form = Form(bot, [([], "Next")], stuck=True)
    clock = iter(range(0, 10_000, 2))
    bot.time.time, real = (lambda: next(clock)), bot.time.time
    try:
        assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is False
    finally:
        bot.time.time = real
    assert form.pressed == ["Next", "Next", "dismiss"] and bot.reviews == [["the step did not advance"]]


def test_the_sites_own_daily_limit_ends_the_run_and_rests_linkedin(bot):
    driver = SimpleNamespace(execute_script=lambda *a: "You've reached today's Easy Apply limit. Great effort!")
    assert bot._easy_apply_limit(driver) and "Easy Apply limit" in bot._HALT
    assert REAL_BLOCKED("linkedin")
    driver.execute_script = lambda *a: "Easy Apply"
    assert not bot._easy_apply_limit(driver)


# ---------------------------------------------------------------- shared answers
def test_shared_answers_use_saved_answers_and_exact_options(monkeypatch):
    monkeypatch.syspath_prepend(str(BOTS))
    import form_qa
    import hub_answers
    hub_answers._FORMS.clear()
    monkeypatch.setattr(core, "load_profile", lambda: {"applicant": {"name": "Asha Example"}})
    monkeypatch.setattr(form_qa, "answers", lambda **k: {form_qa.answer_key("Preferred shift"): "Night"})
    ask = {"label": "Preferred shift", "kind": "radio", "options": ["Day shift", "Night"]}
    assert hub_answers.answer(ask, "Example") == "Night"
    assert hub_answers.answer({"label": "Are you legally authorized to work in Canada?", "kind": "radio",
                               "options": ["Yes", "No"]}, "Example") == ""
    assert hub_answers.as_option(["Yes", "No"], "maybe") == ""
    hub_answers._FORMS.clear()


def test_naukri_bot_never_invents_an_answer():
    text = (BOTS / "naukri_bot.py").read_text(encoding="utf-8")
    for invented in ('return "5"', 'return "800000"', 'return "Immediately"', 'return "Yes"'):
        assert invented not in text


# ---------------------------------------------------------------- independent review
def test_cancelling_one_batch_ends_the_platform_for_this_run(board, monkeypatch):
    def cancelled(profile, c, platform, dry, ids, *, queue=None):
        board.batches.append(ids)
        return {"platform": platform, "state": "cancelled", "restriction": "", "run_id": "r1", "jobs": len(ids),
                "application_outcomes": []}
    monkeypatch.setattr(autopilot, "_apply_batch", cancelled)
    out = autopilot.apply_platform(board.profile, autopilot.cfg({}), "linkedin", False)
    assert len(board.batches) == 1 and out["left_for_next_run"] == 12 - autopilot.APPLY_BATCH


def test_after_a_site_did_not_open_the_next_run_tests_it_with_one_job(board, monkeypatch):
    works = autopilot._apply_batch

    def unreachable(profile, c, platform, dry, ids, *, queue=None):
        return {**works(profile, c, platform, dry, ids, queue=queue),
                "application_outcomes": [{"job_id": ids[0], "status": "error", "reason_code": "navigation_stalled"}]}
    monkeypatch.setattr(autopilot, "_apply_batch", unreachable)
    for _ in range(2):
        autopilot.apply_platform(board.profile, autopilot.cfg({}), "linkedin", False)
    assert [len(b) for b in board.batches] == [autopilot.APPLY_BATCH, 1]
    board.batches.clear()
    monkeypatch.setattr(autopilot, "_apply_batch", works)
    autopilot.apply_platform(board.profile, autopilot.cfg({}), "linkedin", False)
    assert [len(b) for b in board.batches] == [1, 5, 5, 1]


def test_the_wait_between_jobs_also_applies_between_batches(board, monkeypatch):
    naps = []
    monkeypatch.setattr(autopilot, "time", SimpleNamespace(monotonic=lambda: 0.0, time=autopilot.time.time, sleep=naps.append))
    board.profile["limits"]["delay_between_jobs_sec"] = 8
    autopilot.apply_platform(board.profile, autopilot.cfg({}), "linkedin", False)
    assert len(board.batches) == 3 and naps == [8.0, 8.0]


def test_a_shorter_pause_never_replaces_a_longer_active_one():
    autopilot.block_platform("linkedin", 24, "Your account is restricted")
    autopilot.block_platform("linkedin", 24, "HTTP 429 Too Many Requests")
    assert pause_hours("linkedin") > 23 and "restricted" in autopilot.platform_blocked("linkedin")


def test_retry_after_keeps_its_unit():
    autopilot.block_platform("linkedin", 24, "429 Too Many Requests, retry after 30 minutes")
    assert pause_hours("linkedin") == pytest.approx(.5, abs=.01)


def test_a_zero_run_limit_starts_nothing(monkeypatch):
    import server
    monkeypatch.setattr(core, "load_profile", lambda: {"limits": {"max_applies_per_run_per_platform": 0}})
    monkeypatch.setattr(core, "spawn", lambda *a, **k: pytest.fail("0 means none"))
    assert "is 0" in server.apply_jobs({"platform": "indeed", "dry_run": True})["error"]


def test_bot_keyword_rules_never_bypass_the_shared_gates(bot, monkeypatch):
    bot.config.EXPERIENCE.update(expected_salary="1200000", total_years="6")
    questions = [field("Expected salary (monthly, USD)"), field("How many years of experience do you have with COBOL?")]
    form = Form(bot, [(questions, "Submit")])
    assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is False
    assert bot.asked == [q["label"] for q in questions] and "Submit" not in form.pressed
    monkeypatch.setattr(bot.hub_answers, "answer", lambda *a: None)  # only without the hub's rules
    assert bot._answer(field("Expected salary"), "Example", "", "Engineer") == "1200000"


def test_a_form_that_stays_open_after_submit_is_not_an_application(bot):
    clock = iter(range(0, 10_000, 2))
    form = Form(bot, [([], "Submit")], stuck=True)
    bot.time.time, real = (lambda: next(clock)), bot.time.time
    try:
        assert bot.handle_easy_apply_modal(form, "Engineer @ Example") is False
    finally:
        bot.time.time = real
    assert form.pressed == ["Submit"] and bot.reviews
