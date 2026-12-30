"""Form answers for the bots in this folder, from the same place as every other application form: the profile, saved
answers, reworded saved questions, then the Master Profile Prompt. The hub's own gates apply (salary unit, work
authorization by country, consent, protected characteristics). '' = not known; nothing is ever guessed."""
import os
import sys
from pathlib import Path

_FORMS = {}  # (company, location) -> (facts, job, ask): one run asks many questions for the same posting


def _hub():
    hub = os.environ.get("JOBHUB_HUB_DIR") or str(Path(__file__).resolve().parents[2] / "hub")
    if hub not in sys.path:
        sys.path.insert(0, hub)


def _form(company, location, title):
    key = (company, location)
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
    """The answer for one field {label, kind, options: [text], value, required}: an exact option text for a choice.
    '' = the hub's rules do not know it or refuse to guess it (final: ask the owner). None = the rules did not load."""
    label = str(field.get("label") or "").strip()
    if not label:
        return ""
    try:
        F, job, ask = _form(company, location, title)
        from career_apply_decide import decide
    except Exception:  # noqa: BLE001
        return None
    try:
        options = [{"text": str(o), "value": str(o)} for o in field.get("options") or []]
        act, value, _ = decide({**field, "label": label, "kind": field.get("kind") or "text", "options": options,
                                "required": True}, F, job, ask)
    except Exception:  # noqa: BLE001 - without the hub's rules this question stays open
        return ""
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


def ask_owner(fields, company="", location="", title=""):
    """Save the open questions so the owner answers each one once in the app; the answer is reused from then on."""
    try:
        _hub()
        import form_qa
        for field in fields:
            form_qa.record_unanswered(field.get("label") or "", [str(o) for o in field.get("options") or []],
                                      company=company, location=location, job_title=title)
        _FORMS.pop((company, location), None)
    except Exception:  # noqa: BLE001 - the job is still listed for review
        pass
