"""The phone and the server agree: one item has one shape, a repeated tap is done once, an old copy of the profile undoes
nothing, and an old key or link does not lock the owner out."""
import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest
import yaml

TOKEN = "t" * 40
os.environ["JOBHUB_API_TOKEN"] = TOKEN

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import attention  # noqa: E402
import autopilot  # noqa: E402
import core  # noqa: E402
import form_qa  # noqa: E402
import notify  # noqa: E402
import question_guard  # noqa: E402

H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "lockout", api._Lockout())  # production limits
    monkeypatch.setattr(notify, "push", lambda *a, **k: True)
    return TestClient(api.create_app())


@pytest.fixture
def prof(tmp_path, monkeypatch):
    root = Path(api.__file__).resolve().parent.parent
    src = (root / "profile.example.yaml").read_text().replace("/app/data/resume.pdf", str(tmp_path / "data" / "resume.pdf"))
    p = tmp_path / "profile.yaml"
    p.write_text(src)
    monkeypatch.setenv("JOBHUB_PROFILE", str(p))
    monkeypatch.setattr(core, "PROFILE_PATH", p)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "ROOT", tmp_path)
    (tmp_path / "secrets").mkdir()
    (tmp_path / "data").mkdir(exist_ok=True)
    return p


def edit(p, fn):
    d = yaml.safe_load(p.read_text())
    fn(d)
    p.write_text(yaml.safe_dump(d, sort_keys=False))


@pytest.mark.parametrize("skill", ["Keycloak", "AWS Secrets Manager", "Azure Key Vault", "JWT tokens"])
def test_skill_years_survive_the_profile_read(client, prof, skill):
    edit(prof, lambda d: d.setdefault("screening", {}).update(skill_years={skill: 4, "Docker": 5}))
    got = client.get("/api/v1/profile", headers=H).json()["profile"]["screening"]["skill_years"]
    assert got == {skill: 4, "Docker": 5}


def test_owner_can_add_a_skill_next_to_keycloak(client, prof):
    edit(prof, lambda d: d.setdefault("screening", {}).update(skill_years={"Keycloak": 4}))
    skills = client.get("/api/v1/profile", headers=H).json()["profile"]["screening"]["skill_years"]
    r = client.patch("/api/v1/profile", headers=H, json={"screening": {"skill_years": {**skills, "Terraform": 3}}})
    assert r.status_code == 200


def _suggested():
    form_qa.remember("Notice period", "15 days")
    form_qa.record_unanswered("Notice period in your current contract", [], "Beta")
    return next(q for q in form_qa.pending() if q["company"] == "Beta")["id"]


@pytest.mark.parametrize("tap,expected", [("Yes", "15 days"), ("No", "")])
def test_the_same_tap_sent_twice(client, prof, tap, expected):
    qid = _suggested()
    shown = next(q for q in client.get("/api/v1/form-questions", headers=H).json()["questions"] if q["id"] == qid)
    for _ in range(2):  # the first reply was lost on the way back to the phone, the owner taps Save again
        r = client.post("/api/v1/form-questions/answer", headers=H, json={"id": qid, "answer": tap})
    assert (next(q["answer"] for q in form_qa.all_questions() if q["id"] == qid) or "") == expected


def test_country_answer_sent_twice_is_reported_as_saved(client, prof):
    form_qa.record_unanswered("Are you authorized to work in this country?", ["Yes", "No"], "Beta")
    row = next(q for q in form_qa.pending() if q["company"] == "Beta")
    body = {"id": row["id"], "answer": "Yes", "country": "India"}
    a = client.post("/api/v1/form-questions/answer", headers=H, json=body)
    b = client.post("/api/v1/form-questions/answer", headers=H, json=body)
    assert a.status_code == 200 and b.status_code == 200


def _review_job(company, reason, question_owner=None, code="ats_unanswered", state="requires_input", n=1):
    with core.db() as db:
        jid = db.execute("INSERT INTO jobs(source,url,title,company,status,score,matched,location) VALUES('linkedin',?,?,?,'scored',80,'[]','Pune, India')",
                         (f"https://www.linkedin.com/jobs/view/{100000 + n}", f"Engineer {n}", company)).lastrowid
        res = {"status": "unresolved", "reason_code": code, "reason": reason, "submission_attempted": False, "submission_confirmed": False}
        tid = db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result) "
                         "VALUES(?,?,'linkedin',?,0,?,'scored',?,?,?)",
                         ("b" * 32, jid, f"https://www.linkedin.com/jobs/view/{100000 + n}", state, core.now_iso(), core.now_iso(), json.dumps(res))).lastrowid
    return jid, tid


