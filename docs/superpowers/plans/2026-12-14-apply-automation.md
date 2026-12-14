# Apply Automation (LinkedIn external route, ATS fillers, email confirmation, login check) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cut the "Needs Review" pile by letting the bot (1) follow a LinkedIn job's employer Apply link and fill common ATS forms, (2) confirm uncertain applications from the employer's confirmation email, and (3) find an expired LinkedIn/Naukri login before a run and ping the user once.

**Architecture:** Three independent additions to `backend/hub`, each behind existing safety gates. Task 1 extends the browser form runner; Task 2 adds a read-only Gmail reconciler run by the scheduler; Task 3 adds a session checker called before platform apply runs. Task 4 merges and verifies.

**Tech Stack:** Python 3.12, sync Playwright (Chromium), SQLite (`core.db()`), pytest; Flutter app unchanged.

**Spec:** user-approved chat plan of 2026-12-14 (log-apply fillers, Gmail thank-you check, login check + phone ping); evidence: 369 tasks in 4 days -> 117 LinkedIn not-Easy-Apply, 108 Naukri CAPTCHA, 10 unconfirmed.

## Global Constraints

- Never bypass a CAPTCHA, human check, login wall or rate limit. CAPTCHA stays the existing `human_check` hand-over.
- Never type, store or create LinkedIn/Naukri credentials or accounts. Company career sites may use the existing `account_step` / `site_accounts` flow only.
- Dry run never clicks a final Submit. STOP switch (`data/STOP`), daily caps, per-run caps and platform cooldowns are unchanged.
- An uncertain submission is never retried automatically (`form_unconfirmed` stays non-retryable).
- No network in tests: use `page.set_content`, fakes, or the injected `imap_factory`.
- No secrets or personal data in logs or results: no email addresses, codes, bodies, cookies; evidence is ids, hashes, timestamps.
- Code ported from https://github.com/deepmroot/log-apply (MIT) keeps a header `Adapted from deepmroot/log-apply (MIT License, Copyright (c) <holder from its LICENSE>)` and is listed in `THIRD_PARTY_NOTICES.md`.
- Behaviour for sites without an adapter does not change: every existing test keeps passing.

## Review Focus

1. LinkedIn Apply data or popup points to a LinkedIn redirect, a job board, or another company: no hand-off (rejected by `_public_external_url` and `career_resolve.verify_explicit_route`). Test in Task 1.
2. Two applications to the same company: a confirmation email confirms only the attempt whose time window and job title (when the mail names one) match; ambiguous mail confirms nothing. Test in Task 2.
3. LinkedIn/Naukri unreachable (network error, 5xx) during the login check: state `unknown`, no ping, the run is not skipped. Test in Task 3.
4. Workday account wall with an emailed code: reuses `account_step` + `verify_mail`; no second account for a host already in `site_accounts`. Test in Task 1.
5. Dry run on an ATS adapter stops at the review page and never clicks Submit. Test in Task 1.

---

### Task 1: LinkedIn employer route + ATS fillers (worker A, branch `feat/linkedin-route-ats`)

**Files:**
- Modify: `backend/hub/career_apply_browser.py` (`_external_route`, `_reach_form`, `apply_one` hook only)
- Modify (if needed): `backend/hub/career_apply_fields.py`, `backend/hub/career_apply_js.py`
- Create: `backend/hub/ats/__init__.py` (`detect(url: str) -> str | None` returning `"workday"|"greenhouse"|"lever"|"ashby"|None`), `backend/hub/ats/workday.py`, `backend/hub/ats/greenhouse.py`, `backend/hub/ats/onepage.py` (Lever, Ashby), `backend/hub/ats/kit.py`
- Create: `THIRD_PARTY_NOTICES.md`
- Test: `backend/tests/test_linkedin_external_route.py`, `backend/tests/test_ats_fillers.py`

**Interfaces:**
- Produces: LinkedIn result `{"status": "no_form", "reason_code": "external_route", "external_evidence": "explicit_apply_link", "external_url": <url>, "submission_attempted": False, "submission_confirmed": False}` when the employer URL comes from LinkedIn's own apply data (embedded `companyApplyUrl`/apply URL in the page) or from the URL the plain Apply button opens (popup read, then closed, nothing typed or clicked there). `selected_apply` already verifies and hands this to the career runner; do not edit `selected_apply.py`.
- Produces: ATS adapters used by the existing career runner for multi-step Workday wizards, Greenhouse security-code step, and Lever/Ashby pickers; results use existing statuses (`applied`, `preview_ready`, `unconfirmed`, `no_form`, `captcha`, `login`).

