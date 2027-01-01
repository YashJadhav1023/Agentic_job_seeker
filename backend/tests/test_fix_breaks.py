"""The other side of the repairs of the break points: what they must not change, and the cases beside the reported ones.
Invented people only."""
import contextlib
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

import api
import attention
import autopilot
import core
import mail_reader
import profile_settings
import resume
import scheduler
import selected_apply as sa
import session_check
import verify_mail
from flow_world import ME, Imap, _undo, job, prof, pushes, raw, spawned, task, use_imap, world  # noqa: F401

EXAMPLE = Path(__file__).resolve().parents[1] / "profile.example.yaml"
H = {"Authorization": "Bearer " + "t" * 40}


@pytest.fixture
def fresh():
    return yaml.safe_load(EXAMPLE.read_text(encoding="utf-8"))


@pytest.fixture
def client(tmp_path, monkeypatch, fresh):
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setattr(core, "ROOT", tmp_path)
    target = tmp_path / "profile.yaml"
    monkeypatch.setenv("JOBHUB_PROFILE", str(target))
    monkeypatch.setattr(core, "PROFILE_PATH", target)
    fresh["applicant"]["resume_path"] = ""
    target.write_text(yaml.safe_dump(fresh, sort_keys=False), encoding="utf-8")
    api._served.clear()
    return TestClient(api.create_app())


