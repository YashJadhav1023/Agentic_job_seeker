"""Dropdowns whose trigger is not a typed input: a button or div that opens a list ("Title  [No selection]"), or a
read-only combobox. The scanner reports them as kind select, widget popup_list; their options are read here by opening
the list once, so decide() answers them like any other select and the choice is verified on the trigger itself."""
from __future__ import annotations

import json

MAX_OPTIONS = 300   # a longer or virtual list is not claimed to be complete
MAX_PROBES = 20     # lists opened per step
OPEN_MS = 2000

_VIS = """const vis = e => !!e && !!e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden' && getComputedStyle(e).display !== 'none';
  const txt = e => (e?.innerText || e?.textContent || '').replace(/\\s+/g, ' ').trim();"""

# Lists already on screen belong to other widgets.
_BEFORE_JS = "() => {" + _VIS + """
  document.querySelectorAll('[data-ajs-popopt],[data-ajs-popold]').forEach(e => { e.removeAttribute('data-ajs-popopt'); e.removeAttribute('data-ajs-popold'); });
  document.querySelectorAll('[role=listbox],[role=option]').forEach(e => vis(e) && e.setAttribute('data-ajs-popold', '1'));
}"""

# Tag the options of the list this trigger opened: the one it controls, else the one list that has just appeared.
_READ_JS = "trigger => {" + _VIS + """
  const own = (trigger.getAttribute('aria-controls') || trigger.getAttribute('aria-owns') || '').split(/\\s+/)
    .map(id => id && document.getElementById(id)).filter(vis);
  const lists = own.length ? own : [...document.querySelectorAll('[role=listbox]')].filter(e => vis(e) && !e.hasAttribute('data-ajs-popold') && !e.contains(trigger));
  if (lists.length !== 1) return null;
  const list = lists[0], opts = [...list.querySelectorAll('[role=option]')].filter(o => vis(o) && o.getAttribute('aria-disabled') !== 'true');
  opts.forEach((o, i) => o.setAttribute('data-ajs-popopt', i));
  let scroller = list;
  while (scroller && scroller !== document.body && scroller.scrollHeight <= scroller.clientHeight + 4) scroller = scroller.parentElement;
  const total = Number(opts[0]?.getAttribute('aria-setsize')) || 0, height = opts.reduce((n, o) => n + o.getBoundingClientRect().height, 0);
  const partial = total > opts.length || !!scroller && scroller !== document.body && list.contains(scroller) && height < scroller.scrollHeight * 0.8;
  return {texts: opts.map(txt), partial};
}"""


def _open(loc) -> dict | None:
    """Open the list and return {texts, partial}; None when no single list opened."""
    page = loc.page
    loc.evaluate(_BEFORE_JS, timeout=2000)
    loc.scroll_into_view_if_needed(timeout=2000)
    loc.click(timeout=4000)
    got = None
    for tick in range(OPEN_MS // 150):
        page.wait_for_timeout(150)
        now = loc.evaluate(_READ_JS, timeout=2000)
        if now and now["texts"] and got == now:
            return now  # the same list twice: it has finished loading
        got = now
        if tick == 4 and now is None and (loc.get_attribute("aria-expanded", timeout=1000) or "") != "true":
            loc.press("ArrowDown", timeout=1000)
    return got if got and got["texts"] else None


def _close(loc) -> None:
    try:  # Escape only with a list open: on its own it would close the application dialog around the form
        if loc.evaluate(_READ_JS, timeout=1000):
            loc.page.keyboard.press("Escape")
            loc.page.wait_for_timeout(100)
        if loc.evaluate(_READ_JS, timeout=1000):
            loc.click(timeout=2000)
    except Exception:  # noqa: BLE001
        pass


def read_options(scope, descs: list, wanted=lambda d: True) -> None:
    """Fill in d["options"] of the unanswered dropdowns. They are also kept on the element, so a later scan has them."""
    left = MAX_PROBES
    for d in descs:
        if d.get("widget") != "popup_list" or d.get("options") or d.get("value") or left <= 0 or not wanted(d):
            continue
        left -= 1
        loc = scope.locator(f'[data-ajs="{d["i"]}"]').first
        try:
            got = _open(loc)
            _close(loc)
            texts = list(dict.fromkeys(t for t in (got or {}).get("texts") or [] if t))
            if not texts or got["partial"] or len(texts) > MAX_OPTIONS or len(texts) != len([t for t in got["texts"] if t]):
                continue  # unread, incomplete or ambiguous: the question goes to the owner
            loc.evaluate("(e, v) => e.setAttribute('data-ajs-popopts', v)", json.dumps(texts), timeout=2000)
            d["options"] = options(texts)
        except Exception:  # noqa: BLE001 - a dropdown that does not open is asked about, never guessed
            continue


def options(texts: list) -> list:
    from ats import kit
    return [{"text": t, "value": t, "placeholder": bool(kit.PLACEHOLDER_RX.match(t)) or t.casefold() == "no selection"} for t in texts]


def _plain(t) -> str:
    return " ".join(str(t or "").split()).casefold()


def choose(scope, loc, want: str) -> bool:
    """Click the one option with exactly this text; True only when the trigger then shows it."""
    got = _open(loc)
    hits = [i for i, t in enumerate((got or {}).get("texts") or []) if _plain(t) == _plain(want)]
    if len(hits) != 1:
        _close(loc)
        return False  # missing or ambiguous: never guess
    home = scope if hasattr(scope, "locator") else loc.page
    home.locator(f'[data-ajs-popopt="{hits[0]}"]').first.click(timeout=4000)
    shown = ""
    for _ in range(10):
        loc.page.wait_for_timeout(100)
        shown = loc.evaluate("e => e.tagName === 'INPUT' ? e.value : (e.innerText || e.textContent || '')", timeout=2000)
        if _plain(want) in _plain(shown):
            _close(loc)
            return True
    _close(loc)
    return False
