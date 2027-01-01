"""Naukri's screening-question chat drawer: answer it question by question from the profile, saved answers and the model.

After Apply on a Naukri-hosted job, Naukri often opens a chatbot drawer that asks one question at a time (notice period,
CTC, years with a skill, location, yes/no, radio / checkbox options) and only finishes the application once every
question is answered. answer_drawer() reads the newest question, decides the answer with the career-form decision code
(career_apply_decide.decide / match_option, so the same never-guess rules apply), types or picks it, presses Save and
waits for the next question, until the drawer closes or a success message shows.

Drawer selectors (container, bot messages, contenteditable text area, radio / checkbox labels, the div.sendMsg Save
control inside a `#sendMsg__… .send disabled` wrapper, chips, the 'Applied to "<title>"' success text) were taken from
two MIT-licensed projects, see THIRD_PARTY_NOTICES.md:
  - GuptaSoujanya/Morrow, naukri_bot/chatbot.py (MIT, Copyright (c) 2026 Morrow contributors)
  - Hemanth-kumar-N-arya/naukri-job-apply-ai, naukri_apply.py (MIT, Copyright (c) 2026)
The code here is a new Playwright implementation; only the selectors and page facts were reused.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

DRAWER = "[id*='ChatbotContainer'], .chatbot_Drawer, [class*='chatbot_Drawer']"
BOT_MESSAGES = ".chatbot_ListItem.botItem .msg, .chatbot_ListItem .botMsg .msg"
USER_MESSAGES = ".chatbot_ListItem.userItem .msg, .userMsg .msg"
RADIO_CONTAINER = ".singleselect-radiobutton-container"
RADIO_LABELS = ".ssrc__label"
CHECKBOX_CONTAINER = ".multiselectcheckboxes, .multicheckboxes-container"
CHECKBOX_LABELS = ".mcc__label"
CHIPS = ".chatbot_Chip, .chipItem"
TEXT_AREAS = (".chatbot_SendMessageContainer .textArea[contenteditable='true'], .chatbot_InputContainer .textArea[contenteditable='true'], "
              "div.textArea[contenteditable='true'], [contenteditable='true']")
PLAIN_INPUTS = "input:not([type]), input[type='text'], input[type='number'], input[type='tel'], input[type='email'], textarea"
SEND = ".sendMsg, .sendMsgbtn_container .sendMsg, [class*='sendMsg']"
SEND_WRAPPER = "[id^='sendMsg__']"
CAPTCHA = "iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile'], .g-recaptcha, .h-captcha, .cf-turnstile"

APPLIED_TO_RX = re.compile(r"\bapplied to\s+[\"“']", re.I)  # Naukri's own toast: Applied to "<job title>"
SKILL_YEARS_RX = (
    re.compile(r"experience\s+(?:do|did|have)\s+you\s+(?:have|got|had)\s+(?:in|with|on|using|working\s+(?:with|on))\s+(?P<skill>[^?]+)", re.I),
    re.compile(r"\byears?\s+of\s+(?P<skill>[\w.+#/ -]+?)\s+experience\b", re.I),
)
NOT_A_SKILL_RX = re.compile(r"(?:total|overall|relevant|work|working|professional|industry|it|the|your|experience)\b", re.I)
NEGATION_RX = re.compile(r"\b(?:not|never|hasn['’]t|wasn['’]t|isn['’]t|unable|failed|could not|cannot)\b", re.I)

OVERALL_SEC = 180.0     # the bot's own work in the whole drawer; the owner's time to answer is not counted in it
QUESTION_WAIT_SEC = 8.0  # the drawer paints before its question; the next question arrives after Save
SEND_WAIT_SEC = 6.0      # Save stays disabled until the chat box has processed the answer
TOAST_WAIT_SEC = 3.0     # 'Applied to "<title>"' shows a moment after the drawer closes
MAX_QUESTIONS = 25
MAX_USER_QUESTIONS = 12  # the drawer shows one question at a time, so they cannot be asked together

ROOT = Path(__file__).resolve().parent.parent

# One JS snapshot of the drawer: open?, newest question, what kind of answer it takes, its options, blockers.
STATE_JS = """([DRAWER, BOT, USER, RADIO_C, RADIO_L, CHECK_C, CHECK_L, CHIPS, TEXT, PLAIN, CAPTCHA]) => {
  const vis = e => !!e && !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length)
                   && getComputedStyle(e).visibility !== 'hidden';
  const drawer = [...document.querySelectorAll(DRAWER)].find(vis);
  if (!drawer) return {open: false};
  const bots = [...drawer.querySelectorAll(BOT)].filter(vis);
  const last = bots.length ? bots[bots.length - 1] : null;
  const textOf = e => (e.innerText || e.textContent || '').replace(/\\s+/g, ' ').trim();
  const question = last ? textOf(last) : '';
  const replies = [...drawer.querySelectorAll(USER)], users = replies.length, reply = replies[users - 1];
  // What the bot said since the last reply: the question and the notes around it, one bubble each.
  const bubbles = bots.filter(b => !reply || reply.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING).map(textOf).filter(Boolean);
  drawer.querySelectorAll('[data-nq]').forEach(e => e.removeAttribute('data-nq'));
  const out = {open: true, question, bubbles, bots: bots.length, users, kind: 'none', options: [],
               password: !!drawer.querySelector('input[type=password]'),
               captcha: [...drawer.querySelectorAll(CAPTCHA)].some(vis)};
  const mark = (els, kind) => {
    els.forEach((e, i) => e.setAttribute('data-nq', kind + i));
    out.kind = kind; out.options = els.map(e => (e.innerText || e.textContent || '').replace(/\\s+/g, ' ').trim());
  };
  const lastVisible = sel => [...drawer.querySelectorAll(sel)].filter(vis).pop();
  const radio = lastVisible(RADIO_C), check = lastVisible(CHECK_C);
  if (radio) { mark([...radio.querySelectorAll(RADIO_L)], 'radio'); return out; }
  if (check) { mark([...check.querySelectorAll(CHECK_L)], 'checkbox'); return out; }
  const pickers = [...drawer.querySelectorAll("select")].filter(vis);
  if (pickers.length) {
    if (pickers.length !== 1 || pickers[0].multiple || pickers[0].disabled) return out;
    const picker = pickers[0];
    const choices = [...picker.options].filter(o => !o.matches(':disabled') && !o.hidden && o.value.trim()
      && !/^(?:please )?(?:select|choose)(?: an? option| one)?[ .…-]*$/i.test(o.text.trim()));
    if (!choices.length) return out;
    picker.setAttribute('data-nq', 'select');
    mark(choices, 'option');
    out.kind = 'select';
    return out;
  }
  const text = [...drawer.querySelectorAll(TEXT)].find(e => vis(e) && e.getAttribute('contenteditable') === 'true')
            || [...drawer.querySelectorAll(PLAIN)].find(e => vis(e) && !e.disabled && !e.readOnly);
  if (text) { text.setAttribute('data-nq', 'text'); out.kind = 'text'; return out; }
  const chips = [...drawer.querySelectorAll(CHIPS)].filter(vis);
  if (chips.length) mark(chips, 'chip');
  return out;
}"""

CLICK_JS = """([sel, expected]) => {
  const e = document.querySelector(sel);
  if (!e || e.matches(':disabled') || e.control?.disabled || e.getAttribute('aria-disabled') === 'true'
      || (e.innerText || e.textContent || '').replace(/\\s+/g, ' ').trim() !== expected) return false;
  if (!e.control?.checked) e.click();
  return true;
}"""

SELECT_JS = """([idx, expected]) => {
  const picker = document.querySelector("select[data-nq='select']");
  const opt = document.querySelector("[data-nq='option" + idx + "']");
  if (!picker || !opt || !picker.contains(opt) || picker.disabled || picker.multiple || opt.matches(':disabled')
      || opt.hidden || opt.text.replace(/\\s+/g, ' ').trim() !== expected) return false;
  picker.selectedIndex = opt.index;
  picker.dispatchEvent(new Event("input", {bubbles: true}));
  picker.dispatchEvent(new Event("change", {bubbles: true}));
  return !picker.isConnected || picker.selectedOptions[0] === opt;
}"""

# The Save control is a div, not a button, and a chatbot_Overlay sits over it: click it from JS once it is enabled.
SEND_STATE_JS = """([SEND, WRAP, DRAWER]) => {
  const vis = e => !!e && !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  // In priority order: '[class*=sendMsg]' also matches the 'sendMsgbtn_container' wrapper, which is not clickable.
  const drawer = [...document.querySelectorAll(DRAWER)].find(vis);
  if (!drawer) return 'missing';
  let s = null;
  for (const sel of SEND.split(',')) { s = [...drawer.querySelectorAll(sel)].find(vis); if (s) break; }
  if (!s) return 'missing';
  const w = s.closest(WRAP) || document.querySelector(WRAP);
  const cls = [s.className, w ? w.className : ''].join(' ').toLowerCase();
  if (/\\bdisabled\\b/.test(cls) || s.getAttribute('aria-disabled') === 'true' || s.disabled) return 'disabled';
  s.click();
  return 'sent';
}"""


def _stop_default() -> bool:
    return (ROOT / "data" / "STOP").exists()


def _state(page) -> dict:
    st = page.evaluate(STATE_JS, [DRAWER, BOT_MESSAGES, USER_MESSAGES, RADIO_CONTAINER, RADIO_LABELS, CHECKBOX_CONTAINER,
                                    CHECKBOX_LABELS, CHIPS, TEXT_AREAS, PLAIN_INPUTS, CAPTCHA])
    if st.get("bubbles"):
        st["question"], st["hint"] = _question_of(st["bubbles"])
    return st


_ASKS_RX = re.compile(r"\?|^(?:please )?(?:confirm|describe|explain|mention|share|tell us|specify|rate|provide|state|list|do|does|did|are|is|have|has|can|could|will|"
                      r"would|what|which|when|where|who|why|how)\b", re.I)
_NOTE_RX = re.compile(r"^\W*(?:please )?(?:enter|type|write|fill|select|choose|pick|tick|use|note|hint|tip|e\.?g|eg|for example|example|format|only|numbers? only|"
                      r"in (?:lakhs?|lacs?|days|months|years|inr)|max(?:imum)?|min(?:imum)?)\b[^?]*$", re.I)


_UNIT_NOTE_RX = re.compile(r"^\W*(?:please )?(?:enter|type|write|fill|mention|give|provide|specify)(?: (?:your|the))?(?: (?:answer|amount|value|number|figure))? in ", re.I)


_REFUSED_RX = re.compile(r"^\W*(?:sorry|oops)?\W*(?:(?:please |kindly )?(?:enter|provide|give|type|select|choose|share) (?:an? |the |your )?(?:valid|correct|proper|appropriate)\b(?P<what>[^?]*)|"
                         r"(?:(?:that|this|your|the|it) )?(?:(?:answer|response|input|value|entry|reply) )?(?:is |was |seems |looks |does )?(?:not (?:a )?valid|not (?:look|seem) \w+|invalid)\b(?P<that>[^?]*))$", re.I)


def _refusal(st: dict, previous: str) -> bool:
    """Is the new bubble Naukri's "Please enter a valid answer" to the last reply, and not a question of its own?"""
    said = st.get("bubbles") or [st.get("question") or ""]
    m = _REFUSED_RX.match(said[-1]) if previous and len(said) == 1 else None
    words = lambda t: set(re.findall(r"[a-z]{3,}", t.lower())) - {"the", "your", "for", "and", "only", "this", "question", "valid", "enter", "please", "format"}  # noqa: E731
    what = words((m["what"] or m["that"] or "")) if m else set()
    return bool(m) and (what <= {"answer", "response", "input", "value", "entry", "reply", "number", "numeric", "date", "option", "text", "digits", "data", "details"} or bool(what & words(previous)))


