"""What only the owner can decide is asked, what he decided goes on by itself, and old files go without losing any proof."""
import json
import os
import time
import uuid
from datetime import datetime, timedelta

import pytest

import apply_confirm
import autopilot
import contacts
import core
import durable
import email_scanner
import form_qa  # noqa: F401
import notify
import retention
import review_inbox
import scheduler
import selected_apply as sa
import unsure
from flow_world import LI, ME, Imap, _undo, job, prof, pushes, raw, run_until_killed, spawned, task, use_imap, world  # noqa: F401
from test_flow_evidence import _state, _uncertain

APPLIED = {"status": "applied", "submission_attempted": True, "submission_confirmed": True}


# ---------------------------------------------------------------- jobs the owner selected go on after a crash
def crash(ids, prof, spawned, monkeypatch, stage="navigation", pressed=False):
    def at(j):
        j["_apply_progress"] = {"submission_attempted": pressed}  # the form filler sets it before every click that can send
        sa.report_stage(j, stage)
    run_until_killed(ids, prof, spawned, monkeypatch, at)


def waiting(ids):
    return [task(i)["state"] for i in ids]


def test_selected_jobs_go_on_in_the_owners_order(prof, spawned, monkeypatch):
    ids = [job(n) for n in (3, 1, 2, 5, 4)]
    crash(ids, prof, spawned, monkeypatch)
    assert sa.continue_selected(prof)["continued"] == ids
    with core.db() as db:
        assert [r[0] for r in db.execute("SELECT job_id FROM application_tasks WHERE state='queued' ORDER BY id")] == ids
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    assert sa.continue_selected(prof) == {}


def test_what_may_have_been_sent_is_not_continued(prof, spawned, monkeypatch):
    ids = [job(1), job(2)]
    crash(ids, prof, spawned, monkeypatch, stage="apply_click", pressed=True)
    assert sa.continue_selected(prof)["continued"] == ids[1:] and task(ids[0])["state"] == "needs_review"


def test_stop_and_skip_win(prof, spawned, monkeypatch):
    ids = [job(n) for n in range(1, 4)]
    crash(ids, prof, spawned, monkeypatch)
    stop = [True]
    monkeypatch.setattr(autopilot, "stopped", lambda: stop[0])
    review_inbox.act("skip", [ids[2]])
    assert sa.continue_selected(prof) == {}
    stop[0] = False
    assert sa.continue_selected(prof)["continued"] == ids[:2]


def test_a_run_the_owner_cancelled_is_not_continued(prof, spawned, monkeypatch):
    ids = [job(1), job(2)]
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, ids, False)
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": False, "state": "cancelled"})
    assert sa.continue_selected(prof) == {} and waiting(ids) == ["cancelled"] * 2


def test_autopilots_own_batch_is_left_to_its_next_run(prof, spawned, monkeypatch):
    ids = [job(1), job(2)]
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.chosen_by_app(sa.enqueue(prof, ids, False))
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": False, "state": "failed"})
    assert sa.continue_selected(prof) == {} and waiting(ids) == ["cancelled"] * 2


def test_a_job_that_keeps_killing_the_run_stops_being_continued(prof, spawned, monkeypatch):
    jid, starts = job(1), 0
    monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": True, "state": "running"})
    sa.enqueue(prof, [jid], False)
    for _ in range(8):
        monkeypatch.setattr(core, "run_status", lambda *a, **k: {"running": False, "state": "failed"})
        starts += bool(sa.continue_selected(prof).get("continued"))
    assert starts == sa.CONTINUE_LIMIT - 1


