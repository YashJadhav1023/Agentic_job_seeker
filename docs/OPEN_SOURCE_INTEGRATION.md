# Open-source integration decisions

The existing FastAPI, SQLite, Playwright and Flutter architecture remains the
deployment target. Prefer local operations and optional, separately tested
dependencies; do not run third-party installers or send a resume to a new
provider merely to evaluate a tool.

| Project | Decision |
| --- | --- |
| [AIHawk](https://github.com/feder-cr/Jobs_Applier_AI_Agent) | Reference the employer-first discovery, exact job selection and submission-evidence workflow. Selected career applications now preflight exact Greenhouse and Lever public postings with bounded read-only requests; unavailable postings go to review. Check the particular upstream revision and license before reuse; the older archived project is AGPL-3.0. Do not import third-party job datasets without checking their individual terms. |
| [ApplyPilot](https://github.com/ibarrajo/ApplyPilot) | Reference the application pipeline and lifecycle design. AGPL-3.0; no upstream source imported. |
| [AI Job Automation](https://github.com/Kshitijnv/Ai-Job-Automation) | Reference sequential questionnaire handling, exact options, and persistent posting identity. No license specified at review time; no upstream source imported. |
| [Browser Use](https://github.com/browser-use/browser-use) | MIT. Candidate for a separately isolated, constrained form-inspection experiment. Existing Playwright stays the production engine; never use it to bypass site challenges or submit unknown answers. |
| [Resume Matcher](https://github.com/srbhr/Resume-Matcher) | Apache-2.0. Resume evidence, recognized skill coverage and gaps implemented locally via the existing composer, exposed as `job_match` and an on-demand Flutter job-details panel. No additional LLM calls or service. |

The first increment does not install or vendor these five upstream codebases.
It independently implements a lightweight resume-analysis feature, exact ATS
preflight and preserves the career resolver's ATS lookup evidence. A full integration requires a
dependency compatibility and license review, offline fixtures, and a successful
staging smoke test before any production replacement.