def test_review_shows_the_question_the_server_will_judge(client, prof):
    qid = _suggested()
    _review_job("Beta", "needs answers: Notice period in your current contract")
    item = client.get("/api/v1/review", headers=H).json()["items"][0]
    q = next(x for x in item["questions"] if x["id"] == qid)
    r = client.post("/api/v1/form-questions/answer", headers=H, json={"id": qid, "answer": "No"})
    left = next(x["answer"] for x in form_qa.all_questions() if x["id"] == qid)
    assert r.json() == {"saved": True, "declined": True} and not left and q["suggestion"] and q["options"] == ["Yes", "No"]


def test_right_key_works_after_old_key_polling(client, prof):
    for path in ("/api/v1/review", "/api/v1/queue", "/api/v1/runs", "/api/v1/today", "/api/v1/form-questions") * 2:
        client.get(path, headers={"Authorization": "Bearer " + "o" * 40})  # the app's background refresh with the old key
    r = client.get("/api/v1/tools", headers=H)
    assert r.status_code == 200


def test_old_notification_links_do_not_lock_the_app(client, prof):
    rid = attention.request("question", "Beta", "https://jobs.example.test/1", "Notice period?", "Engineer @ Beta", {"human_help": {"enabled": True}})
    with attention._db() as c:
        row = dict(c.execute("SELECT * FROM attention WHERE id=?", (rid,)).fetchone())
        k = attention.sign(rid, row["expires"], "answer")
    ok = client.get("/api/v1/attention/answer", params={"id": rid, "k": k})
    attention.resolve(rid, "expired")
    gone = [client.get("/api/v1/attention/answer", params={"id": rid, "k": k}) for _ in range(10)]
    r = client.get("/api/v1/tools", headers=H)
    assert r.status_code == 200


def _serve(app):
    import uvicorn
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off"))
    t = threading.Thread(target=srv.run, kwargs={"sockets": [s]}, daemon=True)
    t.start()
    end = time.time() + 20
    while not srv.started and time.time() < end:
        time.sleep(0.05)
    return srv, t, f"http://127.0.0.1:{port}"


def test_health_answers_while_a_profile_save_waits(prof, monkeypatch):
    import httpx
    monkeypatch.setattr(api, "lockout", api._Lockout())
    srv, t, base = _serve(api.create_app())
    held, free = threading.Event(), threading.Event()

    def holder():  # another worker (a run that saves a learned answer, the nightly backup) has the profile
        with core.profile_lock(prof):
            held.set()
            free.wait(4)
    h = threading.Thread(target=holder)
    try:
        t0 = time.time()
        httpx.get(base + "/health", timeout=30)
        alone = time.time() - t0
        h.start()
        held.wait(5)
        saver = threading.Thread(target=lambda: httpx.patch(base + "/api/v1/profile", headers=H, json={"applicant": {"headline": "x"}}, timeout=40))
        saver.start()
        time.sleep(0.3)
        t0 = time.time()
        r = httpx.get(base + "/health", timeout=40)
        waited = time.time() - t0
        saver.join(40)
        assert waited < 1.5
    finally:
        free.set()
        h.join(10)
        srv.should_exit = True
        t.join(10)


def test_linking_gmail_keeps_a_change_saved_meanwhile(client, prof):
    edit(prof, lambda d: d["safety"].update(dry_run_default=False))
    held = threading.Event()

    def worker():  # another request / a run saves while the phone links Gmail
        with core.profile_lock(prof):
            held.set()
            time.sleep(1.0)
            edit(prof, lambda d: d["safety"].update(dry_run_default=True))  # the owner goes back to practice mode
    t = threading.Thread(target=worker)
    t.start()
    held.wait(5)
    r = client.put("/api/v1/accounts/gmail", headers=H, json={"email": "owner@example.test", "app_password": "", "test": False})
    t.join()
    d = yaml.safe_load(prof.read_text())
    assert d["safety"]["dry_run_default"] is True


def test_skill_learned_while_the_editor_is_open_is_kept(client, prof):
    edit(prof, lambda d: d.setdefault("screening", {}).update(skill_years={"Python": 3}))
    opened = client.get("/api/v1/profile", headers=H).json()["profile"]["screening"]["skill_years"]
    form_qa.record_unanswered("How many years of experience do you have with Docker?", [], "Beta")
    q = form_qa.pending()[0]
    print(client.post("/api/v1/form-questions/answer", headers=H, json={"id": q["id"], "answer": "4"}).json(),
          yaml.safe_load(prof.read_text())["screening"]["skill_years"])
    r = client.patch("/api/v1/profile", headers=H, json={"screening": {"skill_years": {**opened, "Terraform": 2}}})
    after = yaml.safe_load(prof.read_text())["screening"]["skill_years"]
    assert {k.lower() for k in after} == {"python", "docker", "terraform"}