# ---------------------------------------------------------------- a message of unknown delivery
def mail_row(result, minutes=60, to="hr@acme.example"):
    at = (datetime.now().astimezone() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with core.db() as db:
        return db.execute("INSERT INTO emails_sent(to_email,domain,subject,sent_at,result) VALUES(?,?,?,?,?)",
                          (to, to.partition("@")[2], "s", at, result)).lastrowid


def result_of(rid):
    with core.db() as db:
        return db.execute("SELECT result FROM emails_sent WHERE id=?", (rid,)).fetchone()[0]


def test_a_message_that_was_going_out_is_asked_about_once(world, pushes):
    old, now = mail_row("sending"), mail_row("sending", minutes=0)
    for _ in range(3):
        scheduler._alerts(ME)
    assert result_of(old) == "uncertain" and result_of(now) == "sending" and len(pushes) == 1
    assert [(m["kind"], m["id"]) for m in unsure.waiting()["messages"]] == [("email", old)]


@pytest.mark.parametrize("sent", [True, False])
def test_the_owner_decides_and_nothing_is_sent_by_it(world, monkeypatch, sent):
    monkeypatch.setattr(core, "send_via_gmail", lambda *a, **k: pytest.fail("deciding must not send"))
    rid, jid = mail_row("uncertain", minutes=0), job(1, status="emailed")  # today, also right after midnight
    with core.db() as db:
        db.execute("UPDATE jobs SET contact='hr@acme.example',reason='Delivery could not be confirmed (TimeoutError).' WHERE id=?", (jid,))
    import server
    assert server.HANDLERS["decide_message"]({"kind": "email", "id": rid, "sent": sent})["ok"]
    assert core.sent_today() == sent and autopilot.domain_recently_emailed("acme.example", 60) is sent
    with core.db() as db:
        assert db.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0] == ("emailed" if sent else "scored")
    assert "error" in unsure.decide("email", rid, not sent)


# ---------------------------------------------------------------- jobs an old outage took out of the queue
def test_old_outage_jobs_are_listed_and_retried_only_by_the_owner(world):
    why = {"error: SMTPAuthenticationError: (535, b'5.7.8')": False, "error: gaierror: [Errno -2]": False, "error: TimeoutError: timed out": True}
    ids = [job(n, status="error") for n in range(1, 5)]
    with core.db() as db:
        for jid, reason in zip(ids, [*why, "error: SMTPRecipientsRefused: no such user"]):
            db.execute("UPDATE jobs SET reason=? WHERE id=?", (reason, jid))
    scheduler._alerts(ME)
    assert {j["job_id"]: j["maybe_sent"] for j in unsure.waiting()["outage_jobs"]} == dict(zip(ids, why.values()))
    with core.db() as db:
        assert {r[0] for r in db.execute("SELECT status FROM jobs")} == {"error"}
    assert sorted(unsure.retry_outage(every=True)["done"]) == ids[:2]  # not the one that may have been sent
    assert unsure.retry_outage(ids[2:])["done"] == [ids[2]]


# ---------------------------------------------------------------- a mail that is probably the receipt
def test_a_probable_receipt_is_asked_about_and_never_confirms(world, pushes):
    a, b = _uncertain("Data Engineer", ago=2 * 3600), _uncertain("Platform Engineer")  # two open attempts, a mail that names no job
    mail = raw("Globex <jobs@globex.com>", "Thank you for applying", "Thank you for applying to Globex. We received your application.")
    for _ in range(2):
        apply_confirm.reconcile(ME, imap_factory=lambda: Imap([mail]))
    assert _state(a) == _state(b) == "form_unconfirmed"
    cards = {i["job_id"]: i for i in review_inbox.items()}
    assert set(cards) == {a, b} and all(c["need"] == "check_sent" for c in cards.values())
    asked = [i for i in cards if "Is this for this job?" in cards[i]["reason"]]
    assert asked == [a] and "Platform Engineer" in cards[a]["reason"]  # one mail, one question; it names the other job
    import alerts
    alerts.deliver(ME)
    assert len(pushes) == 1
    review_inbox.act("mark_applied", [a])  # one tap
    assert _state(a) == "applied" and _state(b) == "form_unconfirmed"


def test_a_receipt_for_a_clearly_different_job_is_not_asked_about(world, pushes):
    jid = _uncertain("Data Engineer")
    apply_confirm.reconcile(ME, imap_factory=lambda: Imap([raw("Globex <jobs@globex.com>", "Application received - Office Manager", "Thank you for your application.")]))
    assert _state(jid) == "form_unconfirmed" and "maybe_receipt" not in review_inbox.items()[0]


