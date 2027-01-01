"""Workday application wizard (myworkdayjobs.com / wd*.myworkdaysite.com): the per-page widgets.

The generic runner opens Apply -> Apply Manually, hands the account wall to account_step / site_accounts, presses
Save and Continue (through Workday's click_filter overlay) and stops at Review in a dry run. This module fills what the
generic filler cannot read on My Information, My Experience, Application Questions, Voluntary Disclosures and
Self-Identify: listbox buttons ("Select One"), search prompts (How did you hear, phone code, school, field of study),
date sections, the resume drop zone and the disability-declaration checkboxes.

Adapted from deepmroot/log-apply (MIT License, Copyright (c) 2026 ListeningKit): src/fillers/workday.mjs
(myInformation, myExperience, questions, dropdownById, promptPick, selectedNear). Answers come from decide().
"""
from __future__ import annotations

import re
import time
from datetime import date, timedelta
from pathlib import Path

from career_apply_fields import DECLINE_RX, DEMOGRAPHIC_RX, intent, norm

from ats import kit

UPLOAD_WAIT_MS = 9000

STEP_JS = r"""() => (((document.querySelector('[data-automation-id=progressBarActiveStep]') || {}).innerText || '') + ' :: '
  + [...document.querySelectorAll('h2, h3')].map(h => h.innerText.trim()).filter(Boolean).join(' / ')).replace(/\s+/g, ' ')"""

SELECTED_NEAR_JS = r"""(e) => {
  let n = e;
  for (let k = 0; k < 4 && n; k++) {
    n = n.parentElement;
    const s = n && n.querySelector('[data-automation-id=selectedItem]');
    if (s && s.innerText.trim()) return s.innerText.trim();
  }
  return '';
}"""

# Disability self-identification: one checkbox per answer inside a fieldset / CheckboxGroup.
DECLINE_GROUPS_JS = r"""() => {
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const out = [];
  for (const g of document.querySelectorAll('fieldset, [data-automation-id$=-CheckboxGroup]')) {
    if (g.closest('[data-ajs-skip]')) continue;
    const boxes = [...g.querySelectorAll('input[type=checkbox]')].filter(c => vis(c) || (c.labels && [...c.labels].some(vis)));
    if (boxes.length < 2 || boxes.some(c => c.checked)) continue;
    const k = 'g' + Math.random().toString(36).slice(2, 10);
    g.setAttribute('data-ajs-g', k);
    out.push({k, text: txt(g.querySelector('legend')) + ' ' + (g.getAttribute('aria-label') || ''), options: boxes.map((c, i) => { c.setAttribute('data-ajs-gi', k + '_' + i);
      return txt(c.labels && c.labels[0]) || c.getAttribute('aria-label') || c.value || ''; })});
  }
  return out;
}"""


def _step(scope) -> str:
    try:
        return scope.evaluate(STEP_JS)
    except Exception:  # noqa: BLE001
        return ""


def _selected(loc) -> str:
    try:
        return loc.evaluate(SELECTED_NEAR_JS)
    except Exception:  # noqa: BLE001
        return ""


def _chips(scope, loc):
    """The chosen values of this search prompt, as elements."""
    return loc.locator('xpath=ancestor::*[position()<=4][descendant::*[@data-automation-id="selectedItem"]][1]').locator('[data-automation-id="selectedItem"]')


def _drop_chip(scope, loc) -> bool:
    """Take the one chosen value out, so that ours can be chosen."""
    try:
        chips = _chips(scope, loc)
        remove = chips.locator('[data-automation-id="DELETE_charm"]')
        if chips.count() != 1 or remove.count() != 1:
            return False
        remove.click(timeout=3000)
        kit.pause(scope, 300)
        return not _selected(loc)
    except Exception:  # noqa: BLE001
        return False


def pending_step(scope) -> str:
    """Only an explicitly numbered, non-final Workday step can reject a Next click."""
    active = _step(scope).partition(" :: ")[0].strip()
    match = re.match(r"current step (\d+) of (\d+)\b", active, re.I)
    return active if match and 0 < int(match[1]) < int(match[2]) else ""


