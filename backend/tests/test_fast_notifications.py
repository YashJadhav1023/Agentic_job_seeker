"""Fast, high-priority, precise notifications: FCM payload, ntfy urgency, and routing through notify.push."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hub"))

import attention  # noqa: E402
import core  # noqa: E402
import form_qa  # noqa: E402
import notify  # noqa: E402
import phone_alerts  # noqa: E402


def _payload(kind="alert", job_id="", attention_id="", title="t", text="x"):
    data = {"kind": kind, "job_id": str(job_id)}
    if attention_id != "":
        data["attention_id"] = str(attention_id)
    return json.loads(notify._fcm_payload_bytes("tok", title, text, data))["message"]


def test_fcm_android_urgent_settings():
    m = _payload(kind="otp", attention_id=7)
    a = m["android"]
    assert a["priority"] == "HIGH" and a["ttl"] == "600s" and a["collapse_key"] == "att-7"
    n = a["notification"]
    assert n["channel_id"] == "nextrole_urgent" and n["notification_priority"] == "PRIORITY_MAX"
    assert n["default_sound"] is True and n["tag"] == "att-7" and n["visibility"] == "PRIVATE"
    assert m["data"]["attention_id"] == "7" and m["data"]["kind"] == "otp"


def test_fcm_normal_ttl_and_collapse_fallbacks():
    assert _payload(kind="application", job_id=5)["android"]["ttl"] == "3600s"
    assert _payload(kind="application", job_id=5)["android"]["collapse_key"] == "job-5-application"
    assert _payload(kind="application", job_id=5)["android"]["notification"]["tag"] == "job-5-application"
    assert _payload(kind="question", job_id=5)["android"]["collapse_key"] == "job-5-question"
    assert _payload(kind="human_check", attention_id=8)["android"]["ttl"] == "600s"
    assert _payload(kind="whatsapp_reply")["android"]["ttl"] == "600s"
    # Unkeyed alerts must NOT set collapse_key or tag, so distinct replies/questions never overwrite each other.
    unkeyed = _payload(kind="email_reply")["android"]
    assert "collapse_key" not in unkeyed and "tag" not in unkeyed["notification"]
    a = _payload(kind="we ird/kind!" + "x" * 100, job_id=9)["android"]
    assert a["collapse_key"].startswith("job-9-weirdkind") and len(a["collapse_key"]) == 64
    assert "attention_id" not in _payload()["data"]


def test_fcm_payload_stays_under_limit_with_huge_non_ascii():
    raw = notify._fcm_payload_bytes("t" * 160, "é" * 500, "日本語" * 3000,
                                    {"kind": "question", "job_id": "1", "attention_id": "9"})
    assert len(raw) <= notify.FCM_MAX_BYTES
    json.loads(raw)


def test_fcm_sends_attention_id(monkeypatch, tmp_path):
    key = tmp_path / "k.json"
    key.write_text("{}")
    monkeypatch.setattr(notify, "_fcm_key_path", lambda: key)
    monkeypatch.setattr(notify, "_fcm_tokens", lambda: ["tok"])
    monkeypatch.setattr(notify, "_fcm_access_token", lambda p: ("proj", "acc"))
    bodies = []

    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: bodies.append(req.data) or R())
    assert notify.fcm("t", "x", kind="captcha", attention_id=12) is True
    assert json.loads(bodies[0])["message"]["data"]["attention_id"] == "12"


def _ntfy_headers(monkeypatch, **kw):
    reqs = []

    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(notify.urllib.request, "urlopen", lambda req, timeout=0: reqs.append(req) or R())
    prof = {"notifications": {"ntfy_topic": "synthetic_topic_123456"}}
    assert notify.ntfy(prof, "Tïtle", "body", **kw)
    return {k.lower(): v for k, v in reqs[0].header_items()}


def test_ntfy_priority(monkeypatch):
    assert _ntfy_headers(monkeypatch, urgent=True)["priority"] == "urgent"
    assert _ntfy_headers(monkeypatch)["priority"] == "high"
    assert _ntfy_headers(monkeypatch, urgent=False)["priority"] == "high"
    assert _ntfy_headers(monkeypatch, urgent=True)["title"] == "Ttle"


def test_ntfy_keeps_own_answer_link_check(monkeypatch):
    h = _ntfy_headers(monkeypatch, click="https://evil.example/job", urgent=True)
    assert h["click"] == "https://evil.example/job" and "actions" not in h


def test_push_passes_urgent_to_ntfy(monkeypatch):
    seen = []
    monkeypatch.setattr(notify, "ntfy", lambda p, t, x, click="", answer_action=None, urgent=None:
                        seen.append(urgent) or True)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    monkeypatch.setattr(notify, "fcm", lambda *a, **k: False)
    notify.push({}, "t", "x", kind="otp")
    notify.push({}, "t", "x", kind="application")
    assert seen == [True, False]


def test_push_works_with_legacy_patched_channels(monkeypatch):
    monkeypatch.setattr(notify, "ntfy", lambda p, t, x, click="": True)
    monkeypatch.setattr(notify, "telegram", lambda p, t: False)
    monkeypatch.setattr(notify, "fcm", lambda title, text, kind="alert", job_id="": True)
    assert notify.push({}, "t", "x", kind="otp", attention_id=3) is True


def test_record_unanswered_pushes_once(monkeypatch):
    monkeypatch.setattr(core, "load_profile", lambda: {"p": 1})
    calls = []
    monkeypatch.setattr(notify, "push", lambda profile, title, text, *a, **k: calls.append((title, text, k)) or True)
    form_qa.record_unanswered("What is your favourite compiler?", [], "Acme")
    assert len(calls) == 1 and calls[0][2]["kind"] == "form_question"
    assert "favourite compiler" in calls[0][1]
    form_qa.record_unanswered("What is your favourite compiler?", [], "Acme")
    assert len(calls) == 1


def test_selected_apply_question_alert_uses_push():
    src = (Path(__file__).resolve().parent.parent / "hub" / "selected_apply.py").read_text(encoding="utf-8")
    assert "notify.push(" in src and "notify.fcm(" not in src
    block = src[src.index("fcm_q_notified"):][:1500]
    assert 'kind="question"' in block and 'job_id=task["job_id"]' in block


def test_phone_alerts_status_fcm_counts_only(monkeypatch):
    monkeypatch.setattr(notify, "fcm_ready", lambda p=None: True)
    monkeypatch.setattr(notify, "_fcm_tokens", lambda: ["SECRET-TOKEN-1", "SECRET-TOKEN-2"])
    st = phone_alerts.status({})
    assert st["fcm"] == {"configured": True, "devices": 2}
    assert "SECRET-TOKEN" not in json.dumps(st)


def test_phone_alerts_send_test_includes_fcm(monkeypatch):
    import threading
    got = []
    barrier = threading.Barrier(3, timeout=2.0)

    def _hit(name, ok):
        def _fn(*a, **k):
            barrier.wait()
            if name == "fcm":
                got.append((a[0], a[1]))
            return ok
        return _fn

    monkeypatch.setattr(notify, "ntfy", _hit("ntfy", False))
    monkeypatch.setattr(notify, "telegram", _hit("telegram", False))
    monkeypatch.setattr(notify, "fcm", _hit("fcm", True))
    out = phone_alerts.send_test({})
    assert out["sent"] is True and out["channels"] == {"ntfy": False, "telegram": False, "fcm": True}
    assert "NextRole" in got[0][0] and "NextRole" in got[0][1] and "Job Seeker" not in got[0][1]


def test_phone_alerts_send_test_fcm_only_failure_message_is_neutral(monkeypatch):
    monkeypatch.setattr(notify, "ntfy", lambda *a, **k: False)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)
    monkeypatch.setattr(notify, "fcm", lambda *a, **k: False)
    monkeypatch.setattr(notify, "fcm_ready", lambda p=None: True)
    monkeypatch.setattr(notify, "_fcm_tokens", lambda: ["tok"])
    out = phone_alerts.send_test({})
    assert out["sent"] is False and "ntfy" not in out["message"].lower()


def test_attention_forwards_id_and_kind(monkeypatch):
    monkeypatch.setenv("JOBHUB_API_TOKEN", "t" * 40)
    monkeypatch.setenv("JOBHUB_REMOTE_BROWSER_URL", "https://jobs.example.com/browser/vnc.html")
    monkeypatch.setenv("DISPLAY", ":99")
    kws = []
    monkeypatch.setattr(notify, "push", lambda p, title, text, url="", **kw: kws.append(kw) or True)
    prof = {"human_help": {"enabled": True, "wait_minutes": 1}, "notifications": {}}
    rid = attention.request("login", "Workday", "https://x.wd5.myworkdayjobs.com/a", "needs an account", "SRE", prof)
    assert kws[0]["kind"] == "login" and kws[0]["attention_id"] == rid