def test_yaml_editor_does_not_undo_a_newer_safety_change(client, prof):
    edit(prof, lambda d: d["safety"].update(dry_run_default=False))
    text = client.get("/api/v1/profile", headers=H).json()["yaml"]
    client.patch("/api/v1/profile", headers=H, json={"safety": {"dry_run_default": True}})
    r = client.put("/api/v1/profile", headers={**H, "Content-Type": "application/x-yaml"}, content=text.encode())
    now = yaml.safe_load(prof.read_text())["safety"]["dry_run_default"]
    assert now is True


def test_rejected_secret_is_not_echoed(client, prof):
    secret = "synthetic-pass-" + "z" * 60
    r = client.put("/api/v1/accounts/gmail", headers=H, json={"email": "owner@example.test", "app_password": secret})
    assert secret not in r.text


def test_every_route_needs_the_key(client, prof):
    monkey = {}
    api.lockout = api._Lockout(max_fail=10**6)
    for route in client.app.routes:
        for m in sorted((getattr(route, "methods", None) or set()) - {"HEAD", "OPTIONS"}):
            path = route.path
            for name in ("run_id", "rid", "qid", "id", "reply_id", "name", "doc_type"):
                path = path.replace("{" + name + "}", "1")
            monkey[(m, route.path)] = client.request(m, path, json={}).status_code
    open_ = {k: v for k, v in monkey.items() if v not in (401, 403)}
    assert set(open_) == {("GET", "/health")}


@pytest.mark.parametrize("m,path,body", [
    ("GET", f"/api/v1/copilot/payload?job_id={2**63}", None),
    ("PUT", f"/api/v1/emails/replies/{2**63}/draft", {"draft": "x"}),
    ("POST", f"/api/v1/email_replies/{2**63}/ignore", {}),
    ("GET", f"/api/v1/attention/{2**63}/image", None),
])
def test_odd_ids_are_not_a_server_error(prof, monkeypatch, m, path, body):
    c = TestClient(api.create_app(), raise_server_exceptions=False)
    r = c.request(m, path, headers=H, json=body)
    assert r.status_code < 500


def test_live_answer_sent_twice_is_not_called_expired(client, prof):
    rid = attention.request("otp", "Beta", "https://jobs.example.test/1", "Code?", "Engineer @ Beta", {"human_help": {"enabled": True}})
    out = [client.post("/api/v1/tools/attention_resolve", headers=H, json={"id": rid, "value": "123456"}).json()["result"] for _ in range(2)]
    assert out[1].get("closed") or out[1].get("already_answered")


def test_question_the_alert_opens_is_on_the_page_it_opens(client, prof, monkeypatch):
    """The push carries kind=question, attention_id and no job_id; the app then opens /questions = GET /form-questions."""
    pushed = []
    monkeypatch.setattr(notify, "push", lambda p, title, text, link="", **k: pushed.append(k) or True)
    seen = {}

    def ask_user(shown, options):  # what make_user_asker does: open the request, then wait
        rid = attention.request("question", "Beta", "https://jobs.example.test/1", shown, "Engineer @ Beta",
                                {"human_help": {"enabled": True}})
        seen["live"] = [r["id"] for r in client.post("/api/v1/tools/attention_list", headers=H, json={}).json()["result"]["requests"]]
        seen["questions_page"] = client.get("/api/v1/form-questions", headers=H).json()["questions"]
        attention.resolve(rid, "skipped")
        return None
    question_guard.ask(ask_user, "Which cloud regions have you operated?", [], meta={"key": "Which cloud regions have you operated?"},
                       job={"company": "Beta", "url": "https://jobs.example.test/1", "location": "Pune, India"})
    assert seen["live"] and seen["questions_page"], "the page the alert opens does not hold the question that is waiting"


def test_alarm_created_once_when_the_reply_was_lost(client, prof):
    body = {"time": "09:15", "tasks": ["bulk_email"], "label": "Morning"}
    rs = [client.post("/api/v1/tools/alarm_set", headers=H, json=body).json()["result"] for _ in range(2)]
    if any("error" in r for r in rs):
        import scheduler
    al = client.post("/api/v1/tools/alarm_list", headers=H, json={}).json()["result"]["alarms"]
    assert len([a for a in al if a["time"] == "09:15"]) == 1


