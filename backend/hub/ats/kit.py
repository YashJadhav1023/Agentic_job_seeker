"""Shared helpers for the ATS adapters: read custom widgets (listbox buttons, comboboxes, search prompts), choose an
option with the career runner's own decide(), and mark handled widgets so the generic filler leaves them alone.

Adapted from deepmroot/log-apply (MIT License, Copyright (c) 2026 ListeningKit): src/fillers/kit.mjs
(visibleOptions, clickOptionText, firstMatch, fillText). The answers do not come from log-apply's rule files: every
choice goes through career_apply_decide.decide, so profile facts, saved answers and the LLM rules apply unchanged.
"""
from __future__ import annotations

import datetime
import re
import time

from career_apply_blanks import HELD_JS, SKIP_ATTR  # career_apply_js.COLLECT_JS ignores controls carrying it
from career_apply_decide import decide

PLACEHOLDER_RX = re.compile(r"^(select( one)?|choose|please select|--|—|search)\b", re.I)

_VIS = r"""
  const vis = e => !!e && !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length)
      && !e.closest('[hidden],[aria-hidden=true],[inert]') && getComputedStyle(e).visibility !== 'hidden';
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
"""

IS_REQ_JS = r"""
  const isReq = el => {
    if (!el) return false;
    if (el.getAttribute('aria-required') === 'true') return true;
    const c = typeof el.className === 'string' ? el.className : '';
    if (/(?:^|[\s_-])required(?:$|[\s_-])/i.test(c) && !/optional|not[-_\s]*required|unrequired/i.test(c)) return !/optional/i.test(txt(el));
    return ['::after', '::before'].some(p => { const v = getComputedStyle(el, p).content;
      return !!v && v !== 'none' && v !== 'normal' && /[*\u2731]/.test(v); }) && !/optional/i.test(txt(el));
  };
"""

_LAB_JS = r"""
  const lab = e => {
    if (e.id) { const l = document.querySelector('label[for="' + CSS.escape(e.id) + '"]'); if (l && txt(l)) return [txt(l), l]; }
    const fs = e.closest('fieldset'); if (fs && fs.querySelector('legend') && txt(fs.querySelector('legend'))) return [txt(fs.querySelector('legend')), fs.querySelector('legend')];
    const ab = e.getAttribute('aria-labelledby');
    if (ab) { const t = ab.split(/\s+/).map(id => txt(document.getElementById(id))).join(' ').trim(); if (t) return [t, null]; }
    let n = e;
    for (let k = 0; k < 6 && n; k++) {
      n = n.parentElement;
      const x = n && n.querySelector('label,legend');
      if (x && !x.contains(e) && txt(x)) return [txt(x), x];
    }
    return [e.getAttribute('aria-label') || e.getAttribute('placeholder') || '', null];
  };
  const needed = (e, labText, labEl) => /[*\u2731]/.test(labText) || isReq(labEl) || e.required || e.getAttribute('aria-required') === 'true'
    || /\brequired\b/i.test(e.getAttribute('aria-label') || '') || e.hasAttribute('data-ajs-required');
"""

WIDGETS_JS = r"""([sel, hiddenOk]) => {""" + _VIS + IS_REQ_JS + r"""
""" + _LAB_JS + r"""
  const out = [];
  for (const e of document.querySelectorAll(sel)) {
    if (e.closest('[data-ajs-skip]') || e.closest('.iti') || (!hiddenOk && !vis(e))) continue;
    const k = 'w' + Math.random().toString(36).slice(2, 10);
    e.setAttribute('data-ajs-w', k);
    const [labText, labEl] = lab(e), label = labText.slice(0, 300);
    out.push({k, id: e.id || '', name: e.name || '', tag: e.tagName.toLowerCase(), label,
      value: e.tagName === 'BUTTON' ? txt(e) : (e.value || ''),
      required: needed(e, label, labEl)});
  }
  return out;
}"""

OPTIONS_JS = r"""() => {""" + _VIS + r"""
  const seen = new Set(), out = [];
  for (const x of document.querySelectorAll('[role=listbox] [role=option], [role=option], [data-automation-id=promptOption]')) {
    const o = x.closest('[role=option]') || x;
    if (seen.has(o) || !vis(o) || o.closest('[data-automation-id=selectedItemList]') || o.closest('.iti')) continue;
    seen.add(o);
    const t = txt(o);
    if (t) out.push(t);
  }
  return out;
}"""