def _question_of(bubbles: list[str]) -> tuple[str, str]:
    """(question, notes). The question is the last bubble that asks something; "Please enter the amount in lakhs" below it
    is a note to it, not a question of its own, and a greeting above it is neither."""
    notes = {i for i, b in enumerate(bubbles) if _NOTE_RX.match(b) or "?" not in b and _UNIT_NOTE_RX.match(b)}
    asks = [i for i, b in enumerate(bubbles) if _ASKS_RX.search(b) and i not in notes]
    plain = [i for i in range(len(bubbles)) if i not in notes]
    at = asks[-1] if asks else plain[-1] if plain else len(bubbles) - 1
    if asks and plain[-1] > at:  # "How are you today?" / "Notice period": a later plain bubble may be the real question
        import question_meaning as qm
        at = plain[-1] if qm.understand({"label": bubbles[plain[-1]], "kind": "text"}).topic else at
    return bubbles[at], " ".join(_UNIT_NOTE_RX.sub("Enter in ", b) for b in bubbles[at + 1:])


def drawer_open(page) -> bool:
    try:
        return bool(_state(page).get("open"))
    except Exception:  # noqa: BLE001 - a navigating page has no drawer to answer
        return False


def _body(page) -> str:
    try:
        return page.evaluate("() => document.body ? document.body.innerText : ''") or ""
    except Exception:  # noqa: BLE001
        return ""