def _saved():
    return yaml.safe_load(core.PROFILE_PATH.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- settings
def test_the_known_sample_filter_is_the_one_of_the_sample_file(fresh):
    assert (fresh["search"]["title_include"], fresh["search"]["title_exclude"]) == (profile_settings.SAMPLE_INCLUDE, profile_settings.SAMPLE_EXCLUDE)


def test_the_filter_stays_as_it_is_while_every_chosen_title_fits(fresh):
    found = profile_settings.title_filter(fresh)
    assert (found["include"], found["exclude"]) == (profile_settings.SAMPLE_INCLUDE, profile_settings.SAMPLE_EXCLUDE)


@pytest.mark.parametrize("chosen,fits,not_fits", [
    (["Registered Nurse"], ["Nurse, ICU", "Registered Nurses", "Night Nurse (RN)"], ["DevOps Engineer", "Nursery Teacher", "Senior Nurse"]),
    (["Ward Manager"], ["Ward Manager", "Manager - Surgical Ward"], ["Office Manager", "Senior Ward Manager"]),
    (["Front End Developer"], ["Frontend Engineer", "Developer, Front End"], ["Backend Developer", "Front Desk Agent"]),
    (["Head of Marketing"], ["Marketing Specialist"], ["Head of Sales"]),
    (["Krankenpfleger"], ["Krankenpfleger (m/w/d)"], ["Fahrer"]),
    (["C++ Developer"], ["C++ Software Engineer"], ["C# Developer"]),
    (["DevOps Engineer", "Registered Nurse"], ["Cloud Engineer", "Nurse"], ["Accountant"]),
])
def test_the_filter_made_from_the_chosen_titles(fresh, chosen, fits, not_fits):
    fresh["search"]["keywords"] = chosen
    assert [t for t in [*chosen, *fits] if not autopilot.title_ok(fresh, t)] == []
    assert [t for t in not_fits if autopilot.title_ok(fresh, t)] == []
    once = profile_settings.effective(fresh)
    assert profile_settings.title_filter(once)["include"] == once["search"]["title_include"]  # read twice is read once


def test_his_own_filter_wins_and_the_titles_it_refuses_are_named(fresh):
    fresh["search"].update(keywords=["Data Analyst", "Welder"], title_include="analyst", title_exclude="intern")
    found = profile_settings.title_filter(fresh)
    assert found == {"include": "analyst", "exclude": "intern", "source": "own", "left_out": ["Welder"]}


def test_an_empty_filter_still_means_every_title(fresh):
    fresh["search"].update(keywords=["Welder"], title_include="", title_exclude="intern")
    assert autopilot.title_ok(fresh, "Data Analyst") and not autopilot.title_ok(fresh, "Welding Intern")
    assert autopilot.title_ok(profile_settings.effective(fresh), "Data Analyst")


def test_a_filter_read_from_the_resume_follows_when_he_chooses_other_titles(fresh):
    resume.apply_suggestion(fresh, {"search": {"keywords": ["Teacher"], "title_include": "teacher", "title_exclude": r"\bhead\b"}}, True)
    assert autopilot.title_ok(fresh, "Teacher") and not autopilot.title_ok(fresh, "Head Teacher")
    fresh["search"]["keywords"] = ["Head Gardener"]
    assert autopilot.title_ok(fresh, "Head Gardener") and not autopilot.title_ok(fresh, "Teacher")


def test_nothing_to_exclude_does_not_remove_his_own_words(fresh):
    fresh["search"]["title_exclude"] = "night shift"
    resume.apply_suggestion(fresh, {"search": {"title_exclude": ""}}, True)
    assert fresh["search"]["title_exclude"] == "night shift"


def test_the_made_filter_is_shown_but_never_written_into_the_file(client):
    got = client.get("/api/v1/profile", headers=H).json()
    r = client.patch("/api/v1/profile", headers=H, json={"search": {"keywords": ["Registered Nurse"]}})
    assert r.status_code == 200 and r.json()["title_filter"]["source"] == "job titles"
    assert _saved()["search"]["title_include"] == got["profile"]["search"]["title_include"] == profile_settings.SAMPLE_INCLUDE
    assert autopilot.title_ok(core.load_profile(), "Nurse") and "nurse" in core.load_profile()["search"]["title_include"]
    assert "nurse" in client.get("/api/v1/profile", headers=H).json()["title_filter"]["include"]


def test_the_guided_questions_can_be_saved_while_the_filter_follows_the_titles(client, fresh):
    import guided_questions
    fresh["search"]["keywords"] = ["Registered Nurse"]
    fresh["autopilot"]["min_score"] = "high"  # repaired when it is read, too
    core.PROFILE_PATH.write_text(yaml.safe_dump(fresh, sort_keys=False), encoding="utf-8")
    once = core.load_profile()
    assert profile_settings.effective(once) == once != core.stored_profile()
    answers = {"years": 4}
    assert guided_questions.save(answers, guided_questions.preview(once, answers)["review"])["saved"]
    assert _saved()["search"]["title_include"] == profile_settings.SAMPLE_INCLUDE and _saved()["autopilot"]["min_score"] == "high"


@pytest.mark.parametrize("section,name,value", [
    ("search", "title_include", "c++ (senior"), ("search", "title_exclude", "senior|"), ("search", "locations", {"city": "Pune"}),
    ("autopilot", "min_score", "high"), ("autopilot", "min_score", 400), ("autopilot", "send_window", "9 to 5"), ("autopilot", "send_days", ["someday"]),
    ("hr_outreach", "max_emails_per_day", None), ("hr_outreach", "max_emails_per_day", -1), ("hr_outreach", "min_confidence", "very high"),
    ("hr_outreach", "send_delay_sec", [90, 45]), ("limits", "apply_job_timeout_sec", "long"),
])
def test_a_wrong_setting_is_refused_in_words_and_harmless_when_it_is_there_already(client, fresh, section, name, value):
    r = client.patch("/api/v1/profile", headers=H, json={section: {name: value}})
    assert r.status_code == 422 and f"{section}.{name}" in r.json()["detail"]
    fresh[section][name] = value  # an older version or an edit by hand
    core.PROFILE_PATH.write_text(yaml.safe_dump(fresh, sort_keys=False), encoding="utf-8")
    p = core.load_profile()
    autopilot.in_send_window(autopilot.cfg(p)), autopilot.title_ok(p, "Cloud Engineer"), sa.job_time_limit_sec(p), core.email_run_timeout(p, 3)
    assert client.patch("/api/v1/profile", headers=H, json={"applicant": {"name": "Asha Rao"}}).status_code == 200
    assert _saved()[section][name] == value  # his file keeps what he wrote; nothing is put in silently


def test_a_missing_daily_limit_still_blocks_real_applications(fresh):
    del fresh["limits"]["max_applies_per_day_total"]
    fresh["autopilot"]["career_apply_max_per_day"] = "many"
    p = profile_settings.effective(fresh)
    assert core.apply_limits(p) is None


# ---------------------------------------------------------------- queue
def test_a_busy_limit_check_leaves_the_job_in_line(prof, spawned, monkeypatch):
    jid = job(1)
    sa.enqueue(prof, [jid], False)
    batch = json.loads(spawned[-1]["argv"][2])["task_id"]
    monkeypatch.setattr(sa, "_cap_guard", lambda *a, **k: (_ for _ in ()).throw(TimeoutError("busy")))
    opened = []
    out = sa.run(batch, profile=prof, emit=lambda *a, **k: None, execute=lambda *a: opened.append(1))
    assert not opened and out["cancelled"] == 1 and task(jid)["job_status"] == "scored"
    monkeypatch.undo_status()
    monkeypatch.setattr(sa, "_cap_guard", contextlib.nullcontext)
    assert sa.continue_selected(prof)["continued"] == [jid]


def test_the_ones_over_the_limit_wait_and_no_other_job_is_taken_for_them(prof, spawned, monkeypatch):
    ids = [job(1), job(2)]
    monkeypatch.setattr(session_check, "_stopped_jobs", lambda *a: list(ids))
    prof["limits"]["max_applies_per_day_total"] = 1
    core.kv_set("board_session:resume:linkedin", time.time())
    session_check.resume_pending()
    assert [task(i)["state"] for i in ids[:1]] == ["queued"] and core.kv_get("board_session:resume:linkedin")["ids"] == ids[1:]
    prof["limits"]["max_applies_per_day_total"] = 9
    with core.db() as db:
        db.execute("UPDATE application_tasks SET state='closed'")
        db.execute("UPDATE jobs SET status='scored'")
    ids.append(job(3))
    session_check.resume_pending(now=lambda: time.time() + 3600)
    assert json.loads(json.dumps(spawned[-1]["args"]))["job_ids"] == ids[1:2]
    assert not core.kv_get("board_session:resume:linkedin")


# ---------------------------------------------------------------- mail
class Dated(Imap):
    """A server that tells when it received each mail, before or after the text."""

    def __init__(self, mails, after=False):
        super().__init__([m for _, m in mails])
        self.at, self.after, self.read = [t for t, _ in mails], after, []

    def fetch(self, n, w):
        self.read.append(int(n))
        said = f'INTERNALDATE "{datetime.fromtimestamp(self.at[int(n) - 1], timezone.utc).strftime("%d-%b-%Y %H:%M:%S +0000")}"'.encode()
        text = self.m[self.box][int(n) - 1]
        return "OK", [(b"1 (RFC822 {9}", text), b" " + said + b")"] if self.after else [(b"1 (" + said + b" RFC822 {9}", text), b")"]


@pytest.mark.parametrize("after", [False, True])
def test_the_arrival_counts_and_not_the_senders_clock(world, after):
    now = time.time()
    old = raw("Acme <no-reply@acme.example>", "Your verification code", "Your verification code is 111222.", at=now + 600)
    new = raw("Acme <no-reply@acme.example>", "Your verification code", "Your verification code is 482913.", at=now - 9000)
    box = Dated([(now - 9000, old), (now + 5, new)], after)
    got = verify_mail.wait_for(core.load_profile(), "careers.acme.example", now, timeout=0, imap_factory=lambda: box, company="Acme")
    assert got["code"] == "482913"


def test_a_mail_that_was_there_before_the_sign_up_is_never_taken_for_new(world, monkeypatch):
    now, clock = time.time(), [0.0]
    use_imap(monkeypatch, Imap([raw("Acme <no-reply@acme.example>", "Your verification code", "Your verification code is 111222.", at=now - 9000)]))
    got = verify_mail.wait_for(core.load_profile(), "careers.acme.example", now, timeout=30, poll=10, company="Acme",
                               sleep=lambda s: clock.__setitem__(0, clock[0] + s), now=lambda: now + clock[0])
    assert got == {}


def test_old_mail_is_read_back_once_and_an_interrupted_reading_is_repeated(world):
    now = time.time()
    mails = [(now - 5 * 86400 + i * 60, raw(f"Shop <news@shop{i}.example>", "Offer", "Hello")) for i in range(250)]
    broken = Dated(mails)
    real = broken.fetch
    broken.fetch = lambda n, w: real(n, w) if int(n) > 60 else (_ for _ in ()).throw(mail_reader.imaplib.IMAP4.abort("gone"))
    since = now - 6 * 86400
    assert verify_mail.fetch_since(ME, since, imap_factory=lambda: broken).error
    first, second = Dated(mails), Dated(mails)
    assert len(verify_mail.fetch_since(ME, since, imap_factory=lambda: first)) == 250
    assert len(verify_mail.fetch_since(ME, since, imap_factory=lambda: second)) == 100
    earlier = Dated(mails)  # an attempt that is older than what was read so far
    assert len(verify_mail.fetch_since(ME, since - 86400, imap_factory=lambda: earlier)) == 250


# ---------------------------------------------------------------- files and texts
def _pdf(words="Asha Rao Nurse"):
    import pymupdf
    with pymupdf.open() as doc:
        for _ in range(3):
            doc.new_page().insert_text((72, 72), words)
        return doc.tobytes()


def test_a_whole_pdf_is_fine_and_a_cut_one_is_not(prof, pushes):
    path = Path(prof["applicant"]["resume_path"])
    path.write_bytes(_pdf())
    assert resume.problem(path) == "" and core.missing_profile_fields(prof) == []
    path.write_bytes(_pdf()[:-200])
    assert resume.problem(path) and not core.real_actions_allowed(prof)[0]
    import alerts
    for _ in range(3):
        resume.tell_damage(prof)
        alerts.deliver(prof)
    assert len(pushes) == 1


def test_an_answer_that_is_too_long_is_refused_with_its_length(client):
    import form_qa
    form_qa.record_unanswered("Why do you want to work here?", [], company="Acme")
    qid = form_qa.pending()[0]["id"]
    r = client.post("/api/v1/form-questions/answer", headers=H, json={"id": qid, "answer": "x" * 1200})
    assert r.status_code == 422 and "1200" in r.json()["detail"] and form_qa.pending()


# ---------------------------------------------------------------- timers
def test_a_failed_backup_is_told_once_and_done_when_it_works_again(world, pushes, monkeypatch):
    import backup
    works = [False]
    monkeypatch.setattr(backup, "make_backup", lambda: {"ok": works[0], "error": "" if works[0] else "disk full"})
    monkeypatch.setattr(scheduler, "_profile", lambda: ({}, "x"))
    for name in ("_disk", "_inbox", "_confirm", "_retention"):
        monkeypatch.setattr(scheduler, name, lambda *a: None)
    start = datetime(2027, 1, 4, 3, 30)
    for day in range(3):
        for minute in range(0, 24 * 60, 15):
            scheduler.tick(start + timedelta(days=day, minutes=minute))
    assert len([t for t, _ in pushes if "backup" in t]) == 1 and core.kv_get("scheduler:backup:last") is None
    works[0] = True
    scheduler.tick(start + timedelta(days=3))
    scheduler.tick(start + timedelta(days=3, minutes=70))
    assert core.kv_get("scheduler:backup:last") == "2027-01-07" and not core.kv_get("scheduler:backup:retry")


def test_with_a_damaged_profile_nothing_starts_and_the_alarm_is_not_used_up(tmp_path, pushes, monkeypatch):
    monkeypatch.setattr(core, "PROFILE_PATH", tmp_path / "profile.yaml")
    monkeypatch.setattr(scheduler, "_good_profile", {"notifications": {}})
    core.PROFILE_PATH.write_text("search: [unclosed", encoding="utf-8")
    started = []
    monkeypatch.setattr(scheduler, "run_alarm", lambda al: started.append(al) or [])
    core.kv_set("alarms", [{"id": "a1", "time": "12:00", "days": [], "tasks": ["find_emails"], "enabled": True}])
    for i in range(3):
        scheduler.tick(datetime(2027, 1, 4, 12, i))
    assert not started and len(pushes) == 1
    core.PROFILE_PATH.write_text("search: {keywords: [Nurse]}\n", encoding="utf-8")
    scheduler.tick(datetime(2027, 1, 4, 12, 20))
    assert len(started) == 1


# ---------------------------------------------------------------- clocks
def test_after_a_clock_jump_only_a_worker_that_is_really_silent_is_dropped(monkeypatch):
    def ticket():
        with attention._db() as c:
            return c.execute("INSERT INTO attention_queue(run_id,heartbeat) VALUES('',?)", (time.time(),)).lastrowid
    first, second = ticket(), ticket()
    wall, mono, jump, runs = time.time, time.monotonic, [0.0], [0.0]
    monkeypatch.setattr(attention.time, "time", lambda: wall() + jump[0] + runs[0])
    monkeypatch.setattr(attention.time, "monotonic", lambda: mono() + runs[0])
    jump[0] = 3600
    assert attention._poll_turn(second, 0) == "wait"
    runs[0] = 60  # one minute later it still did not beat: not long enough
    assert attention._poll_turn(second, 0) == "wait"
    attention._beat(first)
    runs[0] = 120
    assert attention._poll_turn(second, 0) == "wait"
    runs[0] = 145
    assert attention._poll_turn(second, 0) == "wait"
    runs[0] = 155  # more than QUEUE_STALE_SEC after its last sign of life
    assert attention._poll_turn(second, 0) == "go"
