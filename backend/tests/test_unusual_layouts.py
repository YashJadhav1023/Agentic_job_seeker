"""Unusual application layouts and widgets, through the REAL entry points: career_apply.apply_one (server) and the phone
autofill script built by copilot. Synthetic pages only (unusual_pages.py), loopback only, synthetic person only.

A page passes when it was sent once with every answer right, or stopped before sending with a reason a person can act on.
It fails when anything was sent wrong or blank, another control was pressed, a trap was filled, Submit was pressed on an
incomplete form (the owner is then told "may have been sent"), or the reason does not name the problem."""
import functools
import http.server
import json
import os
import re
import threading

import pytest

import career_apply as ca
import career_apply_browser as cb
import copilot
import question_meaning
from conftest import launch_chromium
from test_career_apply import F, isolated_form_environment  # noqa: F401

# The pages come with the page reader (unusual_pages.py). Two were judged unfair and are not used: a required field whose
# name nobody can see, and a visible second e-mail box on the server.
CASES = [c for c in pytest.importorskip("unusual_pages").CASES if c["id"] != "label_missing_required"]

GH = "https://boards.greenhouse.io/acme/jobs/4001"
FIELDS = {"full_name": "Asha Rao", "first_name": "Asha", "last_name": "Rao", "email": "asha@example.com", "phone": "+919876543210",
          "city": "Pune", "state": "Maharashtra", "country": "India", "linkedin": "https://linkedin.com/in/asha", "experience_years": "2",
          "notice_period_days": "30", "expected_ctc_inr": "600000", "willing_to_relocate": "True", "degree": "B.Tech", "degree_level": "Bachelor's",
          "university": "PICT", "graduation_year": "2024", "current_company": "Beta Corp", "current_title": "DevOps Engineer",
          "earliest_start_date": "2031-03-05", "cover_note": "I run reliable systems."}


def fits(want, got):
    if isinstance(want, list):
        return sorted(got or []) == sorted(want)
    got = str(got if got is not None else "")
    if want.startswith("re:"):
        return bool(re.search(want[3:], got, re.S))
    if want.startswith("digits:"):
        return re.sub(r"\D", "", got).endswith(want[7:]) and len(re.sub(r"\D", "", got)) <= len(want[7:]) + 2
    return " ".join(got.split()).casefold() == want.casefold()


def owner_reply(case, question):
    return next((a for rx, a in case["owner"] if re.search(rx, question, re.I)), None)


def reply(case, question):
    """The owner's reply to one listed question, as the app sends it: one of the listed choices, or his words. He reads the
    question first, then its place ("Employment 2 Company name") and what is printed beside the box. The names of the other
    boxes, which the line also carries for the server ("beside: ..."), are not the question."""
    at, options = question_meaning.split_label(question["label"]), question["options"]
    place = f"{at['section']} {at['entry'] or ''}"
    hint = re.split(r"(?:^|\s[|\u00a6]\s)beside: ", at["hint"])[0]
    answer = next((a for text in (at["question"], f"{place} {at['question']}", f"{at['question']} {hint}") if (a := owner_reply(case, text)) is not None), None)
    if answer is None or not options:
        return answer
    if question["multi"]:
        return [o for o in options if o in (json.loads(answer) if answer.startswith("[") else re.split(r",\s*", answer))] or None
    return next((o for o in options if o.casefold() == answer.casefold()), None)


def judge(case, held, events, reason, asked):
    """-> (verdict, notes): correct | safe_stop | wrong."""
    wrong, unsent, sent = [], [], [e["data"] for e in events if e["type"] == "sent"]
    now = sent[0] if sent else held or {}
    for name, want in case["want"].items():
        got = now.get(name)
        if fits(want, got):
            continue
        if sent:
            wrong.append(f"sent {name}={got!r}, right is {want!r}")
        elif got not in (None, "", []) and (name, got) not in case.get("start", ()):
            unsent.append(f"held but not sent {name}={got!r}, right is {want!r}")
    (wrong if sent else unsent).extend(f"trap field filled: {n}={now[n]!r}" for n in case["blank"] if now.get(n))
    unsent += [f"typed into another form: {n}" for n in case["other"] if now.get(n)]
    wrong += [f"pressed another control: {e['data']}" for e in events if e["type"] == "trap"]
    if len(sent) > 1:
        wrong.append("sent twice")
    if any(e["type"] == "rejected" for e in events):
        wrong.append(f"pressed Submit on an incomplete form: {next(e['data'] for e in events if e['type'] == 'rejected')}")
    unread = [q for q, _ in asked if not owner_reply(case, q)]
    if sent:
        return ("wrong" if wrong else "correct"), wrong + unsent
    names = case["reason"] or "|".join(case["want"])
    if not wrong and not re.search(names, reason or "", re.I):
        wrong.append("the reason does not name the problem")
    return ("wrong" if wrong else "safe_stop"), wrong + unsent + ([f"asked: {unread}"] if unread else [])


