"""One-page application forms: Lever (jobs.lever.co) and Ashby (jobs.ashbyhq.com).

entry_url(): Lever's form is at <posting>/apply, Ashby's at <posting>/application. prepare(): Lever's location picker
(type the city, pick the matching suggestion, which fills the hidden selected-location); Ashby's comboboxes (location,
school, dropdown questions), Yes/No button pairs and date pickers. Name, email, phone, resume, radios, selects and
textareas stay with the generic filler, and so do Submit and the confirmation check.

Adapted from deepmroot/log-apply (MIT License, Copyright (c) 2026 ListeningKit): src/fillers/forms.mjs (the Lever and
Ashby parts; BambooHR is not ported). Answers come from decide().
"""
from __future__ import annotations

import json
import re

import question_meaning as qm
from career_apply_decide import decide
from page_reader_js import YES_NO_JS

from ats import kit
from ats.greenhouse import _press_combo_enter

# Each suggestion a person sees is tagged with its number, so the one read is the one clicked.
LEVER_OPTIONS_JS = r"""() => [...document.querySelectorAll('.dropdown-results .dropdown-location')]
  .filter(x => { x.removeAttribute('data-ajs-lv'); return (x.offsetWidth || x.offsetHeight) && getComputedStyle(x).visibility !== 'hidden'; })
  .map((x, i) => { x.setAttribute('data-ajs-lv', i); return x.innerText.trim(); })"""

ASHBY_YESNO_JS = r"""() => {
  """ + kit.IS_REQ_JS.strip("\n") + "\n" + YES_NO_JS + r"""
  const whole = (rx, t) => rx.test(t) && !t.replace(rx, '').replace(/[\s.!*\u2731]/g, '');
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const out = [];
  for (const first of document.querySelectorAll('button')) {
    if (!vis(first) || first.closest('[data-ajs-skip]')) continue;
    const box = first.parentElement;
    const pair = [...box.querySelectorAll(':scope > button')];
    if (pair.length !== 2 || pair[0] !== first) continue;
    const btns = [YES, NO].map(rx => pair.find(b => whole(rx, txt(b))));  // always [yes, no], however they stand
    if (!btns[0] || !btns[1]) continue;
    const entry = box.closest('[class*=fieldEntry], [class*=field-entry], fieldset') || box.parentElement;
    const lab = entry && entry.querySelector('label, legend');
    const k = 'y' + Math.random().toString(36).slice(2, 10);
    entry.setAttribute('data-ajs-yn', k);
    btns.forEach((b, i) => b.setAttribute('data-ajs-yn-o', k + '_' + i));
    const label = txt(lab);
    out.push({k, label, required: /[*\u2731]/.test(label) || isReq(lab) || entry?.getAttribute('aria-required') === 'true',
      shown: btns.findIndex(b => b.getAttribute('aria-pressed') === 'true' || /active|selected/i.test(b.className))});
  }
  return out;
}"""


START_DATE_RX = r"(?:start|joining|available).{0,20}date|date.{0,20}(?:start|join|available)|earliestStart|availableFrom"


def entry_url(kind: str, url: str) -> str:
    base = re.sub(r"[?#].*$", "", url or "").rstrip("/")
    suffix = {"lever": "/apply", "ashby": "/application"}.get(kind)
    if not suffix or not base:
        return url
    return base if base.endswith(suffix) else base + suffix