def _error_lines(body: str) -> set[str]:
    return {" ".join(line.split()).casefold() for line in (body or "").splitlines()
            if re.match(r"^\s*Error\s*[-:]\s*\S", line, re.I)}


def validation_blocked(scope, previous_step: str, body: str, before_body: str = "") -> bool:
    if not previous_step or not re.search(r"(?im)^\s*Errors Found\s*$", body):
        return False
    errors = _error_lines(body)
    if not errors or pending_step(scope) != previous_step:
        return False
    if before_body and re.search(r"(?im)^\s*Errors Found\s*$", before_body):
        return bool(errors - _error_lines(before_body))
    return True


def _align_phone_code(scope, w, facts):
    """Replace a default prefix only when both profile country and phone agree."""
    from locale_options import calling_code, match_locale_option
    raw = str(facts.get("phone") or "").strip()
    country = str(facts.get("country") or "").strip()
    code = calling_code("+" + raw[2:] if raw.startswith("00") else raw)
    if not raw.startswith(("+", "00")) or not code or not country or calling_code("", country) != code:
        return False
    field_id = w["id"]
    if not re.fullmatch(r"[\w-]*countryPhoneCode", field_id):
        return False
    loc = scope.locator(f'input[id="{field_id}"]')
    field = loc.locator('xpath=ancestor::*[@data-automation-id="formField-countryPhoneCode"][1]')
    chip = field.locator('[data-automation-id="selectedItem"]')
    number = scope.locator(f'input[id="{field_id[:-len("countryPhoneCode")]}phoneNumber"]')

    def matches():
        return chip.count() == 1 and set(re.findall(r"\+\s*(\d{1,3})(?!\d)", chip.inner_text(timeout=1500))) == {code}

    try:
        if field.count() != 1 or number.count() != 1:
            return False
        if matches():
            return True
        existing = number.input_value(timeout=1500).strip()
        if existing and re.sub(r"\D", "", existing) != re.sub(r"\D", "", raw):
            return False
        if chip.count():
            remove = chip.locator('[data-automation-id="DELETE_charm"]')
            if chip.count() != 1 or remove.count() != 1:
                return False
            remove.click(timeout=3000)
            chip.wait_for(state="detached", timeout=2500)
        opts = kit.open_list(scope, loc, typed=country)
        # Workday keeps the first page of countries on screen until the search
        # is committed. Never send Enter to a native form or a different field.
        if (not any(re.search(r"\+\s*" + re.escape(code) + r"(?!\d)", v) for v in opts)
                and loc.input_value(timeout=1500).strip() == country and loc.evaluate(
                    """e => document.activeElement === e && !e.form &&
                      !!e.closest('[data-automation-id=multiselectInputContainer]')""")):
            loc.press("Enter", timeout=1500)
            for _ in range(15):
                kit.pause(scope, 200)
                opts = kit.options(scope)
                if opts and any("+" + code in o for o in opts):
                    break
        _, index = match_locale_option([{"text": v} for v in opts], f"{country} (+{code})")
        if index is None or not re.search(r"\+\s*" + re.escape(code) + r"(?!\d)", opts[index]):
            return False
        if not kit.click_option(scope, opts[index]):
            return False
        for _ in range(12):
            kit.pause(scope, 150)
            if matches():
                kit.mark(loc)
                return True
    except Exception:  # A changed widget must never authorize a guessed prefix.
        return False
    finally:
        kit.escape(scope)
    return False