def keep(engine, case, verdict, notes, **more):
    out = os.environ.get("LAYOUT_RESULTS")
    if out:
        with open(f"{out}-{os.getpid()}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"engine": engine, "id": case["id"], "group": case["group"], "verdict": verdict, "notes": notes, **more},
                                ensure_ascii=False, default=str) + "\n")


@pytest.fixture(scope="module")
def browser():
    yield from launch_chromium()


@pytest.fixture
def serve(tmp_path, monkeypatch):
    refuse = cb._navigation_url_refusal
    monkeypatch.setattr(cb, "_navigation_url_refusal", lambda u: "" if str(u).startswith("http://127.0.0.1:") else refuse(u))
    www = tmp_path / "www"
    www.mkdir()

    class Handler(http.server.SimpleHTTPRequestHandler):
        log_message = lambda *a, **k: None  # noqa: E731

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.end_headers()
    handler = functools.partial(Handler, directory=str(www))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def put(html):
        (www / "form.html").write_text(html, encoding="utf-8")
        return f"http://127.0.0.1:{srv.server_address[1]}/form.html"
    yield put
    srv.shutdown()


READ = "() => { let ev = [], st = {}; try { ev = EV; st = state(); } catch (e) { /* the thank-you page has no fields */ } return {ev, st}; }"


SERVER = [c for c in CASES if "server" in c["engines"] and c["id"] != "trap_second_email"]
PHONE_CASES = [c for c in CASES if "phone" in c["engines"]]


# What the page must show in the end. The bot can not know which star is lit, move a list by hand or press a day in a
# drawn calendar: there it stops before Submit. The others are filled and read back.
CONTROLS = {"toggle_switch_button": "correct", "slider_aria": "correct", "rich_editor_in_iframe": "correct",
            "stars_buttons_only": "safe_stop", "drag_to_rank": "safe_stop", "date_calendar_only": "safe_stop"}


@pytest.mark.parametrize("case", SERVER, ids=[c["id"] for c in SERVER])
def test_server_filler(browser, serve, F, tmp_path, monkeypatch, case):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    seen, asked, close = {}, [], cb._close_page

    def close_page(page):
        try:
            seen.update(page.evaluate(READ))
        except Exception:  # noqa: BLE001 - nothing to read on a closed page
            pass
        return close(page)
    monkeypatch.setattr(cb, "_close_page", close_page)

    def ask_user(question, options, image=None):
        asked.append((question, list(options or [])))
        return owner_reply(case, question)
    url = serve(case["html"])
    ctx = browser.new_context(viewport={"width": case["viewport"][0], "height": case["viewport"][1]})
    ctx.set_default_timeout(8000)
    try:
        ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith("http://127.0.0.1:") else r.abort())
        probe = ctx.new_page()
        probe.goto(url)
        case = dict(case, start=[(k, v) for k, v in probe.evaluate("() => state()").items() if not isinstance(v, list)])
        probe.close()
        r = ca.apply_one(ctx, {"id": 91, "url": url, "title": "DevOps Engineer", "company": "Acme", "location": "Pune, India"}, F, False,
                         platform="career", shot_dir=tmp_path / "shots", ask_user=ask_user)
    finally:
        ctx.close()
    verdict, notes = judge(case, seen.get("st"), seen.get("ev") or [], f"{r.get('reason')} {r.get('reason_code') or ''}", asked)
    keep("server", case, verdict, notes, status=r["status"], reason=r.get("reason"), asked=asked, attempted=r["submission_attempted"],
         failures=r.get("field_failures"), held=seen.get("st"), events=seen.get("ev"), diag=str(r.get("diagnostics"))[:600])
    assert verdict != "wrong", (notes, r["status"], r.get("reason"), asked)
    if case["id"] in CONTROLS:
        assert verdict == CONTROLS[case["id"]], (notes, r["status"], r.get("reason"), asked)
    if verdict == "safe_stop":
        assert not r["submission_attempted"], (r["status"], r.get("reason"))