TAG_OPTION_JS = r"""(t) => {""" + _VIS + r"""
  document.querySelectorAll('[data-ajs-opt]').forEach(e => e.removeAttribute('data-ajs-opt'));
  for (const x of document.querySelectorAll('[role=listbox] [role=option], [role=option], [data-automation-id=promptOption]')) {
    const o = x.closest('[role=option]') || x;
    if (vis(o) && !o.closest('[data-automation-id=selectedItemList]') && txt(o) === t) { o.setAttribute('data-ajs-opt', '1'); return true; }
  }
  return false;
}"""


def keyboard(scope):
    return scope.keyboard if hasattr(scope, "keyboard") else scope.page.keyboard


def pause(scope, ms: int) -> None:
    (scope if hasattr(scope, "wait_for_timeout") else scope.page).wait_for_timeout(ms)


def escape(scope) -> None:
    try:
        keyboard(scope).press("Escape")
    except Exception:  # noqa: BLE001
        pass


def widgets(scope, selector: str, hidden_ok: bool = False) -> list:
    """Visible, not yet handled elements matching selector: [{k, id, name, tag, label, value, required}]."""
    try:
        return scope.evaluate(WIDGETS_JS, [selector, hidden_ok])
    except Exception:  # noqa: BLE001 - frame navigated away
        return []


def at(scope, w: dict):
    return scope.locator(f'[data-ajs-w="{w["k"]}"]').first


def mark(loc) -> None:
    try:
        loc.evaluate("(e, a) => e.setAttribute(a, '1')", SKIP_ATTR)
    except Exception:  # noqa: BLE001
        pass


RELEASE_JS = "(attr) => {" + _VIS + IS_REQ_JS + _LAB_JS + HELD_JS + r"""
  let n = 0;
  for (const e of document.querySelectorAll('[' + attr + ']')) {
    if (!e.matches('input,select,textarea,button,[role=combobox]') || held(e) !== false || !needed(e, ...lab(e))) continue;
    e.removeAttribute(attr);
    n++;
  }
  return n;
}"""


def release(scope) -> int:
    """Take the mark off required controls that hold no value, so an answer given since the last pass is applied."""
    try:
        return int(scope.evaluate(RELEASE_JS, SKIP_ATTR) or 0)
    except Exception:  # noqa: BLE001 - frame navigated away
        return 0


REOPEN_JS = "([attr, labels]) => {" + _VIS + IS_REQ_JS + _LAB_JS + r"""
  for (const e of document.querySelectorAll('[' + attr + ']')) if (labels.includes(lab(e)[0].slice(0, 300))) e.removeAttribute(attr);
}"""


def reopen(scope, labels: list) -> None:
    """A question the adapter reported as open is never "handled", also when its control shows a value: the site may have
    put another choice there than the answer. The next pass compares it again instead of leaving it as it is."""
    try:
        scope.evaluate(REOPEN_JS, [SKIP_ATTR, [str(x)[:300] for x in labels if x]])
    except Exception:  # noqa: BLE001 - frame navigated away
        pass


def options(scope) -> list:
    try:
        return scope.evaluate(OPTIONS_JS)
    except Exception:  # noqa: BLE001
        return []


def click_option(scope, text: str) -> bool:
    try:
        if not scope.evaluate(TAG_OPTION_JS, text):
            return False
        scope.locator('[data-ajs-opt="1"]').first.click(timeout=4000)
        return True
    except Exception:  # noqa: BLE001
        return False


def first_match(opts: list, patterns: list):
    """First option matching the first pattern that matches any option (log-apply firstMatch)."""
    for src in patterns:
        try:
            rx = re.compile(src, re.I)
        except re.error:
            continue
        hit = next((o for o in opts if rx.search(o)), None)
        if hit:
            return hit
    return None


def desc(label: str, opts: list, required: bool, kind: str = "select") -> dict:
    """A field description in career_apply_js.COLLECT_JS's shape, so decide() reads it like any other field."""
    return {"kind": kind, "type": kind, "label": label, "name": "", "id": "", "autocomplete": "", "required": bool(required),
            "value": "", "checked": False, "maxlength": 0, "role": "", "i": "",
            "options": [{"text": o, "value": o, "placeholder": bool(PLACEHOLDER_RX.match(o))} for o in opts]}


