"""ATS-specific steps for the career-page form runner (career_apply_browser.apply_one).

detect(url) names the applicant tracking system a job URL belongs to. The runner then calls, per form step,
prepare() of that adapter: it fills the custom widgets the generic filler cannot read (Workday listbox buttons and
search prompts, Greenhouse/Ashby comboboxes, Lever's location picker, Ashby yes/no buttons, date sections, the
Workday resume drop zone), marks them so the generic filler leaves them alone, and returns the required questions it
could not answer. Answers always come from career_apply_decide.decide (profile facts, saved answers, LLM), never from
the adapters. Navigation, Next/Submit, dry-run stop, STOP switch and confirmation evidence stay in the generic runner.

Adapted from deepmroot/log-apply (MIT License, Copyright (c) 2026 ListeningKit): src/fillers/*.mjs.
"""
from __future__ import annotations

import importlib
import re
from urllib.parse import urlparse

from ats_preflight import is_workday_host

HOSTS = [
    ("greenhouse", re.compile(r"^(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io$")),
    ("lever", re.compile(r"^jobs(?:\.eu)?\.lever\.co$")),
    ("ashby", re.compile(r"^jobs\.ashbyhq\.com$")),
    ("workable", re.compile(r"^apply\.workable\.com$")),
]
MODULES = {"workday": "ats.workday", "greenhouse": "ats.greenhouse", "lever": "ats.onepage", "ashby": "ats.onepage",
           "workable": "ats.workable"}


def detect(url: str) -> str | None:
    """-> ATS name or None (any other site keeps the generic behaviour)."""
    try:
        u = urlparse(url or "")
    except (TypeError, ValueError):
        return None
    host = (u.hostname or "").lower().rstrip(".")
    if u.scheme not in ("http", "https") or not host or u.username or u.password:
        return None
    if is_workday_host(host):
        return "workday"
    from ats import portals
    return next((name for name, rx in HOSTS if rx.match(host)), None) or portals.detect(u)


def _module(kind: str):
    from ats import portals
    if kind in portals.HOSTS:
        return portals
    return importlib.import_module(MODULES[kind]) if kind in MODULES else None


def entry_url(kind: str | None, url: str) -> str:
    """The page that holds the application form (Lever: <job>/apply, Ashby: <job>/application); else url."""
    mod = _module(kind) if kind else None
    return mod.entry_url(kind, url) if mod and hasattr(mod, "entry_url") else url


def prepare(kind: str | None, scope, F: dict, job: dict, ask=None) -> list:
    """Fill this step's ATS widgets. -> labels of required questions left unanswered ([] = carry on)."""
    mod = _module(kind) if kind else None
    if mod is None:
        return []
    # "Handled" is only true while the control holds a value: an answer the owner gave since the last pass, or a value the
    # page cleared, must reach it (live, 30 Dec 2026: two answered dropdowns stayed "Select..." and were submitted).
    from ats import kit
    kit.release(scope)
    missing = mod.prepare(kind, scope, F, job, ask) or []
    if missing:
        kit.reopen(scope, missing)
    return missing


def after_submit(kind: str | None, page, scope, code_source=None, ask_code=None, since: float = 0.0) -> bool:
    """A post-Submit step the ATS adds (Greenhouse emailed security code). True = handled and Submit pressed again."""
    mod = _module(kind) if kind else None
    if mod is None or not hasattr(mod, "after_submit"):
        return False
    return bool(mod.after_submit(page, scope, code_source, ask_code, since))
