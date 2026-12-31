"""More application layouts (more_layout_pages.py) through the REAL entry points, judged like test_unusual_layouts.py: by what
the employer would have received. On top of that:
  - a page a careful person can send must be sent (goal "correct"); a safe stop there is a gap, not a pass
  - what is reported must be true: "applied" only when the page was sent once, never "maybe sent" when the site refused
  - text nobody can see never reaches the owner's question (nor the AI, which gets the same question)
KNOWN_* list the pages that fail today, with the number of the finding in reports/hunt-layouts. Strict: a page that works
again fails the run until its line is removed. `--runxfail` shows the failures. LAYOUT_RESULTS=<file> keeps a line per page."""
import functools
import http.server
import re
import threading

import pytest

import career_apply as ca
import career_apply_browser as cb
import career_apply_decide as decide_rules
import more_layout_pages as pages
import test_unusual_layouts as ul
from test_career_apply import F, field, isolated_form_environment  # noqa: F401
from test_unusual_layouts import browser  # noqa: F401

KNOWN_SERVER: dict[str, str] = {}
KNOWN_PHONE: dict[str, str] = {}
JOB = {"id": 91, "title": "DevOps Engineer", "company": "Acme", "location": "Pune, India"}


def _params(engine, known):
    return [pytest.param(c, id=c["id"], marks=[pytest.mark.xfail(reason=known[c["id"]], strict=True)] if c["id"] in known else [])
            for c in pages.CASES if engine in c["engines"]]


@pytest.fixture
def site(tmp_path, monkeypatch):
    """The page, its frames, and a server that takes the application (POST /apply), as an employer's server does."""
    refuse = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else refuse(u))
    www = tmp_path / "www"
    www.mkdir()

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok": true}')

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(www)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def put(case):
        for name, html in {**case["files"], "form.html": case["html"]}.items():
            (www / name).write_text(html, encoding="utf-8")
        return f"http://127.0.0.1:{srv.server_address[1]}/form.html"
    yield put
    srv.shutdown()


def reply(case, question, options):
    """The owner's reply. He sees the choices, so he gives the one that answers the question."""
    for rx, answer in case["owner"]:
        if answer is not None and re.search(rx, question, re.I):
            replies = answer if isinstance(answer, list) else [answer]
            return next((a for a in replies if a.casefold() in [o.casefold() for o in options]), replies[0])
    return None


def run_server(browser, site, F, tmp_path, monkeypatch, case):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    seen, asked, close = {}, [], cb._close_page

    def close_page(page):
        try:
            seen.update(page.evaluate(ul.READ))
        except Exception:  # noqa: BLE001 - nothing to read on a closed page
            pass
        return close(page)
    monkeypatch.setattr(cb, "_close_page", close_page)

    def ask_user(question, options, image=None):
        asked.append((question, list(options or [])))
        return reply(case, question, list(options or []))
    url = site(case)
    ctx = browser.new_context(viewport={"width": case["viewport"][0], "height": case["viewport"][1]})
    ctx.set_default_timeout(8000)
    try:
        ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith("http://127.0.0.1:") else r.abort())
        r = ca.apply_one(ctx, {**JOB, "url": url}, F, False, platform="career", shot_dir=tmp_path / "shots", ask_user=ask_user)
    finally:
        ctx.close()
    events = seen.get("ev") or []
    verdict, notes = ul.judge(dict(case, start=[]), seen.get("st"), events, f"{r.get('reason')} {r.get('reason_code') or ''}", asked)
    ul.keep("server", case, verdict, notes, status=r["status"], reason=r.get("reason"), asked=asked, attempted=r["submission_attempted"], held=seen.get("st"), events=events)
    return r, asked, events, verdict, notes


@pytest.mark.parametrize("case", _params("server", KNOWN_SERVER))
def test_server(browser, site, F, tmp_path, monkeypatch, case):  # noqa: F811
    r, asked, events, verdict, notes = run_server(browser, site, F, tmp_path, monkeypatch, case)
    kinds, said = [e["type"] for e in events], (r["status"], r.get("reason"), asked, notes)
    if case["never_ask"]:
        assert not re.search(case["never_ask"], " ".join(q for q, _ in asked)), ("must not stand in a question", said)
    if "sent" in kinds:
        assert verdict == "correct", ("wrong values were sent", said)
        assert case["goal"] != "stop", ("sent although nobody could answer", said)
        assert r["status"] == "applied" or case["quiet"] and r["status"] == "unconfirmed", ("sent, but not reported as sent", said)
        return
    assert r["status"] not in ("applied", "unconfirmed") and not r["submission_attempted"], ("nothing was sent, but reported as sent or maybe sent", said)
    if "rejected" in kinds and case["refusal_ok"]:
        notes = [n for n in notes if not n.startswith(("pressed Submit on an incomplete form", "held but"))]
        assert not notes and re.search(case["reason"], r["reason"] or ""), said
        return
    assert verdict != "wrong", said
    assert case["goal"] != "correct", ("a person can send this page, the bot stopped", said)


