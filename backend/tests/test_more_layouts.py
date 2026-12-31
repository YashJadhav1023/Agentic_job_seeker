"""More application layouts (more_layout_pages.py) through the REAL entry points, judged like test_unusual_layouts.py: by what
the employer would have received. On top of that:
  - a page a careful person can send must be sent (goal "correct"); a safe stop there is a gap, not a pass
  - what is reported must be true: "applied" only when the page was sent once, never "maybe sent" when the site refused
  - text nobody can see never reaches the owner's question (nor the AI, which gets the same question)
KNOWN_* list the pages that fail today, with the number of the finding in reports/hunt-layouts. Strict: a page that works
again fails the run until its line is removed. `--runxfail` shows the failures. LAYOUT_RESULTS=<file> keeps a line per page."""
import functools
import http.server
import json
import re
import threading

import pytest

import career_apply as ca
import career_apply_browser as cb
import career_apply_decide as decide_rules
import more_layout_pages as pages
import question_meaning
import test_unusual_layouts as ul
from test_career_apply import F, field, isolated_form_environment  # noqa: F401
from test_unusual_layouts import browser  # noqa: F401

KNOWN_SERVER: dict[str, str] = {
    "required_error_only_at_the_top": "L8", "refusal_in_another_language": "L8",
    "location_needs_the_hidden_coordinates": "L13",
    "tag_box_only_from_the_list": "L14",
    "submit_is_a_link": "L15", "arabic_yes_no_and_country": "L15", "right_to_left_labels_beside": "L15",
    "consent_gate_asks_place_and_language": "L16",
    "one_question_per_page_choice_moves_on": "L17",
    "tabs_second_tab_has_required": "L18", "terms_must_be_scrolled_first": "L18", "one_question_in_its_own_frame": "L18",
    "chosen_js_over_hidden_select": "L20", "menu_opens_on_hover_only": "L20",
}
KNOWN_PHONE: dict[str, str] = {
    "location_needs_the_hidden_coordinates": "L13",
    "tabs_second_tab_has_required": "L18",
    "chosen_js_over_hidden_select": "L20",
    "date_of_three_typed_parts": "L21", "options_arrive_after_a_wait": "L21", "search_box_inside_the_menu": "L21", "phone_flag_picker_starts_abroad": "L21",
}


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
    to_owner = []  # what the server's rules could not answer. The other listed lines only went to them: "Notice period (days)" always does
    monkeypatch.setattr(ul, "reply", lambda case, q: (to_owner.append(q["label"]), _phone_reply(case, q))[1])
    ul.test_phone_autofill(browser, case)
    said = (seen["state"], seen["empty"], seen["asked"], seen["manual"])
    if case["never_ask"]:
        lines = [q for q, _ in seen["asked"]]
        if case["never_ask"] == ".":  # the owner is asked nothing, and no line carries the word glued to it
            assert not to_owner and not any("Required" in x for x in lines), ("must not stand in a question", said)
        else:
            assert not re.search(case["never_ask"], " ".join(lines)), ("must not stand in a question", said)
    own = [m["label"] for m in seen["manual"] or [] if m.get("reason") in ("private", "consent")]  # by design his own to fill
    if case["goal"] == "correct" and not own:
        assert seen["verdict"] == "correct", ("a person can fill this page, the phone left it", said)


def _phone_reply(case, q):
    """He reads the question first, then its place ("Family > Father"). What stands beside the box is not the question."""
    at, options = question_meaning.split_label(q["label"]), q["options"] or []
    for text in (at["question"], f"{at['section']} {at['entry'] or ''} {at['question']}", re.split(r"(?:^|\s[|\u00a6]\s)beside: ", q["label"])[0]):
        answer = reply(case, text, options)
        if answer is not None:
            break
    if answer is None or not options:
        return answer
    if q["multi"]:
        return [o for o in options if o in (json.loads(answer) if answer.startswith("[") else [answer])] or None
    return next((o for o in options if o.casefold() == answer.casefold()), None)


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


@pytest.mark.parametrize("label,hint,want", [("Email *", "We will never share your email.", "asha@example.com"), ("Phone *", "The hiring team may use this number to contact you about this job.", "+919876543210"),
                                             ("City *", "The town you live in today.", "Pune"), ("LinkedIn profile *", "Paste the full link to your profile.", "https://linkedin.com/in/asha"),
                                             ("Notice period (days) *", "We ask this to plan your start.", "30"), ("First name *", "1 Personal details | 2 Work details | 3 Check and send", "Asha")])
def test_a_helper_text_that_narrows_nothing_does_not_make_a_known_fact_unknown(F, label, hint, want):  # noqa: F811
    assert _decide(F, label, hint=hint)[:2] == ("fill", want)


@pytest.mark.parametrize("label,hint", [("City *", "City where you took the exam."), ("Email *", "Email of your manager."), ("Current company *", "If you have none, write the name of your school."), ("Phone *", "Number of a person we call in an emergency.")])
def test_a_helper_text_that_narrows_the_question_still_counts(F, label, hint):  # noqa: F811
    """The other side of the fault above: these must stay with the owner after the repair, too."""
    assert _decide(F, label, hint=hint)[0] == "unresolved"


@pytest.mark.parametrize("options", [("United States +1", "British Indian Ocean Territory +246", "India +91"), ("France (+33)", "India (+91)"), ("India", "France")])
def test_the_country_list_of_a_phone_number_is_chosen(F, options):  # noqa: F811
    act, value, note = _decide(F, "Country *", kind="select", section="Phone", options=_list(*options), parts=[{"role": "code", "i": "e1"}, {"role": "number", "i": "e2"}])
    assert (act, value) == ("select", 1 + next(i for i, o in enumerate(options) if re.match(r"India\b", o))), (act, value, note)


