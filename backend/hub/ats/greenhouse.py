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
import time
import unicodedata
from urllib.parse import urlparse

from ats import kit
from career_apply_fields import PHONE_CODE_RX, intent, norm
from locale_options import _country as _locale_country, calling_code, match_locale_option

HAS_VALUE_JS = r"""e => {
  const c = e.closest('[class*=select__control i], [class*=select-shell i], [class*=select__container i], [class*=value-container i], [class*=valuecontainer i], [class*=-control]') || e.parentElement;
  const v = c && c.querySelector('[class*=single-value i], [class*=singlevalue i], [class*=multi-value i], [class*=multivalue i]');
  return !!(v && (v.innerText || v.textContent || '').trim());
}"""

SELECT_STATE_JS = r"""e => {
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const sel = e.selectedOptions && e.selectedOptions[0];
  const selText = sel ? txt(sel) : '';
  const hasValue = !!(sel && sel.value && !/^(select|choose|please|--|—|search)\b/i.test(selText));
  const options = [...e.options].map(o => {
    const text = txt(o);
    return {
      text,
      value: o.value || '',
      placeholder: !o.value || /^(select|choose|please|--|—|search)\b/i.test(text),
    };
  });
  return {hasValue, options};
}"""

ACTIVE_OPTION_JS = r"""e => {
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const aid = e.getAttribute('aria-activedescendant');
  if (aid) {
    const el = document.getElementById(aid);
    if (el) return txt(el);
  }
  const focused = document.querySelector('[role=option][aria-selected=true], [role=option][class*=focused i]');
  return focused ? txt(focused) : '';
}"""

_OTHER_OR_UNLISTED_RX = re.compile(r"^(?:other(?:\b.*)?|.*not listed.*|none of the above)$")
_LOADING_OPTION_RX = re.compile(r"^(?:loading|searching|type to search|no options|no results)\b", re.I)
_STOP_FIRST_WORDS = {"the", "a", "an", "of"}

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


