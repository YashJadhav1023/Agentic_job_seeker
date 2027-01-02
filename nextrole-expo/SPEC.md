# NextRole Android (Jetpack Compose) — Headless Feature & Logic Specification

> **Phase 1 deliverable.** Strictly functional and backend-contract specification for the greenfield Jetpack Compose Android client. Contains zero visual design, layout, color, typography, widget, or screen-structure guidance.

---

## 1. Executive Summary & Headless-Only Confirmation

- **Product scope:** Native Android remote-control client for the self-hosted NextRole job-hub backend (FastAPI HTTPS API + MCP tool surface). Covers job discovery, resume & Document Vault management, profile & Master Profile Prompt configuration, guided onboarding questions, screening Q&A & Answer Sources analytics, human-in-the-loop browser/OTP/CAPTCHA/question waits, application review inbox, recruiter reply triage & outbound emails, HR contacts, WhatsApp outreach, Naukri job-alert email sync, scheduled runs/alarms, run progress/queue monitoring, site-login metadata, phone alert setup, conversion/funnel analytics, and generic invocation of all 66 hub tools.
- **Strict headless-only audit confirmation:**
  - Zero legacy UI files, layout files, drawable/resource XML files, fonts, themes, color palettes, or mockups were read, inspected, listed, decompiled, or referenced.
  - Specifically, none of `mobile/lib/ui/`, `mobile/android/app/src/main/res/`, `paused-task-apk-rebuild/`, `app-rebuild-2027-01-01/`, `NextRole_design_1230/`, or `lanes/apk-design-refinement/` were accessed.
  - Legacy appearance fields (`setLook` theme sync parameters and legacy appearance preference keys) are intentionally excluded from this functional contract.
- **Reference APK status (honest disclosure):**
  - Neither `D:\YashDevops\Job Seeker\reference-apk\app.apk` nor `D:\YashDevops\Job Seeker\QA_build42_a05eb0e\lanes\app-shell\reference-apk\app.apk` existed on disk during this audit.
  - All facts below were audited directly from the headless client and backend sources:
    - `mobile/android/app/src/main/AndroidManifest.xml` (and SDK/version metadata from `mobile/android/app/build.gradle.kts`, `mobile/android/gradle/wrapper/gradle-wrapper.properties`, `mobile/pubspec.yaml` version only, and Flutter Gradle extension defaults)
    - `mobile/lib/api/` (`client.dart`, `tap_memory.dart`)
    - `mobile/lib/models/` (all 8 model files)
    - `mobile/lib/state/` (all 8 state files)
    - `mobile/lib/native/` (all 4 bridge contract files; visual parameters ignored)
    - `backend/hub/` (`api.py`, `repeats.py`, `server.py`, `server_tools_schema.py`, `answer_sources.py`, `guided_questions.py`, `documents.py`, `profile_settings.py`, `phone_alerts.py`, `notify.py`, `alerts.py`, `remote_view.py`, `attention.py`, `review_inbox.py`, `site_accounts.py`, `core.py` display/outcome helpers, `selected_apply.py` states & stop-alert helper)
    - `fix-all-2026-12-31/APP-CONTRACT-FINAL.md`
- **Redaction notice:** All example URLs, tokens, emails, phone numbers, hosts, and companies use placeholders (`<server-base-url>`, `<bearer-token>`, `Example Corp`, `<user-email>`). Zero secrets, API keys, credentials, or personal data are included.

---

## 2. Android Manifest & Platform Contract

### 2.1 Identity & SDK Targets
| Property | Value | Source / Notes |
| --- | --- | --- |
| `applicationId` / `namespace` | `com.yashjadhav.agentic_job_seeker` | Required for in-place upgrades and FCM registration continuity (note: contains owner identifier inherited from the legacy app; confirm in Phase 2 whether to retain or change). |
| App label | `NextRole` | `android:label` |
| Version (baseline) | `1.0.0` (`versionCode` `1`) | From project version metadata (`1.0.0+1`). |
| `minSdk` | `24` (Android 7.0) | Inherited default from legacy Gradle extension config. |
| `compileSdk` / `targetSdk` | `36` (Android 16) | Inherited default from legacy Gradle extension config. |
| `ndkVersion` (legacy) | `28.2.13676358` | Only needed if native code is added; Compose client may omit NDK unless required by a library. |
| Java / Kotlin JVM target | `17` | `JavaVersion.VERSION_17` / `JvmTarget.JVM_17` |

### 2.2 Permissions
| Permission | Purpose | Runtime Prompt? |
| --- | --- | --- |
| `android.permission.INTERNET` | HTTPS API calls, FCM, remote-view frames, resume/document uploads/downloads. | No (normal) |
| `android.permission.POST_NOTIFICATIONS` | FCM push alerts and live-run local notification (Android 13+). | Yes (track `fcm_permission_prompted`) |
| `android.permission.REQUEST_INSTALL_PACKAGES` | Self-hosted APK update installation flow via `FileProvider`. | System special access |

> **Absent permissions (intentional):** No camera, contacts, SMS, location, microphone, storage read/write (`READ_EXTERNAL_STORAGE`), `FOREGROUND_SERVICE*`, `WAKE_LOCK`, `RECEIVE_BOOT_COMPLETED`, or `SCHEDULE_EXACT_ALARM` permissions are declared. File picking uses Android Storage Access Framework / system picker.

### 2.3 Application Flags & Security Policy
| Attribute | Value | Functional Requirement |
| --- | --- | --- |
| `android:usesCleartextTraffic` | `false` | HTTPS only for all traffic. |
| `android:allowBackup` | `false` | Disable Android Auto Backup completely so tokens and caches never leave the device. |
| `android:dataExtractionRules` | Configured XML rules resource | Exclude credentials/caches from cloud backup and device-to-device transfer (resource XML intentionally unread). |
| `android:fullBackupContent` | Configured XML rules resource | Legacy pre-API-31 backup exclusion rules (resource XML intentionally unread). |
| `android:enableOnBackInvokedCallback` | `true` | Predictive back gesture support enabled. |

### 2.4 Components, Providers, Services & Intents
- **Main Activity (`.MainActivity`):**
  - `exported="true"`, `launchMode="singleTop"`, `taskAffinity=""`, `hardwareAccelerated="true"`, `windowSoftInputMode="adjustResize"`.
  - `configChanges` handles orientation, keyboard/keyboardHidden, screenSize, smallestScreenSize, locale, layoutDirection, fontScale, screenLayout, density, uiMode. (Compose may use standard lifecycle or ViewModel retention across config changes.)
  - Launcher intent filter: `ACTION_MAIN` + `CATEGORY_LAUNCHER`.
  - **Deep links:** None declared (no custom URI scheme or App Links `VIEW` intent filter in manifest).
- **FileProvider (`androidx.core.content.FileProvider`):**
  - `authorities="${applicationId}.updates"`, `exported="false"`, `grantUriPermissions="true"`.
  - Exposes only the update APK path defined in the provider paths XML resource (resource XML intentionally unread).
- **BroadcastReceiver (`.RunNoticeReceiver`):**
  - `exported="false"`.
  - Receives swipe-dismiss callback for the ongoing running-task local notification so that dismissed notification stays suppressed for that specific `run_id` until disconnect or a new run starts.
- **Foreground Services:** **None declared.** No `Service` or `foregroundServiceType` is declared.
- **Firebase Cloud Messaging:**
  - Uses default FCM service contributed by `com.google.firebase:firebase-messaging` + `com.google.gms.google-services` plugin.
  - Default notification channel metadata: `com.google.firebase.messaging.default_notification_channel_id = "nextrole_urgent"`.
  - Default notification icon/accent metadata resources are referenced in manifest (visual resources intentionally unread).
- **Package Visibility (`<queries>`):**
  - `ACTION_PROCESS_TEXT` (`text/plain`).
  - `ACTION_VIEW` with `scheme="https"` (required to open external job postings, company career pages, and legacy VNC remote login links in the browser).
- **WebView Capability:**
  - Client includes an in-app WebView Copilot feature (used with `/api/v1/copilot/payload`, `/api/v1/copilot/draft-answers`, `/api/v1/copilot/answer`, `/api/v1/copilot/mark-submitted`, and `/api/v1/resume/file` to attach the saved resume PDF on employer application forms). No extra manifest permission beyond `INTERNET` is needed.
- **Release Signing:**
  - Reads optional `key.properties` or `KEYSTORE_*` env vars (`KEYSTORE_PATH`, `KEYSTORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD`); falls back to debug key when absent.

### 2.5 Native Platform Bridge Contract (Functional Only)
Originally exposed over method channel `nextrole/native`. In native Jetpack Compose, implement directly in Kotlin:
- `showRun(facts)` -> `NoticeState` (`shown`, `swiped`, `off`, `ended`, `unavailable`). Inputs: `runId`, `title`, `live`, `seen`, `isLive`, `done?`, `total?`, `canStop`, `heardAt`, `stayMs`.
- `hideRun(forget: Boolean)` — removes ongoing run notification; `forget=true` clears per-run swipe-dismiss memory (called on disconnect or server switch).
- `takeTap()` -> `NativeTap(runId, askStop)?` — returns the pending notification tap once (deep-routes to `/runs/{runId}`; if `askStop=true`, prompts Stop confirmation — **never** cancels automatically on tap).
- `onTapped` callback — fires when a new tap arrives while active.
- `privateFolder()` -> `String?` — app-private non-backed-up directory (e.g., `noBackupFilesDir` or `codeCacheDir`) intended for `LastKnownFiles` and `taps.json`. *(Note: Legacy Dart `lastKnownFilesProvider` actually pointed to `Directory.systemTemp.path + '/nextrole_last_known'`, not `privateFolder()`.)*
- *(Note: Legacy `setLook` appearance-sync hook is excluded from this headless contract.)*

---

## 3. Authentication, Session, Security & Privacy Contract

### 3.1 Bearer Token Auth & Server Validation
- **Auth scheme:** `Authorization: Bearer <bearer-token>` on every endpoint **except**:
  - `GET /health` (open liveness check; client marks `open=true` so it does not affect auth-refusal state)
  - `POST /api/v1/whatsapp/webhook?s=<webhook-secret>` (gateway webhook authenticated by URL query secret)
  - `GET /api/v1/browser/enter?t=<ticket>` (single-use VNC ticket -> sets `HttpOnly`, `Secure`, `SameSite=Lax` cookie scoped to `/browser`)
  - `GET /api/v1/attention/open?id=<rid>&k=<sig>` (64-hex HMAC capability link scoped strictly to `login`/`human_check`)
  - `GET / POST /api/v1/attention/answer?id=<rid>&k=<sig>` (64-hex HMAC capability link scoped strictly to `otp`/`question`)
  - `GET /internal/browser-auth` (internal proxy `forward_auth` checking cookie)
- **Server token requirements:** `JOBHUB_API_TOKEN` must be at least `32` characters; server refuses to start otherwise. Compared using constant-time `hmac.compare_digest`.
- **Token storage on device:** Android Keystore-backed encrypted storage (`EncryptedSharedPreferences` / Tink / DataStore + Keystore). Never logged, never included in crash reports, never backed up.
- **Base URL normalization:** Trailing slashes stripped; HTTPS required (`usesCleartextTraffic="false"`).
- **Proxy / captive-portal detection:** Non-JSON response bodies on API endpoints raise an `ApiException` (with `maybeDone=true` for mutations) explaining that an intermediary (e.g., Wi-Fi sign-in page or proxy) answered instead of the server.

### 3.2 Brute-Force Lockout & Client Refusal Backoff
- **Server lockout (`_Lockout`):**
  - `max_fail = 10` failures within `window = 300 s` (5 min) triggers a `ban = 900 s` (15 min) lockout per client IP (`HTTP 429` with `Retry-After` seconds and message `"too many failed auth attempts; try later"`).
  - Deduplicates repeated identical wrong keys of length `>= 32` per IP so a stale phone polling does not lock out the valid token; shorter malformed keys always count.
  - Real client IP is read from `X-Forwarded-For` first hop only when `JOBHUB_TRUST_PROXY=1`.
