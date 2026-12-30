"""One-page application forms: Lever (jobs.lever.co) and Ashby (jobs.ashbyhq.com).

entry_url(): Lever's form is at <posting>/apply, Ashby's at <posting>/application. prepare(): Lever's location picker
(type the city, pick the matching suggestion, which fills the hidden selected-location); Ashby's comboboxes (location,
school, dropdown questions), Yes/No button pairs and date pickers. Name, email, phone, resume, radios, selects and
textareas stay with the generic filler, and so do Submit and the confirmation check.

Adapted from deepmroot/log-apply (MIT License, Copyright (c) 2026 ListeningKit): src/fillers/forms.mjs (the Lever and
Ashby parts; BambooHR is not ported). Answers come from decide().
"""
from __future__ import annotations

import re

from career_apply_fields import intent

from ats import kit

LEVER_OPTIONS_JS = r"""() => [...document.querySelectorAll('.dropdown-results .dropdown-location')]
  .filter(x => x.offsetWidth || x.offsetHeight).map(x => x.innerText.trim())"""

ASHBY_YESNO_JS = r"""() => {
  """ + kit.IS_REQ_JS.strip("\n") + r"""
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const out = [];
  for (const yes of document.querySelectorAll('button')) {
    if (!vis(yes) || txt(yes) !== 'Yes' || yes.closest('[data-ajs-skip]')) continue;
    const box = yes.parentElement;
    const btns = [...box.querySelectorAll(':scope > button')];
    if (btns.length !== 2 || txt(btns[1]) !== 'No' || btns[0] !== yes) continue;
    const entry = box.closest('[class*=fieldEntry], [class*=field-entry], fieldset') || box.parentElement;
    const lab = entry && entry.querySelector('label, legend');
    const k = 'y' + Math.random().toString(36).slice(2, 10);
    entry.setAttribute('data-ajs-yn', k);
    btns.forEach((b, i) => b.setAttribute('data-ajs-yn-o', k + '_' + i));
    const label = txt(lab);
    out.push({k, label, required: /[*\u2731]/.test(label) || isReq(lab) || entry?.getAttribute('aria-required') === 'true',
      answered: btns.some(b => b.getAttribute('aria-pressed') === 'true' || /active|selected/i.test(b.className))});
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


def _lever_location(scope, F: dict) -> list:
    loc = scope.locator("#location-input")
    try:
        if not loc.count() or not loc.first.is_visible() or loc.first.evaluate("e => !!e.closest('[data-ajs-skip]')"):
            return []
    except Exception:  # noqa: BLE001
        return []
    loc = loc.first
    selected = scope.locator("#selected-location")
    picked = lambda: bool(selected.count() and selected.first.input_value())  # noqa: E731
    label = "Current location"
    w = next((x for x in kit.widgets(scope, "#location-input")), None)
    required = bool(w and w["required"])
    if picked():
        kit.mark(loc)
        return []
    city = F.get("city") or ""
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
            idx = next((i for i, o in enumerate(opts) if o.lower().startswith(city.lower())), None)
            if idx is not None:
                scope.locator(".dropdown-results .dropdown-location").nth(idx).click(timeout=4000)
                kit.pause(scope, 300)
                if not picked():  # Lever's keyboard path (log-apply): ArrowDown to the suggestion, Enter
                    kb = kit.keyboard(scope)
                    for _ in range(idx + 1):
                        kb.press("ArrowDown")
                    kb.press("Enter")
                    kit.pause(scope, 500)
            ok = picked()
        except Exception:  # noqa: BLE001
            ok = False
    kit.mark(loc)
    return [] if ok or not required else [label]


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
        if g["answered"]:
            kit.mark(entry)
            continue
        i = kit.answer(g["label"], ["Yes", "No"], g["required"], F, job, ask, kind="radio")
        verified = False
        if i is not None:
            btn = scope.locator(f'[data-ajs-yn-o="{g["k"]}_{i}"]').first
            try:
                btn.click(timeout=4000)
                kit.pause(scope, 150)
                verified = _is_yesno_selected(btn)
            except Exception:  # noqa: BLE001
                verified = False
        if verified:
            kit.mark(entry)
        elif g["required"]:
            # Never mark unanswered or unverified required Yes/No groups with data-ajs-skip:
            # otherwise retrying after the owner replies skips this question forever (Lyzr #1263).
            missing.append(g["label"])
    return missing


def _ashby_comboboxes(scope, F: dict, job: dict, ask) -> list:
    import form_qa
    missing = []
    for w in kit.widgets(scope, 'input[role=combobox]'):
        loc = kit.at(scope, w)
        if w["value"]:
            kit.mark(loc)
            continue
        it = intent({"kind": "select", "type": "select", "label": w["label"], "name": w["name"], "id": w["id"], "autocomplete": ""})
        verify = lambda loc=loc: bool(loc.input_value())  # noqa: E731
        ok = False
        try:
            not_current_city = bool(re.search(r"\b(?:birth|previous|prior|former|school|university|college|company|employer)\b", w["label"], re.I))
            city_label = (it == "city" or bool(re.search(r"location|\bcity\b", w["label"], re.I))) and not not_current_city
            if city_label:
                pats = kit.city_patterns(F)
                opts = []
                pick = None
                verify_pick = lambda p: loc.input_value().strip().casefold() == str(p).strip().casefold()  # noqa: E731
                if pats:
                    opts = kit.open_list(scope, loc, F["city"])
                    pick = kit.first_match(opts, pats)
                    ok = bool(pick) and kit.click_option(scope, pick)
                    kit.pause(scope, 300)
                    ok = ok and verify_pick(pick)
                    kit.escape(scope)
                if not ok:
                    saved = str((F.get("qa") or {}).get(form_qa.answer_key(w["label"])) or "").strip()
                    if saved:
                        try:
                            loc.fill("", timeout=2000)
                        except Exception:  # noqa: BLE001
                            pass
                        saved_opts = kit.open_list(scope, loc, saved)
                        if saved_opts:
                            opts = saved_opts
                        exact = [o for o in saved_opts if o.strip().casefold() == saved.casefold()]
                        prefix = [o for o in saved_opts if re.match(rf"^{re.escape(saved)}\b", o.strip(), re.I)]
                        pick = exact[0] if len(exact) == 1 else (prefix[0] if len(prefix) == 1 else None)
                        ok = bool(pick) and kit.click_option(scope, pick)
                        kit.pause(scope, 300)
                        ok = ok and verify_pick(pick)
                        kit.escape(scope)
                if ok and isinstance(job.get("_missing_options"), dict):
                    job["_missing_options"].pop(w["label"], None)
                elif not ok:
                    try:
                        loc.fill("", timeout=2000)
                    except Exception:  # noqa: BLE001
                        pass
                    if w["required"] and opts:
                        job.setdefault("_missing_options", {})[w["label"]] = opts[:50]
            elif not_current_city and it == "city":
                saved = str((F.get("qa") or {}).get(form_qa.answer_key(w["label"])) or "").strip()
                if saved:
                    try:
                        loc.fill("", timeout=2000)
                    except Exception:  # noqa: BLE001
                        pass
                    saved_opts = kit.open_list(scope, loc, saved)
                    exact = [o for o in saved_opts if o.strip().casefold() == saved.casefold()]
                    pick = exact[0] if len(exact) == 1 else None
                    ok = bool(pick) and kit.click_option(scope, pick)
                    kit.pause(scope, 300)
                    ok = ok and loc.input_value().strip().casefold() == str(pick).strip().casefold()
                    kit.escape(scope)
                    if not ok:
                        try:
                            loc.fill("", timeout=2000)
                        except Exception:  # noqa: BLE001
                            pass
            elif it != "university" or F.get("university"):
                typed = F.get("university") if it == "university" else None  # school lists are searched, not listed
                ok = kit.choose(scope, loc, w["label"], w["required"], F, job, ask, typed=typed, verify=verify)
        except Exception:  # noqa: BLE001
            ok = False
        if ok or not w["required"]:
            kit.mark(loc)
        elif w["required"]:
            # Never stamp data-ajs-skip on an unresolved required combobox: otherwise
            # retrying after the owner answers in-app skips it forever.
            missing.append(w["label"])
    return missing


def _ashby_dates(F: dict, scope, job: dict | None = None) -> list:
    """Only a recorded YYYY-MM-DD start date (or, when required, the notice period) fills a start date; otherwise optional
    pickers stay empty and a required one goes to the user, whose saved YYYY-MM-DD answer to this question fills it."""
    missing = []
    for w in kit.widgets(scope, 'input[placeholder="Pick date..."]'):
        loc = kit.at(scope, w)
        kit.mark(loc)
        start = re.search(START_DATE_RX, w["label"], re.I) and not re.search(r"birth|end|attended", w["label"], re.I)
        parts = kit.start_date_parts(F, bool(w["required"])) if start else None
        if not parts and w["required"] and w["label"]:
            import form_qa
            parts = kit.iso_date_parts((F.get("qa") or {}).get(form_qa.answer_key(w["label"])))
        if not w["value"] and parts:
            kit.type_into(scope, loc, "-".join(parts))
            try:
                if loc.input_value().strip():
                    continue
            except Exception:  # noqa: BLE001
                pass
        if not w["value"] and w["required"]:
            missing.append(w["label"] or "date")
    return missing


def prepare(kind, scope, F: dict, job: dict, ask=None) -> list:
    if kind == "lever":
        return _lever_location(scope, F)
    if kind == "ashby":
        return _ashby_yes_no(scope, F, job, ask) + _ashby_comboboxes(scope, F, job, ask) + _ashby_dates(F, scope, job)
    return []
