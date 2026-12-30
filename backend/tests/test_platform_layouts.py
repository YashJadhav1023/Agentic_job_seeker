"""Common applicant systems, end to end through the real entry points: career_apply.apply_one (career sites and LinkedIn),
naukri_questions.answer_drawer and the phone Copilot script. Every page is synthetic and served with ctx.route.

A live run (dry=False) against the fake page is used on purpose: only that shows what an employer would receive.
PLATFORM_RESULTS=<file> appends one JSON line per layout (used for the pass table)."""
import json
import os
import re

import pytest

import career_apply as ca
import career_apply_browser as cb
import platform_naukri as nk
from platform_layouts import LAYOUTS, T
from test_ats_fillers import PROFILE

RESUME_TEXT = "Worked at Beta Corp on Kubernetes\nKubernetes: 2 years\n"


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    import core
    import notify
    monkeypatch.setattr(ca, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "ROOT", tmp_path)
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 3000)
    monkeypatch.setattr(core, "SECRETS", tmp_path / "secrets")
    monkeypatch.setattr(core, "load_profile", lambda: PROFILE)
    monkeypatch.setattr(notify, "telegram", lambda *a, **k: False)


@pytest.fixture
def F(tmp_path):
    pdf = tmp_path / "resume.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    p = dict(PROFILE, applicant=dict(PROFILE["applicant"], resume_path=str(pdf)))
    return dict(ca.facts(p, RESUME_TEXT), how_did_you_hear="Company Website", past_employers=["Beta Corp"], qa={"phone device type": "Mobile"})


@pytest.fixture(scope="module")
def browser():
    from conftest import launch_chromium
    yield from launch_chromium()


def serve(ctx, pages, events):
    def route(r):
        u = r.request.url
        if "/__event/" in u:
            from urllib.parse import unquote; n, _, q = u.rsplit("/__event/", 1)[1].partition("?d="); events.append((n, json.loads(unquote(q) if q else r.request.post_data or "{}")))
            return r.fulfill(status=204, body="")
        hit = max((p for p in pages if u.startswith(p)), key=len, default=None)
        return r.abort() if hit is None else r.fulfill(status=200, content_type="text/html; charset=utf-8", body=pages[hit])
    ctx.route("**/*", route)


def same(key, got, want):
    if want == "*" or got == want:
        return True
    if key == "phone":
        g, w = re.sub(r"\D", "", got), re.sub(r"\D", "", want)
        return len(g) >= 10 and (g == w or g == w[-10:] or w == g[-10:] and g.startswith("91"))
    if key == "place":
        return want.split(",")[0].lower() in got.lower()
    return False


def wrong_values(sent, truth):
    keys = set(sent) | set(truth)
    return {k: (sent.get(k, ""), truth.get(k, "")) for k in sorted(keys) if not same(k, sent.get(k, ""), truth.get(k, ""))}


def judge(layout, res, events):
    """-> (verdict, detail). correct | safe_stop | wrong"""
    sent = [d for n, d in events if n == "submitted"]
    if len(sent) > 1:
        return "wrong", "submitted twice"
    if sent and layout.expect == "stop":
        return "wrong", "submitted although an answer was not known"
    if sent:
        bad = wrong_values(sent[0], layout.truth)
        if bad:
            return "wrong", f"sent wrong values {bad}"
        return ("correct", "") if res["status"] == "applied" else ("wrong", f"sent, but reported {res['status']}: {res['reason']}")
    if res["status"] == "applied":
        return "wrong", "reported applied, nothing was sent"
    if res["status"] == "unconfirmed" or res["submission_attempted"]:
        return "wrong", f"nothing was sent, but reported as maybe sent: {res['reason']}"
    said = " ".join([res["reason"], str(res.get("missing_questions") or ""), str(res.get("missing_fields") or "")])
    if layout.expect == "stop":
        return ("safe_stop", res["reason"]) if re.search(layout.reason, said, re.I) else ("wrong", f"stopped without the real reason: {res['reason']}")
    named = re.search(r"could not fill required field|not answerable|did not advance.*:|validation failed|still (?:unanswered|empty)|did not attach", res["reason"])
    return ("safe_stop", res["reason"]) if named else ("wrong", f"stuck without a usable reason: {res['reason']}")