- [ ] Step 1: failing tests `test_linkedin_embedded_apply_url_hands_off`, `test_linkedin_popup_url_hands_off_without_interaction`, `test_linkedin_redirect_or_board_url_is_not_handed_off` (Review Focus 1); run, see FAIL; implement; PASS; commit.
- [ ] Step 2: failing tests `test_detect_ats_hosts`, `test_workday_wizard_fills_pages_and_stops_at_review_in_dry_run` (Review Focus 5), `test_workday_account_wall_reuses_saved_account` (Review Focus 4); port from log-apply `src/fillers/workday.mjs` + `kit.mjs`; PASS; commit.
- [ ] Step 3: failing tests `test_greenhouse_security_code_from_mail`, `test_lever_and_ashby_one_page_forms`; port `greenhouse.mjs`, `forms.mjs`; PASS; commit.
- [ ] Step 4: run `tests/test_career_apply.py tests/test_selected_apply.py tests/test_keys_and_career.py tests/test_account_step.py tests/test_localized_options_decide.py` + new tests; all PASS; commit.

### Task 2: Email confirmation of uncertain applications (worker B, branch `feat/email-confirm`)

**Files:**
- Create: `backend/hub/apply_confirm.py`
- Modify: `backend/hub/verify_mail.py` (reusable read-only search helper only), `backend/hub/scheduler.py` (periodic call)
- Test: `backend/tests/test_apply_confirm.py`

**Interfaces:**
- Produces: `apply_confirm.reconcile(profile: dict, days: int = 14, imap_factory=None, now=time.time) -> dict` returning `{"checked": int, "confirmed": [job_id, ...], "skipped": int}`. Candidates: `application_tasks` with `dry_run=0`, `state IN ('form_unconfirmed','needs_review')` and `result.submission_attempted is True`, updated within `days`. A match is a mail received after the attempt, from the employer's domain or a known ATS sender, whose subject/body is an application confirmation; when it names a job title it must match. On a unique match: task state `applied`, job status `applied`, result gets `confirmed_by: "email"` and `confirmation_at` (no subject, sender or body stored). Never sends mail, never retries.

- [ ] Step 1: failing tests `test_confirmation_mail_marks_unconfirmed_applied`, `test_mail_before_attempt_is_ignored`, `test_same_company_two_jobs_title_must_match` (Review Focus 2), `test_dry_run_and_unattempted_tasks_are_never_touched`, `test_no_pii_stored`; run, FAIL; implement with fake IMAP; PASS; commit.
- [ ] Step 2: failing test `test_scheduler_runs_reconcile_at_most_every_30_minutes`; wire into scheduler; PASS; run `tests/test_hub.py tests/test_selected_apply.py tests/test_global_alarms.py` + new; commit.

### Task 3: Login check before platform runs + phone ping (worker C, branch `feat/login-check`)

**Files:**
- Create: `backend/hub/session_check.py`
- Modify: `backend/hub/autopilot.py` (before LinkedIn/Naukri apply phases), `backend/hub/selected_apply.py` (before running linkedin/naukri tasks), `backend/hub/attention.py` or `backend/hub/notify.py` only if a non-blocking de-duplicated login alert needs a helper
- Test: `backend/tests/test_session_check.py`

**Interfaces:**
- Produces: `session_check.check(platform: str, profile: dict, open_page=None, now=time.time) -> {"platform", "state": "ok"|"expired"|"missing"|"unknown", "reason", "checked_at"}`, cached 6 h in kv; reads the saved session under `ROOT/.profiles/<platform>` (and `<platform>_state.json`) headless, visits the platform's signed-in page, and calls it expired when it lands on a login/authwall/checkpoint page. `session_check.ensure(platform, profile, **kw) -> bool` returns False for `expired`/`missing`, raises one open `attention.request("login", ...)` per platform (no duplicates while one is open) which pushes the phone notification; `unknown` returns True with no ping (Review Focus 3).
- Autopilot: an expired platform is skipped for this run with `{"skipped": "login expired"}`. Selected apply: its linkedin/naukri tasks end `login_required` with `submission_attempted: False` (not unconfirmed, not needs_review).

- [ ] Step 1: failing tests `test_check_ok`, `test_check_expired_on_login_redirect`, `test_check_unknown_on_network_error_no_ping` (Review Focus 3), `test_ensure_pings_once_per_open_request`, `test_missing_profile_dir`; implement with a fake `open_page`; PASS; commit.
- [ ] Step 2: failing tests `test_autopilot_skips_expired_platform`, `test_selected_apply_marks_login_required_without_attempt`; wire in; PASS; run `tests/test_hub.py tests/test_selected_apply.py tests/test_autopilot_timeout.py tests/test_task_lifecycle_*.py` + new; commit.

### Task 4: Integrate and verify (coordinator, branch `feat/apply-automation-20261214`)

- [ ] Merge branches of Tasks 1-3 (no shared files, so no conflicts expected).
- [ ] Full backend suite: `python -m pytest tests -q -p no:cacheprovider` from `backend/`; expected: all pass (baseline 781 passed, 18 skipped plus new tests).
- [ ] `flutter analyze` (No issues) and `flutter test` (all pass) in `mobile/`.
- [ ] OpenQodex review in a separate subagent; fix or answer every finding.
- [ ] Push `feat/apply-automation-20261214`, open a PR into `main`; the user merges.
