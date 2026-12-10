# Mobile and application workflow review

The mobile application now leads with Today, Discover, Applications, Progress and Account. Job cards show the application route, match information and individual outcome. Preview, queued work, a completed worker and a confirmed application are separate states.

**Selected applications**

The mobile client sends `apply_to_jobs` with explicit integer `job_ids` and an explicit boolean `dry_run`. The backend stores the selected targets before starting a worker. It does not repeat discovery to choose a different batch. A valid employer `apply_url` takes precedence over its discovery board; otherwise LinkedIn and Naukri job detail URLs use their respective saved browser sessions. Company and supported form-host URLs use the career form engine.

The response contains accepted `routes` and per-job `skipped` reasons. Only accepted IDs become queued in the client. Skipped items keep their selection when still eligible. A request that accepts no items returns its reasons without creating a successful-looking run.

The form engine handles multi-step forms, required inputs, candidate facts, scoped company answers, file uploads and review steps. Unknown personal facts stay unknown. LinkedIn uses the Easy Apply dialog. Naukri preview stops before its initial Apply control because that control can submit immediately. Missing login, CAPTCHA, unanswered questions and unavailable forms produce actionable outcomes.

Preview is the mobile default and cannot become a recorded live submission. A real application requires the profile's existing live-action approval and the user's application confirmation. A result becomes newly applied only when the form engine supplies fresh submission evidence. Historical already-applied observations do not increase the count of new applications today.

**Duplicate protection and interrupted work**

Reservations cover both the selected row and its canonical target URL. Tracking variants and separate discovery rows pointing to the same employer target cannot run concurrently. The worker checks submission history again immediately before opening a form, including legacy ledger URLs that predate canonical storage.

If a live worker stops during an application, the target remains blocked until its outcome is checked. The original uncertain task and its evidence remain available for review. A queued task cancelled before it starts can be released without pretending that a form was submitted.

The `review_application` tool takes `job_id`, the latest `application_task_id` as `task_id`, an observed outcome of `applied` or `not_submitted`, and an optional note. The mobile dialog requires the user to confirm that they checked the original posting and application history. Review records that observation; it never starts another application. A confirmed ledger entry cannot be cleared by a not-submitted review. The old outcome is retained in the review audit record.

**Worker ownership**

Browser profile ownership is shared across selected applications, native platform workers, login helpers and career runs. A bounded operating-system lock serializes dispatcher decisions between server, scheduler and autopilot processes. A parent waiting for a child does not let an older outsider prevent that child from starting. Running siblings still respect browser ownership.

Windows status checks inspect process handles and creation identity. They do not use `os.kill(pid, 0)`, whose Windows semantics are unsuitable for this check. Cancellation verifies the owned launcher identity. The launcher owns its descendants and cleans them up before writing normal completion or timeout status. Runtime tests use synthetic processes, not application sessions.

**Profile, inbox and data changes**

- Profile edits validate types and finite nonnegative numbers, preserve blank or null unknown values, and PATCH only changed fields. Atomic file replacement prevents partial writes. Resume extraction first returns suggestions for review.
- Recruiter replies use the reviewed recipient, exact draft body and attachment choice. A transactional send claim prevents concurrent duplicate sends. An uncertain SMTP outcome stays blocked for review.
- Posting identity preserves distinct requisitions, normalizes tracking aliases and retains legacy archive keys. Ranking keeps score evidence and uses transaction-wide advisory locks for writes.
- Application-history tooling allocates unique attempts and archive locations, updates exact CSV rows with conflict tokens, preserves existing columns, and prevents different attempts from overwriting each other's documents.
- Six portal adapters validate their boundaries, bound requests and retry handling, and expose honest provider errors. Fork-specific behavior in the vendored framework is retained.

**Verification and limits**

The broad backend integration checkpoint passed 341 tests with three platform-specific skips. The subsequent selected-application, persistence and API regression run passed 90 tests after adding alias guards, history rechecks and review-filter corrections. These runs overlap and must not be added together as a unique test count.

The final review-worktree Flutter suite passed 33 tests and static analysis found no issues. Responsive fixtures include 320-pixel layouts with 1.8-times text scaling. PDF selection also covers oversized files, unreadable metadata and leaving the screen during an asynchronous lookup. Four controlled renders use real widgets and synthetic data. They are generated under `mobile/build/review` by `mobile/tool/capture_ui_test.dart`.

The final review snapshot also includes a resume keyword-coverage screen. Its backend/API/reviewed-action integration gate passed 40 tests. Temporary PDF analysis does not save a resume or modify the candidate profile, and the report describes keyword coverage rather than an employer ATS score.

The standalone portal suites passed 373 tests; the vendored portal suites passed 556 tests. All six TypeScript checks passed in each copy. The framework data suites completed 381 and 569 tests respectively, with five existing optional PyYAML-dependent skips in each run.

The Windows dispatcher and worker regression run passed 26 tests with two Linux-only skips. The final lifetime suite then passed six tests after the last compatibility correction. The same six lifetime fixture bodies passed on Linux through a standard-library harness because pytest was unavailable there. These include nested process sessions, normal-exit orphan cleanup, cancellation, launch registration failure and the pidfd fallback. macOS lifetime behavior was not validated.

Validation does not submit applications, send recruiter email, or use the candidate's live profile. Fixture coverage cannot guarantee that every current employer form or authenticated portal variation will work unchanged. Existing account sessions, truthful candidate information and any interactive login or CAPTCHA step remain necessary for live use.

**Build and rollout**

The mobile source and updated backend should be deployed together. In particular, the redesigned client uses selected-run outcomes and `review_application`; an older backend will not provide those contracts.

The dedicated `Review APK` workflow builds only the review branch and uploads a test artifact. It does not invoke the repository's deployment workflow. Without a production signing configuration, the existing Gradle configuration signs release-mode builds with the development key. Such an APK is suitable for testing and must not be represented as a production-signed store release.

Source publication and production deployment are separate actions. No production deployment or live application submission is part of these verification steps.