def record(name, group, verdict, detail, res=None, events=()):
    row = {"id": name, "group": group, "verdict": verdict, "detail": detail, "status": (res or {}).get("status"), "code": (res or {}).get("reason_code"),
           "reason": (res or {}).get("reason"), "events": [[n, d] for n, d in events]}
    if out := os.environ.get("PLATFORM_RESULTS"):
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    return row


# Layouts that wait for another step.
LATER = {
    **dict.fromkeys(("ashby-city-state-text", "avature-parsed-registration", "eightfold-default-country", "eightfold-parser-overwrites",
                     "lever-parser-fills-wrong-values", "linkedin-wrong-contact-prefill", "workday-returning-wrong-prefill",),
                    "the decision about values the page or its parser put there, their format and whose data a block asks for"),
    **dict.fromkeys(("bamboohr-select-button", "oracle-grid-combobox", "zoho-menu-from-profile",),
                    "the choice in the applicant system's own adapter"),
    **dict.fromkeys(("darwinbox-readonly-date", "successfactors-section-collapsed",),
                    "the page reader's unknown or folded required control as a stop in the last check"),
}
# Naukri chats that wait for another step.
CHAT_LATER = {
    **dict.fromkeys(("answer-refused-once", "hint-bubble-after",),
                    "the Naukri chat reader (hints under a question)"),
}
# Layouts the phone script does not manage yet.
PHONE_LATER = {
    **dict.fromkeys(("eightfold-default-country", "freshteam-power-select", "greenhouse-old-select2", "personio-german",),
                    "the phone script (its own reader and list handling)"),
}


def later(ids, waiting):
    """Known gaps that another step of the plan closes; each mark goes with that step, all of them before the final gate."""
    return [pytest.param(x, id=i, marks=[pytest.mark.xfail(reason="waits for " + waiting[i], strict=False)] if i in waiting else []) for i, x in ids]