def _finished(page, before: str, answered: int) -> str:
    """The site's own words that the application is in. With the drawer gone and an answer taken by Naukri, a plain
    receipt ("Thank you for applying") is enough too."""
    import career_apply_blanks as blanks
    gone, traffic = answered > 0 and not drawer_open(page), blanks.traffic_of(page)
    return _evidence(before, _body(page), form_gone=gone, sent=bool(gone and traffic is not None and traffic.accepted()))


def _evidence(before: str, after: str, *, form_gone: bool = False, sent: bool = False) -> str:
    from career_apply_browser import submission_evidence
    found = submission_evidence(before, after, form_gone=form_gone, sent=sent)
    if found:
        return found
    seen = set(before.splitlines())
    for line in after.splitlines():
        if line not in seen and APPLIED_TO_RX.search(line) and not NEGATION_RX.search(line):
            return line.strip()[:300]
    return ""


def _descriptor(st: dict) -> dict:
    """The newest question as a career-form field descriptor, so decide() treats it like any required form field."""
    choice = st["kind"] in ("radio", "checkbox", "chip", "select")
    return {"kind": "select" if st["kind"] == "select" else "radio" if choice else "text", "type": "text", "label": st["question"], "hint": st.get("hint") or "", "name": "", "id": "",
            "autocomplete": "", "required": True, "value": "", "checked": False, "maxlength": 0, "role": "",
            "options": [{"i": f"o{i}", "text": t} for i, t in enumerate(st["options"])] if choice else [], "i": "q"}