def national_phone_fields(scope, descs, facts):
    """Workday renders a separate calling-code picker but omits tel-national."""
    from locale_options import calling_code
    raw = str(facts.get("phone") or "").strip()
    if not raw.startswith(("+", "00")):
        return True
    full = "+" + raw[2:] if raw.startswith("00") else raw
    prefix = calling_code(full)
    for d in descs:
        field_id = d.get("id") or ""
        if d.get("kind") != "text" or not d.get("i"):
            continue
        if not re.search(r"(?:^|--)phoneNumber$", field_id, re.I) and not re.fullmatch(
                r"(?:mobile )?phone number", norm(d.get("label", "").split("|")[0]).strip(" *:"), re.I):
            continue
        # Use the selected value paired with this exact number, never country
        # names elsewhere in the form or a code in an open list of options.
        selected = scope.evaluate(r"""key => {
          const number = document.querySelector('[data-ajs="' + CSS.escape(key) + '"]');
          if (!number) return '';
          const code = /phoneNumber$/i.test(number.id)
            ? document.getElementById(number.id.replace(/phoneNumber$/i, 'countryPhoneCode')) : null;
          const root = number.form || document;
          const fields = [...root.querySelectorAll('[data-automation-id="formField-countryPhoneCode"]')]
            .filter(e => e.getClientRects().length);
          const field = code?.closest('[data-automation-id^="formField-"]')
            || (fields.length === 1 ? fields[0] : null);
          if (code?.tagName === 'SELECT') return code.selectedOptions[0]?.innerText || '';
          const chip = field?.querySelector('[data-automation-id="selectedItem"],[data-automation-id="selectedItemList"]');
          return chip?.innerText || chip?.getAttribute('aria-label') || field?.querySelector('button[aria-haspopup="listbox"]')?.innerText
            || code?.value || '';
        }""", d["i"])
        codes = set(re.findall(r"\+\s*(\d{1,3})(?!\d)", selected))
        if not codes:
            continue
        if not prefix or codes != {prefix}:
            return False
        # Reuse the ordinary national-number decision, including length checks.
        # Only correct a prefill that exactly matches our international number.
        if d.get("value") and re.sub(r"\D", "", d["value"]) == re.sub(r"\D", "", raw):
            d["value"] = ""
        d["autocomplete"] = "tel-national"
    return True


def _prompt_search(w: dict, F: dict):
    """What to type into a search prompt so the right leaf shows; None = open the list without typing."""
    b = w["id"] + " " + w["label"]
    if re.search(r"countryPhoneCode|phone code|country code", b, re.I):
        return F.get("country") or None
    it = intent({"kind": "select", "label": w["label"], "name": "", "id": w["id"], "autocomplete": "", "type": "select"})
    if it == "university":
        return F.get("university") or None
    if it == "branch":
        return F.get("branch") or None
    return None


def _is_source(w: dict) -> bool:
    return bool(re.search(r"how did you (?:hear|find|learn)|source--source", w["id"] + " " + w["label"], re.I))


def _alt_labels(w: dict) -> tuple:
    """Workday wording that decide() reads better under the profile's own term (log-apply's degreeLevel patterns)."""
    b = w["id"] + " " + w["label"]
    if re.search(r"--degree\b|^degree\b", b, re.I):
        return ("Highest education level",)
    if re.search(r"countryPhoneCode|phone code|country code", b, re.I):
        return ("Country",)
    return ()


def _source_selection(scope, loc, opts, aliases, facts, missing_options, path=()):
    """Return True for a verified chip, a new question for a submenu, or False."""
    import form_qa
    hits = [s for s in opts if form_qa.key(s) in aliases]
    if len(hits) != 1 or not kit.click_option(scope, hits[0]):
        return False
    # A parent category changes the list without selecting a value. Wait for
    # either a chip or stable child options. Never click Enter or guess a leaf.
    children = []
    for _ in range(12):
        kit.pause(scope, 150)
        selected = _selected(loc)
        if selected:
            return form_qa.key(selected) in aliases
        visible = kit.options(scope)
        if visible and visible != opts and any(o not in opts for o in visible):
            if visible == children:
                break
            children = visible
        else:
            children = []
    else:
        return False
    if len(path) >= 2:
        return False
    path = (*path, hits[0].replace("|", " ")[:60])
    choices = [o for o in children if o not in opts and form_qa.key(o) not in ("", "back", "go back")]
    if not choices:
        return False
    # Keep both the parent and the child answer so the next pass can replay
    # the path without replacing "Job Board" with a portal name.
    question = "Which application source under " + " / ".join(path) + "?"
    missing_options[question] = choices
    saved = form_qa.saved(facts, question)
    if not saved or not any(form_qa.key(o) == form_qa.key(saved) for o in choices):
        return question
    result = _source_selection(scope, loc, children, {form_qa.key(saved)}, facts, missing_options, path)
    return result or question