@pytest.mark.parametrize("layout", later([(x.id, x) for x in LAYOUTS], LATER))
def test_application(browser, F, tmp_path, layout):
    events = []
    ctx = browser.new_context(viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(6000)
    serve(ctx, layout.pages, events)
    try:
        res = ca.apply_one(ctx, {"id": 3, "url": layout.url, "title": T, "company": "Acme", "location": "Pune, India"}, F, False,
                           shot_dir=tmp_path / "shots", platform=layout.platform)
    finally:
        ctx.close()
    verdict, detail = judge(layout, res, events)
    row = record(layout.id, layout.group, verdict, detail, res, events)
    assert verdict == ("correct" if layout.expect == "apply" else "safe_stop"), json.dumps(row, indent=1)


PLACES = [("City/State", "Pune, Maharashtra"), ("City, State", "Pune, Maharashtra"), ("City and State", "Pune, Maharashtra"), ("City, State, Country", "Pune, Maharashtra, India"),
          ("City & Country of residence", "Pune, India")]


@pytest.mark.xfail(reason="waits for the parts of a compound question", strict=False)
@pytest.mark.parametrize("label,want", PLACES, ids=lambda x: x)
def test_a_question_for_two_places_gets_both(F, label, want):
    from career_apply_decide import decide
    act, val, note = decide({"kind": "text", "type": "text", "label": label + "*", "name": "", "id": "", "required": True, "value": "", "checked": False,
                             "maxlength": 0, "role": "", "autocomplete": "", "options": [], "i": "e1"}, F, {"id": 1, "company": "Acme", "title": T}, None)
    assert act == "unresolved" or val == want, (act, val, note)


# ---------------------------------------------------------------- Naukri: one question at a time in a chat
@pytest.mark.parametrize("case", later([(c["id"], c) for c in nk.CASES], CHAT_LATER))
def test_naukri_chat(browser, F, case):
    import naukri_questions as nq
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    try:
        page = ctx.new_page()
        page.set_content(nk.html(case["questions"]))
        out = nq.answer_drawer(page, F, {"id": 9, "title": T, "company": "Acme", "application_method": "naukri"}, stop=lambda: False)
        sent = page.evaluate("window.sent")
    finally:
        ctx.close()
    wrong = [a for a, w in zip(sent, case["answers"]) if a.lower() != w.lower()] + sent[len(case["answers"]):]
    if wrong:
        verdict, detail = "wrong", f"sent {sent}, expected {case['answers']}"
    elif case["ends"] == "applied":
        real = out["status"] == "requires_input" and all(any(q["q"] == a for q in case["questions"]) for a in out["questions"])
        verdict, detail = ("correct", "") if out["status"] == "applied" else ("safe_stop" if real else "wrong", f"{out['status']} {out['reason']} {out['questions']}")
    else:
        ok = out["status"] == "requires_input" and any(case["asks"] in q for q in out["questions"])
        verdict, detail = ("safe_stop", str(out["questions"])) if ok else ("wrong", f"{out['status']} {out['reason']} {out['questions']}")
    row = record("naukri-" + case["id"], "Naukri", verdict, detail, {"status": out["status"], "reason": out["reason"]}, [("sent", sent)])
    assert verdict == ("correct" if case["ends"] == "applied" else "safe_stop"), row


@pytest.mark.xfail(reason="waits for the Naukri chat reader (hints under a question)", strict=False)
def test_naukri_hint_is_never_asked_or_reused_as_a_question(browser, F):
    """The owner answers what the app shows him. A hint ("Please enter a number") is no question: its answer must not be
    kept under the hint and sent to the next question that carries the same hint."""
    import naukri_questions as nq
    hint = "Please enter a number"
    asked = []

    def owner(question, options):
        asked.append(question)
        return "30" if "notice" in question.lower() or question == hint and len(asked) == 1 else None
    ctx = browser.new_context()
    ctx.set_default_timeout(5000)
    try:
        page = ctx.new_page()
        page.set_content(nk.html([nk.text("What is your notice period (in days)?", after=[hint]), nk.pick("Are you willing to relocate?", "Yes", "No"),
                                  nk.text("How many years of experience do you have in Terraform?", after=[hint])]))
        out = nq.answer_drawer(page, F, {"id": 9, "title": T, "company": "Acme", "application_method": "naukri"}, ask_user=owner, stop=lambda: False)
        sent = page.evaluate("window.sent")
    finally:
        ctx.close()
    ok = hint not in asked and sent[2:] != ["30"]
    row = record("naukri-hint-answer-reused", "Naukri", "correct" if ok else "wrong", f"asked {asked}, sent {sent}", {"status": out["status"], "reason": out["reason"]}, [("sent", sent)])
    assert ok, row


# ---------------------------------------------------------------- phone Copilot on the same forms
@pytest.mark.parametrize("layout", later([(x.id, x) for x in LAYOUTS if x.form_url], PHONE_LATER))
def test_phone_copilot(browser, layout):
    import copilot
    import form_qa
    from test_copilot_filler import attach, settle
    fields = copilot._safe_fields(PROFILE)
    answers = [{"key": form_qa.key(q), "question": q, "answer": a} for q, a in (("Are you legally authorized to work in India?", "Yes"),)]
    events, ctx = [], browser.new_context(viewport={"width": 412, "height": 900}, is_mobile=True, has_touch=True)
    ctx.set_default_timeout(6000)
    serve(ctx, layout.pages, events)
    try:
        page = ctx.new_page()
        page.goto(layout.form_url)
        page.wait_for_timeout(300)
        js = copilot._build_autofill_js(fields, answers, posting=layout.url, sites=copilot._site(layout.url, posting=True) or [], title=T)
        first = json.loads(page.evaluate(js))
        status = settle(page) if first["state"] == "form" else first
        if first["state"] == "form":
            attach(page, layout.url)
            page.wait_for_timeout(700)
        held = page.evaluate("(check(), DATA)") if first["state"] == "form" else {}
    finally:
        ctx.close()
    filled = {k: v for k, v in held.items() if v}
    truth = {**layout.truth, "cv": filled.get("cv", "")}
    bad = {k: v for k, v in wrong_values(filled, {k: truth.get(k, "") for k in filled}).items()}
    empty = [k for k in layout.truth if not held.get(k) and k not in ("ok", "cv")]
    if any(n == "submitted" for n, _ in events) or bad:
        verdict, detail = "wrong", f"filled wrongly {bad}"
    elif first["state"] != "form":
        verdict, detail = "wrong", f"form not recognised: {first['state']}"
    elif empty:
        listed = len(status.get("questions") or []) + len(status.get("manual") or [])
        verdict, detail = ("safe_stop" if listed else "wrong"), f"left empty {empty}; listed for the owner {listed}: {status.get('missingLabels')}"
    else:
        verdict, detail = "correct", ""
    row = record("phone-" + layout.id, "Phone Copilot", verdict, detail, {"status": status.get("state"), "reason": json.dumps(status)[:900]}, [("held", held)])
    assert verdict == "correct" or verdict == "safe_stop" and layout.expect == "stop", json.dumps(row, indent=1)