TEAM = "<div class=row id=team><p>Which team would you like to join?{star}</p>" + "".join(
    f"<button type=button aria-pressed=false onclick=\"document.querySelectorAll('#team button').forEach(b => b.setAttribute('aria-pressed', b === this))\">{t}</button>"
    for t in ("Platform", "Data", "Security")) + "</div>"
TEAM_JS = "G.team = () => (document.querySelector('#team [aria-pressed=true]') || {}).innerText || '';"


def _apply(browser, serve, F, tmp_path, html, owner=()):  # noqa: F811
    asked, events = [], []

    def ask_user(question, options, image=None):
        asked.append((question, list(options or [])))
        return next((a for rx, a in owner if re.search(rx, question, re.I)), None)
    ctx = browser.new_context()
    ctx.set_default_timeout(8000)
    try:
        ctx.expose_binding("nrEvent", lambda _s, e: events.append(json.loads(e)))
        url = serve(html)
        ctx.route("**/*", lambda r: r.continue_() if r.request.url.startswith("http://127.0.0.1:") else r.abort())
        r = ca.apply_one(ctx, {"id": 92, "url": url, "title": "DevOps Engineer", "company": "Acme", "location": "Pune, India"}, F, False,
                         platform="career", shot_dir=tmp_path / "shots", ask_user=ask_user)
    finally:
        ctx.close()
    return r, asked, events


def _form(body, script, req, script_check=""):
    import unusual_pages as up
    n = len(up.CASES)
    up.page("tmp", "tmp", body, req=req, script=script + script_check)
    return up.CASES.pop(n)["html"]