def _lever_location(scope, F: dict, job: dict) -> list:
    loc = scope.locator("#location-input")
    try:
        if not loc.count() or not loc.first.is_visible() or loc.first.evaluate("e => !!e.closest('[data-ajs-skip]')"):
            return []
    except Exception:  # noqa: BLE001
        return []
    loc = loc.first
    selected = scope.locator("#selected-location")
    picked = lambda: bool(selected.count() and selected.first.input_value())  # noqa: E731

    def holds(place: str) -> bool:
        """The location the form will send is the one chosen, not merely some location."""
        if not picked():
            return False
        try:
            name = json.loads(selected.first.input_value()).get("name")
        except (ValueError, AttributeError):
            name = None
        return str(name or loc.input_value()).strip().casefold() == place.strip().casefold()
    label = "Current location"
    w = next((x for x in kit.widgets(scope, "#location-input")), None)
    required = bool(w and w["required"])
    field = kit.desc(label, [], required, "text")
    if picked() and kit.confirmed(label, loc.input_value(), required, F, job):
        kit.mark(loc)
        return []
    act, value, _ = decide(field, F, job)
    city = str(value).split(",")[0].strip() if act == "fill" else ""
    ok = False
    if city:
        try:
            loc.fill("", timeout=6000)
            loc.press_sequentially(city, delay=60, timeout=10000)
            opts = []
            for _ in range(12):
                kit.pause(scope, 250)
                opts = scope.evaluate(LEVER_OPTIONS_JS)
                if opts:
                    break
            pick = _searched(opts, str(value).strip(), F, True)
            idx = opts.index(pick) if pick is not None else None
            if idx is not None:
                scope.locator(f'.dropdown-results [data-ajs-lv="{idx}"]').first.click(timeout=4000)
                kit.pause(scope, 300)
                if not picked():  # Lever's keyboard path (log-apply): ArrowDown to the suggestion, Enter
                    kb = kit.keyboard(scope)
                    for _ in range(idx + 1):
                        kb.press("ArrowDown")
                    _press_combo_enter(scope, loc)
                    kit.pause(scope, 500)
                ok = holds(pick)
        except Exception:  # noqa: BLE001
            ok = False
    kit.mark(loc)
    return [] if ok or not required and not picked() else [label]


def _is_yesno_selected(btn) -> bool:
    try:
        return bool(btn.evaluate(
            """el => el.getAttribute('aria-pressed') === 'true'
                || el.getAttribute('aria-checked') === 'true'
                || el.getAttribute('aria-selected') === 'true'
                || el.getAttribute('data-selected') === 'true'
                || el.getAttribute('data-active') === 'true'
                || /^(?:active|selected|checked)$/i.test(el.getAttribute('data-state') || '')
                || /(?:^|[\\s_-])(?:active|selected|pressed|checked)(?:$|[\\s_-])/i.test(typeof el.className === 'string' ? el.className : '')"""
        ))
    except Exception:  # noqa: BLE001
        return False


def _ashby_yes_no(scope, F: dict, job: dict, ask) -> list:
    missing = []
    try:
        groups = scope.evaluate(ASHBY_YESNO_JS)
    except Exception:  # noqa: BLE001
        return []
    for g in groups:
        entry = scope.locator(f'[data-ajs-yn="{g["k"]}"]').first
        i = kit.answer(g["label"], ["Yes", "No"], g["required"], F, job, ask, kind="radio")
        verified = i is not None and i == g["shown"]
        if i is not None and not verified:
            btn = scope.locator(f'[data-ajs-yn-o="{g["k"]}_{i}"]').first
            try:
                btn.click(timeout=4000)
                kit.pause(scope, 150)
                verified = _is_yesno_selected(btn)
            except Exception:  # noqa: BLE001
                verified = False
        if verified:
            kit.mark(entry)
        elif g["required"] or g["shown"] >= 0:
            # Never mark unanswered or unverified required Yes/No groups with data-ajs-skip:
            # otherwise retrying after the owner replies skips this question forever (Lyzr #1263).
            missing.append(g["label"])
    return missing