# ---------------------------------------------------------------- inbox every 30 minutes; bounces
@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr("session_check.refresh_due", lambda *a, **k: "")
    monkeypatch.setattr("backup.make_backup", lambda: {"ok": True})


def test_the_inbox_is_read_every_30_minutes_also_during_stop(world, quiet, monkeypatch, pushes):
    monkeypatch.setattr(autopilot, "stopped", lambda: True)
    monkeypatch.setattr(core, "send_via_gmail", lambda *a, **k: pytest.fail("reading must not send"))
    monkeypatch.setattr(sa, "enqueue", lambda *a, **k: pytest.fail("reading must not apply"))
    use_imap(monkeypatch, Imap([raw("Priya <priya@acme.example>", "Interview invitation", "We would like to invite you to an interview for your application")]))
    start = datetime(2027, 1, 1, 9, 0)
    ran = [m for m in range(0, 91) if "inbox_scan" in scheduler.tick(start + timedelta(minutes=m))]
    assert ran == [0, 30, 60, 90] and len(pushes) == 1


@pytest.mark.parametrize("change", [{"inbox_scan": {"schedule_every_hours": 0}}, {"hr_outreach": {}}], ids=["switched_off", "not_linked"])
def test_no_reading_when_switched_off_or_not_linked(world, quiet, monkeypatch, change):
    monkeypatch.setattr(core, "load_profile", lambda: {**ME, **change})
    assert "inbox_scan" not in scheduler.tick(datetime(2027, 1, 1, 9, 0))


def test_a_bounce_is_a_line_in_the_days_summary_and_no_push(world, monkeypatch, pushes):
    mail_row("sent")
    use_imap(monkeypatch, Imap([raw("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Delivery Status Notification (Failure)", "Address not found: hr@acme.example")]))
    for _ in range(3):
        autopilot.process_inbox(ME)
    assert not pushes and contacts.is_suppressed("hr@acme.example")
    assert core.today_activity()["bounced"] == ["hr@acme.example"] and "hr@acme.example" in core.today_activity()["notes"][0]


# ---------------------------------------------------------------- old files
OLD = time.time() - 60 * 86400


@pytest.fixture
def folders(tmp_path, monkeypatch):
    import career_apply_browser
    runs, shots = tmp_path / "runs", tmp_path / "shots"
    runs.mkdir(), shots.mkdir()
    monkeypatch.setattr(core, "RUNS", runs)
    monkeypatch.setattr(career_apply_browser, "SHOTS", shots)
    return runs, shots


def old_file(path, at=OLD):
    path.write_bytes(b"x" * 1000)
    os.utime(path, (at, at))
    return path


def attempt(jid, state, run_id="", method="career"):
    with core.db() as db:
        db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                   "VALUES(?,?,?,?,?,0,?,'scored','2026-01-01','2026-01-01','{}')", (uuid.uuid4().hex, jid, run_id, method, uuid.uuid4().hex, state))


def run_row(rid, runs, kind="applications-selected", dry=0, ended=True):
    log = old_file(runs / f"{rid}.log")
    if ended:
        old_file(runs / f"{rid}.log.exit").write_text("0\n")
        os.utime(runs / f"{rid}.log.exit", (OLD, OLD))
    with core.db() as db:
        db.execute("INSERT INTO runs VALUES(?,?,'{}','2026-01-01',?,0,?)", (rid, kind, str(log), dry))
    return log


def test_old_files_of_finished_work_go_and_counting_deletes_nothing(folders):
    runs, shots = folders
    jid = job(1, status="skip")
    attempt(jid, "cancelled", "r1")
    gone = [old_file(shots / f"{jid}-{int(OLD)}.png"), old_file(shots / f"step-stuck-{jid}-step2-{int(OLD)}.png"), run_row("r1", runs), run_row("s1", runs, "global-search")]
    assert retention.clean() == {"files": 4, "mb": 0.0, "kept_old": 0, "deleted": False} and all(p.exists() for p in gone)
    assert retention.clean(delete=True)["files"] == 4 and not any(p.exists() for p in gone)
    assert core.run_status("r1")["state"] == "ok"  # how the run ended is still known
    with core.db() as db:
        assert db.execute("SELECT COUNT(*) FROM application_tasks").fetchone()[0] == 1