@pytest.mark.parametrize("hint", ["Do not enter Beta Corp.", "Do not enter a client.", "Do not include previous employers.", "e.g. your last employer", "Example: Client Name", "Enter the full legal name of your last company."])
def test_a_helper_text_that_shuts_something_out_goes_to_the_owner(F, hint):  # noqa: F811
    assert _decide(F, "Current company *", hint=hint)[0] == "unresolved"


@pytest.mark.parametrize("label", ["Do you require sponsorship? If not, are you willing to relocate? *", "Are you unable to relocate? If not, are you based in Mysuru? *", "Are you based in Mysuru? If not, are you unwilling to relocate? *"])
def test_two_questions_without_one_common_answer_are_asked(F, label):  # noqa: F811
    """A "Yes" for moving would also say that he needs a visa."""
    assert _decide(F, label, kind="select", options=_list("Yes", "No"))[0] == "unresolved"


@pytest.mark.parametrize("text", ["2 - 3 years of experience", "5 years of experience", "24 months notice?", "C. Programming", "3.5 years", "E-mail", "IV drip experience"])
def test_a_number_that_belongs_to_the_question_stays(text):
    assert question_meaning.without_counter(text) == text


@pytest.mark.parametrize("start,want", [("linkedin.com/in/", "asha"), ("https://www.linkedin.com/", "in/asha"), ("https://", "linkedin.com/in/asha"), ("github.com/", None)])
def test_only_the_rest_of_an_address_goes_behind_its_printed_start(F, start, want):  # noqa: F811
    assert _decide(F, "LinkedIn profile *", unit=start)[:2] == (("fill", want) if want else ("unresolved", None))


@pytest.mark.parametrize("lengths,want", [((3, 3, 4), ["987", "654", "3210"]), ((5, 5), ["98765", "43210"]), ((3, 3), [None, None]), ((3, 3, 3), [None] * 3)])
def test_a_number_in_several_short_boxes_is_never_cut(F, lengths, want):  # noqa: F811
    at, parts = 0, []
    for i, n in enumerate(lengths):
        parts.append({"role": f"digits {at + 1}-{at + n} of {sum(lengths)}", "i": f"p{i}"})
        at += n
    got = [_decide(F, "Mobile number *", i=p["i"], question="Mobile number *", parts=parts, maxlength=n)[1] for p, n in zip(parts, lengths)]
    assert got == want


@pytest.mark.parametrize("answer", ["1999-02-03", "3 February 1999", "03/02/1999", "03-02-1999", "03.02.1999", "03 02 1999"])
def test_a_date_is_never_cut_into_boxes_without_a_name(F, answer):  # noqa: F811
    """[  ][  ][    ] under "Date of birth": the page does not say whether the day or the month comes first."""
    parts = [{"role": "digits 1-2 of 8", "i": "p0"}, {"role": "digits 3-4 of 8", "i": "p1"}, {"role": "digits 5-8 of 8", "i": "p2"}]
    d = field("Date of birth *", i="p0", question="Date of birth *", parts=parts, maxlength=2)
    assert decide_rules.decide(d, dict(F, dob=answer, date_of_birth=answer), JOB, None)[0] == "unresolved"
    assert decide_rules._digits("digits 1-2 of 8", answer) is None


@pytest.mark.parametrize("label", ["Day", "DD", "Day | DD", "Day *"])
@pytest.mark.parametrize("title", ["Earliest start date *", ""])
def test_a_whole_date_never_goes_into_the_box_for_the_day(F, title, label):  # noqa: F811
    """Three text boxes under one title: the owner says the date once and the box for the day takes the day of it."""
    parts = [{"role": "day", "i": "p0"}, {"role": "month", "i": "p1"}, {"role": "year", "i": "p2"}]
    for i, want in (("p0", "05"), ("p1", "03"), ("p2", "2031")):
        d = field(label, i=i, question=title or label, parts=parts)
        assert decide_rules._said(d, question_meaning.understand(d, JOB), "2031-03-05", "owner", F) == ("fill", want, "owner")
        assert not title or decide_rules._tidy(d)["whole"]


def _pay(F, amount, part, options=(), job=JOB):  # noqa: F811
    both = ["Expected salary (Lakhs)", "Expected salary (Thousands beyond the full Lakhs)"]
    d = field(both[part], kind="select" if options else "text", options=_list(*options) if options else [], peers=[both[1 - part]])
    return decide_rules.decide(d, dict(F, expected_ctc=amount), job, None)[:2]


def test_an_amount_in_lakhs_and_thousands_is_split_exactly(F):  # noqa: F811
    hundred = [str(n) for n in range(100)]
    assert [_pay(F, "650000", 0), _pay(F, "650000", 1)] == [("fill", "6"), ("fill", "50")]
    assert [_pay(F, "650000", 0, hundred), _pay(F, "650000", 1, hundred)] == [("select", 7), ("select", 51)]
    assert _pay(F, "650500", 1)[0] == "unresolved", "half a thousand can not be said here"
    assert _pay(F, "650000", 1, ["0", "25", "75"])[0] == "unresolved"
    assert _pay(F, "650000", 0, job=dict(JOB, location="Dhaka, Bangladesh"))[0] == "unresolved", "lakhs of another money"


def test_every_page_has_its_own_name():
    ids = [c["id"] for c in pages.CASES]
    assert len(ids) == len(set(ids)) >= 80
    assert not set(ids) & {c["id"] for c in ul.CASES}
    assert set(KNOWN_SERVER) | set(KNOWN_PHONE) <= set(ids)
