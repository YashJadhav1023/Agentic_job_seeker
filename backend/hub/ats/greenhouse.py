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

import form_qa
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
  const ids = ((e.getAttribute('aria-controls') || '') + ' ' + (e.getAttribute('aria-owns') || '')).split(/\s+/).filter(Boolean);
  // A box that names its lists is answered by those alone, never by another list that happens to be open.
  const lists = ids.length ? ids.map(id => document.getElementById(id)).filter(Boolean) : [...document.querySelectorAll('[role=listbox]')];
  return lists.some(lb => vis(lb) && [...lb.querySelectorAll('[role=option]')].some(vis));
}"""

ACTIVE_OPTION_JS = r"""e => {
  if (!e || document.activeElement !== e) return '';
  const vis = n => !!n && !!(n.offsetWidth || n.offsetHeight || n.getClientRects().length)
    && !n.closest('[hidden],[aria-hidden=true],[inert]') && getComputedStyle(n).visibility !== 'hidden';
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const ids = ((e.getAttribute('aria-controls') || '') + ' ' + (e.getAttribute('aria-owns') || '')).split(/\s+/).filter(Boolean);
  const lists = ids.length ? ids.map(id => document.getElementById(id)).filter(Boolean) : [...document.querySelectorAll('[role=listbox]')];
  const aid = e.getAttribute('aria-activedescendant');
  if (aid) {
    const el = document.getElementById(aid);
    const opt = el && (el.getAttribute('role') === 'option' ? el : el.closest('[role=option]'));
    if (opt && vis(opt) && (!ids.length || lists.some(l => l.contains(opt)))) return txt(opt);
  }
  const focused = [...new Set(lists.flatMap(l => [...l.querySelectorAll('[role=option][aria-selected=true], [role=option][class*=focused i]')]))].filter(vis);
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
  const asks = /security code|verification code|code de (?:sécurité|vérification)|código de (?:seguridad|segurança|verificación|verificação)|sicherheitscode|bestätigungscode|codice di (?:sicurezza|verifica)|(?:beveiligings|verificatie)code|セキュリティコード|認証コード|验证码|安全码|보안 코드|인증 코드/i;
  if (!asks.test(document.body ? document.body.innerText : '')) return [];
  const other = /zip|postal|post code|postale|fiscale|plz|postleitzahl|codice[\s_-]*postale|code[\s_-]*postal|c[oó]digo[\s_-]*postal|(?<![a-z])cap(?![a-z])|promo|coupon|referr|invite|country|area|phone/i;
  const attrs = e => e.id + ' ' + (e.name || '') + ' ' + (e.getAttribute('aria-label') || '');
  const ins = [...document.querySelectorAll('input')].filter(e => vis(e) && !['hidden', 'checkbox', 'radio', 'file', 'submit'].includes(e.type)
    && !other.test(attrs(e)) && (/security|code|código|codice/i.test(attrs(e)) || asks.test(attrs(e)) || e.maxLength === 1));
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
    if sel == pick or _same_folded(sel, pick):
        return True
    handled, idx = match_locale_option([{"text": sel, "placeholder": False}], pick)
    return handled and idx == 0


def _fold_alnum(s: str) -> str:
    """Letters and digits of every script, and the signs that tell choices apart: "C++", "C#", "B2/C1"."""
    out, base = [], ""
    for c in unicodedata.normalize("NFKD", str(s or "")).casefold():
        kind = unicodedata.category(c)[0]
        if kind == "M":
            if not base.isascii():  # an accent on a Latin letter is ignored; in other scripts the mark is part of the letter
                out.append(c)
            continue
        base = c
        if c not in "'’":
            out.append("-" if c in "–—" else c if kind in "LN" or c in "+#/-" else " ")
    text = re.sub(r"(?<![^\W_])[-/]|[-/](?![^\W_])", " ", "".join(out))  # a dash or slash counts only inside a word
    return unicodedata.normalize("NFC", " ".join(text.split()))


def _same_folded(a: str, b: str) -> bool:
    folded = _fold_alnum(a)
    return bool(folded) and folded == _fold_alnum(b)


def _equiv_key(s: str) -> str:
    words = re.sub(r"(?<=[^\W\d_]{3})[-/](?=[^\W\d_]{3})", " ", _fold_alnum(s)).split()
    return " ".join(w for w in words if w not in _EQUIV_STOP_WORDS)


def _country_matches(opt_country: str, profile_country: str) -> bool:
    a, b = _locale_country(opt_country), _locale_country(profile_country)
    if a and b:
        return a == b
    return _same_folded(opt_country, profile_country)


_AU_STATES = {"nsw": "new south wales", "vic": "victoria", "qld": "queensland", "wa": "western australia", "sa": "south australia",
              "tas": "tasmania", "act": "australian capital territory", "nt": "northern territory"}
_CA_PROVINCES = {"ab": "alberta", "bc": "british columbia", "mb": "manitoba", "nb": "new brunswick", "nl": "newfoundland and labrador",
                 "ns": "nova scotia", "nt": "northwest territories", "nu": "nunavut", "on": "ontario", "pe": "prince edward island",
                 "qc": "quebec", "sk": "saskatchewan", "yt": "yukon"}


def _region_tables(country: str) -> list[dict]:
    """The code tables that may read a region of this country; all of them when the country is not known."""
    from career_resolve import _US_STATES
    from posting_identity import _STATE_ABBR
    tables = {"US": _US_STATES, "IN": _STATE_ABBR, "AU": _AU_STATES, "CA": _CA_PROVINCES}
    iso = _locale_country(country) if country else None
    return list(tables.values()) if not iso else [tables[iso]] if iso in tables else []


def _state_matches(opt_state: str, profile_state: str, country: str = "") -> bool:
    a, b = _fold_alnum(opt_state), _fold_alnum(profile_state)
    if not a or not b:
        return False
    if a == b:
        return True
    tables = _region_tables(country)
    names = [{t[x] for t in tables if x in t} or {x} for x in (a, b)]  # "ME" is Maine and nothing else
    return bool(names[0] & names[1])


def _state_code_name(code: str, country: str) -> str:
    """The state a two- or three-letter code names in the profile's country ('CA' in the US is California), or ''."""
    tables = _region_tables(country) if country and _locale_country(country) else []
    return tables[0].get(code.lower(), "") if tables else ""


def _city_matches_components(raw: str, region: str, country: str) -> bool:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    rest = parts[1:]
    if not rest:
        return True
    if len(rest) >= 2:
        if country and not _country_matches(rest[-1], country):
            return False
        if region and not any(_state_matches(st, region, country or rest[-1]) for st in rest[:-1]):
            return False
        return True
    p1 = rest[0]
    state_name = _state_code_name(p1, country) if country and region else ""
    if state_name:
        # 'Los Angeles, CA' or 'Pune, MH': a state code of the profile's own country, not a country code. With no
        # profile state the code cannot be told from a country (CA is also Canada), so the rules below apply.
        return _state_matches(p1, region, country)
    p1_iso = _locale_country(p1)
    state_ok = bool(region and _state_matches(p1, region, country))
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


_END_YEAR_LABEL_RX = re.compile(r"\bend\s*(?:date\s*[-–—(/]?\s*)?year\b", re.I)
_END_YEAR_ID_RX = re.compile(r"(?:^|[-_\[])end[-_]?year(?:$|[-_\]])|\[end_date\]\[year\]", re.I)
_NON_END_YEAR_RX = re.compile(r"\b(?:start|month|day)\b", re.I)

IN_EDUCATION_BLOCK_JS = r"""e => {
  const txt = n => ((n && (n.innerText || n.textContent)) || '').replace(/\s+/g, ' ').trim();
  const EMP_ATTR = /employ|work[-_ ]?(?:experience|history)|job[-_ ]?history/i;
  const EDU_ATTR = /educat|schooling|academic/i;
  const EMP_HEAD = /\b(?:employment(?:\s+history)?|work\s+experience|work\s+history|career\s+history|job\s+history|professional\s+experience|previous\s+employment)\b|^\s*experience\s*$/i;
  const EDU_HEAD = /\b(?:education(?:\s+history)?|academic(?:\s+background|history)?|qualifications?|schooling)\b/i;
  const DATE_LEGEND = /^(?:start|end)\s*date\b/i;
  const EDU_FIELD = /^(?:school(?:\s+(?:or\s+university|name))?|university|college|degree|discipline|major|field\s+of\s+study)\b|^(?:school|degree|discipline)--|educations?_attributes/i;
  const EMP_FIELD = /^(?:company(?:\s+name)?|employer(?:\s+name)?|job\s+title|title|role|position)\b|^(?:company|company-name|employer|title|job-title)--|employments?_attributes/i;
  const fieldMeta = f => {
    let flab = '';
    if (f.id) { const l = document.querySelector('label[for="' + CSS.escape(f.id) + '"]'); if (l) flab = txt(l); }
    return [flab, f.id || '', f.name || '', f.getAttribute('aria-label') || ''].join(' ').trim();
  };
  const own = (e.id || '') + ' ' + (e.name || '') + ' ' + (e.getAttribute('aria-label') || '');
  if (EMP_ATTR.test(own)) return false;
  if (EDU_ATTR.test(own)) return true;

  let cur = e.parentElement;
  while (cur && cur !== document.body && cur !== document.documentElement) {
    if (cur.tagName === 'FORM' || cur.id === 'app') break;
    const attrs = [cur.id || '', typeof cur.className === 'string' ? cur.className : '',
      cur.getAttribute('aria-label') || '', cur.getAttribute('data-testid') || ''].join(' ');
    const heads = [...cur.querySelectorAll('h2, h3, h4, h5, h6, legend, [role=heading]')].map(txt).filter(t => t && !DATE_LEGEND.test(t));
    const hasEmp = EMP_ATTR.test(attrs) || heads.some(h => EMP_HEAD.test(h));
    const hasEdu = EDU_ATTR.test(attrs) || heads.some(h => EDU_HEAD.test(h));
    if (hasEmp && !hasEdu) return false;
    if (hasEdu && !hasEmp) return true;
    if (!hasEmp && !hasEdu && cur.querySelectorAll('input, select').length >= 2) {
      let sawEdu = false, sawEmp = false;
      for (const f of cur.querySelectorAll('input, select')) {
        if (f.type === 'hidden') continue;
        const fm = fieldMeta(f);
        if (EDU_FIELD.test(fm)) sawEdu = true;
        if (EMP_FIELD.test(fm)) sawEmp = true;
      }
      if (sawEmp && !sawEdu) return false;
      if (sawEdu && !sawEmp) return true;
      if (sawEdu && sawEmp) break;
    }
    cur = cur.parentElement;
  }

  const root = e.closest('form') || document.body;
  if (!root) return false;
  let state = false;
  for (const n of root.querySelectorAll('h2, h3, h4, h5, h6, legend, [role=heading], input, select')) {
    if (n === e) return state;
    if (n.matches('h2, h3, h4, h5, h6, legend, [role=heading]')) {
      const t = txt(n);
      if (t && !DATE_LEGEND.test(t)) state = EDU_HEAD.test(t) && !EMP_HEAD.test(t);
    } else if (n.type !== 'hidden') {
      const fm = fieldMeta(n);
      if (EMP_FIELD.test(fm)) state = false;
      else if (EDU_FIELD.test(fm)) state = true;
    }
  }
  return false;
}"""


def _is_end_date_year(w: dict) -> bool:
    label = norm(w.get("label"))
    ident = norm(" ".join([w.get("name", ""), w.get("id", "")]))
    if _NON_END_YEAR_RX.search(label):
        return False
    if _END_YEAR_LABEL_RX.search(label):
        return True
    return bool(_END_YEAR_ID_RX.search(ident) and not _NON_END_YEAR_RX.search(ident))


def _in_education_block(loc) -> bool:
    if loc is None:
        return False
    try:
        return bool(loc.evaluate(IN_EDUCATION_BLOCK_JS))
    except Exception:  # noqa: BLE001
        return False


def _classify(w: dict, loc=None) -> tuple[str | None, str | None]:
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
    if it is None and _is_end_date_year(w) and _in_education_block(loc):
        return "grad_year", "grad_year"
    return None, it


_PROFILE_KINDS = ("city", "university", "country", "nationality", "branch", "grad_year")


def _profile_value(field_kind: str, F: dict) -> str:
    key = {"city": "city", "university": "university", "country": "country",
           "nationality": "nationality", "branch": "branch", "grad_year": "grad_year"}.get(field_kind, "")
    return str(F.get(key) or "").strip() if key else ""


def _read_answers(w: dict, field_kind: str | None, F: dict, job: dict) -> dict:
    """Put the owner's own answer to this control into w["saved"] and return the facts it may be filled from: the profile
    value counts only when decide() would write it here, so the school of a second entry or the country of birth stays open."""
    import form_qa
    from career_apply_decide import decide
    field = kit.text_field(w)
    w["saved"] = form_qa.saved(F, field, job) or ""
    if field_kind in (None, "phone_code") or w["saved"]:
        return F
    if field_kind == "grad_year":
        return F if int(field.get("entry") or 0) <= 1 else dict(F, grad_year="")
    act, value, _ = decide(field, F, job)
    return dict(F, **{field_kind: str(value) if act == "fill" else ""})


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
      const send = HTMLFormElement.prototype.submit;
      HTMLFormElement.prototype.submit = function () {};
      let expiry = 0;
      window.__ajsEnterGuard = () => {
        clearTimeout(expiry);
        HTMLFormElement.prototype.submit = send;
        window.removeEventListener('keydown', onKey, false);
        window.removeEventListener('submit', onSubmit, true);
        delete window.__ajsEnterGuard;
      };
      expiry = setTimeout(window.__ajsEnterGuard, 1500);  // if the cleanup below never arrives
    }"""
    scope.evaluate(guard)
    try:
        loc.press("Enter", timeout=1000)  # shorter than the guard lives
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
    base = {**(w.get("where") or {}), "kind": "select", "type": "select", "name": w.get("name", ""), "id": w.get("id", ""),
            "autocomplete": "", "required": bool(w.get("required")), "value": "", "checked": False,
            "maxlength": 0, "role": "", "i": "", "options": desc_opts}
    for lab in (w.get("label", ""), *alt_labels):
        act, val, _ = decide(dict(base, label=lab), F, job, ask)
        if act in ("select", "choose") and isinstance(val, int) and 0 <= val < len(opts):
            return val
    # Map affirmative user answers (e.g. "Yes I agree", "yes") to single acknowledgement/consent options.
    saved = str((w["saved"] if "saved" in w else form_qa.saved(F, w, job)) or "")
    if saved and re.fullmatch(r"(?:yes|y|true|agree|yes i agree|i agree|confirm|acknowledge|accepted?)", saved.strip(), re.I):
        ack_hits = [
            i for i, o in enumerate(desc_opts)
            if not o.get("placeholder")
            and re.search(r"\b(?:acknowledge|confirm|i agree|agree|yes)\b", o.get("text", ""), re.I)
            and not re.search(r"\b(?:do not|don't|not|never|decline|disagree)\b", o.get("text", ""), re.I)
        ]
        if len(ack_hits) == 1:
            return ack_hits[0]
    return None


def _needs_school_other(field_kind: str | None, F: dict, required: bool, saved: str = "") -> bool:
    """True when a required School field may fall back to 'Other' without overriding a saved answer."""
    if field_kind != "university" or not required:
        return False
    if saved:
        return " ".join(saved.casefold().split()) == "other"
    return bool(_profile_value("university", F))


def _match_school_other(field_kind: str | None, opts: list, F: dict, required: bool, saved: str = "") -> int | None:
    """Fall back to 'Other' for a required School field when the owner's school is not listed."""
    if _needs_school_other(field_kind, F, required, saved):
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
                                F: dict, own: dict, job: dict, ask, alt_labels: tuple) -> tuple[bool, bool]:
    """Validate an existing combobox selection against the profile facts of this control and the saved answers. -> (handled, ok)."""
    if field_kind is not None and not w["saved"]:
        if _match_profile_option(field_kind, [cur_val], own) == 0:
            return True, True
        return False, False
    try:
        opts = _open_combo(scope, loc, typed=None)
    except Exception:  # noqa: BLE001
        opts = []
    if opts:
        idx = _answer_desc(w, opts, F, job, ask, alt_labels)
        if idx is not None:
            if _same_folded(opts[idx], cur_val):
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
            after.get("selectedIndex") == idx or _same_folded(after.get("selectedText"), expected_text)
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
    opts_map = job.setdefault("_missing_options", {})
    for w in kit.widgets(scope, 'input[role=combobox]'):
        if w["id"].startswith("iti"):  # the phone flag picker: leave the default country code
            continue
        loc = kit.at(scope, w)
        field_kind, it = _classify(w, loc)
        alt = ("Highest education level",) if (it == "degree" or w["id"].startswith("degree--")) else ()
        cur_val = _selected_value(loc)
        own = _read_answers(w, field_kind, F, job)
        ok = False
        handled = False
        if cur_val:
            handled, ok = _validate_preselected_combo(scope, loc, w, field_kind, cur_val, F, own, job, ask, alt)
        if not handled:
            if field_kind is not None:
                ok = False if w["saved"] else _answer_searchable_combo(scope, loc, field_kind, own)
                if not ok and w["saved"]:  # the owner's own answer comes before the profile
                    ok = (_answer_decide_combo(scope, loc, w, F, job, ask, ())
                          or field_kind in _PROFILE_KINDS and _answer_searchable_combo(scope, loc, field_kind, dict(F, **{field_kind: w["saved"]})))
                if not ok and _needs_school_other(field_kind, own, w["required"], w["saved"]):
                    ok = _pick_school_other_combo(scope, loc)
            else:
                ok = _answer_decide_combo(scope, loc, w, F, job, ask, alt)
            if not ok and cur_val:
                _clear_combo(scope, loc)
        kit.mark(loc)
        if not ok and w["required"]:
            missing.append(w["label"])
            try:
                combo_opts = _open_combo(scope, loc, typed=None, wait_ms=1500)
                if combo_opts:
                    opts_map[w["label"]] = combo_opts[:30]
                kit.escape(scope)
            except Exception:  # noqa: BLE001
                pass

    def _select_labels(options_list: list) -> list[str]:
        return [o["text"] for o in options_list if not o.get("placeholder") and str(o.get("text") or "").strip()][:30]

    for w in kit.widgets(scope, 'select'):
        loc = kit.at(scope, w)
        try:
            state = loc.evaluate(SELECT_STATE_JS)
        except Exception:  # noqa: BLE001
            continue
        opts = state.get("options") or []
        field_kind, _ = _classify(w, loc)
        own = _read_answers(w, field_kind, F, job)
        use_profile_matcher = field_kind is not None and not w["saved"]
        if state.get("hasValue"):
            sel_idx = state.get("selectedIndex")
            sel_text = str(state.get("selectedText") or "").strip()
            idx = _match_profile_option(field_kind, opts, own) if use_profile_matcher else _answer_desc(w, opts, F, job, ask)
            if idx is None:
                idx = _match_school_other(field_kind, opts, own, w["required"], w["saved"])
            if idx is not None and (idx == sel_idx or _same_folded(opts[idx]["text"], sel_text)):
                kit.mark(loc)
                continue
            ok = False
            if idx is not None:
                ok = _select_native_option(loc, idx, opts[idx]["text"])
                kit.mark(loc)
                if not ok and w["required"]:
                    missing.append(w["label"])
                    opts_map[w["label"]] = _select_labels(opts)
                continue
            ph_idx = next((i for i, o in enumerate(opts) if o.get("placeholder")), None)
            if ph_idx is not None:
                _select_native_option(loc, ph_idx, opts[ph_idx]["text"], expect_placeholder=True)
                if use_profile_matcher:
                    kit.mark(loc)
                    if w["required"]:
                        missing.append(w["label"])
                        opts_map[w["label"]] = _select_labels(opts)
            elif w["required"]:  # an optional choice that can not be taken back is compared by the generic filler
                kit.mark(loc)
                missing.append(w["label"])
                opts_map[w["label"]] = _select_labels(opts)
            continue
        if not use_profile_matcher:
            # Handle sentinel placeholders (like value="-1") that the generic collector would treat as prefilled.
            if state.get("selectedValue"):
                idx = _answer_desc(w, opts, F, job, ask)
                if idx is None:
                    idx = _match_school_other(field_kind, opts, own, w["required"], w["saved"])
                if idx is not None:
                    ok = _select_native_option(loc, idx, opts[idx]["text"])
                    kit.mark(loc)
                    if not ok and w["required"]:
                        missing.append(w["label"])
                        opts_map[w["label"]] = _select_labels(opts)
                    continue
                empty_ph = next((i for i, o in enumerate(opts) if not o.get("value")), None)
                if empty_ph is not None:
                    _select_native_option(loc, empty_ph, opts[empty_ph]["text"], expect_placeholder=True)
                    continue
                kit.mark(loc)
                if w["required"]:
                    missing.append(w["label"])
                    opts_map[w["label"]] = _select_labels(opts)
            continue
        ok = False
        idx = _match_profile_option(field_kind, opts, own)
        if idx is None:
            idx = _match_school_other(field_kind, opts, own, w["required"], w["saved"])
        if idx is not None:
            ok = _select_native_option(loc, idx, opts[idx]["text"])
        kit.mark(loc)
        if not ok and w["required"]:
            missing.append(w["label"])
            opts_map[w["label"]] = _select_labels(opts)
    for w in kit.widgets(
        scope,
        "input:not([role=combobox]):not([type=hidden]):not([type=checkbox]):not([type=radio])"
        ":not([type=file]):not([type=submit]):not([type=button]):not([type=reset]):not([type=image])",
    ):
        if w["id"].startswith("iti") or not _is_end_date_year(w):
            continue
        own = _read_answers(w, "grad_year", F, job)
        if w["saved"]:
            continue
        loc = kit.at(scope, w)
        if not _in_education_block(loc):
            continue
        grad_year = _profile_value("grad_year", own)
        if not grad_year:
            continue
        try:
            info = loc.evaluate(
                "e => ({disabled: !!e.disabled, readOnly: !!e.readOnly, maxLength: e.maxLength > 0 ? e.maxLength : 0})"
            )
        except Exception:  # noqa: BLE001
            continue
        if info.get("disabled") or info.get("readOnly"):
            continue
        val = grad_year
        if info.get("maxLength") and info["maxLength"] < len(val):  # "24" for 2024; a year is never cut to its first digits
            if info["maxLength"] != 2:
                continue
            val = val[-2:]
        if str(w.get("value") or "").strip() == val:
            kit.mark(loc)
            continue
        try:
            loc.fill(val, timeout=4000)
            if norm(loc.input_value()) == norm(val):
                kit.mark(loc)
                continue
        except Exception:  # noqa: BLE001
            pass
        if w["required"]:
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