def _ashby_comboboxes(scope, F: dict, job: dict, ask) -> list:
    """Each combobox is answered with what decide() says; a list that is searched gets that answer typed into it."""
    missing = []
    for w in kit.widgets(scope, 'input[role=combobox]'):
        loc = kit.at(scope, w)
        shown = w["value"].strip()
        if shown and kit.confirmed(w["label"], shown, w["required"], F, job, **w["where"]):
            kit.mark(loc)
            continue
        act, value, _ = decide(kit.text_field(w), F, job)
        typed = str(value).strip() if act == "fill" else ""
        topic = qm.understand(kit.text_field(w), job).topic
        current = lambda loc=loc: loc.input_value().strip()  # noqa: E731
        ok = False
        try:
            if topic == "city" or typed and topic == "university" or not topic and typed:  # places and schools are searched, not listed
                opts = kit.open_list(scope, loc, typed) if typed else []
                pick = _searched(opts, typed, F, topic == "city")
                if pick is None and opts and topic != "city":
                    i = kit.answer(w["label"], opts, w["required"], F, job, None, **w["where"])
                    pick = opts[i] if i is not None else None
                ok = pick is not None and kit.click_option(scope, pick)
                kit.pause(scope, 300)
                ok = ok and current().casefold() == pick.strip().casefold()
                kit.escape(scope)
                if ok:
                    (job.get("_missing_options") or {}).pop(w["label"], None)
                else:
                    try:
                        loc.fill("", timeout=2000)
                    except Exception:  # noqa: BLE001
                        pass
                    if w["required"] and opts:
                        job.setdefault("_missing_options", {})[w["label"]] = opts[:50]
            elif topic != "university":
                ok = kit.choose(scope, loc, w["label"], w["required"], F, job, ask, verify=None if shown else lambda c=current: bool(c()),
                                holds=current if shown else None, **w["where"])
        except Exception:  # noqa: BLE001
            ok = False
        if ok or not w["required"] and not shown:
            kit.mark(loc)
        else:
            # Never stamp data-ajs-skip on an unresolved required combobox: otherwise
            # retrying after the owner answers in-app skips it forever.
            missing.append(w["label"])
    return missing


def _searched(opts: list, typed: str, F: dict, city: bool):
    """The one suggestion that is what was typed; a city also by its name with the state or country the profile gives."""
    exact = [o for o in opts if o.strip().casefold() == typed.casefold()]
    if exact:
        return exact[0] if len(exact) == 1 else None
    if city:
        return kit.first_match(opts, kit.city_patterns(dict(F, city=typed.split(",")[0].strip())))
    begins = [o for o in opts if re.match(rf"{re.escape(typed)}(?!\w)", o.strip(), re.I)]
    return begins[0] if len(begins) == 1 else None


def _ashby_dates(F: dict, scope, job: dict | None = None) -> list:
    """Only a recorded YYYY-MM-DD start date (or, when required, the notice period) fills a start date; otherwise optional
    pickers stay empty and a required one goes to the user, whose saved YYYY-MM-DD answer to this question fills it."""
    import form_qa
    missing = []
    for w in kit.widgets(scope, 'input[placeholder="Pick date..."]'):
        loc = kit.at(scope, w)
        kit.mark(loc)
        saved = kit.iso_date_parts(form_qa.saved(F, kit.text_field(w), job))
        start = re.search(START_DATE_RX, w["label"], re.I) and not re.search(r"birth|end|attended", w["label"], re.I)
        parts = saved or (kit.start_date_parts(F, bool(w["required"])) if start else None)
        shown = w["value"].strip()
        if shown and parts and shown == "-".join(parts):
            continue
        if shown and not parts and not w["required"]:  # a date nobody confirmed is taken out again
            try:
                loc.fill("", timeout=2000)
                continue
            except Exception:  # noqa: BLE001
                missing.append(w["label"] or "date")
                continue
        if parts:
            kit.type_into(scope, loc, "-".join(parts))
            try:
                if loc.input_value().strip():
                    continue
            except Exception:  # noqa: BLE001
                pass
        if w["required"] or parts and shown:
            missing.append(w["label"] or "date")
    return missing


def prepare(kind, scope, F: dict, job: dict, ask=None) -> list:
    if kind == "lever":
        return _lever_location(scope, F, job)
    if kind == "ashby":
        return _ashby_yes_no(scope, F, job, ask) + _ashby_comboboxes(scope, F, job, ask) + _ashby_dates(F, scope, job)
    return []