def _skill_years(label: str) -> str:
    """'How many years of experience do you have in Kubernetes?' -> 'Kubernetes' ('' when not a skill-specific ask)."""
    from screening_answers import month_skill, skill_threshold
    if skill_threshold(label) or month_skill(label):
        return ""  # Yes/no cutoffs are not requests for a number, and months are never answered with years.
    try:  # "totl experience" names no skill
        from question_canonical import canonical
        read = canonical(label)
        if read.usable and read.language == "en":
            label = read.text
    except Exception:  # noqa: BLE001 - optional: the label is read as written
        pass
    if re.search(r"\b(?:weeks?|days?|hours?|hrs?|quarters?|semesters?)\b", label or "", re.I):
        return ""  # the saved number counts years
    for rx in SKILL_YEARS_RX:
        m = rx.search(label or "")
        if m:
            skill = m.group("skill").strip(" ?.:-")
            if skill and not NOT_A_SKILL_RX.match(skill):
                return skill
    return ""


def _skill_label(skill: str) -> str:
    """The career-form wording of a skill-years question, which the shared skill answer key understands."""
    return f"Years of experience with {skill}"


def _decide(d: dict, F: dict, job: dict, ask):
    """-> ('fill', text, note) | ('choose', index, note) | None, using the shared guarded career decision."""
    from career_apply_decide import decide
    job = {"pay_currency": "INR", **(job or {})}  # amounts in this drawer are rupees unless the posting says another country
    skill = _skill_years(d["label"])
    act, val, note = decide(d, F, job, None if skill else ask)
    if skill and act not in ("fill", "choose", "select"):  # the wording _ask_user() stores the answer under
        act, val, note = decide(dict(d, label=_skill_label(skill)), F, job, ask)
    if act == "fill" and str(val or "").strip():
        return ("fill", " ".join(str(val).split()), note)  # a newline is Enter in a chat box: it would send half an answer
    if act in ("choose", "select") and val is not None:
        return ("choose", int(val), note)
    return None


