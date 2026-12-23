# ATS Apply Coverage Audit & Fixes (2026-12-23)

Branch: `fix/ats-apply-coverage-20261223` (base: `origin/main` at `ff300a33c8ef`, PR #79)  
Mode: **Read-only / Preview (`dry_run=True`) verification only.** Zero live employer submissions were performed.

## 1. Live `hub.db` Baseline (read-only audit, 828 total jobs)

| System | Total Jobs | Applied | Emailed | Unconfirmed | Scored | Fail / Skip | Top Live Reason Codes |
|---|---:|---:|---:|---:|---:|---:|---|
| Greenhouse | 47 | 9 | 2 | 1 | 25 | 10 | `ats_unanswered` (75), `input_required` (6), `answer_pending` (5) |
| Lever | 4 | 0 | 0 | 3 | 0 | 1 | `job_timeout` (2), `answer_pending` (2), `manual_review` (2), `submission_unconfirmed` (1) |
| Ashby | 19 | 0 | 0 | 1 | 11 | 7 | `needs_review` (11 title-timing), `route_unverified` (5), `answer_pending` (1) |
| Workable | 11 | 0 | 0 | 4 | 4 | 3 | `form_unconfirmed` (3), `needs_review` (3), `job_timeout` (1), phone digit mismatch |
| Workday | 23 | 0 | 0 | 5 | 11 | 7 | `route_unverified` (9), `needs_review` (5), `form_unconfirmed` (3), `submission_unconfirmed` (2) |
| SmartRecruiters | 76 | 0 | 0 | 10 | 10 | 56 | `form_unconfirmed` (10 `"no application form found"`), `step_stuck` (2), `unsupported_control` (2) |
| Zoho Recruit | 1 | 0 | 1 | 0 | 0 | 0 | `route_unverified` (1) |
| iCIMS | 0 | 0 | 0 | 0 | 0 | 0 | No live postings in queue |
| SAP SuccessFactors | 2 | 0 | 0 | 0 | 0 | 2 | Both `skip` (account wall / external site) |
| BambooHR | 0 | 0 | 0 | 0 | 0 | 0 | No live postings in queue |
| Google Forms | 1 | 0 | 0 | 0 | 1 | 0 | `unverified_redirect` (4 tasks on job `289`, now `/closedform`) |
| Generic career sites | 209 | 0 | 8 | 23 | 100 | 78 | `route_unverified` (41), `unverified_redirect` (36), `company_site_manual` (28), `access_denied` (20), `unsupported_control` (17) |

> Live `hub.db` check confirmed there is currently **1** Google Form job (`289`, already closed at `/closedform`) and **0** Google-sign-in-blocked Google Form jobs. Login-blocked tasks across all 828 jobs were `www.linkedin.com` (6) and `jobs.siemens.com` (2).

## 2. Before / After Read-Only Preview Results (12 Live Public Postings + Dummy Profile/PDF)

All probes used local Playwright Chromium 1248 (`dry=True`, dummy profile + dummy PDF, `ROOT` redirected to a temp dir). No form was submitted and no database was mutated.

| System (Sample Job) | Before (live symptom / DOM probe) | After (`dry=True` preview) | Filled | Reached Submit / Expected Stop | Questions / Remaining Reason |
|---|---|---|---:|---|---|
| **Greenhouse** (`733` Everpure) | SSR form; false `"Attach"` failure noise in `field_failures` | `unresolved` (`ats_unanswered`), **0 `field_failures`** | 0 (blocked pre-fill by adapter Qs) | Stopped cleanly before Submit | Genuine employer questions: prior Everpure employment, deemed export rule |
| **Lever** (`717` Bounteous) | `cards[uuid][field0]` unnamed labels; `✱` (`\u2731`) missed by `COLLECT_JS` | `unresolved` with real sibling label text + `✱` enforced | 0 (blocked pre-fill by required Qs) | Stopped cleanly before Submit | `"Where did you learn about Bounteous/this opportunity? ✱"`, `"Are there any accommodations..."` |
| **Ashby** (`746` Legora) | `forms=0`, CSS `::after` `"*"` invisible to `innerText` (required Yes/No treated optional) | `unresolved` (`ats_unanswered`), CSS `::after` required detected | 0 (blocked pre-fill by required Q) | Stopped cleanly before Submit | `"Background Check Consent"` (honestly asked, never invented) |
| **Workable** (`672` Virallens) | `no application form found` + `.iti` phone digit mismatch | **`dry_filled` — reached final review** | **5** | **Yes** (`dry=True`, not submitted) | None (`0` field failures) |
| **Workday** (`765` Genpact) | Slow >10s SPA shell (`140` chars at 4s → `no_form`) | Waits 16s, loads `7,713` chars, clicks `Apply`, surfaces **`Apply Manually`** | 0 | Next hop (`Apply Manually`) requires site sign-in / account creation | External Workday portal wizard (tested via local fixtures) |
| **Workday** (`804` Guidewire) | Bot wall / Security Check | `error` (`rate_limited`, HTTP 429) | 0 | Stopped honestly | External rate limit / bot check — **never bypassed** |
| **SmartRecruiters** (`799` Miratech) | Duplicate `js-oneclick` `I'm interested` anchors rejected (`unsupported_control`) | Collapses duplicate identical-href anchors to 1 and navigates to `oneclick-ui` | 0 | Blocked by SmartRecruiters server | `oneclick-ui` returns empty **HTTP 403** — **never bypassed** |
| **SAP SuccessFactors** (`633` ExxonMobil) | Redirects to `jobs.exxonmobil.com` (`Apply now »`) | `no_form` (`unverified_redirect`) | 0 | Stopped honestly | Cross-domain employer redirect without matching ATS host |
| **Google Forms** (`289`) | `unverified_redirect` (4 tasks) | **`closed`** (`"no longer accepting applications"`) | 0 | Verified `forms.gle` → `/closedform` | Posting closed. Multi-section + `div[role=listbox]` verified on local fixture `fx_gforms_multisection.html` |
| **Keka** (`749` Flentas) | `no_form` on SPA Apply click | Reached real application form, `unresolved` | 0 | Stopped cleanly at `Captcha` | Requires human CAPTCHA — **never bypassed** |
| **Oracle Cloud** (`750` Jefferies) | SPA `requisitions/preview/5221` → `job/5221` | `no_form` (`unsupported_control`) | 0 | Stopped honestly | Non-standard SPA apply button |
| **Infosys** (`818`) | HTTP 403 `Access Denied` | `error` (`access_denied`) | 0 | Stopped honestly | Server-side 403 — **never bypassed** |

> Screenshot evidence from the initial DOM probes is kept locally (not committed to git) under `scratch/ats-probes-before/` and `scratch/ats-probes-after/`.

## 3. Root Causes Fixed (Batches 1–3 + OpenQodex Review Fixes)

### Batch 1 — Generic runner & collector (`career_apply_browser.py`, `career_apply_js.py`)
- **X1 (SPA post-click polling):** Unified read-only polling loop up to `STEP_WAIT_MS` after `_open_apply` regardless of URL change; checks `_blocked`, `_route_changed` (including after the final poll tick!), `submission_evidence`, `ALREADY_APPLIED_RX`, and `_find_form(in_progress=True)`. Never clicks Apply twice; keeps `submission_attempted` safety intact.
- **X2 (Lever `\u2731`):** All four required-marker checks in `COLLECT_JS` now match both `*` and `\u2731` (`✱`).
- **X3 (Lever sibling labels):** `labelOf` walks up to 3 ancestors only while the wrapper holds a single non-hidden control, ignoring labels containing `el`.
- **X5 (Dropzone uploads):** `_DROPZONE_SHOWS_JS` verifies uploads when `e.files` is cleared by checking the basename in the nearest single-file-input container (up to 4 ancestors, stopping before `body`/`FORM`).

### Batch 2 — Adapter widgets & validation (`ats/kit.py`, `ats/onepage.py`, `ats/workday.py`, `career_apply_js.py`, `career_apply_browser.py`)
- **Ashby CSS `::after` / `.required` detection:** Added `IS_REQ_JS` (`kit.py`), updated `ASHBY_YESNO_JS` (`onepage.py`), and added `isReqEl`/`reqLabel` (`career_apply_js.py`) with `optional`/`not-required` guards so optional fields inside required fieldsets remain optional.
- **X6 (`intl-tel-input` phone check):** `_iti_phone_ok` accepts national digits only for explicit `+CC` numbers inside `.iti` / `.iti__tel-input` when the visible selector dial code (`.iti__selected-country, .iti__selected-flag`) strictly matches `cc` (fails closed when unreadable).
- **Profile `earliest_start_date`:** Added strict `YYYY-MM-DD` `kit.iso_date_parts()`. Wired into Ashby `_ashby_dates` and Workday `_date_value` while excluding historical `workExperience|education|school|employ|previous|prior` start dates.
- **X7 (City combobox):** Uses `kit.city_patterns(F)` with unique-match-only selection; rejects ambiguous matches.

### Batch 3 — Routing, preflight, Google Forms & portals (`ats/portals.py`, `ats/workable.py`, `ats_preflight.py`, `career_apply_fields.py`, `career_apply_browser.py`, `career_apply_js.py`)
- **SmartRecruiters `js-oneclick`:** `capture_publication` includes `a.js-oneclick[href*="/publication/"]`; `entry_buttons(..., allowed_publication=...)` accepts only verified same-tenant publication UUIDs (still rejecting `smartr.me`, other tenants, and wrong IDs); collapses two duplicate `smart_entry` controls only when their `href` matches identically.
- **Google Forms:** `_route_changed` accepts initial HTTPS redirects from `forms.gle/<short_id>` to `docs.google.com/forms/d/e/<form_id>/(viewform|closedform)` (no userinfo/non-443 port, `after_click=False`, calls `reserve_redirect`, reports `/closedform` as `closed`). Added `div[role=listbox]` collection (excluding `<select>`, nested inputs, `aria-controls`, and `aria-owns` combobox menus) and verified `_pick_listbox` exact-unique selection.
- **Workable `entry_url`:** Rewrites `https://apply.workable.com/<account>/j/<code>` → `.../apply/` (never guesses `<account>` on bare `/j/<code>`).
- **Ashby/Workday preflight:** Returns `unavailable` when a valid Ashby board JSON lacks the posting UUID; `_published_by_preflight` skips the body title heuristic only when exact-ID preflight confirms `published` (zero extra HTTP calls when title already matched).
- **Zoho Recruit tenant rule:** Allows `zohorecruit` hops in `allowed_ats` only when the single-label subdomain matches the company slug and `portals.identity` succeeds.
- **X8 (`CLOSED_RX`):** Removed bare `404` and `re.M`; requires HTTP/error/status context or `\A\s*404\s*\Z` so multi-line job pages containing `404` in IDs or cells are never marked closed.

### Safety Checks
- Zero CAPTCHA / bot-wall / HTTP 403 / HTTP 429 bypasses (Guidewire 429, Infosys 403, SmartRecruiters `oneclick-ui` 403, Keka CAPTCHA all stop honestly).
- Zero invented answers (`earliest_start_date` requires strict ISO fact; Ashby consent and Lever employer questions become Review questions).
- Zero guessed apply URLs (`forms.gle` follows Google's own redirect only; Workable rewrites only after `<account>` is present).
- `submission_attempted` never retried; dry-run never submits.

## 4. Known External / Remaining Gaps
1. **SmartRecruiters `oneclick-ui` HTTP 403** (Miratech `799`) — server-side bot block after navigation.
2. **Infosys HTTP 403** (`818`) & **Workday Guidewire HTTP 429** (`804`) — external access denial / rate limit.
3. **Keka CAPTCHA** (`749`) — requires human verification.
4. **Google Forms with file upload** — require Google sign-in; recommended follow-up is **Phone handoff** (same pattern as Naukri Phone apply) rather than storing Google passwords or cookies on the VM.
5. **SAP SuccessFactors** (`633`) / **Oracle Cloud** (`750`) — cross-domain / non-standard SPA entry flows remain honest manual stops pending verified tenant rules.
