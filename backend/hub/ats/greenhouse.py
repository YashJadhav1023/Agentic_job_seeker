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
from locale_options import _country as _locale_country, calling_code, match_locale_option, search_terms

SELECTED_VALUE_JS = r"""e => {
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const c = e.closest('[class*=select__control i], [class*=select-shell i], [class*=select__container i], [class*=value-container i], [class*=valuecontainer i], [class*=-control]') || e.parentElement;
  const v = c && c.querySelector('[class*=single-value i], [class*=singlevalue i], [class*=multi-value i], [class*=multivalue i]');
  return v ? txt(v) : '';
}"""

SELECT_STATE_JS = r"""e => {
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const isPh = (v, t) => !v || v === '-1' || !t || /^(?:(?:select|choose|please|search)\b|[-—–]+(?:\s|$|[^0-9])|-1$)/i.test(t);
  const sel = e.selectedOptions && e.selectedOptions[0];
  const selText = sel ? txt(sel) : '';
  const selValue = sel ? (sel.value || '') : '';
  const hasValue = !!(sel && !isPh(selValue, selText));
  const options = [...e.options].map(o => {
    const text = txt(o);
    const value = o.value || '';
    return {text, value, placeholder: isPh(value, text)};
  });
  return {hasValue, selectedIndex: e.selectedIndex, selectedText: selText, selectedValue: selValue, options};
}"""

COMBO_READY_JS = r"""e => {
  if (!e || e.tagName !== 'INPUT' || e.getAttribute('role') !== 'combobox' || e.disabled || e.readOnly) return false;
  if (document.activeElement !== e) return false;
  const vis = n => !!n && !!(n.offsetWidth || n.offsetHeight || n.getClientRects().length)
    && !n.closest('[hidden],[aria-hidden=true],[inert]') && getComputedStyle(n).visibility !== 'hidden';
  const hasKnownCtrl = !!(e.closest('[class*=select__control i], [class*=select-shell i], [class*=select__container i], [class*=value-container i], [class*=valuecontainer i], [class*=-control]')
    || e.getAttribute('aria-expanded') === 'true'
    || e.hasAttribute('aria-controls') || e.hasAttribute('aria-owns') || e.hasAttribute('aria-autocomplete'));
  if (!hasKnownCtrl) return false;
  const ctrlId = e.getAttribute('aria-controls') || e.getAttribute('aria-owns');
  if (ctrlId) {
    const lb = document.getElementById(ctrlId);
    if (lb) return vis(lb) && !![...lb.querySelectorAll('[role=option]')].some(vis);
  }
  return !![...document.querySelectorAll('[role=listbox]')].find(lb => vis(lb) && [...lb.querySelectorAll('[role=option]')].some(vis));
}"""

ACTIVE_OPTION_JS = r"""e => {
  if (!e || document.activeElement !== e) return '';
  const vis = n => !!n && !!(n.offsetWidth || n.offsetHeight || n.getClientRects().length)
    && !n.closest('[hidden],[aria-hidden=true],[inert]') && getComputedStyle(n).visibility !== 'hidden';
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const aid = e.getAttribute('aria-activedescendant');
  if (aid) {
    const el = document.getElementById(aid);
    const opt = el && (el.getAttribute('role') === 'option' ? el : el.closest('[role=option]'));
    if (opt && vis(opt)) return txt(opt);
  }
  const focused = [...document.querySelectorAll('[role=listbox] [role=option][aria-selected=true], [role=listbox] [role=option][class*=focused i]')].filter(vis);
  return focused.length === 1 ? txt(focused[0]) : '';
}"""

_PLACEHOLDER_RX = re.compile(r"^(?:(?:select|choose|please|search)\b|[-—–]+(?:\s|$|[^0-9])|-1$)", re.I)
_OTHER_OR_UNLISTED_RX = re.compile(r"^(?:other(?:\b.*)?|.*not listed.*|none of the above)$")
_LOADING_OPTION_RX = re.compile(r"^(?:loading|searching|type to search|no options|no results)\b", re.I)
_STOP_FIRST_WORDS = {"the", "a", "an", "of"}
_EQUIV_STOP_WORDS = {"the", "of", "at", "in", "and", "for", "on"}
_SCHOOL_ALIAS_GROUPS = [
    {"mit", "massachusetts institute technology"},
    {"nyu", "new york university"},
    {"cmu", "carnegie mellon university"},
    {"ucla", "university california los angeles"},
    {"uc berkeley", "university california berkeley"},
    {"ucsd", "university california san diego"},
    {"usc", "university southern california"},
    {"uiuc", "university illinois urbana champaign"},
    {"ut austin", "university texas austin"},
    {"caltech", "california institute technology"},
    {"georgia tech", "georgia institute technology"},
    {"eth zurich", "swiss federal institute technology zurich"},
]
_SCHOOL_ALIASES = {alias: frozenset(group) for group in _SCHOOL_ALIAS_GROUPS for alias in group}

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