def test_a_key_makes_every_change_happen_once(client, prof):
    head, body = {**H, "Idempotency-Key": "tap-1"}, {"time": "09:15", "tasks": ["bulk_email"]}
    first = client.post("/api/v1/tools/alarm_set", headers=head, json=body)
    client.post("/api/v1/tools/alarm_list", headers=H, json={})  # looking at the list does not end a tap with an id
    again = client.post("/api/v1/tools/alarm_set", headers=head, json=body)
    assert again.json() == first.json() and again.headers["Idempotent-Replay"] == "true"
    client.post("/api/v1/tools/alarm_set", headers={**H, "Idempotency-Key": "tap-2"}, json=body)
    assert len(client.post("/api/v1/tools/alarm_list", headers=H, json={}).json()["result"]["alarms"]) == 2


def test_a_reply_is_never_given_to_another_key(client, prof):
    head = {**H, "Idempotency-Key": "tap-1"}
    client.post("/api/v1/tools/alarm_set", headers=head, json={"time": "09:15", "tasks": ["bulk_email"]})
    r = client.post("/api/v1/tools/alarm_set", headers={**head, "Authorization": "Bearer " + "x" * 40}, json={"time": "09:15", "tasks": ["bulk_email"]})
    assert r.status_code == 401


def test_a_change_that_is_still_being_done_is_not_started_again(client, prof):
    import repeats
    rid, by_body = repeats.request_id("POST", "/api/v1/tools/alarm_set", H["Authorization"], "tap-1", b"{}")
    assert repeats.begin(rid, by_body)[0] == "new"
    r = client.post("/api/v1/tools/alarm_set", headers={**H, "Idempotency-Key": "tap-1"}, json={"time": "09:15", "tasks": ["bulk_email"]})
    assert r.status_code == 503 and r.headers["Retry-After"]


def test_the_same_word_answers_the_next_question_once_the_phone_has_looked(client, prof):
    """An older app sends no key: 'No' to the offered answer, then the plain question is shown, then 'No' is its answer."""
    qid = _suggested()
    no = lambda: client.post("/api/v1/form-questions/answer", headers=H, json={"id": qid, "answer": "No"}).json()
    assert no().get("declined") is True
    client.get("/api/v1/form-questions", headers=H)
    assert no() == {"saved": True}
    assert next(q["answer"] for q in form_qa.all_questions() if q["id"] == qid) == "No"


def test_a_save_on_an_old_version_is_refused(client, prof):
    old = client.get("/api/v1/profile", headers=H).json()["version"]
    now = client.patch("/api/v1/profile", headers={**H, "If-Match": old}, json={"applicant": {"headline": "a"}})
    assert now.status_code == 200 and now.json()["version"] != old
    assert client.patch("/api/v1/profile", headers={**H, "If-Match": old}, json={"applicant": {"headline": "b"}}).status_code == 409
    assert yaml.safe_load(prof.read_text())["applicant"]["headline"] == "a"


def test_a_removed_skill_is_removed_and_a_mask_is_never_saved(client, prof):
    edit(prof, lambda d: (d.setdefault("screening", {}).update(skill_years={"Python": 3, "Docker": 4}), d.setdefault("extra", {}).update(api_key="synthetic-value")))
    shown = client.get("/api/v1/profile", headers=H).json()["profile"]
    assert shown["extra"]["api_key"] == "***"
    r = client.patch("/api/v1/profile", headers=H, json={"screening": {"skill_years": {"Python": 3}}, "extra": shown["extra"]})
    saved = yaml.safe_load(prof.read_text())
    assert r.status_code == 200 and saved["screening"]["skill_years"] == {"Python": 3} and saved["extra"]["api_key"] == "synthetic-value"
    assert client.patch("/api/v1/profile", headers=H, json={"extra": {"other_token": "***"}}).status_code == 422


def test_the_yaml_editor_can_still_switch_practice_mode_off(client, prof):
    edit(prof, lambda d: d["safety"].update(dry_run_default=True))
    text = client.get("/api/v1/profile", headers=H).json()["yaml"].replace("dry_run_default: true", "dry_run_default: false")
    assert client.put("/api/v1/profile", headers={**H, "Content-Type": "application/x-yaml"}, content=text.encode()).status_code == 200
    assert yaml.safe_load(prof.read_text())["safety"]["dry_run_default"] is False


def test_different_wrong_keys_are_still_locked_out(client, prof):
    codes = [client.get("/api/v1/tools", headers={"Authorization": f"Bearer {n:040d}"}).status_code for n in range(11)]
    r = client.get("/api/v1/tools", headers=H)
    assert codes[0] == 401 and r.status_code == 429 and int(r.headers["Retry-After"]) > 0