def _source_prompt(scope, loc, w, F, job, missing_options):
    """Use the owner's answer for this employer, then the profile's source, then the job origin."""
    import form_qa
    label = w["label"]
    saved = form_qa.saved(F, kit.text_field(w), job)
    source = str(saved or F.get("how_did_you_hear") or "").strip()
    if not source:
        origin = norm(job.get("source") or job.get("application_method"))
        source = {"linkedin": "LinkedIn", "naukri": "Naukri", "career": "Company Website"}.get(origin, "")
    if not source or len(source) > 100:
        try:
            missing_options[label] = kit.open_list(scope, loc)
        except Exception:
            pass
        finally:
            kit.escape(scope)
        return False
    # A search can reach the leaf directly even when it lives under a category like Job Boards.
    # No Enter key: a portal may treat it as a form submission.
    key = form_qa.key(source)
    aliases = {key}
    if key in {"linkedin", "linked in"}:
        aliases |= {"linked in", "linkedin", "linkedin jobs", "linkedin com"}
    if key in {"company website", "company career page", "company careers site", "career website", "corporate website"}:
        aliases |= {"company website", "company career page", "company careers site", "career website", "corporate website"}
    try:
        for typed in (None, source):
            if typed:
                loc.fill("", timeout=2000)
            opts = kit.open_list(scope, loc, typed=typed)
            if opts and (not typed or label not in missing_options):
                missing_options[label] = opts
            hits = [s for s in opts if form_qa.key(s) in aliases]
            if len(hits) == 1:
                return _source_selection(scope, loc, opts, aliases, F, missing_options)
            kit.escape(scope)
        if not _selected(loc):
            loc.fill("", timeout=2000)
    except Exception:  # A rerendered prompt must not count as answered.
        return False
    finally:
        kit.escape(scope)
    return False


def _saved_start_date(answer):
    """Reuse an exact answer only if it has one unambiguous calendar interpretation."""
    raw = str(answer or "").strip()
    parts = kit.iso_date_parts(raw)
    if not parts:
        match = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})", raw)
        if not match:
            return None
        a, b, year = map(int, match.groups())
        if len(match[3]) == 2:
            year += 2000
        candidates = {kit.iso_date_parts(f"{year:04d}-{m:02d}-{d:02d}") for m, d in ((a, b), (b, a))}
        candidates.discard(None)
        if len(candidates) != 1:
            return None
        parts = candidates.pop()
    return parts if date.fromisoformat("-".join(parts)) >= date.today() else None


def _saved_date(raw) -> dict:
    """{"Year": "2021", "Month": "05"}: the parts a date he answered for a past role or school has; {} when it is unclear."""
    m = re.fullmatch(r"(?:(\d{1,2})[/.-])?(\d{4})|(\d{4})-(\d{1,2})(?:-(\d{1,2}))?", str(raw or "").strip())
    if not m:
        return {}
    month, day = m[1] or m[4], m[5]
    if month and not 1 <= int(month) <= 12 or day and not 1 <= int(day) <= 31:
        return {}
    return {"Year": m[2] or m[3], **({"Month": f"{int(month):02d}"} if month else {}), **({"Day": f"{int(day):02d}"} if day else {})}


def _date_part(w: dict) -> str:
    section = re.search(r"dateSection(Month|Day|Year)", w.get("section") or w["id"])
    return section[1] if section else ""