def _is_placeholder(text: str, value: str | None = None) -> bool:
    t = str(text or "").strip()
    if not t:
        return True
    if value is not None:
        v = str(value).strip()
        if not v or v == "-1":
            return True
    return bool(_PLACEHOLDER_RX.match(t))


def _selected_value(loc) -> str:
    try:
        val = str(loc.evaluate(SELECTED_VALUE_JS) or "").strip()
        return "" if _is_placeholder(val) else val
    except Exception:  # noqa: BLE001
        return ""


def _has_value(loc) -> bool:
    return bool(_selected_value(loc))


def _matches_selected(loc, pick: str) -> bool:
    sel = _selected_value(loc)
    if not sel:
        return False
    if sel == pick or _fold_alnum(sel) == _fold_alnum(pick):
        return True
    handled, idx = match_locale_option([{"text": sel, "placeholder": False}], pick)
    return handled and idx == 0


def _fold_alnum(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).casefold()
    s = re.sub(r"['’]", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _equiv_key(s: str) -> str:
    return " ".join(w for w in _fold_alnum(s).split() if w not in _EQUIV_STOP_WORDS)


def _country_matches(opt_country: str, profile_country: str) -> bool:
    a, b = _locale_country(opt_country), _locale_country(profile_country)
    if a and b:
        return a == b
    return _fold_alnum(opt_country) == _fold_alnum(profile_country)


def _state_matches(opt_state: str, profile_state: str) -> bool:
    a, b = _fold_alnum(opt_state), _fold_alnum(profile_state)
    if not a or not b:
        return False
    if a == b:
        return True
    # Do not treat a 2-letter state abbreviation as resolving or contradicting a full state name.
    return (len(a) == 2) != (len(b) == 2)


def _state_code_name(code: str, country: str) -> str:
    """The state a two-letter code names in the profile's country ('CA' in the US is California), or ''."""
    from career_resolve import _US_STATES
    from posting_identity import _STATE_ABBR
    table = {"US": _US_STATES, "IN": _STATE_ABBR}.get(_locale_country(country) or "", {})
    return table.get(code.lower(), "") if len(code) == 2 else ""


def _city_matches_components(raw: str, region: str, country: str) -> bool:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    rest = parts[1:]
    if not rest:
        return True
    if len(rest) >= 2:
        if country and not _country_matches(rest[-1], country):
            return False
        if region and not any(_state_matches(st, region) for st in rest[:-1]):
            return False
        return True
    p1 = rest[0]
    state_name = _state_code_name(p1, country) if country and region else ""
    if state_name:
        # 'Los Angeles, CA' or 'Pune, MH': a state code of the profile's own country, not a country code. With no
        # profile state the code cannot be told from a country (CA is also Canada), so the rules below apply.
        return _fold_alnum(region) in (_fold_alnum(state_name), p1.lower())
    p1_iso = _locale_country(p1)
    state_ok = bool(region and _state_matches(p1, region))
    country_ok = bool(country and _country_matches(p1, country))
    if country:
        if p1_iso and p1.lower() != "georgia" and (len(p1) > 2 or _fold_alnum(region) != p1.lower()):
            return country_ok
        if region and not state_ok:
            return False
        return True
    if region:
        if p1_iso and p1.lower() != "georgia" and len(p1) > 2:
            return True
        return state_ok
    return True


def _option_text(opt) -> tuple[str, bool]:
    if isinstance(opt, dict):
        text = str(opt.get("text") or "").strip()
        value = opt.get("value")
        return text, bool(opt.get("placeholder")) or _is_placeholder(text, value)
    text = str(opt or "").strip()
    return text, _is_placeholder(text)


def pick_combobox_option(options: list, value: str, *, is_city: bool = False, is_nationality: bool = False,
                         is_branch: bool = False, region: str = "", country: str = "") -> int | None:
    """Pick a unique matching option index from profile value, failing closed on ties or non-matches.

    Order:
    1. Exact match ignoring case and punctuation.
    2. For city questions, single option starting with '<city>,' whose state/country components do not contradict
       the profile's region or country.
    3. Equivalent name (ignoring articles/connectors) or explicit school alias; never a superset name merely
       containing the same words (e.g. 'University of York' != 'State University of New York').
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
        if not raw or is_placeholder or _LOADING_OPTION_RX.match(raw):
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
            head, sep, _ = raw.partition(",")
            if sep == "," and _fold_alnum(head) == val_folded and _city_matches_components(raw, region, country):
                city_hits.append(idx)
        return city_hits[0] if len(city_hits) == 1 else None

    val_equiv = _equiv_key(val)
    if val_equiv:
        alias_set = _SCHOOL_ALIASES.get(val_equiv, frozenset())
        equiv_hits = []
        for idx, raw, _, _ in candidates:
            opt_equiv = _equiv_key(raw)
            if opt_equiv == val_equiv or (alias_set and opt_equiv in alias_set):
                equiv_hits.append(idx)
        if len(equiv_hits) == 1:
            return equiv_hits[0]
        if len(equiv_hits) > 1:
            return None

    if is_branch:
        contains = [idx for idx, _, _, words in candidates if val_words <= words]
        return contains[0] if len(contains) == 1 else None

    return None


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


def _saved_qa(label: str, F: dict) -> str:
    try:
        import form_qa
        return str((F.get("qa") or {}).get(form_qa.answer_key(label)) or "")
    except Exception:  # noqa: BLE001
        return ""


def _has_saved_qa(label: str, F: dict) -> bool:
    return bool(_saved_qa(label, F))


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


def _press_combo_enter(scope, loc) -> None:
    """Press Enter on an active combobox while preventing implicit HTML form submission."""
    guard = r"""() => {
      if (window.__ajsEnterGuard) return;
      const onKey = e => { if (e.key === 'Enter' && !e.defaultPrevented) e.preventDefault(); };
      const onSubmit = e => { e.preventDefault(); e.stopImmediatePropagation(); };
      window.addEventListener('keydown', onKey, false);
      window.addEventListener('submit', onSubmit, true);
      window.__ajsEnterGuard = () => {
        window.removeEventListener('keydown', onKey, false);
        window.removeEventListener('submit', onSubmit, true);
        delete window.__ajsEnterGuard;
      };
    }"""
    scope.evaluate(guard)
    try:
        loc.press("Enter", timeout=3000)
    finally:
        try:
            scope.evaluate("() => { if (window.__ajsEnterGuard) window.__ajsEnterGuard(); }")
        except Exception:  # noqa: BLE001
            pass


def _select_combo_option(scope, loc, pick: str, opts: list[str]) -> bool:
    if kit.click_option(scope, pick):
        kit.pause(scope, 350)
        if _matches_selected(loc, pick):
            return True
    # Keyboard fallback only when the widget is a focused searchable combobox with an active listbox and `pick` highlighted.
    try:
        if not loc.evaluate(COMBO_READY_JS):
            return _matches_selected(loc, pick)
        remaining = _valid_options(kit.options(scope))
        if not remaining or pick not in remaining:
            return _matches_selected(loc, pick)
        if loc.evaluate(ACTIVE_OPTION_JS) == pick:
            _press_combo_enter(scope, loc)
            kit.pause(scope, 350)
            return _matches_selected(loc, pick)
        for _ in range(len(remaining)):
            loc.press("ArrowDown", timeout=3000)
            kit.pause(scope, 50)
            if loc.evaluate(ACTIVE_OPTION_JS) == pick:
                _press_combo_enter(scope, loc)
                kit.pause(scope, 350)
                break
    except Exception:  # noqa: BLE001
        pass
    return _matches_selected(loc, pick)


def _phone_code_answer(F: dict) -> tuple[str, list[str]]:
    country = str(F.get("country") or "").strip()
    phone = str(F.get("phone") or "").strip()
    code = calling_code(phone, country)
    if not country and not code:
        return "", []
    country_code = calling_code("", country) if country else None
    use_country = bool(country and (not code or not country_code or country_code == code))
    answer = f"{country} (+{code})" if use_country and code else (country if use_country else f"+{code}")
    if use_country:
        queries = [q for q in (country, f"+{code}" if code else "", code or "") if q]
    else:
        queries = [q for q in (f"+{code}" if code else "", code or "") if q]
        if code:
            for t in search_terms(f"+{code}", phone=True):
                if t not in queries:
                    queries.append(t)
                    if len(queries) >= 4:
                        break
    return answer, queries


def _match_profile_option(field_kind: str, opts: list, F: dict) -> int | None:
    if field_kind == "phone_code":
        answer, _ = _phone_code_answer(F)
        if not answer:
            return None
        opt_dicts = [o if isinstance(o, dict) else {"text": o, "placeholder": _is_placeholder(o)} for o in opts]
        handled, idx = match_locale_option(opt_dicts, answer)
        return idx if handled else None

    val = _profile_value(field_kind, F)
    if not val:
        return None
    if field_kind == "country":
        opt_dicts = [o if isinstance(o, dict) else {"text": o, "placeholder": _is_placeholder(o)} for o in opts]
        handled, loc_idx = match_locale_option(opt_dicts, val)
        if handled:
            return loc_idx
    return pick_combobox_option(
        opts,
        val,
        is_city=(field_kind == "city"),
        is_nationality=(field_kind == "nationality"),
        is_branch=(field_kind == "branch"),
        region=str(F.get("state") or "") if field_kind == "city" else "",
        country=str(F.get("country") or "") if field_kind == "city" else "",
    )


def _answer_desc(w: dict, opts: list, F: dict, job: dict, ask, alt_labels: tuple = ()) -> int | None:
    from career_apply_decide import decide
    desc_opts = [
        {"text": o["text"], "value": o["value"], "placeholder": bool(o.get("placeholder")) or _is_placeholder(o.get("text"), o.get("value"))}
        if isinstance(o, dict) else
        {"text": str(o), "value": str(o), "placeholder": _is_placeholder(str(o))}
        for o in opts
    ]
    base = {"kind": "select", "type": "select", "name": w.get("name", ""), "id": w.get("id", ""),
            "autocomplete": "", "required": bool(w.get("required")), "value": "", "checked": False,
            "maxlength": 0, "role": "", "i": "", "options": desc_opts}
    for lab in (w.get("label", ""), *alt_labels):
        act, val, _ = decide(dict(base, label=lab), F, job, ask)
        if act in ("select", "choose") and isinstance(val, int) and 0 <= val < len(opts):
            return val
    return None


def _needs_school_other(field_kind: str | None, F: dict, required: bool, label: str = "") -> bool:
    """True when a required School field may fall back to 'Other' without overriding a saved answer."""
    if field_kind != "university" or not required:
        return False
    saved = _saved_qa(label, F) if label else ""
    if saved:
        return " ".join(saved.casefold().split()) == "other"
    return bool(_profile_value("university", F))


def _match_school_other(field_kind: str | None, opts: list, F: dict, required: bool, label: str = "") -> int | None:
    """Fall back to 'Other' for a required School field when the owner's school is not listed."""
    if _needs_school_other(field_kind, F, required, label):
        return pick_combobox_option(opts, "Other")
    return None


def _pick_school_other_combo(scope, loc) -> bool:
    """Search and select 'Other' in a School combobox when the profile's school is absent."""
    try:
        opts = _open_combo(scope, loc, typed="Other")
        idx = pick_combobox_option(opts, "Other") if opts else None
        if idx is not None and _select_combo_option(scope, loc, opts[idx], opts):
            return True
    except Exception:  # noqa: BLE001
        pass
    _clear_combo(scope, loc)
    return False


def _answer_searchable_combo(scope, loc, field_kind: str, F: dict) -> bool:
    if field_kind == "phone_code":
        _, queries = _phone_code_answer(F)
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
        idx = _answer_desc(w, opts, F, job, ask, alt_labels)
        if idx is not None and _select_combo_option(scope, loc, opts[idx], opts):
            return True
    except Exception:  # noqa: BLE001
        pass
    _clear_combo(scope, loc)
    return False


def _validate_preselected_combo(scope, loc, w: dict, field_kind: str | None, cur_val: str,
                                F: dict, job: dict, ask, alt_labels: tuple) -> tuple[bool, bool]:
    """Validate an existing combobox selection against profile/QA. -> (handled, ok)."""
    if field_kind is not None and not _has_saved_qa(w["label"], F):
        if _match_profile_option(field_kind, [cur_val], F) == 0:
            return True, True
        return False, False
    try:
        opts = _open_combo(scope, loc, typed=None)
    except Exception:  # noqa: BLE001
        opts = []
    if opts:
        idx = _answer_desc(w, opts, F, job, ask, alt_labels)
        if idx is not None:
            if _fold_alnum(opts[idx]) == _fold_alnum(cur_val):
                kit.escape(scope)
                return True, True
            ok = _select_combo_option(scope, loc, opts[idx], opts)
            if not ok:
                _clear_combo(scope, loc)
            return True, ok
        _clear_combo(scope, loc)
        return True, False
    if _answer_desc(w, [cur_val], F, job, ask, alt_labels) == 0:
        return True, True
    return False, False


def _select_native_option(loc, idx: int, expected_text: str, *, expect_placeholder: bool = False) -> bool:
    try:
        loc.select_option(index=idx, timeout=4000)
        after = loc.evaluate(SELECT_STATE_JS)
        if expect_placeholder:
            return not after.get("hasValue")
        return bool(after.get("hasValue")) and (
            after.get("selectedIndex") == idx or _fold_alnum(after.get("selectedText")) == _fold_alnum(expected_text)
        )
    except Exception:  # noqa: BLE001
        return False


def prepare(kind, scope, F: dict, job: dict, ask=None) -> list:
    if not job.get("page_text"):
        try:
            body_text = scope.evaluate("() => document.body ? document.body.innerText : ''")
            if body_text:
                job = dict(job, page_text=body_text)
        except Exception:  # noqa: BLE001
            pass
    missing = []
    for w in kit.widgets(scope, 'input[role=combobox]'):
        if w["id"].startswith("iti"):  # the phone flag picker: leave the default country code
            continue
        loc = kit.at(scope, w)
        field_kind, it = _classify(w)
        alt = ("Highest education level",) if (it == "degree" or w["id"].startswith("degree--")) else ()
        cur_val = _selected_value(loc)
        ok = False
        handled = False
        if cur_val:
            handled, ok = _validate_preselected_combo(scope, loc, w, field_kind, cur_val, F, job, ask, alt)
        if not handled:
            if field_kind is not None:
                ok = _answer_searchable_combo(scope, loc, field_kind, F)
                if not ok and _has_saved_qa(w["label"], F):
                    ok = _answer_decide_combo(scope, loc, w, F, job, ask, ())
                if not ok and _needs_school_other(field_kind, F, w["required"], w["label"]):
                    ok = _pick_school_other_combo(scope, loc)
            else:
                ok = _answer_decide_combo(scope, loc, w, F, job, ask, alt)
            if not ok and cur_val:
                _clear_combo(scope, loc)
        kit.mark(loc)
        if not ok and w["required"]:
            missing.append(w["label"])

    for w in kit.widgets(scope, 'select'):
        loc = kit.at(scope, w)
        try:
            state = loc.evaluate(SELECT_STATE_JS)
        except Exception:  # noqa: BLE001
            continue
        opts = state.get("options") or []
        field_kind, _ = _classify(w)
        use_profile_matcher = field_kind is not None and not _has_saved_qa(w["label"], F)
        if state.get("hasValue"):
            sel_idx = state.get("selectedIndex")
            sel_text = str(state.get("selectedText") or "").strip()
            idx = _match_profile_option(field_kind, opts, F) if use_profile_matcher else _answer_desc(w, opts, F, job, ask)
            if idx is None:
                idx = _match_school_other(field_kind, opts, F, w["required"], w["label"])
            if idx is not None and (idx == sel_idx or _fold_alnum(opts[idx]["text"]) == _fold_alnum(sel_text)):
                kit.mark(loc)
                continue
            ok = False
            if idx is not None:
                ok = _select_native_option(loc, idx, opts[idx]["text"])
                kit.mark(loc)
                if not ok and w["required"]:
                    missing.append(w["label"])
                continue
            ph_idx = next((i for i, o in enumerate(opts) if o.get("placeholder")), None)
            if ph_idx is not None:
                _select_native_option(loc, ph_idx, opts[ph_idx]["text"], expect_placeholder=True)
                if use_profile_matcher:
                    kit.mark(loc)
                    if w["required"]:
                        missing.append(w["label"])
            else:
                kit.mark(loc)
                if w["required"]:
                    missing.append(w["label"])
            continue
        if not use_profile_matcher:
            # Handle sentinel placeholders (like value="-1") that the generic collector would treat as prefilled.
            if state.get("selectedValue"):
                idx = _answer_desc(w, opts, F, job, ask)
                if idx is None:
                    idx = _match_school_other(field_kind, opts, F, w["required"], w["label"])
                if idx is not None:
                    ok = _select_native_option(loc, idx, opts[idx]["text"])
                    kit.mark(loc)
                    if not ok and w["required"]:
                        missing.append(w["label"])
                    continue
                empty_ph = next((i for i, o in enumerate(opts) if not o.get("value")), None)
                if empty_ph is not None:
                    _select_native_option(loc, empty_ph, opts[empty_ph]["text"], expect_placeholder=True)
                    continue
                kit.mark(loc)
                if w["required"]:
                    missing.append(w["label"])
            continue
        ok = False
        idx = _match_profile_option(field_kind, opts, F)
        if idx is None:
            idx = _match_school_other(field_kind, opts, F, w["required"], w["label"])
        if idx is not None:
            ok = _select_native_option(loc, idx, opts[idx]["text"])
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