@pytest.mark.parametrize("case", _params("phone", KNOWN_PHONE))
def test_phone(browser, monkeypatch, case):  # noqa: F811
    seen = {}
    monkeypatch.setattr(ul, "keep", lambda engine, case, verdict, notes, **more: seen.update(more, verdict=verdict, notes=notes))
    monkeypatch.setattr(ul, "reply", lambda case, q: _phone_reply(case, q))
    ul.test_phone_autofill(browser, case)
    said = (seen["state"], seen["empty"], seen["asked"], seen["manual"])
    if case["never_ask"]:
        assert not re.search(case["never_ask"], " ".join(q for q, _ in seen["asked"])), ("must not stand in a question", said)
    own = [m["label"] for m in seen["manual"] or [] if m.get("reason") in ("private", "consent")]  # by design his own to fill
    if case["goal"] == "correct" and not own:
        assert seen["verdict"] == "correct", ("a person can fill this page, the phone left it", said)


def _phone_reply(case, q):
    answer = reply(case, q["label"].replace(" > ", " "), q["options"] or [])
    if answer is None or not q["options"]:
        return answer
    if q["multi"]:
        import json
        return [o for o in q["options"] if o in (json.loads(answer) if answer.startswith("[") else [answer])] or None
    return next((o for o in q["options"] if o.casefold() == answer.casefold()), None)


# ------------------------------------------------------------------------------------------------ the same faults without a browser
def _decide(F, label, **k):  # noqa: F811
    return decide_rules.decide(field(label, **k), F, JOB, None)


def _list(*texts):
    return [{"text": "Select", "value": "", "placeholder": True}] + [{"text": t, "value": t} for t in texts]


NOT_LATIN = {"japanese": ("セイ *", "メイ *"), "russian": ("Отчество *", "Девичья фамилия *"), "arabic": ("اسم الأب *", "اسم الأم *"),
             "hindi": ("पिता का नाम *", "माता का नाम *"), "greek": ("Όνομα πατέρα *", "Όνομα μητέρας *"), "chinese": ("父亲姓名 *", "母亲姓名 *")}


@pytest.mark.parametrize("first,second", NOT_LATIN.values(), ids=NOT_LATIN)
def test_the_answer_to_one_question_is_not_written_into_another(F, first, second):  # noqa: F811
    """The owner answered the first box. The second one asks something else in the same alphabet: he must be asked again."""
    one, two = field(first), field(second, i="e2")
    F.setdefault("_only_here", {})[decide_rules._once_key(one)] = "Vikram"
    assert decide_rules.decide(two, F, JOB, None)[:2] == ("unresolved", None)


@pytest.mark.parametrize("before", ["1. ", "2) ", "Q3. ", "Question 4: ", "(v) ", "a) ", "6 - "])
@pytest.mark.parametrize("label,want", [("Current company *", "Beta Corp"), ("Notice period (days) *", "30"), ("First name *", "Asha")])
def test_a_number_before_the_question_changes_nothing(F, before, label, want):  # noqa: F811
    assert _decide(F, before + label)[:2] == ("fill", want)


@pytest.mark.parametrize("label,hint,want", [("Current company *", "e.g. Northwind Traders", "Beta Corp"), ("City *", "e.g. Oslo", "Pune"), ("Email *", "Example: name@example.org", "asha@example.com"),
                                             ("Notice period (days) *", "e.g. 45", "30"), ("Current job title *", "Example: Accountant", "DevOps Engineer")])
def test_an_example_below_the_box_does_not_make_a_known_fact_unknown(F, label, hint, want):  # noqa: F811
    assert _decide(F, label, hint=hint)[:2] == ("fill", want)


@pytest.mark.parametrize("label", ["Are you based in Mysuru? If not, are you willing to relocate? *", "Do you live in Mysuru or would you relocate there? *",
                                   "Are you currently in Mysuru, or willing to relocate to Mysuru? *"])
def test_here_or_willing_to_move_is_never_answered_no(F, label):  # noqa: F811
    """He lives in Pune and would move, so the honest answer is Yes. Asking is fine too; "No" turns him away."""
    act, value, note = _decide(F, label, kind="select", options=_list("Yes", "No"))
    assert act == "unresolved" or (act, value) == ("select", 1), (act, value, note)


def test_every_page_has_its_own_name():
    ids = [c["id"] for c in pages.CASES]
    assert len(ids) == len(set(ids)) >= 80
    assert not set(ids) & {c["id"] for c in ul.CASES}
    assert set(KNOWN_SERVER) | set(KNOWN_PHONE) <= set(ids)