def _is_signature_date(w: dict) -> bool:
    """Today goes only into a date that says it is the day of signing, or is called just "Date"."""
    b = w["id"] + " " + w["label"]
    signed = re.search(r"dateSignedOn|signature.{0,10}date|date.{0,10}signature|date signed|signed on|today.?s date|(?:signing|application) date|date of (?:signing|application)", b, re.I) \
        or re.fullmatch(r"\W*date\W*(?:required\W*)?", w["label"], re.I)
    return bool(signed and not re.search(r"birth|start|end|attended|certif|issu|expir|credential|licen[cs]|award|valid", b, re.I))


def _first_school(w: dict) -> bool:
    """The profile's graduation year belongs to the first school of the list only."""
    if "first_education" in w:
        return w["first_education"]
    entry = (w.get("where") or {}).get("entry") or w.get("entry")
    if entry:
        return int(entry) <= 1
    number = re.search(r"\beducation-(\d+)", w["id"])
    return not number or int(number[1]) == 1


def _same_date_part(actual: str, expected: str) -> bool:
    a, b = str(actual or "").strip(), str(expected or "").strip()
    if a.isdigit() and b.isdigit():
        return int(a) == int(b)
    return a == b


def _date_value(w: dict, F: dict, job: dict | None = None) -> str:
    """Value for one date-section input (Month / Day / Year), or "" when the profile does not know it."""
    b = w["id"] + " " + w["label"]
    part = _date_part(w)
    import form_qa
    if re.search(r"(?:start|joining|available).{0,20}date|date.{0,20}(?:start|join|available)|earliestStart|availableFrom", b, re.I) \
            and not re.search(r"birth|end|attended|workExperience|education|school|employ|previous|prior", b, re.I):
        saved = form_qa.saved(F, kit.text_field(w), job)
        parts = _saved_start_date(saved) if saved else kit.start_date_parts(F, bool(w.get("required")))
        return dict(zip(("Year", "Month", "Day"), parts)).get(part, "") if parts else ""
    today = date.today()
    if _is_signature_date(w):
        return {"Month": f"{today.month:02d}", "Day": f"{today.day:02d}", "Year": str(today.year)}.get(part, "")
    if re.search(r"lastYearAttended|graduat", b, re.I) and part == "Year" and _first_school(w):
        return str(F.get("grad_year") or "")
    return _saved_date(form_qa.saved(F, kit.text_field(w), job)).get(part, "")


def _prefilled_signature_ok(sig_parts: dict, today: date) -> bool:
    """Accept a prefilled signature date within +/-1 day of today (UTC vs local timezone)."""
    window = {today - timedelta(days=1), today, today + timedelta(days=1)}
    year, month, day = sig_parts.get("Year", ""), sig_parts.get("Month", ""), sig_parts.get("Day", "")
    if year and month and day:
        if not (year.isdigit() and month.isdigit() and day.isdigit()):
            return False
        try:
            return date(int(year), int(month), int(day)) in window
        except ValueError:
            return False
    return all(
        any(_same_date_part(val, {"Year": str(d.year), "Month": f"{d.month:02d}", "Day": f"{d.day:02d}"}[p]) for d in window)
        for p, val in sig_parts.items() if val
    )


def _fill_date_section(scope, loc, value):
    # Some Workday spinbuttons are less than one pixel wide. Clicking can
    # miss or focus a sibling. Type only with verified focus, then read back.
    try:
        loc.focus(timeout=2000)
        ready = "e => e === document.activeElement && !e.readOnly && !e.disabled"
        if not loc.evaluate(ready):
            return False
        if loc.input_value(timeout=1500):  # another value stands there: ours replaces it
            kit.keyboard(scope).press("Control+A")
            kit.keyboard(scope).press("Backspace")
        if not loc.evaluate(ready + " && !e.value"):
            return False
        kit.keyboard(scope).type(value, delay=125)
        kit.pause(scope, 300)
        actual = loc.input_value(timeout=1500) or loc.get_attribute("aria-valuenow", timeout=1500)
        return bool(actual) and int(actual) == int(value)
    except Exception:  # noqa: BLE001 - a rejected component must not be treated as filled
        return False