def _fold_alnum(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    s = re.sub(r"['’]", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _option_text(opt) -> tuple[str, bool]:
    if isinstance(opt, dict):
        text = str(opt.get("text") or "").strip()
        return text, bool(opt.get("placeholder"))
    text = str(opt or "").strip()
    return text, False


def pick_combobox_option(options: list, value: str, *, is_city: bool = False, is_nationality: bool = False,
                         region: str = "") -> int | None:
    """Pick a unique matching option index from profile value, failing closed on ties or non-matches.

    Order:
    1. Exact match ignoring case and punctuation.
    2. Single option containing all value words (skipped for city questions so 'North Chicago' never matches 'Chicago').
    3. For city questions, single option starting with '<city>,' (ignoring case/punctuation); when several do, the one
       whose next part is the profile state (region), as kit.city_patterns did.
    Never picks 'Other' or 'Not listed' unless the profile value itself is 'Other'.
    """
    val = str(value or "").strip()
    val_folded = _fold_alnum(val)
    if not val_folded:
        return None
    val_words = set(val_folded.split())
    val_compact = val_folded.replace(" ", "")
    allow_other = val_folded == "other"

    candidates = []
    for idx, opt in enumerate(options or []):
        raw, is_placeholder = _option_text(opt)
        if not raw or is_placeholder or kit.PLACEHOLDER_RX.match(raw) or _LOADING_OPTION_RX.match(raw):
            continue
        folded = _fold_alnum(raw)
        if not folded:
            continue
        if _OTHER_OR_UNLISTED_RX.match(folded) and not (allow_other and folded == "other"):
            continue
        candidates.append((idx, raw, folded, set(folded.split())))

    if not candidates:
        return None

    exact = [idx for idx, _, folded, _ in candidates if folded == val_folded]
    if not exact:
        exact = [idx for idx, _, folded, _ in candidates if folded.replace(" ", "") == val_compact]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        return None

    if is_city:
        city_hits = []
        for idx, raw, _, _ in candidates:
            head, sep, rest = raw.partition(",")
            if sep == "," and _fold_alnum(head) == val_folded:
                city_hits.append((idx, rest))
        if len(city_hits) > 1 and _fold_alnum(region):
            city_hits = [(idx, rest) for idx, rest in city_hits if _fold_alnum(rest.split(",")[0]) == _fold_alnum(region)]
        return city_hits[0][0] if len(city_hits) == 1 else None

    val_iso = _locale_country(val) if is_nationality and len(val_words) == 1 else None
    contains = []
    for idx, raw, _, words in candidates:
        if not (val_words <= words):
            continue
        if is_nationality and len(val_words) == 1:
            opt_iso = _locale_country(raw)
            if opt_iso and opt_iso != val_iso:
                continue
        contains.append(idx)
    return contains[0] if len(contains) == 1 else None


def _search_queries(value: str) -> list[str]:
    """Queries to type into a searchable combobox, derived strictly from the profile value."""
    val = " ".join(str(value or "").split()).strip()
    if not val:
        return []
    tokens = val.split()
    first = re.sub(r"^[^\w]+|[^\w]+$", "", tokens[0])
    # Strip internal punctuation like "St." -> "St" if needed for substring filters.
    first_clean = re.sub(r"[^\w]+", "", tokens[0])
    if len(val) > 25 and first and first.lower() not in _STOP_FIRST_WORDS and first.lower() != val.lower():
        out = [first, val]
    else:
        out = [val]
        if first and first.lower() != val.lower():
            out.append(first)
    if first_clean and first_clean.lower() not in {q.lower() for q in out}:
        out.append(first_clean)
    return list(dict.fromkeys(out))


def _classify(w: dict) -> tuple[str | None, str | None]:
    d = {"kind": "select", "type": "select", "label": w["label"], "name": w["name"], "id": w["id"], "autocomplete": ""}
    it = intent(d)
    b = norm(" ".join([w["label"], w["name"], w["id"]]))
    if it == "phone" and PHONE_CODE_RX.search(b):
        return "phone_code", it
    if it == "city" or w["id"] == "candidate-location":
        return "city", "city"
    if it == "university" or re.match(r"school--", w["id"]):
        return "university", "university"
    if it == "country":
        return "country", "country"
    if it == "nationality":
        return "nationality", "nationality"
    if it == "branch":
        return "branch", "branch"
    return None, it


def _profile_value(field_kind: str, F: dict) -> str:
    key = {"city": "city", "university": "university", "country": "country",
           "nationality": "nationality", "branch": "branch"}.get(field_kind, "")
    return str(F.get(key) or "").strip() if key else ""


def _has_saved_qa(label: str, F: dict) -> bool:
    try:
        import form_qa
        return bool((F.get("qa") or {}).get(form_qa.answer_key(label)))
    except Exception:  # noqa: BLE001
        return False


def _valid_options(opts: list[str]) -> list[str]:
    return [o for o in opts if not _LOADING_OPTION_RX.match(o)]


def _clear_combo(scope, loc) -> None:
    try:
        if loc.input_value():
            loc.click(timeout=3000)
            kb = kit.keyboard(scope)
            kb.press("Control+A")
            kb.press("Backspace")
    except Exception:  # noqa: BLE001
        pass
    kit.escape(scope)


def _open_combo(scope, loc, typed: str | None = None, wait_ms: int = 3500) -> list[str]:
    kit.escape(scope)
    loc.scroll_into_view_if_needed(timeout=4000)
    loc.click(timeout=6000)
    if typed is not None:
        try:
            if loc.input_value():
                kb = kit.keyboard(scope)
                kb.press("Control+A")
                kb.press("Backspace")
        except Exception:  # noqa: BLE001
            pass
        kit.keyboard(scope).type(str(typed), delay=20)
        kit.pause(scope, 400)
    else:
        kit.pause(scope, 250)
    end = time.monotonic() + wait_ms / 1000
    opts = _valid_options(kit.options(scope))
    if not opts and typed is None:
        try:
            loc.press("ArrowDown")
            kit.pause(scope, 200)
            opts = _valid_options(kit.options(scope))
        except Exception:  # noqa: BLE001
            pass
    while not opts and time.monotonic() < end:
        kit.pause(scope, 150)
        opts = _valid_options(kit.options(scope))
    if typed is not None and opts:
        kit.pause(scope, 150)
        opts = _valid_options(kit.options(scope)) or opts
    return opts


def _select_combo_option(scope, loc, pick: str, opts: list[str]) -> bool:
    if kit.click_option(scope, pick):
        kit.pause(scope, 350)
        if _has_value(loc):
            return True
    # Fallback for Enter-only comboboxes, strictly verifying the highlighted option matches `pick`.
    try:
        remaining = _valid_options(kit.options(scope))
        kb = kit.keyboard(scope)
        if len(remaining) == 1 and remaining[0] == pick:
            kb.press("Enter")
            kit.pause(scope, 350)
            if _has_value(loc):
                return True
        elif remaining and pick in remaining:
            for _ in range(len(remaining)):
                kb.press("ArrowDown")
                kit.pause(scope, 50)
                if loc.evaluate(ACTIVE_OPTION_JS) == pick:
                    kb.press("Enter")
                    kit.pause(scope, 350)
                    break
    except Exception:  # noqa: BLE001
        pass
    return _has_value(loc)


def _match_profile_option(field_kind: str, opts: list, F: dict) -> int | None:
    if field_kind == "phone_code":
        country = str(F.get("country") or "").strip()
        code = calling_code(F.get("phone"), country)
        if not country and not code:
            return None
        answer = f"{country} (+{code})" if country and code else (country or f"+{code}")
        opt_dicts = [o if isinstance(o, dict) else {"text": o, "placeholder": bool(kit.PLACEHOLDER_RX.match(o))} for o in opts]
        handled, idx = match_locale_option(opt_dicts, answer)
        return idx if handled else None

    val = _profile_value(field_kind, F)
    if not val:
        return None
    idx = pick_combobox_option(opts, val, is_city=(field_kind == "city"), is_nationality=(field_kind == "nationality"),
                               region=str(F.get("state") or "") if field_kind == "city" else "")
    if idx is None and field_kind == "country":
        opt_dicts = [o if isinstance(o, dict) else {"text": o, "placeholder": bool(kit.PLACEHOLDER_RX.match(o))} for o in opts]
        handled, loc_idx = match_locale_option(opt_dicts, val)
        if handled:
            idx = loc_idx
    return idx


def _answer_searchable_combo(scope, loc, field_kind: str, F: dict) -> bool:
    if field_kind == "phone_code":
        country = str(F.get("country") or "").strip()
        code = calling_code(F.get("phone"), country)
        queries = [q for q in (country, f"+{code}" if code else "") if q]
    else:
        queries = _search_queries(_profile_value(field_kind, F))

    if not queries:
        return False

    for q in queries:
        try:
            opts = _open_combo(scope, loc, typed=q)
            if not opts:
                continue
            idx = _match_profile_option(field_kind, opts, F)
            if idx is not None and _select_combo_option(scope, loc, opts[idx], opts):
                return True
        except Exception:  # noqa: BLE001
            pass
    _clear_combo(scope, loc)
    return False


def _answer_decide_combo(scope, loc, w: dict, F: dict, job: dict, ask, alt_labels: tuple) -> bool:
    try:
        opts = _open_combo(scope, loc, typed=None)
        if not opts:
            _clear_combo(scope, loc)
            return False
        idx = kit.answer(w["label"], opts, w["required"], F, job, ask, alt_labels=alt_labels)
        if idx is not None and _select_combo_option(scope, loc, opts[idx], opts):
            return True
    except Exception:  # noqa: BLE001
        pass
    _clear_combo(scope, loc)
    return False


def prepare(kind, scope, F: dict, job: dict, ask=None) -> list:
    missing = []
    for w in kit.widgets(scope, 'input[role=combobox]'):
        if w["id"].startswith("iti"):  # the phone flag picker: leave the default country code
            continue
        loc = kit.at(scope, w)
        if _has_value(loc):
            kit.mark(loc)
            continue
        field_kind, it = _classify(w)
        ok = False
        if field_kind is not None:
            ok = _answer_searchable_combo(scope, loc, field_kind, F)
            if not ok and _has_saved_qa(w["label"], F):
                ok = _answer_decide_combo(scope, loc, w, F, job, ask, ())
        else:
            alt = ("Highest education level",) if (it == "degree" or w["id"].startswith("degree--")) else ()
            ok = _answer_decide_combo(scope, loc, w, F, job, ask, alt)
        kit.mark(loc)
        if not ok and w["required"]:
            missing.append(w["label"])

    for w in kit.widgets(scope, 'select'):
        loc = kit.at(scope, w)
        try:
            state = loc.evaluate(SELECT_STATE_JS)
        except Exception:  # noqa: BLE001
            continue
        if state.get("hasValue"):
            kit.mark(loc)
            continue
        field_kind, _ = _classify(w)
        if field_kind is None or _has_saved_qa(w["label"], F):
            continue
        ok = False
        idx = _match_profile_option(field_kind, state.get("options") or [], F)
        if idx is not None:
            try:
                loc.select_option(index=idx, timeout=4000)
                ok = bool(loc.evaluate(SELECT_STATE_JS).get("hasValue"))
            except Exception:  # noqa: BLE001
                ok = False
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
    if not code:
        return False
    boxes = page.locator("[data-ajs-code]")
    if len(lengths) > 1 and len(lengths) >= len(code):
        for i, ch in enumerate(code):
            boxes.nth(i).fill(ch, timeout=6000)
    else:
        boxes.first.fill(code, timeout=6000)
    submit = [b for b in cb._buttons(page) if not b["disabled"] and cb._button_match(b, SUBMIT_RX) and b["tag"] != "a"]
    if len(submit) != 1:
        return False
    cb._click_button(page, submit[0])
    return True