def _ask_user(d: dict, F: dict, job: dict, ask_user):
    """Ask the user in the app; a valid reply is saved to form_qa (and F['qa']) for next time. -> reply or None."""
    import form_qa
    from career_apply_decide import match_option
    from screening_answers import number, skill_question
    label = d["label"]
    if len(form_qa.key(label)) < 3:
        return None
    skill = _skill_years(label)
    store = _skill_label(skill) if skill else label  # the wording _decide() asks decide() with
    # A years-with-a-skill question is asked as a plain number, like the career forms ask it;
    # decide() then picks the range option that contains it.
    numeric = bool(skill_question(store))
    opts = [] if numeric else [o["text"] for o in d["options"]]
    meta = {"key": store, "max_value": 50} if numeric else {"key": store, "choices": opts}
    kept = dict(d, label=store)
    context = form_qa.place(kept, job)[1]
    import question_meaning as qm
    shown = qm.join_label("", 0, label, d["hint"]) if d.get("hint") else label

    def resolved():
        # Another job, or the owner in the app, may have answered while this one waited for its turn.
        where = {"location": job.get("location", "")}
        fresh = dict(F, qa={**(F.get("qa") or {}), **form_qa.answers(job.get("company", ""), **where)},
                     qa_context={**(F.get("qa_context") or {}), **form_qa.answer_contexts(job.get("company", ""), **where)})
        if _decide(d, fresh, job, None) is None:
            return False
        F.setdefault("qa", {}).update(fresh["qa"])
        F.setdefault("qa_context", {}).update(fresh["qa_context"])
        return True

    try:
        import attention
        import question_guard
        raw = question_guard.ask(ask_user, shown, opts, meta=meta, job=job, resolved=resolved, label=store)
        if raw is attention.RELEASED:
            return raw
        reply = str(raw or "").strip()
    except Exception:  # noqa: BLE001 - a broken question channel is the same as no answer
        return None
    if not reply or (opts and match_option(d["options"], reply) is None):
        return None
    if numeric and number(reply, 50) is None:
        return None  # a years-with-a-skill question needs a number from 0 to 50
    if qm.always_asked(qm.understand(d, job)):  # a government id is typed for this application only and never kept
        from career_apply_decide import _once_key
        F.setdefault("_only_here", {})[_once_key(d)] = reply
        return reply
    try:
        form_qa.remember(store, reply, job.get("company", ""), location=job.get("location", ""), context=context,
                         job_url=job.get("url", ""), job_id=job.get("id"), job_title=job.get("title", ""))
    except ValueError:  # form_qa refuses an answer it cannot store; the question stays unanswered
        return None
    form_qa.keep(F, kept, reply, job)
    return reply


def _record_unanswered(d: dict, job: dict) -> None:
    try:
        import form_qa
        form_qa.record_unanswered(d["label"], [o["text"] for o in d["options"]], job.get("company", ""),
                                  location=job.get("location", ""), job_url=job.get("url", ""), context=form_qa.place(d, job)[1],
                                  job_id=job.get("id"), job_title=job.get("title", ""))
    except Exception:  # noqa: BLE001 - bookkeeping must not change the result
        pass


def _put(page, st: dict, decision) -> bool:
    """Type the text or click the chosen option. Never touches a password field (the state refuses those first)."""
    act, val = decision
    if act == "fill":
        if st["kind"] != "text":
            return False
        target = page.locator("[data-nq='text']").first
        target.fill(val)
        got = target.evaluate("e => (e.value !== undefined && e.tagName !== 'DIV') ? e.value : (e.innerText || e.textContent || '')")
        return " ".join(str(got).split()) == val
    if st["kind"] not in ("radio", "checkbox", "chip", "select") or not 0 <= val < len(st["options"]):
        return False
    expected = st["options"][val]
    if not expected or st["options"].count(expected) != 1:
        return False
    if st["kind"] == "select":
        return bool(page.evaluate(SELECT_JS, [val, expected]))
    return bool(page.evaluate(CLICK_JS, [f"[data-nq='{st['kind']}{val}']", expected]))


