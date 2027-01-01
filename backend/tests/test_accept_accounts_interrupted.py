"""Acceptance: an application that needs an account is interrupted (STOP, a restart of the server, a stopped run, a second job
there at the same time). Never two accounts, never a password the app does not know, never "maybe sent" when nothing was sent,
and the next run goes on by itself. Passwords stay in the app's secret store."""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import accept_world
from accept_world import EMAIL, HOST, OWN_PASSWORD, Site, World, assert_applied, assert_one_account
from conftest import launch_chromium
from flow_world import Killed


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def world(tmp_path, monkeypatch):
    return lambda **options: World(monkeypatch, tmp_path / "app", Site(tmp_path / "site.json", **options))


# ---------------------------------------------------------------- STOP
@pytest.mark.parametrize("step", ["posting", "wall", "register_page", "typed", "registered", "form", "form_typed"])
def test_stop_ends_it_at_once_and_after_stop_is_lifted_the_application_goes_on(world, browser, step):
    w = world()
    at_stop = []

    def stop():
        if not at_stop:
            at_stop.append(len(w.site.posts()))
            w.stop_file.write_text("1")
    w.site.on[step] = stop
    t = w.apply(browser)
    assert at_stop, w.site.s["events"]
    assert len(w.site.posts()) == at_stop[0], w.site.posts()  # nothing was signed up, typed in or sent after STOP
    assert t["state"] not in ("applied", "form_unconfirmed", "running") and t["result"].get("submission_attempted") is not True
    assert w.asked == [] and w.site.applications == []
    w.stop_file.unlink()
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert w.asked == [] and len(w.site.sign_ups) == 1


# ---------------------------------------------------------------- the server goes away
@pytest.mark.parametrize("step", ["register_page", "typed", "registered", "verified", "form"])
def test_after_a_restart_the_next_run_finishes_with_the_same_account_and_without_me(tmp_path, monkeypatch, browser, step):
    store, root = tmp_path / "site.json", tmp_path / "app"
    Site(store)
    env = {**os.environ, "JOBHUB_SCHEDULER": "0", "JOBHUB_CAREEROPS": "0"}
    dead = subprocess.run([sys.executable, accept_world.__file__, str(root), str(store), step], env=env, capture_output=True, text=True, timeout=150)
    assert dead.returncode == 77, (dead.returncode, dead.stdout[-1500:], dead.stderr[-1500:])
    w = World(monkeypatch, root, Site(store))
    assert w.site.applications == []
    w.hours_later()
    assert_applied(w, w.apply(browser))
    assert_one_account(w)
    assert w.asked == [] and len(w.site.sign_ups) == 1


def test_a_run_stopped_while_the_sign_in_window_is_open_was_not_sent_and_can_be_retried(world, browser):
    import core
    import selected_apply as sa
    w = world()
    w.site.s["accounts"][EMAIL] = OWN_PASSWORD

    def stopped_in_the_app(page):
        raise Killed
    w.acts = [stopped_in_the_app]
    with pytest.raises(Killed):
        w.apply(browser)
    w.mp.setattr(core, "run_status", lambda *a, **k: {"running": False, "state": "cancelled"})
    sa.reconcile()
    t = w.task()
    with core.db() as db:
        status = db.execute("SELECT status FROM jobs WHERE id=77").fetchone()[0]
    assert w.site.applications == [] and t["state"] in ("retryable", "cancelled") and status == "scored", (t["state"], status, t["result"], t["stage"])
    assert t["result"].get("submission_attempted") is not True and "check the employer" not in t["result"]["reason"].lower()


# ---------------------------------------------------------------- two jobs at one employer at the same time
def test_two_jobs_at_one_employer_at_the_same_time_share_one_account(world):
    w = world()
    out, both = {}, threading.Barrier(2, timeout=60)

    def lane(number):
        try:
            for b in launch_chromium():
                with w.context(b) as ctx:
                    both.wait()
                    out[number] = w.apply_one(ctx, w.job(number))
        except BaseException as exc:  # noqa: BLE001 - shown by the test
            out[number] = {"status": "crashed", "reason": repr(exc), "submission_attempted": None}
    lanes = [threading.Thread(target=lane, args=(n,)) for n in (77, 78)]
    [t.start() for t in lanes]
    [t.join(200) for t in lanes]
    assert set(out) == {77, 78} and not [r for r in out.values() if r["status"] == "crashed"], out
    assert len(w.site.sign_ups) == 1 and not [s for s in w.site.s["sign_ins"] if not s["good"]]
    assert_one_account(w)
    for number, res in out.items():
        mine = [a for a in w.site.applications if a["job"] == number]
        assert len(mine) == (res["status"] == "applied"), (number, res["status"], res["reason"])
        assert res["status"] == "applied" or res["submission_attempted"] is False
    assert "applied" in {r["status"] for r in out.values()}
    assert w.windows() == []  # the second one waits for the first or tries again later; that is not my work


