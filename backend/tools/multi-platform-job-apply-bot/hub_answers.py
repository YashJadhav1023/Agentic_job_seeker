"""Form answers for the bots in this folder, from the same place as every other application form: the profile, saved
answers, reworded saved questions, then the Master Profile Prompt. The hub's own gates apply (salary unit, work
authorization by country, consent, protected characteristics). '' = not known; nothing is ever guessed."""
import os
import sys
from pathlib import Path

_FORMS = {}  # (company, location, title) -> (facts, job, ask): one run asks many questions for the same posting
_OPTIONAL = "(optional)"


def _hub():
    hub = os.environ.get("JOBHUB_HUB_DIR") or str(Path(__file__).resolve().parents[2] / "hub")
    if hub not in sys.path:
        sys.path.insert(0, hub)


def _form(company, location, title):
    key = (company, location, title)
    if key not in _FORMS:
        _hub()
        import composer
        import core
        import form_qa
        from career_apply_decide import make_asker
        from career_apply_fields import facts
        profile = core.load_profile()
        resume = (profile.get("applicant") or {}).get("resume_path") or ""
        try:
            text = composer.resume_text(resume) if resume and Path(resume).is_file() else ""
        except Exception:  # noqa: BLE001 - an unreadable resume only means fewer facts
            text = ""
        F = facts(profile, text)
        F["qa"] = form_qa.answers(company=company, location=location)
        F["qa_context"] = form_qa.answer_contexts(company=company, location=location)
        job = {"company": company, "location": location, "title": title}
        _FORMS[key] = (F, job, make_asker(F, job))
    return _FORMS[key]


def answer(field, company="", location="", title=""):
    """The answer for one field {label, kind, options: [text], value, required, many}: an exact option text for a choice,
    one line per box for a question with several ticks. `value` is what the form already shows: it comes back when the
    hub's rules say the same, else the right answer does.
    '' = the hub's rules do not know it or refuse to guess it (final: ask the owner). None = the rules did not load."""
    label = question(field)
    if not label:
        return ""
    try:
        F, job, ask = _form(company, location, title)
        import career_apply_decide  # noqa: F401
    except Exception:  # noqa: BLE001
        return None
    try:
        return _decided(dict(field, label=label), F, job, ask)
    except Exception:  # noqa: BLE001 - without the hub's rules this question stays open
        return ""


def question(field):
    """The question of a field. LinkedIn writes it twice, once for screen readers."""
    label = " ".join(str(field.get("label") or "").split())
    half = len(label) // 2
    return label[:half] if len(label) > 5 and label[:half] == label[half + 1:] and label[half] == " " else label


def _decided(field, F, job, ask):
    from career_apply_decide import _with_group_saved_yes, decide
    label, shown = field["label"], str(field.get("value") or "").strip()
    required = field.get("required") is not False and _OPTIONAL not in label.lower()
    if field.get("many"):
        boxes = [{"kind": "checkbox", "label": str(o), "group": label, "required": required, "i": i, "options": []}
                 for i, o in enumerate(field.get("options") or [])]
        F = _with_group_saved_yes(F, boxes)
        done = [decide(b, F, job)[0] for b in boxes]
        return "\n".join(b["label"] for b, act in zip(boxes, done) if act == "check") if "unresolved" not in done else ""
    options = [{"text": str(o), "value": str(o)} for o in field.get("options") or []]
    act, value, note = decide({**field, "label": label, "kind": field.get("kind") or "text", "options": options,
                               "checked": field.get("kind") == "checkbox" and bool(shown), "value": shown,
                               "required": required}, F, job, ask)
    if act == "skip" and shown and note == "prefilled":
        return shown
    if act in ("choose", "select"):
        return options[value]["text"] if isinstance(value, int) and 0 <= value < len(options) else ""
    if act in ("check", "uncheck"):
        return "Yes" if act == "check" else "No"
    return str(value).strip() if act == "fill" and value is not None else ""


def as_option(options, value):
    """`value` as the text of the one option it clearly means, or ''."""
    if not options or not value:
        return value
    try:
        _hub()
        from career_apply_decide import match_option
        i = match_option([{"text": str(o), "value": str(o)} for o in options], value)
    except Exception:  # noqa: BLE001
        i = next((n for n, o in enumerate(options) if str(o).strip().casefold() == str(value).strip().casefold()), None)
    return str(options[i]) if i is not None else ""


def from_config(config, field, company="", location="", title=""):
    """The same decision from the values in this folder's config.py, for a run that could not read the hub's profile.
    Never a rule of its own: what the shared rules can not prove from these values stays open."""
    def values(name):
        return getattr(config, name, None) or {}

    def text(v):
        return "" if v is None or isinstance(v, (dict, list)) else str(v).strip()
    try:
        _hub()
        import form_qa
        from career_apply_fields import facts
        me, auth, edu, exp = values("PERSONAL"), values("WORK_AUTH"), values("EDUCATION"), values("EXPERIENCE")
        F = facts({
            "applicant": {
                "name": f"{text(me.get('first_name'))} {text(me.get('last_name'))}".strip(), "email": text(me.get("email")),
                "phone": text(me.get("phone")), "linkedin": text(me.get("linkedin_url")),
                "location": {"city": text(me.get("city")), "state": text(me.get("state")), "country": text(me.get("country")),
                             "postal_code": text(me.get("zip_code"))},
                "experience_years": text(exp.get("total_years")), "willing_to_relocate": text(auth.get("willing_to_relocate")),
                "work_authorization": auth.get("authorized_to_work"), "requires_sponsorship": auth.get("require_sponsorship"),
                "education": {k: text(edu.get(k)) for k in ("highest_level", "degree", "university", "graduation_year", "gpa")}},
            "compensation": {"current_ctc_inr": text(exp.get("current_salary")), "expected_ctc_inr": text(exp.get("expected_salary")),
                             "min_ctc_inr": text(exp.get("min_salary")), "notice_period_days": text(auth.get("notice_period"))},
            "experience": {"current_company": text(exp.get("current_company")), "current_title": text(exp.get("current_title"))}})
        F["qa"] = {form_qa.answer_key(str(k)): text(v) for k, v in values("SAVED_ANSWERS").items() if text(v)}
        job = {"company": company, "location": location or text(values("SEARCH").get("location")), "title": title}
        return _decided(dict(field, label=question(field)), F, job, None)
    except Exception:  # noqa: BLE001 - without the shared rules nothing is guessed
        return ""


def ask_owner(fields, company="", location="", title=""):
    """Save the open questions so the owner answers each one once in the app; the answer is reused from then on."""
    try:
        _hub()
        import form_qa
        for field in fields:
            import question_meaning as qm
            shown = str(field.get("value") or "").strip()  # what the form holds and nobody confirmed
            form_qa.record_unanswered(qm.join_label("", 0, question(field), "", shown) if shown else question(field),
                                      [str(o) for o in field.get("options") or []], company=company, location=location,
                                      job_title=title, multi=bool(field.get("many")))
        _FORMS.pop((company, location, title), None)
    except Exception:  # noqa: BLE001 - the job is still listed for review
        pass