def answer(label: str, opts: list, required: bool, F: dict, job: dict, ask=None, alt_labels=(), kind: str = "select"):
    """Index into opts that decide() picks for this question, or None (no guessing)."""
    for lab in (label, *alt_labels):
        act, val, _ = decide(desc(lab, opts, required, kind), F, job, ask)
        if act in ("select", "choose") and isinstance(val, int) and 0 <= val < len(opts):
            return val
    return None


def open_list(scope, loc, typed: str | None = None, enter: bool = False, wait_ms: int = 2500) -> list:
    """Open a listbox/combobox/prompt (optionally typing a search) and return its visible option texts."""
    escape(scope)
    loc.scroll_into_view_if_needed(timeout=4000)
    loc.click(timeout=6000)
    pause(scope, 300)
    if typed:
        kb = keyboard(scope)
        kb.type(str(typed), delay=40)
        if enter:
            kb.press("Enter")
    end = time.monotonic() + wait_ms / 1000
    opts = options(scope)
    while not opts and time.monotonic() < end:
        pause(scope, 200)
        opts = options(scope)
    if typed and opts:
        pause(scope, 300)  # search results settle after the first match renders
        opts = options(scope)
    return opts


def choose(scope, loc, label: str, required: bool, F: dict, job: dict, ask=None, typed: str | None = None, enter: bool = False,
           alt_labels=(), depth: int = 1, verify=None, missing_options=None) -> bool:
    """Open the widget, let decide() pick one of its options, click it. depth > 1 follows drill-down lists (Workday
    prompts: "Job Board" -> "LinkedIn"). verify() -> bool confirms the widget now holds a value."""
    try:
        opts = open_list(scope, loc, typed, enter)
        for _ in range(depth):
            if not opts:
                break
            if missing_options is not None:
                missing_options[label] = opts
            i = answer(label, opts, required, F, job, ask, alt_labels)
            if i is None or not click_option(scope, opts[i]):
                break
            pause(scope, 600)
            if verify is None or verify():
                return True
            opts = options(scope)
        escape(scope)
        return bool(verify and verify())
    except Exception:  # noqa: BLE001 - a widget that does not behave stays unanswered
        escape(scope)
        return False


def choose_pattern(scope, loc, patterns: list, verify=None) -> bool:
    """Same, with fixed option patterns for non-question widgets (Workday phone device type)."""
    try:
        pick = first_match(open_list(scope, loc), patterns)
        if pick and click_option(scope, pick):
            pause(scope, 500)
            return verify() if verify else True
        escape(scope)
        return False
    except Exception:  # noqa: BLE001
        escape(scope)
        return False


def city_patterns(F: dict) -> list:
    city, region = re.escape(F.get("city") or ""), re.escape(F.get("state") or "")
    pats = ([f"^{city}, {region}"] if region else []) + [f"^{city},", f"^{city}\\b"]
    return pats if city else []


def start_date_parts(F: dict, required: bool):
    """(year, month, day) the candidate can start: the recorded date, else for a required field what decide()
    derives from the notice period (an optional one stays empty).
    A page filler must know the same date as decide(), or a field counted as answerable is left empty."""
    import form_qa
    from career_apply_decide import _notice_start
    recorded = F.get("earliest_start_date")
    if recorded and not form_qa.is_past_date(str(recorded)):
        return iso_date_parts(recorded)
    return iso_date_parts(_notice_start(F)) if required else None


def iso_date_parts(val) -> tuple[str, str, str] | None:
    """(year, month, day) of a strict YYYY-MM-DD profile date; anything vague or invalid is None (never guessed)."""
    s = val.strip() if isinstance(val, str) else ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return None
    try:
        d = datetime.date.fromisoformat(s)
    except ValueError:
        return None
    return str(d.year).zfill(4), f"{d.month:02d}", f"{d.day:02d}"


def type_into(scope, loc, value: str) -> bool:
    """Click and type key by key (date sections and pickers react to keystrokes, not to fill())."""
    try:
        loc.click(timeout=6000)
        kb = keyboard(scope)
        kb.press("Control+A")
        kb.press("Backspace")
        kb.type(str(value), delay=40)
        return True
    except Exception:  # noqa: BLE001
        return False