def _press_send(page, deadline: float, stop, signature) -> str:
    """Revalidate the question after any delay, including an automatic advance."""
    end = min(deadline, time.monotonic() + SEND_WAIT_SEC)
    while True:
        current = _state(page)
        if current.get("captcha") or current.get("password"):
            return "blocked"
        if stop():
            return "stopped"
        if time.monotonic() >= deadline:
            return "timeout"
        if _signature(current) != signature:
            return "advanced"
        r = page.evaluate(SEND_STATE_JS, [SEND, SEND_WRAPPER, DRAWER])
        if r == "sent" or time.monotonic() >= end:
            return r
        page.wait_for_timeout(250)


def _signature(st: dict) -> tuple:
    return (st.get("open"), st.get("bots"), st.get("users"), st.get("question"), st.get("kind"))


def answer_drawer(page, F: dict, job: dict | None = None, ask=None, ask_user=None, dry: bool = False,
                  deadline: float | None = None, stop=None, before: str | None = None) -> dict:
    """Answer Naukri's screening-question drawer on `page`.

    -> {"status", "reason", "answered", "questions", "planned", "answer_notes", "evidence"}; status is one of
       applied        a new success message appeared (evidence holds it)
       closed         the drawer closed after the answers, no success text (the caller decides: unconfirmed)
       requires_input a required question nothing can answer (questions lists it); recorded in form_qa
       preview_ready  dry run: the first answer is decided but nothing is typed or sent
       stopped        the STOP file appeared
       blocked        a password field or CAPTCHA showed in the drawer (the caller's hand-over handles it)
       stalled        a question or the Save control did not behave; left as is
       timeout        the drawer budget or the per-job deadline ran out
       absent         no drawer on the page
    ask: the LLM asker (career_apply_decide.make_asker); ask_user(question, options) -> str | None asks in the app.
    Only Exception is caught: selected_apply.JobTimedOut (a BaseException) always propagates."""
    job = job or {}
    stop = stop or _stop_default
    end = time.monotonic() + OVERALL_SEC
    if deadline is not None:
        end = min(end, deadline)
    before = _body(page) if before is None else before
    out = {"status": "absent", "reason": "", "answered": 0, "questions": [], "planned": [], "answer_notes": [], "evidence": ""}
    asked_user, last, by_owner, rereads = 0, None, False, 0
    import answer_sources

    def done(status, reason=""):
        out.update(status=status, reason=reason)
        return out

    st = _state(page)
    if not st.get("open"):
        return done("absent", "no Naukri question drawer")
    for _ in range(MAX_QUESTIONS):
        # The drawer paints before its question; wait (bounded) for a question with something to answer it with.
        while st.get("open") and (not st["question"] or st["kind"] == "none") and not (st["password"] or st["captcha"]):
            if time.monotonic() >= end:
                break
            if stop():
                return done("stopped", "Applications paused")
            page.wait_for_timeout(250)
            st = _state(page)
        evidence = _finished(page, before, out["answered"])
        if evidence:
            out["evidence"] = evidence
            return done("applied", "Naukri confirmed the application after the questions")
        if not st.get("open"):
            return done("closed", "the question drawer closed")
        if st["password"] or st["captcha"]:
            return done("blocked", "the question drawer asks for a password or a CAPTCHA")
        if stop():
            return done("stopped", "kill switch requested before answering a Naukri question")
        if time.monotonic() >= end:
            return done("timeout", "ran out of time while answering Naukri questions")
        if not st["question"] or st["kind"] == "none":
            return done("stalled", "the question drawer shows nothing to answer")
        d = _descriptor(st)
        if last is not None and _refusal(st, last["label"]):  # asked with the question it belongs to, never as one of its own
            _record_unanswered(last, job)
            out["questions"].append(last["label"])
            return done("requires_input", f"Naukri did not accept the answer \"{out['planned'][-1][1][:60]}\" to: " + last["label"][:120])
        if out["planned"] and out["planned"][-1][0] == d["label"]:
            return done("stalled", "Naukri asked the same question again (answer rejected?): " + d["label"][:120])
        decision, by_owner = _decide(d, F, job, ask), False
        if decision is None and ask_user is not None and not dry and asked_user < MAX_USER_QUESTIONS:
            asked_user += 1
            waited = time.monotonic()
            if _ask_user(d, F, job, ask_user):
                decision, by_owner = _decide(d, F, job, ask), True
            if deadline is None:  # an answer given after three minutes is as good as one after ten seconds
                end += time.monotonic() - waited
        # Never apply an old index after waiting for a person or a model.
        fresh = _state(page)
        if stop():
            return done("stopped", "Applications paused")
        if time.monotonic() >= end:
            return done("timeout", "Question expired while waiting for an answer")
        if fresh.get("password") or fresh.get("captcha"):
            return done("blocked", "Question needs human verification")
        if _signature(fresh) != _signature(st):
            if rereads < 3 and fresh.get("open") and fresh.get("users") == st.get("users"):
                rereads += 1  # a further bubble came, often a note under the question: nothing is typed yet, so it is read again
                st = fresh
                continue
            return done("stalled", "The question changed while an answer was pending")
        if decision and decision[0] == "choose":
            idx = decision[1]
            if not 0 <= idx < len(st["options"]):
                return done("stalled", "No matching option")
            meaning = st["options"][idx]
            if st["options"].count(meaning) != 1 or fresh["options"].count(meaning) != 1:
                return done("stalled", "The answer is missing or ambiguous")
            decision = ("choose", fresh["options"].index(meaning), decision[2])
        st = fresh
        if decision is None:
            _record_unanswered(d, job)
            out["questions"].append(d["label"])
            return done("requires_input", "Naukri question not answerable: " + d["label"][:120])
        shown = decision[1] if decision[0] == "fill" else st["options"][decision[1]]
        out["planned"].append((d["label"], shown))
        out["answer_notes"].append(decision[2])
        if dry:
            # Naukri may submit the application with any answer (the last one); a preview never sends one.
            return done("preview_ready", "Naukri questions found; preview stopped before answering")
        sig = _signature(st)
        if stop():
            return done("stopped", "Applications paused")
        if not _put(page, st, decision[:2]):
            return done("stalled", "could not enter the answer to: " + d["label"][:120])
        if st["kind"] == "chip":
            page.wait_for_timeout(1500)  # a chip usually sends itself
        sent = _press_send(page, end, stop, sig)
        if sent in ("stopped", "blocked", "timeout"):
            return done(sent, "Answer paused before Save")
        if sent not in ("sent", "advanced") and _signature(_state(page)) == sig:
            return done("stalled", f"Save stayed {sent} for: " + d["label"][:120])
        out["answered"] += 1
        last = d
        if by_owner:
            answer_sources.record(d, decision[0], "owner", job, "naukri")
        else:
            answer_sources.filled({**d, "said_by": (decision[2], getattr(ask, "source", ""))}, decision[0], F, job, "naukri")
        # Wait for the next question (a new bot message), the drawer to close, or a success message.
        wait_end = min(end, time.monotonic() + QUESTION_WAIT_SEC)
        while True:
            page.wait_for_timeout(250)
            st = _state(page)
            if not st.get("open"):
                close_end = min(end, time.monotonic() + TOAST_WAIT_SEC)  # the success toast follows the close
                while not _finished(page, before, out["answered"]) and time.monotonic() < close_end:
                    page.wait_for_timeout(250)
                break
            nothing_new = st["bots"] == sig[1] and st.get("users") and not st.get("bubbles")  # its last bubble is the note above his own reply
            if st["bots"] > sig[1] or st["question"] != d["label"] and not nothing_new or _evidence(before, _body(page)):
                break
            if time.monotonic() >= wait_end:
                return done("stalled", "no next Naukri question after answering: " + d["label"][:120])
    return done("stalled", "too many Naukri questions")
