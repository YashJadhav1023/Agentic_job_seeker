"""Read-only diagnostics for the Workable application phone widget.

The public form confirms an international telephone widget with a country picker.
It does not establish what happened during the failed fill, so the generic filler
remains responsible for all values and validation.
"""
from __future__ import annotations

import logging
import re


log = logging.getLogger(__name__)

PHONE_DIAGNOSTICS_JS = r"""() => {
  const visible = e => !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length)
    && !e.closest('[hidden],[aria-hidden=true],[inert]') && getComputedStyle(e).visibility !== 'hidden';
  return [...document.querySelectorAll(
    'form[data-ui="application-form"] [data-ui="phone"] input[type="tel"][name="phone"]'
  )].filter(visible).map(e => ({
    type: e.type,
    country_picker: !!e.closest('[data-ui="phone"]').querySelector('button.iti__selected-country'),
    digit_count: (e.value.match(/[0-9]/g) || []).length
  }));
}"""


def phone_diagnostics(scope) -> list:
    """Return structural information and counts only; never read raw phone values into Python."""
    try:
        return scope.evaluate(PHONE_DIAGNOSTICS_JS)
    except Exception:  # noqa: BLE001 - diagnostics must not alter the form result
        return []


def entry_url(kind: str, url: str) -> str:
    """A redirected posting <account>/j/<code> opens its form at /apply/. A bare short-link never guesses the account."""
    base = re.sub(r"[?#].*$", "", url or "").rstrip("/")
    if re.fullmatch(r"https://apply\.workable\.com/[A-Za-z0-9_-]+/j/[A-Za-z0-9]+", base):
        return base + "/apply/"
    return url


def prepare(kind, scope, F: dict, job: dict, ask=None) -> list:
    profile_count = len(re.findall(r"[0-9]", str(F.get("phone") or "")))
    for widget in phone_diagnostics(scope):
        # Warning is retained by the default server log configuration. This is a
        # pre-fill observation, not a claim that the field failed.
        log.warning("Workable phone diagnostic before fill: type=%s country_picker=%s digit_count=%d profile_digit_count=%d",
                    widget["type"], widget["country_picker"], widget["digit_count"], profile_count)
    return []  # do not mark, modify or fill the widget