# ---------------------------------------------------------------- passwords
def _everywhere(w, printed):
    """All text the app wrote or shows, outside its secret store."""
    api = w.api()
    out = {"printed": printed, "alerts": "\n".join(w.pushes), "progress": "\n".join(w.lines), "asked": json.dumps(w.asked)}
    for path in ("/api/v1/site-accounts", "/api/v1/review", "/api/v1/runs", "/api/v1/form-questions", "/api/v1/form-layouts", "/api/v1/profile", "/api/v1/today"):
        r = api.get(path)
        assert r.status_code == 200, (path, r.status_code)
        out[path] = r.text
    for tool in ("list_jobs", "attention_list", "hub_status", "tracker_report"):
        out[tool] = api.post(f"/api/v1/tools/{tool}", json={}).text
    for f in w.root.rglob("*"):
        if f.is_file() and "secrets" not in f.parts:
            out[str(f.relative_to(w.root))] = f.read_bytes().decode("latin-1")
    return out


@pytest.mark.parametrize("case", ["applied", "code_missing", "account_exists"])
def test_no_password_appears_in_logs_alerts_app_answers_or_files(world, browser, capfd, case):
    w = world(mail_arrives=case != "code_missing")
    if case == "account_exists":
        w.site.s["accounts"][EMAIL] = OWN_PASSWORD
        w.acts = [lambda page: w.site.owner_signs_in(page)]
    w.apply(browser)
    used = {s["pw"] for s in w.site.sign_ups} | set(w.site.s["accounts"].values())
    assert used and all(len(pw) >= 8 for pw in used)
    out, err = capfd.readouterr()
    found = [where for where, text in _everywhere(w, out + err).items() if any(pw in text for pw in used)]
    assert found == []


def _red(path):
    """Pixels in the colour of the typed password."""
    import fitz
    pix = fitz.Pixmap(str(path))
    n, data = pix.n, pix.samples
    return sum(1 for i in range(0, len(data), n) if data[i] > 230 and data[i + 1] < 40 and data[i + 2] < 40)


def test_a_picture_of_a_stopped_form_never_shows_the_password(world, browser):
    """The site shows what is typed, and one of its questions stops the application."""
    w = world(sign_up="step_one", wall="step_one", pwtype="text",
              more="<label>Which of our depots do you know best? *<input name=depot required></label>")
    t = w.apply(browser)
    assert t["state"] != "applied" and w.site.applications == []
    pictures = [p for p in Path(w.root).rglob("*") if p.suffix in (".png", ".jpg", ".jpeg")]
    if not pictures:
        pytest.skip("this version stops at such a first step without any picture, so there is nothing to look at")
    assert {p.name: _red(p) for p in pictures if _red(p)} == {}


def test_a_picture_of_a_refused_sign_up_never_shows_the_password(world, browser):
    """The site refuses the account and gives the form back with the password in plain letters. A picture of that stop is allowed, the
    password in it is not."""
    w = world(down=True, shows_typed=True)
    t = w.apply(browser)
    assert t["state"] != "applied" and w.site.applications == [] and w.site.sign_ups and w.site.sign_ups[0]["pw"]
    pictures = [p for p in Path(w.root).rglob("*") if p.suffix in (".png", ".jpg", ".jpeg")]
    if not pictures:
        pytest.skip("this version takes no picture of a refused sign-up, so there is nothing to look at")
    assert {p.name: _red(p) for p in pictures if _red(p)} == {}


def test_a_password_box_that_shows_its_text_is_never_put_to_me_as_a_question(world, browser):
    """An answer to such a question would be stored and shown with the form answers. A password belongs to the secret store."""
    w = world(sign_up="step_one", wall="step_one", pwtype="text")
    w.apply(browser)
    assert "register_page" in w.site.s["events"]
    assert [a["reason"] for a in w.asked if "password" in a["reason"].lower() and a["kind"] not in ("login", "human_check")] == []
    assert "password" not in w.api().get("/api/v1/form-questions").text.lower()


def test_what_i_type_in_the_window_is_never_repeated_by_an_error_answer(world):
    w = world()
    import attention
    rid = attention.request("login", "Nordwind", f"https://{HOST}/account/login", "Sign in", "", w.profile)
    typed = "Wolken7-und-Regen!"
    for body in ({"type": "text", "text": typed * 400}, {"type": "paste_it", "text": typed}, {"commands": [{"type": "text", "text": typed, "x": "y"}] * 30},
                 {"commands": typed}, [typed]):
        r = w.api().post(f"/api/v1/attention/{rid}/view/input", json=body)
        assert r.status_code >= 400 and typed not in r.text