def _upload_resume(scope, F: dict) -> None:
    """My Experience: put the resume into the drop zone once (log-apply myExperience, without deleting old uploads)."""
    path = F.get("resume_path") or ""
    files = kit.widgets(scope, 'input[type=file]', hidden_ok=True)
    if not files:
        return
    name = Path(path).name if path else ""
    try:
        body = scope.evaluate("() => document.body.innerText")
    except Exception:  # noqa: BLE001
        body = ""
    target = None
    for w in files:
        loc = kit.at(scope, w)
        try:
            near = loc.evaluate(r"""e => { let n = e; for (let k = 0; k < 6 && n; k++) { n = n.parentElement;
              if (n && n.querySelectorAll('input[type=file]').length > 1) return false;
              const t = (n && n.innerText || ''); if (/cover[ _-]?letter/i.test(t)) return false;
              if (/resume|\bcv\b|curriculum/i.test(t)) return true; } return false; }""")
        except Exception:  # noqa: BLE001
            near = False
        if near and target is None:
            target = loc  # other attachment slots stay with the generic rules
    if target is None or not path or not Path(path).exists():
        return  # no resume: the generic filler reports the required upload as unresolved
    if name not in body:
        try:
            target.set_input_files(path, timeout=8000)
            end = time.monotonic() + UPLOAD_WAIT_MS / 1000
            while time.monotonic() < end and name not in scope.evaluate("() => document.body.innerText"):
                kit.pause(scope, 300)
            if name not in scope.evaluate("() => document.body.innerText"):
                return  # not taken: leave the slot to the generic filler, which uploads, verifies and gives the reason
        except Exception:  # noqa: BLE001 - the generic check of required fields reports it
            return
    kit.mark(target)


def _decline_self_identify(scope) -> None:
    """Self-Identify (disability): tick the 'I do not want to answer' box, as decide() declines demographic questions."""
    try:
        groups = scope.evaluate(DECLINE_GROUPS_JS)
    except Exception:  # noqa: BLE001
        return
    for g in groups:
        hits = [i for i, o in enumerate(g["options"]) if DECLINE_RX.search(o)]
        if len(hits) != 1 or not DEMOGRAPHIC_RX.search(" ".join([g.get("text", ""), *g["options"]])):
            continue
        box = scope.locator(f'[data-ajs-gi="{g["k"]}_{hits[0]}"]').first
        try:
            box.check(timeout=6000, force=True)
        except Exception:  # noqa: BLE001
            continue
        kit.mark(scope.locator(f'[data-ajs-g="{g["k"]}"]').first)


