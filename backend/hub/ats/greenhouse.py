"""Greenhouse application form (boards.greenhouse.io / job-boards.greenhouse.io).

prepare(): the react-select comboboxes the generic filler cannot read (country, candidate location, school, degree,
discipline, every dropdown question). after_submit(): the emailed security code Greenhouse asks for after Submit,
read from the inbox through verify_mail.wait_for (via the runner's wait_mail), else asked in the app. Text fields,
files, checkboxes, the Submit click and the confirmation check stay with the generic runner.

Adapted from deepmroot/log-apply (MIT License, Copyright (c) 2026 ListeningKit): src/fillers/greenhouse.mjs
(openOptions, choose, the candidate-location pick and the step-3 security code). Answers come from decide().
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from ats import kit

HAS_VALUE_JS = r"""e => {
  const c = e.closest('[class*=select__control], [class*=select-shell], [class*=select__container]') || e.parentElement;
  const v = c && c.querySelector('[class*=single-value], [class*=multi-value]');
  return !!(v && v.innerText.trim());
}"""

CODE_INPUTS_JS = r"""() => {
  const vis = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length);
  document.querySelectorAll('[data-ajs-code]').forEach(e => e.removeAttribute('data-ajs-code'));
  // Only Greenhouse's own "Security code" step: the page says so, and zip / postal / promo style fields never count.
  if (!/security code/i.test(document.body ? document.body.innerText : '')) return [];
  const other = /zip|postal|post code|promo|coupon|referr|invite|country|area|phone/i;
  const attrs = e => e.id + ' ' + (e.name || '') + ' ' + (e.getAttribute('aria-label') || '');
  const ins = [...document.querySelectorAll('input')].filter(e => vis(e) && !['hidden', 'checkbox', 'radio', 'file', 'submit'].includes(e.type)
    && !other.test(attrs(e)) && (/security|code/i.test(attrs(e)) || e.maxLength === 1));
  ins.forEach((e, i) => e.setAttribute('data-ajs-code', String(i)));
  return ins.map(e => e.maxLength);
}"""


def _has_value(loc) -> bool:
    try:
        return bool(loc.evaluate(HAS_VALUE_JS))
    except Exception:  # noqa: BLE001
        return False


def _typed(w: dict, F: dict):
    if re.match(r"school--", w["id"]):
        return F.get("university") or None
    if w["id"] == "candidate-location":
        return F.get("city") or None
    return None


def prepare(kind, scope, F: dict, job: dict, ask=None) -> list:
    missing = []
    for w in kit.widgets(scope, 'input[role=combobox]'):
        if w["id"].startswith("iti"):  # the phone flag picker: leave the default country code
            continue
        loc = kit.at(scope, w)
        if _has_value(loc):
            kit.mark(loc)
            continue
        verify = lambda loc=loc: _has_value(loc)  # noqa: E731
        if w["id"] == "candidate-location":
            ok = False
            pats = kit.city_patterns(F)
            if pats:
                try:
                    pick = kit.first_match(kit.open_list(scope, loc, F["city"], wait_ms=3500), pats)
                    ok = bool(pick) and kit.click_option(scope, pick)
                    kit.pause(scope, 500)
                    ok = ok and verify()
                except Exception:  # noqa: BLE001
                    ok = False
                kit.escape(scope)
        else:
            alt = ("Highest education level",) if w["id"].startswith("degree--") else ()
            ok = kit.choose(scope, loc, w["label"], w["required"], F, job, ask, typed=_typed(w, F), alt_labels=alt, verify=verify)
        kit.mark(loc)
        if not ok and w["required"]:
            missing.append(w["label"])
    return missing


def after_submit(page, scope, code_source=None, ask_code=None, since: float = 0.0) -> bool:
    """Greenhouse's 'Security code' step: type the emailed code and press Submit once more. False = no such step / no code."""
    import career_apply_browser as cb
    from career_apply_fields import SUBMIT_RX
    try:
        lengths = page.evaluate(CODE_INPUTS_JS)
    except Exception:  # noqa: BLE001
        return False
    if not lengths:
        return False
    host = (urlparse(page.url).hostname or "").lower()
    code = None
    if code_source is not None:
        try:
            code = (code_source(host, since) or {}).get("code")
        except Exception:  # noqa: BLE001 - no mail access: ask instead
            code = None
    if not code and ask_code is not None:
        try:
            code = ask_code(host, page.url)
        except Exception:  # noqa: BLE001
            code = None
    code = re.sub(r"\s+", "", str(code or ""))
    if not code or cb._stop_requested():  # N1: STOP turned on during the mail / app wait (up to minutes)
        return False
    boxes = page.locator("[data-ajs-code]")
    if len(lengths) > 1 and len(lengths) >= len(code):
        for i, ch in enumerate(code):
            boxes.nth(i).fill(ch, timeout=6000)
    else:
        boxes.first.fill(code, timeout=6000)
    submit = [b for b in cb._buttons(page) if not b["disabled"] and cb._button_match(b, SUBMIT_RX) and b["tag"] != "a"]
    if len(submit) != 1 or cb._stop_requested():  # N1: last check right before the click that sends the application
        return False
    cb._click_button(page, submit[0])
    return True