@pytest.mark.parametrize("state", ["applied", "already_applied", "form_unconfirmed", "needs_review", "requires_input", "login_required",
                                   "human_check", "failed", "queued", "running", "a_state_of_a_later_version"])
def test_files_of_an_application_that_was_sent_or_waits_are_kept(folders, state):
    runs, shots = folders
    jid = job(1, status="scored")
    attempt(jid, state, "r1")
    attempt(jid, "cancelled", "r2") if state not in ("queued", "running") else None
    kept = [old_file(shots / f"{jid}-{int(OLD)}.png"), old_file(shots / f"{jid}-{int(OLD)}-after-submit.png"), run_row("r1", runs)]
    retention.clean(delete=True)
    assert all(p.exists() for p in kept)


@pytest.mark.parametrize("status", ["applied", "emailed", "form_submitted", "form_unconfirmed", "queued", "replied", "a_later_status"])
def test_files_of_a_job_in_an_open_or_sent_status_are_kept(folders, status):
    kept = old_file(folders[1] / f"{job(1, status=status)}-{int(OLD)}.png")
    retention.clean(delete=True)
    assert kept.exists()


def test_proof_recorded_without_a_task_is_kept(folders):
    a, b = job(1, status="scored"), job(2, status="scored")
    with core.db() as db:
        db.execute("INSERT INTO form_attempts(job_id,at,status,dry) VALUES(?,'2026-01-01','applied',0)", (a,))
        db.execute("INSERT INTO applications(platform,url,status,at) VALUES('career',(SELECT url FROM jobs WHERE id=?),'applied','2026-01-01')", (b,))
    kept = [old_file(folders[1] / f"{j}-{int(OLD)}.png") for j in (a, b)]
    retention.clean(delete=True)
    assert all(p.exists() for p in kept)


def test_everything_in_doubt_is_kept(folders, tmp_path):
    runs, shots = folders
    jid = job(1, status="skip")
    kept = [old_file(shots / f"{jid}-{int(OLD)}-after-submit.png"),  # always proof
            old_file(shots / f"job-{int(OLD)}.png"), old_file(shots / f"999999-{int(OLD)}.png"), old_file(shots / "resume.pdf"),
            old_file(shots / f"{jid}-{int(time.time())}.png"), old_file(shots / f"{jid}-{int(OLD)}.png", at=time.time()),
            old_file(runs / "unknown.log"), run_row("open", runs, ended=False), run_row("bot", runs, "linkedin-apply")]
    (shots / "sub").mkdir()
    kept.append(old_file(shots / "sub" / f"{jid}-{int(OLD)}.png"))
    retention.clean(delete=True)
    assert all(p.exists() for p in kept)


def test_links_are_never_followed(folders, tmp_path, monkeypatch):
    import career_apply_browser
    jid, outside = job(1, status="skip"), tmp_path / "outside"
    outside.mkdir()
    target = old_file(outside / f"{jid}-{int(OLD)}.png")
    try:
        (folders[1] / f"{jid}-{int(OLD) + 1}.png").symlink_to(target)
        (tmp_path / "linked").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this system does not allow links")
    retention.clean(delete=True)
    monkeypatch.setattr(career_apply_browser, "SHOTS", tmp_path / "linked")
    retention.clean(delete=True)
    assert target.exists()


def test_the_timer_waits_for_the_first_run_by_hand(folders):
    jid = job(1, status="skip")
    shot = old_file(folders[1] / f"{jid}-{int(OLD)}.png")
    assert retention.daily() is None and shot.exists()
    core.kv_set("retention:on", core.now_iso())
    assert retention.daily()["files"] == 1 and not shot.exists()