def prepare(kind, scope, F: dict, job: dict, ask=None) -> list:
    missing = []
    missing_options = job.setdefault("_missing_options", {})
    step = _step(scope)

    # listbox buttons: Country, Phone Device Type, Degree, every "Select One" question
    for w in kit.widgets(scope, 'button[aria-haspopup=listbox]'):
        loc = kit.at(scope, w)
        shown = "" if kit.PLACEHOLDER_RX.match(w["value"]) else w["value"]
        if shown and kit.confirmed(w["label"], shown, w["required"], F, job, _alt_labels(w), **w["where"]):
            kit.mark(loc)
            continue

        def holds(loc=loc):
            try:
                return loc.inner_text(timeout=2000).strip()
            except Exception:  # noqa: BLE001
                return ""

        def chosen(holds=holds):
            return bool(holds()) and not kit.PLACEHOLDER_RX.match(holds())
        ok = kit.choose(scope, loc, w["label"], w["required"], F, job, ask, alt_labels=_alt_labels(w),
                        verify=None if shown else chosen, holds=holds if shown else None, missing_options=missing_options, **w["where"])
        if not ok and (w["required"] or shown):
            missing.append(w["label"])
        else:
            kit.mark(loc)

    # search prompts: How Did You Hear About Us, phone code, school, field of study
    for w in kit.widgets(scope, '[data-automation-id=multiselectInputContainer] input, input[placeholder="Search"]'):
        loc = kit.at(scope, w)
        if w["id"].endswith("countryPhoneCode") and _align_phone_code(scope, w, F):
            kit.mark(loc)
            continue
        shown = _selected(loc)
        if shown:
            try:
                chips = _chips(scope, loc).all_inner_texts() or [shown]
            except Exception:  # noqa: BLE001
                chips = [shown]
            if all(kit.confirmed(w["label"], c.strip(), w["required"], F, job, _alt_labels(w), **w["where"]) for c in chips):
                kit.mark(loc)
                continue
            if not _drop_chip(scope, loc):
                missing.append(w["label"])
                continue
        typed = _prompt_search(w, F)
        if _is_source(w):
            ok = _source_prompt(scope, loc, w, F, job, missing_options)
            if isinstance(ok, str):
                if w["required"]:
                    missing.append(ok)
                continue
        else:
            ok = kit.choose(scope, loc, w["label"], w["required"], F, job, ask, typed=typed, enter=bool(typed),
                            alt_labels=_alt_labels(w), depth=3, verify=lambda loc=loc: bool(_selected(loc)),
                            missing_options=missing_options, **w["where"])
        if not ok and w["required"]:
            missing.append(w["label"])
        else:
            kit.mark(loc)

    # Leave blank required sections discoverable on the next pass after
    # the owner replies. Marking them too early hides them from kit.widgets.
    date_widgets = kit.widgets(scope, 'input[data-automation-id^=dateSection], input[id*="-dateSection"]')
    sig_groups: dict[str, dict[str, str]] = {}
    ready_dates = []
    for w in date_widgets:
        loc = kit.at(scope, w)
        if "dateSection" not in w["id"]:
            try:
                w["section"] = loc.get_attribute("data-automation-id", timeout=1500)
            except Exception:  # noqa: BLE001 - dynamic rerender must remain retryable
                missing.append(w["label"] or "date")
                continue
        if _is_signature_date(w):
            part = _date_part(w)
            if part and w["value"]:
                sig_groups.setdefault(norm(w["label"] or "date"), {})[part] = str(w["value"]).strip()
        ready_dates.append((w, loc))
    today = date.today()
    try:  # Workday's numbers are not 1, 2, 3: the first school is the one that stands first on the page
        first_school = scope.evaluate("() => [...document.querySelectorAll('[id^=\"education-\"]')].map(e => /^education-\\d+/.exec(e.id)?.[0]).find(Boolean) || ''")
    except Exception:  # noqa: BLE001
        first_school = ""
    for w, loc in ready_dates:
        school = re.match(r"education-\d+", w["id"])
        if school and first_school:
            w["first_education"] = school[0] == first_school
        value = _date_value(w, F, job)
        if w["value"]:
            if _is_signature_date(w):
                sig_parts = sig_groups.get(norm(w["label"] or "date"), {})
                if not _prefilled_signature_ok(sig_parts, today):
                    missing.append(w["label"] or "date")
                    continue
            elif value and not _same_date_part(w["value"], value):
                if not _fill_date_section(scope, loc, value):  # the date we know replaces another one
                    missing.append(w["label"] or "date")
                    continue
            elif not value and w["required"]:  # nobody confirmed the date the form shows
                missing.append(w["label"] or "date")
                continue
        elif value:
            if not _fill_date_section(scope, loc, value):
                missing.append(w["label"] or "date")
                continue
        elif w["required"]:
            missing.append(w["label"] or "date")
            continue
        kit.mark(loc)

    # My Experience: the resume. The boxes of each employer and school are plain fields of their own entry.
    if re.search(r"experience", step, re.I):
        _upload_resume(scope, F)

    if re.search(r"self.?identify|disabilit", step, re.I):
        _decline_self_identify(scope)
    seen = set()
    return [m for m in missing if not (norm(m) in seen or seen.add(norm(m)))]