- **Client refusal throttling:**
  - On `401 Unauthorized` or lockout `429` (message containing `"auth attempts"`), client stores `_refused` and sets `_askAgainAt = max(now + 60s, Retry-After)`.
  - Background/automatic **reads** throw cached refusal without hitting the server until `_askAgainAt` passes.
  - Explicit user taps (mutations and manual retries after calling `askAgain()`) bypass cached refusal.
  - On `401`/`429` lockout, cached data must **not** be presented as current (show auth error instead).

### 3.3 HTTP Connection Pools, Timeouts & Error Handling
- **Two separate HTTP clients:**
  - **Mutations client (`_http`):** Short idle timeout (`4 s`, below Uvicorn's `5 s` keep-alive close) and `15 s` connect timeout. **Never** auto-retries a mutation on socket/TLS drop.
  - **Reads client (`_reads`):** Longer idle timeout (`60 s`) and `15 s` connect timeout. Automatically opens a fresh connection and retries **once** on stale-connection errors (`"closed before full header"`, `"connection reset"`, `"broken pipe"`).
  - **Connection warm-up (`warmUp()`):** Fires a silent `GET /health` to open a second kept-alive TLS socket before remote-browser taps so input does not block behind a held frame long-poll.
- **Request timeouts:**
  - Status (`_statusTimeout`): `15 s` (`GET /health`, `GET /api/v1/tools`, `GET /api/v1/runs/{id}`, `GET /api/v1/browser/session/{run_id}/attention`, `GET /api/v1/naukri-alerts`, `PUT /api/v1/naukri-alerts`, `POST /api/v1/notifications/fcm-token`, `hub_status`, `attention_list`).
  - Default mutation (`_timeout`): `20 s`.
  - Default read (`_readTimeout`): `30 s`.
  - Copilot answer (`copilot/answer`): `30 s`.
  - Resume download (`resume/file`) & Naukri sync (`naukri-alerts/sync`): `60 s`.
  - Remote view (`attention/{rid}/image`, `view/frame`, `view/input`): `12 s` (`+ wait_ms` for long-poll frames).
  - Long (`_longTimeout`): `90 s` (profile saves, `POST /api/v1/profile/guided-questions/save`, `review/actions`, `browser/session`, `accounts/gmail`, `notifications/test`, `emails/replies/{id}/send`, `autopilot_stop`, `cancel_run`, `guard_job_posting`, `apply_to_jobs`, `apply_jobs`, `career_apply`, `autopilot_run`, `alarm_run_now`, `login_platform`, `unlink_platform`, `job_detail`, `job_match`, `send_email`, `whatsapp_link`, `whatsapp_unlink`, `whatsapp_import_numbers`).
  - Slow (`_slowTimeout`): `300 s` (file uploads, `emails/scan`, `review/confirm-email`, `master-prompt/generate`, `qa/preview`, `copilot/draft-answers`, `search_jobs`, `multi_board_search`, `lead_finder_search`, `find_contact`, `find_company_emails`, `mailscout_find_emails`, `verdict_email_tool`, `verify_email`, `compose_email`, `tailor_application`, `generate_linkedin_pitch`, `send_hr_emails`, `resume_to_profile`, `verify_resume_pdf`).
- **Error parsing & secret safety:**
  - Extracts first non-empty string from `detail`, `message`, `reason`, or `error` (handles FastAPI Pydantic error lists by formatting `loc.last: msg`).
  - Server `RequestValidationError` handler returns only `{type, loc, msg}` — **never** echoes rejected input values (may contain passwords).
  - Client `ApiException` exposes `message`, `status?`, `detail?` (technical only), `maybeDone: Boolean`, `retryAfter?`, `unauthorized` (`status == 401`), `lockedOut` (`status == 429 && message contains "auth attempts"`).
  - **`maybeDone` classification:** For mutations:
    - Network errors **before** send (`refused`, `host lookup`, `unreachable`, `no route to host`, `handshake`, `http connection timed out`) -> `maybeDone = false`.
    - Other transport failures / timeouts / non-JSON responses -> `maybeDone = true` ("may or may not have been done; check before retrying").
    - HTTP `>= 500` with no JSON server sentence, or `503` with `Retry-After` -> `maybeDone = true`.
    - HTTP `< 500` or `>= 500` with an explicit server JSON message (except `503` + `Retry-After`) -> `maybeDone = false`.
- **Server version compatibility (`_ifKnown`):** New optional read endpoints (`answer-sources`, `guided-questions`) treat `404`/`405` as `null` (feature unavailable on older server) rather than failing the flow.

### 3.4 Idempotency Contract (`Idempotency-Key` + `repeats.py` + `TapMemory`)
- **Client side (`ApiClient._once` + `TapMemory`):**
  - Every mutating request (`POST`/`PUT`/`PATCH`/`DELETE`, multipart uploads, and non-read tools) sends `Idempotency-Key: <32-hex-char CSPRNG token>`.
  - Deduplication key is `digestOf("$method $path $body")` (64-bit FNV-1a hex + base36 length — **never** stores raw body text).
  - In-flight map (`_underWay`) joins simultaneous duplicate taps to the exact same `Future` (double-tap safety).
  - Unconfirmed taps (`status >= 500` or `maybeDone == true` or transport drop) retain their `Idempotency-Key` in `taps.json` for up to `10 minutes`, surviving app kill/restart so retrying the same tap replays safely instead of double-applying/double-sending.
  - Clear responses (`status < 500` and `!maybeDone`) immediately remove the tap entry so a subsequent intentional tap gets a fresh key.
  - **Private paths NEVER persisted to `taps.json`:** Paths matching `/(secrets|accounts|browser|notifications)/|/attention_resolve|/whatsapp_` keep their in-flight key in memory only so digests of passwords/codes/tokens are never written to disk.
- **Server side (`backend/hub/repeats.py`):**
  - Header: `Idempotency-Key` (trimmed, max `200` chars). Key hashed via SHA-256 with `(method, path, Authorization, idempotency_key_or_body)`.
  - Persisted in SQLite table `client_taps(id, thing, by_body, boot, status, reply, at)`.
  - Retention: `KEEP_SEC = 86400 s` (24 h); `SAME_BODY_SEC = 120 s` (legacy apps without header); `PENDING_SEC = 600 s` (in-progress crash recovery); `MAX_REPLY = 262144` bytes (256 KB); only `status < 300` cached.
  - Replay response header: `Idempotent-Replay: true`.
  - Concurrent duplicate while still executing: `HTTP 503` with `Retry-After: 5` and `"This is still being done. Its result appears in a moment."`.
  - **Legacy headerless fallback (`BY_BODY`):** Applies body-based dedupe to `/api/v1/form-questions/answer`, `/api/v1/tools/attention_resolve`, `/api/v1/tools/alarm_set`, `/api/v1/tools/form_answer`. Cleared whenever client reads any `LOOKS` endpoint (`/api/v1/form-questions`, `/api/v1/review`, `/api/v1/tools/attention_list`, `/api/v1/tools/alarm_list`, `/api/v1/tools/form_questions`, `/api/v1/tools/hub_status`).
  - **Never replay stored response (always re-execute, invalidate related cache on `< 300`):**
    - `GET`/`HEAD`/`OPTIONS`, `PUT`/`PATCH` (`repeats.thing()` returns `(False, path)` for any method not in `("POST", "DELETE")`), and `multipart/*` uploads (server skips `_once` middleware on multipart!).
    - `STOPS`: `/api/v1/tools/autopilot_stop`, `/api/v1/tools/cancel_run` (also invalidates *all* cached replies).
    - `SIGN_INS`: `/api/v1/tools/login_platform`, `/api/v1/tools/unlink_platform`, `/api/v1/browser/session`.
    - `/api/v1/documents/*`.
    - `/api/v1/review/actions` **except** when `action == "retry"` (only `retry` replays; `skip`, `mark_applied`, `not_applied`, `not_this_mail`, `undo` execute fresh).

### 3.5 Privacy, Masking & Data Safety Rules
- **Write-only secrets:** Secret values (`ALLOWED_SECRETS`, Gmail app password, API keys) are never returned. `GET /api/v1/secrets` returns booleans + cooldown info only.
- **Profile redaction:** `_shown()` replaces any key ending in `key|apikey|secret|password|passwd|token` (outside `skill_years`) with `"***"` and runs `keys.redact()` on strings. Sending `"***"` back preserves the stored value (`_unmask`); sending `"***"` when no stored value exists returns `422`.
- **Site accounts zero-credential view:** `GET /api/v1/site-accounts` exposes only host/source/status/state/timestamps/detail — never emails, passwords, or cookies.
- **Form layouts zero-PII:** `GET /api/v1/form-layouts` exposes structural recipes only — never answers or PII.
- **Answer sources zero-PII:** `GET /api/v1/answer-sources` stores only source category, topic code, flow, timestamp, and hashed key — never question text or answer text.
- **Funnel analytics zero-PII:** `GET /api/v1/analytics/funnel` aggregates counts only.
- **Attention DB hygiene:** `PRAGMA secure_delete=ON` overwrites deleted OTP/ID values in SQLite; CAPTCHA PNGs are deleted as soon as an attention request closes.
- **Answer length enforcement:** Max `1000` characters (`code points`, trimmed). Over-limit answers are rejected with `422` and **never** silently truncated.
- **ID numbers / sensitive answers:** Never stored persistently; `StopNote.answers_kept = false` warns the user when an ID number must be re-entered.
- **Filename sanitization:** `Content-Disposition` filenames stripped to basename, control/reserved chars removed, max 80-char stem, forced `.pdf` for resume downloads.
- **Document Vault KYC blocking:** `pan`, `aadhaar`, `passport`, `form16`, `bank_details` are rejected server-side (`403`) at upload and never stored or auto-attached.
- **Remote view headers:** `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff`; signed answer/open links set `X-Frame-Options: DENY` and strict CSP `default-src 'none'`; access logs redact query parameter `k`.
- **API docs disabled by default:** `/docs` and `/openapi.json` are `null` unless `JOBHUB_ENABLE_DOCS=1`.
- **Remote-view IPC:** Directory `0700`, files `0600`, symlink checks enforced.
- **Notifications:** FCM sets `visibility: "PRIVATE"`; ntfy topic (`>= 12` chars `[A-Za-z0-9_-]`) returned only by `POST /api/v1/notifications/ntfy/setup` and never logged.

---

## 4. Complete API Endpoint Table

Total FastAPI route handlers audited: **70** (66 in `backend/hub/api.py`, 1 in `backend/hub/answer_sources.py`, 3 in `backend/hub/guided_questions.py`).

Legend:
- **Auth:** `Bearer` = `Authorization: Bearer <bearer-token>`; `Open` = unauthenticated; `Ticket` / `HMAC(k)` / `Secret(s)` / `Cookie` = alternative auth.
- **Idem:**
  - `S+C` = client sends `Idempotency-Key` AND server caches reply (`repeats.py`).
  - `C-only` = client sends `Idempotency-Key`, but server does NOT cache reply (multipart, `STOPS`, `SIGN_INS`, `documents/*`, non-retry `review/actions`, or `GET`).
  - `Body` = legacy headerless body-hash fallback supported by server (`BY_BODY`).
  - `Seq` = uses `seq` integer batch dedupe (120 s window) instead of `Idempotency-Key`.
  - `N/A` = read-only / non-client endpoint.

### 4.1 System, Discovery & Tools
| Method | Path | Auth | Query / Body | Response | Error Codes | Idem |
| --- | --- | --- | --- | --- | --- | --- |
| `GET` | `/health` | Open | — | `{ok, version, tools, commit}` | `503` `{ok:false, reason}` | N/A |
| `GET` | `/api/v1/tools` | Bearer | — | `{tools: [ToolSpec]}` (66 tools) | `401`, `429` | N/A |
| `POST` | `/api/v1/tools/{name}` | Bearer | JSON object (tool args) | `{tool, is_error, result}` | `401`, `404` unknown tool, `422` non-object/missing required, `429`, `503` busy | `S+C` (except 9 client read-tools, `STOPS`, `SIGN_INS`; `Body` on `attention_resolve`, `alarm_set`, `form_answer`) |
| `POST` | `/mcp` | Bearer | JSON-RPC 2.0 (`initialize`, `ping`, `tools/list`, `tools/call`) or batch array | JSON-RPC response or `202` for notifications | `401`, `429`; RPC `-32700`/`-32600`/`-32601`/`-32602` | `S+C` (if header sent) |

*(Client sends the 9 read-only tools — `hub_status`, `attention_list`, `alarm_list`, `list_jobs`, `list_hr_contacts`, `search_results`, `tracker_report`, `whatsapp_status`, `waiting_decisions` — over `_reads` without `Idempotency-Key`.)*

### 4.2 Activity, Runs, Queue & Analytics
| Method | Path | Auth | Query / Body | Response | Error Codes | Idem |
| --- | --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/today` | Bearer | — | Today's applications and sent HR emails | `401`, `429` | N/A |
| `GET` | `/api/v1/runs` | Bearer | `limit` (1..200, def 30) | `{runs: [RunSummary]}` (queued first) | `401`, `429` | N/A |
| `GET` | `/api/v1/runs/{run_id}` | Bearer | `tail` (1..500, def 80; client asks 120 or 500) | Run status + log tail + `application_outcomes` | `401`, `404`, `429` | N/A |
| `GET` | `/api/v1/queue` | Bearer | — | `{running, queued, max_parallel}` | `401`, `429` | N/A |
| `GET` | `/api/v1/conversion` | Bearer | — | `{platforms: [...], phone: {...}}` | `401`, `429` | N/A |
| `POST` | `/api/v1/conversion/opened` | Bearer | `{task_id: int}` | `{ok: true}` | `401`, `409` no longer available, `422` | `S+C` |
| `GET` | `/api/v1/analytics/funnel` | Bearer | — | Zero-PII funnel metrics | `401`, `429` | N/A |
| `GET` | `/api/v1/answer-sources` | Bearer | `days` (1..30, def 30) | `{days, total, jobs, sources: [{source, count, percent}], asked_most: [{topic, count}]}` | `401`, `422` out of range, `429` | N/A |

### 4.3 Profile, Guided Questions, Standing Answers & Master Prompt
| Method | Path | Auth | Query / Body | Response | Error Codes | Idem |
| --- | --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/profile` | Bearer | — | `{path, yaml, profile, version, title_filter}` (masked) | `401`, `429` | N/A |
| `PUT` | `/api/v1/profile` | Bearer | YAML or JSON body (<= 64 KB); opt header `If-Match: <version>` | `{saved, version, missing_profile_fields, title_filter, experience_recheck?}` | `401`, `409` version mismatch, `413` >64 KB, `422` invalid YAML/schema/mask, `429` | `C-only` |
| `PATCH` | `/api/v1/profile` | Bearer | JSON patch (<= 64 KB); opt header `If-Match: <version>` | Same as `PUT /api/v1/profile` (`screening.skill_years` replaces whole map w/ merge if no `If-Match`) | `401`, `409` no profile/version mismatch, `413`, `422`, `429` | `C-only` |
| `GET` | `/api/v1/profile/guided-questions` | Bearer | — | `{questions: [GuidedQuestion], done}` | `401`, `429` (client treats `404`/`405` as unsupported) | N/A |
| `POST` | `/api/v1/profile/guided-questions/preview` | Bearer | `{answers: {key: value}}` | `{changes: [{key, question, answer, line}], master_prompt, review, saved: false}` | `401`, `422` invalid value/key/full prompt, `429` | `N/A` (client uses `_reads`, pure preview) |
| `POST` | `/api/v1/profile/guided-questions/save` | Bearer | `{answers, review}` | `{saved: true, questions: [...], done}` | `401`, `409` preview stale or no profile, `422`, `429` | `S+C` |
| `GET` | `/api/v1/master-prompt/additions` | Bearer | `company`, `location`, `global_only` (def true) | `{additions: [...]}` | `401`, `429` | N/A |
| `POST` | `/api/v1/master-prompt/generate` | Bearer | `{brief?, existing_prompt?}` | Draft Master Profile Prompt | `401`, `422` length/type, `502` LLM error, `429` | `S+C` |
| `POST` | `/api/v1/qa/preview` | Bearer | `{question, kind?, multi?, options?, max_chars?, master_prompt?, company?, title?, location?, description?}` | `{result: {..., source}}` (`source`: `profile`\|`saved_answer`\|`rule`\|`master_prompt`\|`ai`\|`""`) | `401`, `422` invalid question (1..400 chars), `429` | `S+C` |

### 4.4 Form Questions, Layouts & Review Inbox
| Method | Path | Auth | Query / Body | Response | Error Codes | Idem |
| --- | --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/form-questions` | Bearer | `all` (bool, def false) | `{questions: [...]}` (pending or all incl. Memory Vault) | `401`, `429` | N/A (`LOOKS`) |
| `POST` | `/api/v1/form-questions/answer` | Bearer | `{id: int, answer: str, country?: str}` (`id < 0` answers live waiting form `-id`; `id > 0` saves persistent answer) | `{saved: bool, declined?: true}` | `401`, `422` >1000 chars/empty/invalid id, `429` | `S+C`, `Body` |
| `POST` | `/api/v1/form-questions/custom` | Bearer | `{question: str, answer: str}` | `{ok: true}` | `401`, `422` short/empty/employer-specific, `429` | `S+C` |
| `DELETE` | `/api/v1/form-questions/{qid}` | Bearer | Path `qid` (1..int64 max) | `{deleted: bool}` | `401`, `422`, `429` | `S+C` |
| `GET` | `/api/v1/form-layouts` | Bearer | `limit` (def 100), `ats`, `host` | `{layouts: [...]}` (zero PII) | `401`, `429` | N/A |
| `GET` | `/api/v1/review` | Bearer | — | `{counts: {need: int}, items: [ReviewItem]}` | `401`, `429` | N/A (`LOOKS`) |
| `POST` | `/api/v1/review/actions` | Bearer | `{action, job_ids: [int], dry_run?: bool, task_ids?: {jobIdStr: taskId}}` (`action` in `retry`\|`skip`\|`mark_applied`\|`not_applied`\|`not_this_mail`\|`undo`) | `{done: [int], skipped: [{job_id, reason, reason_code?}], run_id?}` | `401`, `422` invalid action/ids, `429` | `S+C` **only** for `retry`; `C-only` for others |
| `POST` | `/api/v1/review/confirm-email` | Bearer | — | Read-only Gmail reconciliation result | `401`, `429` | `S+C` |

### 4.5 Attention, Remote Sign-In Browser & WebView Copilot
| Method | Path | Auth | Query / Body | Response | Error Codes | Idem |
| --- | --- | --- | --- | --- | --- | --- |
| `POST` | `/api/v1/browser/session` | Bearer | `{platform: linkedin\|naukri\|indeed, mode?: vnc\|inapp}` | `inapp`: `{platform, mode, run_id, queued, reused, position, note}`; `vnc`: adds `{url, expires_in}` | `401`, `409` active conflicting window, `422`, `429` | `C-only` (`SIGN_INS`) |
| `GET` | `/api/v1/browser/session/{run_id}/attention` | Bearer | Path `run_id` (<=100 chars) | `{run_id, attention_id?, status, site?}` (`status:"starting"` if none yet) | `401`, `422`, `429` | N/A |
| `GET` | `/api/v1/browser/enter` | Ticket (`t`) | `t=<single-use-ticket>` | `303` redirect to noVNC + sets `HttpOnly; Secure; SameSite=Lax` cookie | `401` expired/used, `429` | N/A |
| `GET` | `/internal/browser-auth` | Cookie | — | `204` if valid cookie | `401` | N/A |
| `GET` | `/api/v1/attention/open` | HMAC (`k`) | `id`, `k` (browser kinds only) | `303` redirect to noVNC + cookie | `403` expired/invalid, `429` | N/A |
| `GET` | `/api/v1/attention/answer` | HMAC (`k`) | `id`, `k` (value kinds only) | HTML answer form (`maxlength=1000`, Yes/No buttons for suggestions) | `403`, `429` | N/A |
| `POST` | `/api/v1/attention/answer` | HMAC (`k`) | Form: `id`, `k`, `value` (<=1000 chars) | HTML result page (remembers late answers) | `403`, `429` | N/A |
| `GET` | `/api/v1/attention/{rid}/image` | Bearer | Path `rid` | `image/png` CAPTCHA block (`no-store`) | `401`, `404` closed/no image, `429` | N/A |
| `GET` | `/api/v1/attention/{rid}/view/frame` | Bearer | `wait_ms` (0..10000), `q` (`low`\|`auto`\|`high`), `w` (max width); req header `If-None-Match` | `200` JPEG + meta headers, `304` unchanged, `204` no frame yet (`X-Session-State`, `X-Capture-Error?`) | `401`, `404` finished/skipped, `429` view busy | N/A |
| `POST` | `/api/v1/attention/{rid}/view/input` | Bearer | Single command OR `{commands: [1..20], seq: int}` (incl. `{type:"create_account"}`) | `{ok: true, seq, queued: true, type?}` + `X-Remote-Features` | `401`, `404` closed/finished, `422` invalid/not offered, `429` rate limit | `Seq` (regular input); `S+C` (`create_account` uses `_change('POST', ...)`) |
| `GET` | `/api/v1/copilot/payload` | Bearer | `job_id: int` | Safe autofill payload (no KYC or unapproved `ask`-tier docs) | `401`, `404`, `422`, `429` | N/A |
| `POST` | `/api/v1/copilot/draft-answers` | Bearer | `{job_id: int, questions: [1..25 items]}` | Draft grounded answers (never auto-submits) | `401`, `404`, `422`, `429` | `S+C` |
| `POST` | `/api/v1/copilot/answer` | Bearer | `{job_id: int, question: obj, answer: any, save: bool}` | Answer result + page fill script | `401`, `404`, `422`, `429` | `S+C` |
| `POST` | `/api/v1/copilot/mark-submitted` | Bearer | `{job_id: int, task_id?: int, url?: str}` | Marks job `form_unconfirmed` for Gmail receipt confirmation | `401`, `404`, `422`, `429` | `S+C` |

**Remote-view response headers (`GET /api/v1/attention/{rid}/view/frame`):**
- `X-Remote-Features`: comma-separated subset of `wait_ms,quality,batch,seq,dblclick,longpress,drag,scroll,paste,clear,forward,shortcuts,create_account`. (Missing header = older server; hide unsupported controls.)
- `X-Page-Width`, `X-Page-Height` (default `1280` x `780`).
- `X-Page-Url`, `X-Page-Title` (URL-percent-encoded; decode client-side).
- `ETag`: 16-hex frame signature.
- `X-Session-State`, `X-Capture-Error` (on `204`).
- `X-Sign-In-Options`: contains `create_account` only when server offers account creation on this page.
- `X-Page-Note`: `google_sign_in_blocked` indicates Google refuses sign-in in this automated browser window.

### 4.6 Resume & Document Vault
| Method | Path | Auth | Query / Body | Response | Error Codes | Idem |
| --- | --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/resume` | Bearer | — | Resume metadata (name, size, hash, skills, readable) | `401`, `429` | N/A |
| `POST` | `/api/v1/resume` | Bearer | Multipart `file` (PDF <=5 MB); query `update_profile` (def true), `replace_search` (def false), `sync_naukri` (def false) | `{saved, bytes, resume, profile_update?, naukri_sync?}` | `401`, `413` >5 MB, `422` invalid PDF/path, `429` | `C-only` (multipart) |
| `GET` | `/api/v1/resume/file` | Bearer | — | `application/pdf` (`Cache-Control: no-store`, `Content-Disposition`) | `401`, `404` none uploaded, `422`, `429` | N/A |
| `POST` | `/api/v1/resume/ats` | Bearer | Multipart form `keywords` (<=12000 chars) + optional `file` (PDF <=5 MB) | ATS report + `source: "saved"\|"upload"` (does not replace active resume) | `401`, `413`, `422`, `429` | `C-only` (multipart) |
| `GET` | `/api/v1/documents` | Bearer | — | `{documents: [VaultDoc], max_bytes: 5242880}` | `401`, `429` | N/A |
| `POST` | `/api/v1/documents/{doc_type}` | Bearer | Multipart `file` (<=5 MB; magic-byte & ext verified) | `{document: VaultDoc}` | `401`, `403` blocked KYC type, `413`, `422` bad type/ext/magic/empty, `429` | `C-only` |
| `GET` | `/api/v1/documents/{doc_type}/file` | Bearer | Path `doc_type` | Document binary with stored MIME + filename | `401`, `404`, `422`, `429` | N/A |
| `DELETE` | `/api/v1/documents/{doc_type}` | Bearer | Path `doc_type` | `{deleted: bool, doc_type}` | `401`, `422`, `429` | `C-only` |

### 4.7 Accounts, Site Logins & Secrets
| Method | Path | Auth | Query / Body | Response | Error Codes | Idem |
| --- | --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/accounts` | Bearer | — | `{platforms: {linkedin, naukri, indeed: bool}, gmail: {user, app_password: bool}, remote_browser_url}` | `401`, `429` | N/A |
| `GET` | `/api/v1/site-accounts` | Bearer | — | `{accounts: [...]}` (board + employer overview, zero credentials) | `401`, `429` | N/A |
| `PUT` | `/api/v1/accounts/gmail` | Bearer | `{email, app_password (16 chars if non-empty), test?: true}` | `{gmail_user, app_password_saved, tested}` | `401`, `422` invalid email/pw/auth fail, `502` SMTP unreachable, `429` | `C-only` (not saved to `taps.json`) |
| `GET` | `/api/v1/secrets` | Bearer | — | `{secrets: {name: bool}, cooldowns: {key: ...}}` (13 allowed names) | `401`, `429` | N/A |
| `PUT` | `/api/v1/secrets/{name}` | Bearer | `{value: str}` (1..4096 chars) | `{saved: name}` (clears cooldown for that key) | `401`, `404` unknown secret, `422`, `429` | `C-only` (not saved to `taps.json`) |

Allowed secret names (`ALLOWED_SECRETS`): `gmail_app_password`, `reacher.env`, `kiro_api_key`, `llm_api_key`, `groq_api_key`, `openai_api_key`, `gemini_api_key`, `grok_api_key`, `telegram_bot_token`, `firecrawl_api_key`, `jina_api_key`, `openwebninja_api_key`, `serpapi_api_key`.

### 4.8 Recruiter Replies, Naukri Alerts, WhatsApp & Notifications
| Method | Path | Auth | Query / Body | Response | Error Codes | Idem |
| --- | --- | --- | --- | --- | --- | --- |
| `GET` | `/api/v1/emails/replies` | Bearer | `status?`, `limit` (def 50) | `{replies: [...]}` | `401`, `429` | N/A |
| `POST` | `/api/v1/emails/scan` | Bearer | — | Inbox scan result | `401`, `429` | `S+C` |
| `PUT` | `/api/v1/emails/replies/{id}/draft` | Bearer | `{draft: str}` | `{updated: id}` | `401`, `409` not editable / empty / too long, `429` | `C-only` |
| `POST` | `/api/v1/emails/replies/{id}/send` | Bearer | `{draft?, attach_resume?, expected_recipient?}` | `{ok: true, ...}` | `400` failed to send, `401`, `422` unknown field, `429` | `S+C` |
| `POST` | `/api/v1/email_replies/{reply_id}/ignore` | Bearer | — *(note underscore path!)* | `{ok: true, ...}` | `401`, `404` not found, `409` sending/send_uncertain, `429` | `S+C` |
| `GET` | `/api/v1/naukri-alerts` | Bearer | — | Alert sync status | `401`, `429` | N/A |
| `PUT` | `/api/v1/naukri-alerts` | Bearer | `{enabled: bool}` | Updated status | `401`, `422`, `429` | `C-only` |
| `POST` | `/api/v1/naukri-alerts/sync` | Bearer | — | Synced jobs summary | `401`, `429` | `S+C` |
| `POST` | `/api/v1/whatsapp/numbers` | Bearer | Multipart `file` (PDF/Word/Excel/CSV/text); query `company?`, `default_country_code?` | Import summary | `401`, `422` unreadable, `429` | `C-only` (multipart) |
| `POST` | `/api/v1/whatsapp/webhook` | Secret (`s`) | `s=<webhook-secret>`; JSON event | `{ok: true, ...}` | `401` bad secret, `429` | N/A |
| `GET` | `/api/v1/notifications/status` | Bearer | — | `{ntfy: {configured, server, topic_hint}, telegram: {configured}, fcm: {configured, devices}, last_test: {at, sent}}` | `401`, `429` | N/A |
| `POST` | `/api/v1/notifications/ntfy/setup` | Bearer | `{rotate?: bool}` | `{configured, server, topic, subscribe_url, web_url, install_url, fdroid_url}` | `401`, `429` | `S+C` (not saved to `taps.json`) |
| `POST` | `/api/v1/notifications/test` | Bearer | — | `{sent: bool, channels: {ntfy, telegram, fcm}, message?}` | `401`, `429` | `S+C` (not saved to `taps.json`) |
| `POST` | `/api/v1/notifications/fcm-token` | Bearer | `{token: str (1..4096), platform?: "android"}` | `{saved: true}` | `401`, `422`, `429` | `S+C` (not saved to `taps.json`) |

*(Client note: `PUT /api/v1/emails/replies/{id}/draft` uses plural `emails/replies`; ignore uses underscore `email_replies/{reply_id}/ignore`. Also `registerFcmToken` sends `platform`, which the backend currently ignores and stores token newest-first up to 5 tokens.)*

---

## 5. Local Storage & Caching Schema

### 5.1 Android Keystore-Backed Secure Storage (Preferences)
| Key | Type / Format | Lifecycle / Notes |
| --- | --- | --- |
| `base_url` | `String` (HTTPS URL) | Cleared on disconnect; change triggers full wipe of `LastKnownFiles`. |
| `api_token` | `String` (bearer token, >=32 chars) | Cleared on disconnect; change triggers full wipe of `LastKnownFiles`. Retry read once (`10s`, 50ms backoff, `5s`) on cold start if Keystore is slow; never auto-retry on hard failure. |
| `fcm_permission_prompted` | `"true"` / `"false"` | Tracks whether `POST_NOTIFICATIONS` was already prompted. |
| `mails_not_for_job` | JSON array of `"<task_or_job_id>\|<mail_key_or_at>"` | Fallback refusal list when server cannot store `not_this_mail`; capped at **200** entries. |

*(Legacy appearance preference keys are excluded from this headless contract.)*

### 5.2 Disk SWR Cache (`LastKnownFiles` in App-Private Non-Backed-Up Folder)
- **Root layout:** `<cacheRoot>/nextrole_last_known/<digestOf(serverBaseUrl)>/` (one server at a time; opening a different server deletes all other server folders).
  - *Legacy note:* Legacy Dart `lastKnownFilesProvider` used `Directory.systemTemp.path + '/nextrole_last_known'` rather than `privateFolder()`. In Jetpack Compose, use a dedicated non-backed-up app-private directory (e.g., `noBackupFilesDir` or `codeCacheDir`).
- **File naming:** `<KeptAnswer.name>-<digestOf(variant)>.json` (atomic write via `.tmp` + rename).
- **Envelope:** `{"format": 1, "kind": "<name>", "variant": "<variant>", "server": "<digest>", "at": <epochMs>, "data": <cleanedJson>}`.
- **Quotas & TTLs:**
  - `maxFile`: **512 KB** (files exceeding limit are dropped rather than leaving stale copy; reads reject `> 2x maxFile`).
  - `maxTotal`: **4 MB** per server directory (oldest evicted by `modified`).
  - `maxFiles`: **60** files per server directory.
  - `maxAge`: **14 days** (older entries deleted on startup tidy and rejected on read).
  - Clock-skew guard: age `< -5 minutes` invalidates the entry and deletes the file.
  - Dedup write skip: skips rewrite if identical content digest was written within `1 minute`.
  - `onlyToday` rule: invalidates if `at` local calendar date != current local calendar date.

**Exact `KeptAnswer` allowlist (12 entries):**
| Kind | Variant | Sanitization on Write (`_clean`) | `onlyToday` |
| --- | --- | --- | --- |
| `tools` | `""` | Unchanged | No |
| `jobs` | `status\|minScore\|offset\|needsReview\|excludeFailed\|activeOnly\|runId\|sort` *(disk-kept only when `offset == 0` and `runId` empty)* | Strips `active_run_id` and `waiting_for` from every job; rewrites active (`queued`/`running`/display `running`) to `was_running` (`"Was in progress"`, action `view`) | No |
| `job` | `<jobId>` | Same `_oneJob` sanitization as above | No |
| `review` | `""` | Same `_oneJob` sanitization on `items[]` | No |
| `questions` | `""` | Drops `live == true` or `id <= 0` (live waiting form questions are ephemeral!) | No |
| `decisions` | `""` | Unchanged | No |
| `today` | `""` | Unchanged | **Yes** |
| `todayNumbers` | `""` | Keeps **only** `{applications, emails, limit, no_limit}` from `hub_status` | **Yes** |
| `tracker` | `""` | Unchanged | No |
| `funnel` | `""` | Unchanged | No |
| `contacts` | `""` | Unchanged | No |
| `replies` | `<status or "null">` | Unchanged | No |

### 5.3 Idempotency Memory (`taps.json`)
- Stored beside cached answers inside `<cacheRoot>/nextrole_last_known/<digestOf(server)>/taps.json` so it is wiped together on disconnect/server change.
- Stores ONLY `{fnv1aDigest: [idempotencyKeyHex, epochMs]}` — never request payloads.
- TTL: **10 minutes** (pruned on every mutation).
- Excluded paths (memory-only, never written): `/(secrets|accounts|browser|notifications)/|/attention_resolve|/whatsapp_`.

### 5.4 In-Memory Caches, Freshness & Prefetch Contracts
- **`Known<T>` wrapper fields:** `value?`, `at?`, `refreshing`, `failed?`, `current`, `order` (monotonic sequence counter so older responses never overwrite newer ones).
- **Freshness tiers:**
  - **Live-only (`_liveFor = 90 s`, memory-only, NEVER persisted to disk):** `status` (`hub_status`), `runs`, `queue`, `attention`. Invalidates itself with a timer at expiry (`90 s + 1 s`). Consumers must read `.now` (returns `null` when stale) for safety-critical indicators like running state, sign-in waits, or live-send mode.
  - **Private session-only (memory-only, NEVER persisted to disk):** `profile`, `vault` (answered `form_questions`), `accounts`, `site_accounts`, `alarms` (contains live vs practice flag!).
  - **List/disk-backed (`_listFor = 10 min`):** `jobs`, `job`, `review`, `questions`, `decisions`, `today`, `today_numbers`, `tracker`, `funnel`, `contacts`, `replies`, `tools`. Re-fetches in background on reopen if older than **1 minute** (`_askAgainWhenOld`).
  - **In-memory drafts (`AnswerDrafts`):** Unsubmitted form question drafts (`text`, `picked`, `country`) keyed by `(kind, id, questionText)`. Cleared on server change; never stores OTP codes or CAPTCHAs.
  - **In-memory `SeenAnswers`:** LRU cap of **120** slots; monotonically ordered; closed and cleared on server switch.
  - **Prefetch (`FetchAhead`):** Runs only when app is in foreground (`resumed`), server just returned healthy `status`, at most once every **2 minutes**, exponential backoff up to **16 minutes** on error, capped at **60** prefetch requests/hour. Fetches `questions`, default `jobs` list (`to_apply_group`, newest), and first job detail. Also offers `nextJob(id)` while viewing a job.

### 5.5 What Must NEVER Be Served Stale or Persisted
- **NEVER write to disk:** `hub_status` (except `todayNumbers`), `runs`, `queue`, `attention`, `live == true` form questions, `profile`, `memoryVault` (answered Q&A), `accounts`, `site_accounts`, `alarms`, `secrets`, bearer tokens (outside Keystore), OTPs/CAPTCHAs/ID numbers, remote-view JPEG frames, private-path `Idempotency-Key` digests, `AnswerDrafts`.
- **NEVER display as current when stale or offline:** Active running tasks, open sign-in/check/OTP waits, live-send vs practice mode (`dry_run_default`, `real_actions_allowed`), alarm live/practice flags, daily caps beyond current calendar day, and any cached data when `401` / lockout `429` occurs.
- **On disconnect or server/token change:**
  1. Increment wipe generation counter (`_age++`) to drop any late in-flight disk writes.
  2. Delete entire `nextrole_last_known/` directory recursively (all cached answers + `taps.json`).
  3. Clear `SeenAnswers`, `OwnChanges`, `UndoBar`, `AnswerDrafts`, and reset `ApiClient`.
  4. Call `RunNotice.disconnected()` -> `hideRun(forget = true)` to remove ongoing notification and forget dismissed run ID.
  5. Clear `base_url` and `api_token` from Keystore.
  6. On cold start, if `!settings.configured`, run `wipe()` again to recover from crash mid-disconnect.

---

## 6. Domain Data Models & State Machines

### 6.1 Jobs & Pipeline Groups
- **Job ID extraction:** `job_id ?? id`.
- **Phone handoff URL priority (`pageOnPhone`):** First `http(s)://` value among `handoff_url`, `apply_url`, `url`.
- **Pipeline status groups (`JobFilter`):**
  - `to_apply_group`: `new`, `scored`, `previewed`, `queued`, `running`, `retryable`
  - `applied_group`: `applied`, `already_applied`, `emailed`, `replied`
  - `failed_group`: `error`, `failed`, `retryable`
  - `archived_group`: `skip`, `closed`
  - Default filter: `to_apply_group`, `sort="newest"`, `limit=30`.
- **Server `application_display` states (15 canonical states + `was_running` local cache state):**
  | `display.state` | Default Label | Default Action |
  | --- | --- | --- |
  | `running` | `Applying…` | `view_progress` |
  | `applied` | `Applied` | `view` |
  | `already_applied` | `Applied earlier` | `view` |
  | `check_sent` | `Check if sent` | `confirm_sent` |
  | `requires_input` | `Needs your answers` | `answer` |
  | `human_check` | `Human check on site` | `solve_on_site` |
  | `sign_in` | `Sign in needed` | `sign_in` |
  | `company_site` | `Apply on company site` | `open_site` (includes `url`) |
  | `retryable` | `Will retry later` | `retry` |
  | `failed` | `Failed` (or `"Job link changed"` for `posting_redirected`; `"Not retried by itself"` per newer contract) | `view_reason` (or `retry`) |
  | `closed` | `Job closed` | `archive` |
  | `previewed` | `Preview only` | `apply` |
  | `emailed` | `Emailed HR` | `view` |
  | `skipped` | `Skipped` | `view` |
  | `ready` | `Ready to apply` | `apply` |
  | `was_running` *(local cache only)* | `Was in progress` | `view` |

- **New job contract fields (all optional for backward compatibility):**
  - `waiting_for`: `{kind, text, job_id?, position?, attention_id?}` where `kind` in `your_sign_in`, `your_check`, `your_code`, `your_answer`, `your_choice` (`needsOwner = true`), `queue`, `other_job`, `starting`, `pause`, or `other`.
  - `retry`: `{automatic, possible, text, waiting?}` — show Retry **only** when `possible == true` and `retry_blocked_reason` is absent (or `retry_after` has passed).
  - `undo`: `{action: "applied"|"not_sent", at, label}` — renders Undo button calling `POST /api/v1/review/actions` with `action: "undo"`. Absent = no Undo button.
  - `stopped`: `{answered, answers_kept, site_words, what, sent: "no"|"maybe", options: [retry|open_on_phone|skip|sent|not_sent], retry_blocked}` — render `options` in server-supplied order. Never label `sent == "maybe"` as "not sent".
  - `retry_blocked_reason` (string) + optional `retry_after` (ISO datetime). Without `retry_after`, Retry is permanently blocked — hide Retry and show reason.

### 6.2 Application Tasks, Lanes, Stages & Outcome Codes
- **`ApplicationLaunch`:** Parses batch apply response (`routes`, `done`, `skipped`, `run_id`, `run_ids`, `lanes`, `job_run_ids`). Only maps `fallbackRunId` to jobs when **exactly 1** distinct run ID exists across the entire payload (prevents cross-lane cancel/open bugs). `skipped[]` items may carry `reason_code`: `owner_hold` or `platform_pause`.
- **Task states (`REVIEW_STATES` + terminal/active):**
  - Active: `queued`, `running`
  - Review: `requires_input`, `human_check`, `login_required`, `needs_review`, `form_unconfirmed`, `failed`
  - Terminal/other: `applied`, `already_applied`, `previewed`, `retryable`, `closed`, `cancelled`, `emailed`, `skip`
- **Task stages (`taskStageLabel`):**
  - `browser_start`, `session_check`, `navigation`, `form_scan`, `apply_click`, `sign_in` (`"Signing in or creating the account"`), `filling` (`"Filling the form"` — **the only stage where server guarantees `nothingSentYet == true`**), `drawer`, `confirmation`.
- **`TaskOutcome` fields:** `reason_code`, `reason` (always prefer server text), `site_message`, `account_issue`, `sign_in_site` (for `other_site_unfinished`), `resume_action` (`"upload_later"`), `screenshot`, `missing_fields[]` (`{label, kind, group, options[]}`), `submission_confirmed` (only `true` = proven sent!), `submission_attempted` (`false && !provenSent` = surely not sent), plus optional evidence (`apply_press {kind, proof, requests}`, `entry_buttons`, `external_detail`, `no_tab`, `destination_refused`, `board_request`, `receipt_text`, `click_error`).
- **Known `reason_code` values:** `site_refused` (in `NOT_SENT_CODES`), `resume_upload_failed` (in `NOT_SENT_CODES`), `job_site`, `apply_unclear`, `workday_apply_missing`, `step_stuck`, `job_timeout`, `signup_in_progress`, `owner_hold`, `platform_pause`, `limit_check_busy`, `posting_mismatch`, `ambiguous_posting`, `unverified_redirect`, `unsupported_control`, `account_required`, `posting_redirected`, `consent_required`, `second_confirmation`, `several_forms`, `value_replaced`, `unstable_form`, `manual_review`, `no_form`, `apply_yourself`, `resume_not_selected`, `captcha`, `human_verification`, `captcha_timeout`, `unconfirmed`, `submission_unconfirmed`, `form_unconfirmed`, `login_required`, `login_expired`, `posting_unavailable`, `access_denied`, `restricted`, `rate_limited`, `navigation_failed`, `navigation_stalled`, `http_error`, `browser_action_error`, `browser_start_failed`, `retryable_error`, `failed_before_form`.
- **Known `account_issue` values:** `wrong_code`, `employer_unknown`, `other_site_unfinished` (with `sign_in_site`), `password_rule`, `signup_question`, `signup_in_progress`, `still_signup_form`, `mail_timeout`, `sign_in_unavailable`. (Server supplies human sentence in `reason`.)

### 6.3 Review Inbox & Offered Receipt Mail
- **`need` priority order (`NEED_ORDER`):** `answer` -> `check_sent` -> `company_site` -> `human_check` -> `sign_in` -> `error`.
- **Review actions (`POST /api/v1/review/actions`):** `retry`, `skip`, `mark_applied`, `not_applied` (requires `task_ids[jobId]` matching latest task!), `not_this_mail`, `undo`. Up to 100 job IDs.
- **`OfferedReceipt` (`maybe_receipt` when `need == "check_sent"`):** `{from, subject, at, key?, also: [{job_id, title, company}]}`. Must display `also[]` candidates before owner confirms Yes.

### 6.4 Questions, Answer Sources, Standing Answers, Guided Questions & Profile
- **`AnswerSource` enum:** `profile`, `saved_answer`, `rule`, `master_prompt`, `ai`, `owner`.
- **`AnswerLimit`:** Default `max_chars = 1000` (trimmed Unicode code points); checked client-side before sending and enforced server-side (`422`).
- **Question text hints:** Server may append `"(numbers only)"` or `"(this box does not take \"<reply>\")"` — display verbatim.
- **Live vs persistent questions:** `id < 0` or `live == true` = waiting form question (ephemeral, never cached on disk); `id > 0` = persistent `form_qa` row (answered rows populate Memory Vault). `declined == true` response means suggested answer was rejected and question remains open.
- **Standing answers (`profile.answer_rules`, each `true | false | null` where `null` = ask each time):**
  1. `relatives_at_company`
  2. `worked_at_company_before`
  3. `office_days_in_my_cities`
  4. `interview_on_working_days`
  5. `other_paid_work`
  6. `fixed_term_contract`
  7. `night_or_overseas_shift`
  8. `other_job_offers`
  9. `restrictive_agreement`
  10. `salary_without_currency` *(not in guided questions; requires dedicated switch — `true` formats foreign forms lacking currency as `<amount> INR per year`)*
- **`TitleFilter`:** `{include, exclude, source: "own"|"job titles", left_out: [titles refused by own filter]}`. Warn when `left_out` is non-empty.
- **`GuidedQuestion`:** `{key, group, type, question, options: [{value, label}], unit, min, max, whole, required}`.
  - Types: `text`, `email`, `phone`, `url` (string), `number` (numeric, optional `whole`/`min`/`max`), `yes_no` (`"yes"|"no"`), `yes_no_ask` (`"yes"|"no"|"ask"`), `choice` (option value), `list` (array of strings, <=20, no `,`/`;`), `money` (`{amount, currency (3-letter ISO), period: year|month|week|day|hour, basis: ""|gross|net}`), `unknown` (skip).
  - Covers core identity/work/education/notice/location/work-permission/compensation/personal facts, up to `10` missing `skill_years.<skill>`, and the first `9` standing answers.
  - Preview/Save workflow requires passing exact `review` token from `preview` back to `save` (`409` forces re-preview).
- **Profile schema (`profile.yaml`):**
  - Required top-level objects: `applicant`, `compensation`, `search`, `limits`, `hr_outreach`, `safety`. Optional: `autopilot`, `screening`, `answer_rules`, `post_scan`, `human_help`, `browser`, `notifications`, `llm`.
  - `safety`: `confirmed_by_user` (bool), `dry_run_default` (bool — practice mode safety lock: server preserves `true` on unversioned saves if ambiguous).
  - `applicant.master_prompt`: max `24,000` chars.
  - `limits` / `autopilot`: numeric limits support `null` = unlimited, `0` = none, integer >=0; `platform_apply_minutes` (0..120], `platform_cooldown_hours` (0..168]; `min_job_years`/`max_job_years` [0..30] with `min <= max`.
  - `profile_patch` rules: Blank optional integers/numbers stay `null` (never coerce malformed input to `0`). Only changed fields are PATCHed (preserving unrelated server fields).

### 6.5 Attention Requests & Remote Browser Commands
- **Attention kinds:**
  - `VALUE_KINDS`: `otp`, `question` (`needs_value = true`; answered via `attention_resolve` or signed `/attention/answer` link).
  - `BROWSER_KINDS`: `login`, `human_check` (uses in-app remote view or legacy VNC link).
- **Attention statuses:** `open`, `done`, `skipped`, `expired`.
- **Attention fields:** `id`, `kind`, `site`, `url`, `job`, `reason` (up to `300` chars for sign-ins — display in full; one job may open multiple sign-in requests), `status`, `created`, `expires`, `resolved_at`, `has_image` (CAPTCHA PNG), `qtype` (`""` | `"captcha"` | `"checkbox_group"` | `"radio"`), `run_id`, `location`, `qkey`, `expect`.
- **Remote-view input commands (`POST /api/v1/attention/{rid}/view/input`):**
  - `click`, `dblclick`, `longpress` (`x, y` in `[0,1]`)
  - `drag` (`x, y, x2, y2` in `[0,1]`)
  - `wheel` (`dx, dy` in `[-2000, 2000]`)
  - `scroll` (`x, y` in `[0,1]`, `dx, dy` in `[-2000, 2000]`)
  - `text`, `paste` (`text` length `1..500`)
  - `clear`
  - `key` (allowlist: `Enter`, `Backspace`, `Tab`, `Escape`, `ArrowUp`, `ArrowDown`, `ArrowLeft`, `ArrowRight`, `Space`, `Delete`, `Home`, `End`, `PageUp`, `PageDown`, `Shift+Tab`, `Ctrl+A`, `Ctrl+Z`)
  - `nav` (`action`: `back` | `forward` | `reload`)
  - `create_account` (only when `X-Sign-In-Options` contains `create_account`; ends the request automatically — **do NOT also send Done**)
  - Rate limit: `30/s`, burst `90`; batch max `20` commands; queue max `64 KB`; `seq` dedupe window `120 s`.

### 6.6 Waiting Decisions, Replies, Contacts, WhatsApp, Naukri Alerts, Site Accounts, Vault, Resume & Automation
- **`WaitingDecisions`:**
  - `UnsureMessage`: `{kind: "email"|"whatsapp"|"reply", id, to, subject, check, at}`
  - `OutageJob`: `{job_id, title, company, to, at, maybe_sent}`
- **Recruiter email replies (`email_replies`):**
  - Statuses: `pending_review`, `sending`, `sent`, `send_uncertain`, `ignored`.
  - Editing draft allowed only when `pending_review` and not `ignored`. Ignoring forbidden during `sending`/`send_uncertain` (`409`).
- **HR contacts (`hr_contacts`):** `confidence` (`low`\|`medium`\|`high`), `status` (e.g., `replied`, `bounced`), `email`, `company`, `source_url`, `role`, `city`.
- **WhatsApp:**
  - Link methods: QR data URL OR 8-char pairing code (`phone` with country code).
  - Contact statuses: `new`, `sent`, `replied`, `optout`, `no_whatsapp`, `failed`.
  - Settings: `template` (`{name} {candidate} {role} {company}`), `daily_cap` (1..50), `delay_sec`, `default_country_code`, `recipients_expect_my_message` (must be `true` before any live send).
  - Live send requires BOTH profile live-actions switch AND `recipients_expect_my_message == true`. Daily cap, pauses, and 30-day no-repeat enforced.
- **Naukri alerts:** `{enabled}` toggle + manual email sync (`POST /api/v1/naukri-alerts/sync`).
- **Site accounts (`GET /api/v1/site-accounts`):**
  - `status`: `pending` \| `confirmed`
  - `source`: `created_by_app` \| `signed_in_by_you`
  - `state`: `unfinished` (e.g. tapping Done alone without server verifying sign-in) \| `needs_sign_in` \| `signed_in` \| `saved`
  - Show `detail` verbatim. Never displays emails/passwords/cookies.
- **Document Vault (3 tiers, 5 MB max, magic-byte & extension verified):**
  - `auto` (attached automatically when requested): `cover_letter` (`.pdf/.docx/.doc`), `certifications` (`.pdf/.png/.jpg/.jpeg`), `degree` (`.pdf/.png/.jpg/.jpeg`), `photo` (`.jpg/.jpeg/.png`), `portfolio` (`.pdf`).
  - `ask` (never auto-attached silently; requires approval): `payslips`, `offer_letter`, `relieving_letter` (`.pdf`).
  - `blocked` (rejected `403` on upload, never stored): `pan`, `aadhaar`, `passport`, `form16`, `bank_details`.
- **Resume & ATS:** Active PDF (<=5 MB, validated extractable text). Upload options: `update_profile`, `replace_search`, `sync_naukri`. ATS check supports temporary PDF or saved resume + up to `12,000` chars keywords.
- **Automation status (`AutomationStatus` over `hub_status`):**
  - States: `Paused` (`autopilot.stopped == true`), `Running` (`autopilot-*` in `runs.running`), `Scheduler offline` (`scheduler.thread_running == false`), `Scheduled`, `Status unavailable`, `Idle`.
  - Modes: `Practice` (`dry_run == true`), `Live sends on` (`dry_run == false && real_actions_allowed == true`), `Live sends blocked`, `Mode unknown`.
  - **`PausedService` alerts (from `services_down` + `llm.breaker`):** `mail` (password rejected vs sending paused), `mail_read`, `whatsapp`, `ai` (credits exhausted / key rejected / breaker open with `open_until`), `browser`, `naukri_search` (unless on cooldown), `disk` (`disk_free_mb`).
  - **Alarms:** `id`, `label`, `time` (`HH:MM` 24h server-local), `days` (`mon`..`sun`, empty = every day), `tasks` (`find_emails`, `send_emails`, `bulk_email`, `linkedin_apply`, `naukri_apply`, `scan_posts`, `global_search`, `autopilot`, `all`), `enabled`, `dry_run?`, `auto_apply?`, `bulk_limit` (1..100). Max **3** concurrent runs in FIFO queue.
- **Quick Find index:** Client-side fuzzy/typo-tolerant search (`_distance`, diacritic folding, filler-word removal, Unicode + `C++/C#/.NET`) across screens, actions, settings, up to 100 open jobs (max 8 shown), and server tools (max 20 results). Marks `goesOut=true` for outbound actions/tools.

### 6.7 Complete Catalog of All 66 Hub / MCP Tools
Verified directly from `backend/hub/server_tools_schema.py` (`TOOLS`: **66**, `REQUIRED`: **23**, `ANNOT`: **63**; 3 tools omitted from `ANNOT` default to `WRITE`: `scan_hiring_posts`, `decide_message`, `retry_outage_jobs`).

Flag legend: `R` = readOnly, `W` = write, `D` = destructive, `I` = idempotent, `O` = openWorld (external network/side effects), `dry` = accepts `dry_run`.

| # | Tool Name | Flags | `dry` | Required Args | Purpose |
| --- | --- | --- | --- | --- | --- |
| 1 | `hub_status` | `RI` | No | — | Readiness, caps, paused services, credentials present, scheduler, runs |
| 2 | `review_application` | `W` | No | `job_id`, `task_id`, `outcome` | Record owner check (`applied`\|`not_submitted`) on uncertain application |
| 3 | `login_platform` | `W` | No | `platform` | Open sign-in browser (`naukri`\|`indeed`\|`linkedin`) |
| 4 | `apply_jobs` | `WDO` | Yes | `platform` | Search + apply on Naukri/LinkedIn or discover Indeed + handoffs |
| 5 | `search_jobs` | `WO` | Yes | — | Public LinkedIn job search; opt `save` / `auto_apply` |
| 6 | `job_detail` | `RIO` | No | `id` | Fetch LinkedIn job description |
| 7 | `tailor_application` | `RI` | No | `job_url_or_id` | Return tailoring workspace files |
| 8 | `prepare_linkedin` | `W` | No | — | Write assisted bot config + command |
| 9 | `scan_hiring_posts` | `W` *(no ANNOT)* | Yes | — | Scan LinkedIn hiring posts; opt `auto_apply` |
| 10 | `career_scan` | `WO` | No | — | Crawl company career pages via Firecrawl |
| 11 | `career_page_scan` | `WO` | No | — | Scan user-supplied career/ATS URLs |
| 12 | `career_page_results` | `RI` | No | `run_id` | Results from `career_page_scan` |
| 13 | `career_apply` | `WDO` | Yes | — | Fill & submit company career-page forms |
| 14 | `hiring_post_queries` | `RI` | No | — | Prebuilt web-search queries for hiring posts |
| 15 | `add_hr_contact` | `W` | No | `email`, `source_url` | Store HR/recruiter contact |
| 16 | `find_hr_emails` | `WO` | No | — | Discover HR emails by location/industry |
| 17 | `list_hr_contacts` | `RI` | No | — | List stored HR contacts |
| 18 | `send_hr_emails` | `WDO` | Yes | — | Bulk email best-matched HR contacts with resume |
| 19 | `send_email` | `WDO` | Yes | `to`, `subject`, `body` | Send one custom email from Gmail |
| 20 | `run_status` | `RI` | No | `run_id` | Status + log tail for background run |
| 21 | `tracker_report` | `RI` | No | — | Counts of apps, HR contacts, emails, activity |
| 22 | `autopilot_run` | `WDO` | Yes | — | End-to-end discover, score, apply, email |
| 23 | `list_jobs` | `RI` | No | — | Filter/list pipeline jobs |
| 24 | `job_match` | `RI` | No | `job_id` | Resume evidence, gaps, experience check |
| 25 | `find_contact` | `RIO` | No | — | Find best email for job/company |
| 26 | `verify_email` | `RIO` | No | `email` | Syntax/MX/SMTP/Reacher check |
| 27 | `compose_email` | `RI` | No | — | Draft tailored application email (no send) |
| 28 | `generate_linkedin_pitch` | `RI` | No | — | Draft <=300-char LinkedIn pitch |
| 29 | `cancel_run` | `WI` | No | `run_id` | Stop a background run |
| 30 | `autopilot_stop` | `WI` | No | `on` | Global kill switch (`data/STOP`) |
| 31 | `suppress_contact` | `WI` | No | `email_or_domain` | Permanently suppress address/domain |
| 32 | `guard_job_posting` | `RI` | No | `jd_text` | Sanitize JD + prompt-injection/homoglyph scan |
| 33 | `verify_resume_pdf` | `RI` | No | — | Extract text + keyword check on saved resume |
| 34 | `find_company_emails` | `RIO` | No | — | Multi-source company email discovery + verify |
| 35 | `mailscout_find_emails` | `RIO` | No | `domain` | MailScout email discovery + SMTP check |
| 36 | `verdict_email_tool` | `RIO` | No | — | Verdict discover/verify/audit |
| 37 | `lead_finder_search` | `RIO` | No | — | Lead Finder decision-maker/HR discovery |
| 38 | `multi_board_search` | `RIO` | No | — | JobSpy multi-board read-only search |
| 39 | `resume_info` | `RI` | No | — | Active resume metadata |
| 40 | `resume_to_profile` | `W` | No | — | Extract facts/skills/titles from resume (preview default) |
| 41 | `sync_resume` | `WDO` | Yes | — | Replace resume on Naukri profile |
| 42 | `unlink_platform` | `WD` | No | `platform` | Delete saved LinkedIn/Naukri/Indeed browser session |
| 43 | `scheduler_status` | `RI` | No | — | Interval scheduler status |
| 44 | `global_search` | `WO` | Yes | — | Multi-board search across all keywords x locations; opt `auto_apply` |
| 45 | `search_results` | `RI` | No | `run_id` | Ranked results of `global_search` |
| 46 | `apply_to_jobs` | `WDO` | Yes | `job_ids` | Apply only to selected job IDs |
| 47 | `alarm_list` | `RI` | No | — | List clock-time alarms |
| 48 | `alarm_set` | `WI` | Yes | — | Create/update scheduled alarm |
| 49 | `alarm_delete` | `WD` | No | `id` | Delete an alarm |
| 50 | `alarm_run_now` | `WDO` | Yes | — | Trigger alarm or ad-hoc tasks immediately |
| 51 | `whatsapp_status` | `RIO` | No | — | Gateway status, link state, caps, counts |
| 52 | `whatsapp_link` | `WO` | No | — | Request QR code or 8-char phone pairing code |
| 53 | `whatsapp_unlink` | `WD` | No | — | Log out linked WhatsApp session |
| 54 | `whatsapp_settings` | `WI` | No | — | Template, daily cap, delay, consent flag |
| 55 | `whatsapp_import_numbers` | `W` | No | — | Import pasted numbers (sends nothing) |
| 56 | `whatsapp_contacts` | `RI` | No | — | List WhatsApp contacts |
| 57 | `whatsapp_send` | `WDO` | Yes | — | Bulk WhatsApp send with resume attached |
| 58 | `queue_status` | `RI` | No | — | Running/waiting runs (limit 3) |
| 59 | `attention_list` | `RI` | No | — | Open human-help requests |
| 60 | `attention_history` | `RI` | No | — | Aggregated history counts (`1..2160` h) |
| 61 | `form_questions` | `RI` | No | — | Unanswered (or all) form questions |
| 62 | `form_answer` | `WI` | No | `id`, `answer` | Save reusable form answer |
| 63 | `waiting_decisions` | `RI` | No | — | Unsure messages & outage-failed jobs |
| 64 | `decide_message` | `W` *(no ANNOT)* | No | `kind`, `id`, `sent` | Resolve unsure email/WhatsApp/reply |
| 65 | `retry_outage_jobs` | `W` *(no ANNOT)* | No | — | Re-queue outage-failed jobs |
| 66 | `attention_resolve` | `WI` | No | `id` | Close attention request (`done`/`skipped`/`value`) |

Tool categories: `Status`, `Discover jobs`, `Apply`, `Autopilot`, `Find contacts`, `Outreach`, `Other`. `toolGoesOut` flags any non-read tool in `{apply_jobs, apply_to_jobs, career_apply, autopilot_run, send_hr_emails, send_email, whatsapp_send, sync_resume, alarm_run_now, retry_outage_jobs}` or any `destructiveHint` tool with a `dry_run` property.

---

## 7. Core User Flows & Reversible vs Irreversible Action Matrix

### 7.1 Core Functional Flows
1. **Onboarding & Server Pairing:** Enter HTTPS `<server-base-url>` + `<bearer-token>` (`>=32` chars) -> verify with `GET /health` + `hub_status` -> store in Keystore -> optionally request `POST_NOTIFICATIONS` + register FCM token -> prompt to configure resume/profile/guided questions. On server/token change, wipe all local caches immediately.
2. **Guided Profile Setup & Preview-Save:** Fetch `GET /api/v1/profile/guided-questions` -> collect typed answers -> call `POST .../preview` -> display exact diff + generated Master Prompt -> call `POST .../save` with exact `review` token -> on `409`, re-preview; on success, reload remaining questions.
3. **Job Discovery & Search:** Run `global_search` / `search_jobs` / `multi_board_search` / `career_scan` / `career_page_scan` / `scan_hiring_posts` -> poll `run_status` -> inspect `search_results` / `career_page_results` / `list_jobs` -> review `job_match` & `guard_job_posting` -> select job IDs for `apply_to_jobs` (defaults to practice mode `dry_run=true`).
4. **Apply & Progress Monitoring:** Confirm batch (practice vs live, checking `real_actions_allowed`, caps, `autopilot.stopped`, and `skipped[]` reasons like `owner_hold`/`platform_pause`) -> poll `runs` / `queue` / `runs/{id}` -> mirror active run in `RunNotice` (with safe Stop prompt) -> inspect `application_outcomes` (`submission_confirmed == true` is the *only* proof of submission).
5. **Human-in-the-Loop Attention & Remote Sign-In:**
   - **Browser waits (`login`, `human_check`):** Open in-app remote viewer (polling `view/frame` with `wait_ms`/`ETag`; sending batched commands with `seq`) or fallback external VNC link. Respect `X-Sign-In-Options: create_account` (triggers `{type:"create_account"}` and ends request automatically — do not also send Done) and `X-Page-Note: google_sign_in_blocked`.
   - **Value waits (`otp`, `question`):** Display full question, optional CAPTCHA PNG (`attention/{rid}/image`), options, `max_chars=1000` counter -> submit via `attention_resolve`. Never cache drafts/values.
6. **Review Inbox & Stopped-After-Answers Triage:** Group by `need` order -> handle `check_sent` (show `maybe_receipt.also[]` before confirming Yes; `not_this_mail` if wrong mail; `not_applied` requires `task_id`), `stopped` (render `options[]` in exact server order; never say "not sent" if `sent=="maybe"`), `answer`, `company_site` (open `pageOnPhone`), `human_check`, `sign_in`, `error` -> allow server-backed `undo` where `job.undo` is present.
7. **WebView Copilot (Manual Assisted Apply):** Load `copilot/payload` -> draft non-sensitive fields (`copilot/draft-answers`) -> answer remaining fields (`copilot/answer` returns fill script) -> attach saved resume (`resume/file`) -> user manually submits on employer site -> user confirms `copilot/mark-submitted` (transitions to `form_unconfirmed` awaiting Gmail receipt sweep).
8. **Recruiter Replies & Outbound Outreach:** Scan Gmail (`emails/scan`) -> edit drafts (`emails/replies/{id}/draft`) -> explicitly confirm & send reply (`emails/replies/{id}/send` with `expected_recipient` check) or ignore (`email_replies/{id}/ignore`). Bulk HR/WhatsApp outreach defaults to `dry_run=true`; live send requires double safety gates.
9. **Documents & Resume Management:** Upload/replace PDF resume (optionally update profile / replace search / sync Naukri); run ATS check on temp or saved PDF; manage `auto`/`ask` vault docs while blocking KYC types (`403`).
10. **Waiting Decisions & Outage Recovery:** Check `waiting_decisions` -> inspect Sent folder / WhatsApp externally -> resolve unsure messages (`decide_message` `sent=true|false`) -> explicitly trigger `retry_outage_jobs`.
11. **Disconnect / Switch Server:** Confirm disconnect -> wipe cache/taps/memory/notification/Keystore keys -> return to pairing state.

### 7.2 Optimistic Execution Guard (`OwnChanges` / `ShownEarly`)
The headless state machine **strictly enforces** (throwing `NotShownEarly` otherwise) that only these exact mutations may update UI before server confirmation:
- **`atOnce` (immediate optimistic toggle + rollback on failure; optional server Undo bar):**
  - `PUT /api/v1/naukri-alerts` (`{enabled: bool}`)
  - `PATCH /api/v1/profile` (`{answer_rules: {knownKey: bool|null}}`)
- **`withUndo` (6-second client-side hold before sending; `stays=true` disables timer for accessibility; flushes immediately on app background/pause):**
  - `POST /api/v1/review/actions` (`{action: "skip", job_ids: [int]}` — non-running jobs only)
  - `POST /api/v1/tools/attention_resolve` (`{id: int, status: "skipped"}`)
  - `POST /api/v1/email_replies/{id}/ignore` (empty body)
  - `DELETE /api/v1/form-questions/{id}`
- **`asSaving` (shows `"Saving"` only, never assumes result):**
  - `POST /api/v1/form-questions/answer`
  - `POST /api/v1/form-questions/custom`

Everything else **must wait for the server response**.

### 7.3 Explicit Reversible vs Irreversible Action Matrix

| Action / Endpoint | Classification | Client Hold / Undo? | Confirmation & Server Proof Requirement |
| --- | --- | --- | --- |
| Toggle Naukri alerts (`PUT /api/v1/naukri-alerts`) | **Reversible** | Yes — `atOnce` + Undo toast (flips boolean back) | Reconcile on server error / refresh `status`. |
| Change standing answer rule (`PATCH /api/v1/profile` `answer_rules`) | **Reversible** | Yes — `atOnce` + Undo toast | Reconcile on server error; refresh `profile` & `guided-questions`. |
| Skip non-running job (`review/actions` `skip`) | **Locally reversible before send** *(server cannot un-skip)* | Yes — `withUndo` 6 s hold before POST (no timer for TalkBack) | Flush immediately on app background; once sent, verify `done[]` contains `job_id`. Running jobs must NOT use hold. |
| Skip attention request (`attention_resolve` `status="skipped"`) | **Locally reversible before send** *(worker may abandon job once sent)* | Yes — `withUndo` 6 s hold | Once sent, refresh `attention` + `runs`. |
| Dismiss/ignore recruiter reply (`email_replies/{id}/ignore`) | **Locally reversible before send** | Yes — `withUndo` 6 s hold | Wait for `ok != false`; forbidden (`409`) while `sending`/`send_uncertain`. |
| Delete saved/pending form question (`DELETE /api/v1/form-questions/{id}`) | **Locally reversible before send** *(server delete is permanent)* | Yes — `withUndo` 6 s hold | Once sent, verify `deleted == true`. |
| Answer form question / add custom Q&A (`form-questions/answer`, `custom`) | **Reversible edit** (can be edited/deleted later; triggers waiting jobs!) | No — `asSaving` only | Wait for server `saved == true`; handle `declined == true` and `maybeDone` check-open flow. |
| Edit recruiter reply draft (`PUT /api/v1/emails/replies/{id}/draft`) | **Reversible** | No — wait for server | Confirm `updated == id`. |
| Mark review job `applied` or `not_applied` (`review/actions`) | **Server-undoable (windowed)** | No optimistic update; server-backed `undo` bar & `job.undo` button after success | Wait for server `done[]`; `not_applied` requires explicit `task_id`; show `maybe_receipt.also[]` before confirming receipt; Undo calls `review/actions` `action:"undo"`. |
| Reject offered receipt (`review/actions` `not_this_mail`) | **Reversible-ish / internal** | No — wait for server | Confirm server accepted (fallback to local `mails_not_for_job`). |
| Preview/save guided answers or profile (`PUT/PATCH /api/v1/profile`, `guided-questions/save`) | **Reversible** *(unless toggling `dry_run_default=false` / `confirmed_by_user=true`!)* | No — wait for server | Live-send / `confirmed_by_user` / limit removal changes require **explicit confirmation** showing exact impact; enforce `If-Match` / `review` token. |
| Save/update alarm (`alarm_set`) with `dry_run=false` | **High-impact (schedules real sends)** | No — wait for server | Explicit confirmation displaying schedule + live mode; `dry_run=true` is safe. |
| **Submit live job application** (`apply_to_jobs`, `apply_jobs`, `career_apply`, `autopilot_run`, `alarm_run_now`, `review/actions` `retry` when live) | **IRREVERSIBLE** | **NO Undo, NO optimistic update** | **Explicit confirmation** (job count, live vs practice, daily cap); wait for server launch; treat `submission_confirmed == true` as sole proof of submission. |
| **Send recruiter email reply** (`POST /api/v1/emails/replies/{id}/send`) | **IRREVERSIBLE** | **NO Undo, NO optimistic update** | **Explicit confirmation** showing `expected_recipient`, draft preview, and `attach_resume` flag; require server `ok == true`. |
| **Send custom / bulk HR emails** (`send_email`, `send_hr_emails`) | **IRREVERSIBLE** *(when `dry_run=false`)* | **NO Undo, NO optimistic update** | Default `dry_run=true`; live send requires **explicit confirmation** with recipient/count/resume disclosure + server proof. |
| **Send WhatsApp messages** (`whatsapp_send`) | **IRREVERSIBLE** *(when `dry_run=false`)* | **NO Undo, NO optimistic update** | Default `dry_run=true`; live send requires **explicit confirmation**, `recipients_expect_my_message=true`, and profile live switch. |
| **Sync/overwrite resume on Naukri** (`sync_resume` or `POST /api/v1/resume?sync_naukri=true`) | **IRREVERSIBLE** *(live overwrites external profile)* | **NO Undo, NO optimistic update** | Explicit confirmation when `dry_run=false`; wait for server run outcome. |
| **Mark Copilot submission sent** (`copilot/mark-submitted`) | **IRREVERSIBLE-effect** *(records unconfirmed submission)* | **NO Undo, NO optimistic update** | Explicit confirmation that user actually pressed Submit on employer page. |
| **Remote browser `create_account` / external form actions** (`view/input`) | **IRREVERSIBLE** *(creates employer account / submits data)* | **NO Undo** | Explicit user tap only when `X-Sign-In-Options` offers `create_account`; never auto-send Done. |
| **Delete Document Vault file** (`DELETE /api/v1/documents/{doc_type}`) | **IRREVERSIBLE** *(file permanently unlinked on server)* | **NO Undo, NO optimistic update** | **Explicit confirmation** naming document type & filename; wait for `deleted == true`. |
| **Delete alarm** (`alarm_delete`) | **IRREVERSIBLE** *(schedule deleted)* | **NO Undo, NO optimistic update** | **Explicit confirmation**; wait for server response. |
| **Unlink LinkedIn / Naukri / Indeed session** (`unlink_platform`) | **IRREVERSIBLE** *(browser session wiped, must re-login)* | **NO Undo, NO optimistic update** | **Explicit confirmation** naming platform; wait for `session_saved == false`. |
| **Unlink WhatsApp** (`whatsapp_unlink`) | **IRREVERSIBLE** *(logs out gateway, must re-pair)* | **NO Undo, NO optimistic update** | **Explicit confirmation**; wait for server response. |
| **Suppress contact / domain** (`suppress_contact`) | **IRREVERSIBLE** *(permanent block list)* | **NO Undo, NO optimistic update** | **Explicit confirmation** showing address/domain; wait for server response. |
| **Rotate ntfy topic** (`notifications/ntfy/setup` `rotate=true`) | **IRREVERSIBLE** *(invalidates existing subscriptions)* | **NO Undo, NO optimistic update** | **Explicit confirmation** warning current ntfy devices will stop receiving alerts. |
| **Overwrite/replace secret or Gmail password** (`PUT /api/v1/secrets/{name}`, `PUT /api/v1/accounts/gmail`) | **IRREVERSIBLE** *(previous secret overwritten, write-only)* | **NO Undo, NO optimistic update** | Confirm intent; for Gmail keep `test=true` SMTP check before persisting. |
| **Cancel running task / kill switch** (`cancel_run`, `autopilot_stop`) | **IRREVERSIBLE for cancelled run** *(kill switch itself reversible via `on=false`)* | **NO Undo, NO optimistic update** | **Explicit confirmation** (including when launched from notification Stop button — never auto-cancel on tap!). |
| **Resolve unsure message** (`decide_message`) | **IRREVERSIBLE** *(records sent or re-queues for send!)* | **NO Undo, NO optimistic update** | **Explicit confirmation** — `sent=false` can cause a re-send if message actually left! |
| **Retry outage jobs** (`retry_outage_jobs`) | **IRREVERSIBLE** *(re-queues outbound emails/apps)* | **NO Undo, NO optimistic update** | **Explicit confirmation** distinguishing `maybe_sent` vs confirmed-unsent jobs. |
| **Disconnect / clear server connection** (local wipe) | **IRREVERSIBLE** *(wipes Keystore token, disk cache, `taps.json`, notification state)* | **NO Undo** | **Explicit confirmation** before wiping credentials and caches. |

---

## 8. Push Notification & Background Contract

### 8.1 Channels & FCM Configuration
- **Supported server channels (dispatched concurrently):**
  1. **FCM (Firebase Cloud Messaging HTTP v1)** — direct to registered Android tokens (up to **5** distinct tokens, newest-first in SQLite `kv['fcm_tokens']`; auto-prunes `UNREGISTERED` / invalid-token errors).
  2. **ntfy** — `https://ntfy.sh` or custom `https://` server; topic (`>=12` chars); adds `"Answer now"` action **only** for signed attention answer links on the server's own origin.
  3. **Telegram** — Bot API `sendMessage` (text capped at 4000 chars).
- **FCM Android payload contract (`backend/hub/notify.py`):**
  - `android.priority = "HIGH"`
  - `android.notification.channel_id = "nextrole_urgent"`
  - `android.notification.notification_priority = "PRIORITY_MAX"`
  - `android.notification.default_sound = true`
  - `android.notification.visibility = "PRIVATE"` (hides sensitive content on lock screen)
  - `android.ttl`: **`600s`** for urgent kinds (`question`, `form_question`, `otp`, `login`, `human_check`, `captcha`, `reply`, `email_reply`, `whatsapp_reply`); **`3600s`** for all others.
  - `collapse_key` & `notification.tag`: `att-<attention_id>` if `attention_id` present, else `job-<job_id>-<kind>`, else omitted (sanitized `[A-Za-z0-9_-]`, max 64 chars).
  - Total JSON payload capped at **4096 bytes** (progressively trims `notification.body` UTF-8 bytes; title capped at 200 UTF-8 bytes, body at 3000 UTF-8 bytes).
  - `data` map keys: `kind` (max 100 bytes), `job_id` (string, may be `""`), optional `attention_id` (string).

### 8.2 Exact Server Push Payload `kind` Values
| `kind` | Trigger / Source | Urgent (`600s` TTL)? | Extra Identifiers / Routing Intent |
| --- | --- | --- | --- |
| `login` | `attention.py` (employer/board login needed) | **Yes** | `attention_id` -> open remote sign-in viewer |
| `human_check` | `attention.py` (CAPTCHA / human check) | **Yes** | `attention_id` -> open remote browser / check |
| `otp` | `attention.py` (verification code needed) | **Yes** | `attention_id` -> open code entry |
| `question` | `attention.py` (live question) OR `selected_apply.py` (missing required answer; deduped per `task:job`) | **Yes** | `attention_id` or `job_id` -> open question answer view |
| `form_question` | `form_qa.py` (`"NextRole: answer needed"`) | **Yes** | Open pending Questions |
| `email_reply` | `email_scanner.py` (via durable `alerts`) | **Yes** | Open Recruiter Inbox |
| `whatsapp_reply` | `whatsapp.py` (`"WhatsApp reply from +<number>"`) | **Yes** | Open WhatsApp |
| `review` | `apply_confirm.py` (`"Is this for this job?"`, once per mail) OR `selected_apply.py` (`key="stopped:<task_id>"`, `"Stopped after your answers: <job>"`) | No (`3600s`) | `job_id` -> open that job / Review inbox |
| `job_match` | `autopilot.py` (strong match >= `alert_score`) | No (`3600s`) | `job_id` -> open job detail |
| `application` | `career_apply.py` (career form outcome) | No (`3600s`) | `job_id` -> open job detail |
| `site_login` | `session_check.py` (board session expired) | No (`3600s`) | Open platform sign-in |
| `message_unknown` | `unsure.py` (send outcome uncertain) | No (`3600s`) | Open Waiting Decisions |
| `service` | `services.py` (paused/down shared service) | No (`3600s`) | Open Server Status / Settings |
| `key_alert` | `keys.py` / `llm.py` (API key/model alert) | No (`3600s`) | Open Settings / Secrets |
| `alert` *(default)* | `core.py` (daily application cap reached) OR `resume.py` (`"Your resume must be uploaded again"`, key `resume_damaged:<mtime_ns>`) | No (`3600s`) | Open Home / Activity (or Resume) |
| `test` | `phone_alerts.py` (`POST /api/v1/notifications/test`) | No (`3600s`) | No navigation |

*(Note: `notify.py` also lists `"captcha"` and `"reply"` in `_URGENT_KINDS` for forward/backward compatibility.)*

### 8.3 Durable Server Alerts Queue (`alerts.py`)
- SQLite `alerts(key PRIMARY KEY, title, text, data, created, expires, sent_at, attempts, next_at)` ensures once-only delivery per event key (e.g., `stopped:<task_id>`, `model_gone:<model>:<week>`, `<service>:<since>`).
- Default expiry `72 h`, record retention `90 days`, exponential retry backoff `60s * 2^min(attempts, 6)` capped at `3600s`.
- `attention.py` has its own retry tracker (`MAX_NOTIFY_ATTEMPTS = 10`, backoff `5s..60s`, tracks `notify_channels` already accepted).

### 8.4 Local Running-Task Notification (`RunNotice`) & Current Server Limits
- **Client-side only:** Generated locally from `/api/v1/runs` polling while the app is open (`RunFacts`: `runId`, `title`, `now`, `done?`, `total?`, `practice`, `canStop`).
- **Auto-expiry (`keepFor`):** **10 minutes** without fresh server news (`stayMs` passed to Android). Re-sent every **1 minute** (`_renewAfter`) when unchanged to refresh the deadline.
- **Stale wording:** On failure to reach server, flips `isLive = false` and shows `"Last seen <time>..."`.
- **Stop action:** Tapping Stop launches the app with `askStop=true` and asks confirmation — **never** calls `cancel_run` silently.
- **No outcome claims:** Notification intentionally has no final applied/sent result field; only the run detail view with server proof reports outcomes.
- **Current server limitation (critical):** The server sends **zero** FCM progress updates, **zero** run-completed pushes for arbitrary background runs, and exposes **no** SSE/WebSocket stream. When the app is closed or killed, live progress cannot update — hence no foreground service is declared and `RunNotice` expires after 10 minutes.

---

## 9. Headless Android Build Environment Readiness

Verified read-only on this Windows host (`local.properties` values NOT printed):

| Prerequisite | Status | Details |
| --- | --- | --- |
| JDK 17 | **Present (not on PATH)** | Temurin `openjdk 17.0.21.1+2` (`javac 17.0.21.1`) exists at `D:\Android\jdk-17.0.21.1+2`. **`JAVA_HOME` is unset** and `java` is **not** on `PATH` — Gradle builds must set `JAVA_HOME=D:\Android\jdk-17.0.21.1+2` (or use `org.gradle.java.home`). |
| Android SDK | **Present** | `ANDROID_HOME=D:\Android\Sdk` (`ANDROID_SDK_ROOT` is unset). Installed: `platforms/android-34`, `android-35`, `android-36`; `build-tools/36.0.0`; `cmdline-tools/latest`; `platform-tools/adb.exe`; `ndk/28.2.13676358`; `cmake`; `emulator`; `licenses/android-sdk-license`. |
| System Images & AVDs | **Present** | Images: `android-34/google_apis_playstore/x86_64`, `android-36/google_apis/x86_64`. AVDs in `D:\Android\avd`: `audit50temp`, `b49api36`, `jobseeker`. |
| `adb` on `PATH` | **Shadowed warning** | `Get-Command adb` resolves to `scrcpy`'s bundled `adb.exe`, **not** `D:\Android\Sdk\platform-tools\adb.exe`. Prefer explicit SDK `adb.exe` to avoid version mismatch. |
| Gradle Wrapper / Cache | **Present (no global `gradle`)** | Global `gradle` binary is not on `PATH`. User Gradle cache exists at `%USERPROFILE%\.gradle\wrapper\dists\gradle-9.3.1-all`. New Compose project should include a Gradle wrapper (e.g., matching cached `9.3.1` or downloading target AGP-compatible version). |
| Legacy `local.properties` | **Present** | `mobile\android\local.properties` exists and contains keys `sdk.dir` and `flutter.sdk` (values not printed). New Compose project will need its own `local.properties` with `sdk.dir` only. |

**Missing / Action Needed Before Phase 3 Build:**
- Export `JAVA_HOME=D:\Android\jdk-17.0.21.1+2` (and prepend `%JAVA_HOME%\bin` and `D:\Android\Sdk\platform-tools` to `PATH`) in build shell / CI.
- Provision a Firebase `google-services.json` for the chosen `applicationId` (do **not** copy legacy secrets into spec or source control) or stub FCM cleanly for offline/unit builds.
- Decide release keystore handling (local `key.properties` vs env vars; fallback debug signing).

---

## 10. Open Decisions for Phase 2 / Phase 4 Approval

1. **Package name (`applicationId`):** Retain `com.yashjadhav.agentic_job_seeker` (seamless upgrade + existing Firebase app/token continuity) or introduce a fresh package ID (side-by-side install, requires new Firebase registration and re-pairing)?
2. **Irreversible actions UX policy:** Confirm that all **IRREVERSIBLE** actions in Section 7.3 (live apply, send reply, send email/WhatsApp, sync resume, delete doc/alarm, unlink platform/WhatsApp, suppress contact, rotate ntfy, replace secret, decide unsure message, retry outage jobs, cancel run, disconnect) use **explicit modal confirmation** with **no Undo toast and no optimistic state**, while only the 4 `withUndo` actions (skip non-running job, skip attention, ignore reply, delete form question) + 2 `atOnce` toggles use optimistic updates.
3. **Closed-app live status / push extensions (optional backend work):** Should Phase 4 keep the current server limitation (no FCM progress, 10-minute `RunNotice` expiry, polling while open), or extend the backend with FCM silent/data events for run completion, progress milestones, or SSE/WebSocket streaming while foregrounded?
4. **Update installation (`REQUEST_INSTALL_PACKAGES`):** Should the greenfield Compose app keep self-hosted in-app APK updates (requires `FileProvider` + `REQUEST_INSTALL_PACKAGES`), or omit self-update permissions and distribute via Play Store / manual sideload?
5. **Legacy VNC fallback vs in-app remote view only:** Keep external browser VNC fallback (`mode="vnc"` + `https` `VIEW` intent) alongside in-app remote view (`mode="inapp"`), or standardize exclusively on in-app remote view?
6. **WebView Copilot scope:** Keep full in-app WebView Copilot (autofill + `resume/file` attachment + `mark-submitted`) in v1 of the Compose app, or gate it as a Phase 4 module while shipping external browser handoff first?
7. **`form_questions` offline cache vs fresh-only:** Confirm whether `pendingQuestions` should remain cached on disk (excluding `live==true`) for offline viewing, while keeping `memoryVault` (answered Q&A) strictly memory-only.
8. **Missing tool annotations on server (`scan_hiring_posts`, `decide_message`, `retry_outage_jobs`):** Flag for backend maintainer to add explicit `ANNOT` entries (client already treats missing annotations as non-read-only `WRITE` and enforces confirmation on `decide_message` / `retry_outage_jobs`).
9. **Route naming inconsistency (`emails/replies` vs `email_replies/{id}/ignore`):** Keep exact legacy paths in the Retrofit/Ktor client until a future versioned server API unifies them.
10. **`fcm-token` `platform` field & multi-device management:** Confirm whether client needs a device-unregister endpoint on Disconnect (currently server has no `DELETE /api/v1/notifications/fcm-token`; old token stays until replaced or rejected as `UNREGISTERED`).