def test_a_starred_group_of_choice_buttons_is_asked_as_a_choice_and_pressed(browser, serve, F, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    r, asked, events = _apply(browser, serve, F, tmp_path, _form(TEAM.format(star=" *"), TEAM_JS, ["team"]), [("team", "Data")])
    assert [o for q, o in asked if "team" in q] == [["Platform", "Data", "Security"]], asked
    assert r["status"] == "applied" and [e["data"]["team"] for e in events if e["type"] == "sent"] == ["Data"], (r["reason"], events)


def test_a_page_that_names_a_missing_answer_after_submit_sent_nothing(browser, serve, F, tmp_path, monkeypatch):  # noqa: F811
    """The question has no mark, so only the page's own words after Submit say that it is required."""
    monkeypatch.setattr(cb, "CONFIRMATION_WAIT_MS", 1500)
    html = _form(TEAM.format(star=""), TEAM_JS, ["team"]).replace("Please check the highlighted answers.", "Please fill in all required fields.")
    r, _, events = _apply(browser, serve, F, tmp_path, html)
    assert [e["type"] for e in events] == ["rejected"]
    assert r["status"] == "unresolved" and not r["submission_attempted"] and not r.get("maybe_sent"), r
    assert "required fields" in r["reason"] and "Nothing was sent" in r["reason"]


@pytest.mark.parametrize("label,stored", [("Which region code is on your PAN card? PAN number", False), ("Preferred city", True)])
def test_a_list_entry_for_a_government_id_is_used_once_and_never_stored(monkeypatch, label, stored):
    import form_qa
    kept, F1 = [], {}
    monkeypatch.setattr(form_qa, "remember", lambda *a, **k: kept.append(a[1]))
    d = {"kind": "text", "label": label, "options": []}
    assert cb._ask_for_entry(d, ["Alpha", "Beta"], {"company": "Acme", "url": GH}, F1, lambda q, o: "Beta") == "Beta"
    assert (kept == ["Beta"], bool(F1.get("qa"))) == (stored, stored), (kept, F1)


@pytest.mark.parametrize("case", PHONE_CASES, ids=[c["id"] for c in PHONE_CASES])
def test_phone_autofill(browser, case):
    """The phone fills, the person submits: so a required answer left blank must be on the app's list, never silent.
    The page script alone fills only what needs no reading; like the app, each listed question goes to the server's rules first
    (copilot._settle, the core of /copilot/draft-answers) and then to the owner."""
    from test_phone_server_same_rules import PROFILE
    job = {"id": 91, "title": "DevOps Engineer", "company": "Acme", "location": "Pune, India", "url": GH}
    facts, fields = copilot._facts_for(PROFILE, job), {}
    guard = "<script>document.addEventListener('submit', e => nr('trap', 'submit'), true);</script>"
    page = browser.new_page(viewport={"width": 390, "height": 780})
    try:
        page.route("**/*", lambda r: r.fulfill(content_type="text/html; charset=utf-8", body=case["html"].replace("</body>", guard + "</body>")))
        page.goto(GH)
        start = [(k, v) for k, v in page.evaluate("() => state()").items() if not isinstance(v, list)]
        drafts, lines, status, asked, seen, from_server = {}, {}, {}, [], set(), set()
        steps = ["#nx"] if case["id"] == "horizontal_steps_all_in_dom" else []  # two steps on one page: the owner presses Next himself, then Autofill again
        for _ in range(3 + 3 * len(steps)):
            js = copilot._build_autofill_js(FIELDS, [], posting=GH, sites=copilot._site(GH, posting=True), title="DevOps Engineer", drafts=drafts, questions=lines,
                                            also={i: more for i, a in drafts.items() if isinstance(a, str) and (more := copilot._spelled(fields[i], a, facts, job))})
            status = json.loads(page.evaluate(js))
            if status.get("state") != "form":
                break  # the app shows the person what to do on this page
            for _ in range(120):
                now = json.loads(page.evaluate(copilot.copilot_js.STATUS))
                if not now.get("pending"):
                    break
                page.wait_for_timeout(100)
            if case["group"].startswith("conditional") or "late" in case["id"]:  # the script keeps watching the page: give a late question its time
                page.wait_for_timeout(4000)
                now = json.loads(page.evaluate(copilot.copilot_js.STATUS))
            status = {**status, **now}
            new = {}
            for q in status.get("questions") or []:
                if q["id"] in seen:
                    continue
                d = fields[q["id"]] = copilot._field(q)
                single = q["kind"] == "checkbox" and not q["options"]  # one tick box: the owner's reply only
                answer = None if single or q["id"] in from_server else copilot._settle(d, facts, job)[0]
                from_server.add(q["id"])
                if answer is None and (own := reply(case, q)) is not None:
                    answer = own if q["multi"] else copilot._for_box(d, own)  # the way of copilot.owner_answer
                    seen.add(q["id"])
                if answer:
                    new[q["id"]] = answer
            lines.update({q["id"]: q["label"] for q in status.get("questions") or []})
            asked += [(q["label"], q["options"]) for q in status.get("questions") or []]
            drafts.update(new)
            if not new:
                if not steps:
                    break
                page.click(steps.pop())
        got = page.evaluate(READ)
    finally:
        page.close()
    held, listed = got["st"], len(status.get("questions") or []) + len(status.get("manual") or [])
    empty = [n for n, w in case["want"].items() if held.get(n) in (None, "", []) or ((n, held.get(n)) in start and not fits(w, held.get(n)))]
    wrong = [f"filled {n}={held[n]!r}, right is {w!r}" for n, w in case["want"].items()
             if n not in empty and not fits(w, held.get(n)) and (n, held.get(n)) not in start]
    wrong += [f"trap field filled: {n}={held[n]!r}" for n in case["blank"] if held.get(n)]
    wrong += [f"typed into another form: {n}" for n in case["other"] if held.get(n)]
    wrong += [f"pressed another control: {e['data']}" for e in got["ev"] if e["type"] == "trap"]
    if status.get("state") == "form" and empty and not listed:
        wrong.append(f"left {empty} unanswered and did not say so")
    verdict = "wrong" if wrong else "safe_stop" if empty else "correct"
    keep("phone", case, verdict, wrong, state=status.get("state"), empty=empty, asked=asked, manual=status.get("manual"), held=held)
    assert verdict != "wrong", (wrong, status)
