"""MCP tool table of the job-hub server (server.py): input schemas (TOOLS), annotations (ANNOT), required arguments."""


def _s(desc, **props):
    return {"type": "object", "properties": props, "additionalProperties": False, "description": desc}


TOOLS = {
    "hub_status": ("Readiness report: profile, missing fields, credentials present, daily counters, safety gate. Call first.",
                   _s("")),
    "review_application": ("Record your check of the original posting after an uncertain application result. "
                           "applied records an existing application; not_submitted permits a separately confirmed new attempt. This tool never submits.",
                           _s("", job_id={"type": "integer", "minimum": 1}, task_id={"type": "integer", "minimum": 1},
                              outcome={"type": "string", "enum": ["applied", "not_submitted"]}, note={"type": "string", "maxLength": 2000})),
    "login_platform": ("Open a visible Chrome so YOU log in to naukri|indeed|linkedin (Google/OTP fine). Saves only the browser "
                       "session in .profiles/ - the hub never sees your password. Close the window when done.",
                       _s("", platform={"type": "string", "enum": ["naukri", "indeed", "linkedin"]})),
    "apply_jobs": ("Search + auto-apply on naukri|linkedin (Easy Apply) using profile.yaml and your saved login session, "
                   "or discover Indeed via JobSpy (no login required) with direct-ATS routing and 1-tap phone handoffs. "
                   "DRY-RUN by default (logs what it would apply to). Runs in background; poll run_status.",
                   _s("", platform={"type": "string", "enum": ["naukri", "indeed", "linkedin"]},
                      limit={"type": "integer", "minimum": 1, "maximum": 100},
                      dry_run={"type": "boolean", "default": True},
                      headless={"type": "boolean", "default": True,
                                "description": "Run hidden in the background (default). false = show the browser."},
                      ignore_cooldown={"type": "boolean", "default": False,
                                       "description": "Run even if the platform is currently on cooldown."})),
    "search_jobs": ("Discover jobs via LinkedIn's PUBLIC job pages (no login) using the ai-job-search CLI; results are filtered "
                    "by profile title include/exclude (drops Senior/Lead etc.). Searching is read-only. save=true stores and scores the "
                    "matches in the hub; auto_apply=true prepares the matching LinkedIn or employer application forms, "
                    "DRY-RUN unless dry_run=false and the profile allows live actions.",
                    _s("", query={"type": "string", "description": "e.g. 'devops engineer'; default: profile keywords[0]"},
                       location={"type": "string", "description": "any city or Remote (default: first profile location)"},
                       days={"type": "integer", "enum": [1, 7, 14, 30]}, limit={"type": "integer", "minimum": 1, "maximum": 30},
                       save={"type": "boolean", "default": False}, auto_apply={"type": "boolean", "default": False},
                       apply_limit={"type": "integer", "minimum": 1, "maximum": 100, "default": 10}, dry_run={"type": "boolean"})),
    "job_detail": ("Full description of a LinkedIn job id/url from search_jobs (for fit check / tailoring).",
                   _s("", id={"type": "string"})),
    "tailor_application": ("Return the ai-job-search workspace + exact workflow files an agent should follow to evaluate fit and "
                           "draft a tailored CV/cover letter (/apply) for a job. Does not call an LLM itself.",
                           _s("", job_url_or_id={"type": "string"})),
    "prepare_linkedin": ("Write config for the assisted LinkedIn/Foundit/Glassdoor bot and return the terminal command. "
                         "You must log in manually in the browser it opens.", _s("")),
    "scan_hiring_posts": ("Scan recent LinkedIn HIRING POSTS (saved session, hidden browser) for roles that fit the profile. "
                          "Posts pass a regex gate, then an LLM (profile llm.provider: kiro with KIRO_API_KEY, ollama, openai) "
                          "extracts company/role/location and checks them against your preferences; profile rules are used "
                          "when no LLM is set. Stores published HR emails as contacts and apply links in data/post_leads.jsonl, "
                          "optional Telegram alert. BULK: scrolls every results page until it stops growing (dozens of posts per query, many queries). "
                          "auto_apply=true also emails the published HR addresses and applies through the posts' company links "
                          "(DRY-RUN unless dry_run=false and the profile allows live actions). Runs in background; poll run_status.",
                          _s("", keywords={"type": "array", "items": {"type": "string"},
                                           "description": "target job keywords/titles (e.g. DevOps, SRE, Cloud Engineer)"},
                             locations={"type": "array", "items": {"type": "string"},
                                        "description": "any target locations, cities, regions, or Remote"},
                             queries={"type": "array", "items": {"type": "string"},
                                      "description": "optional custom LinkedIn queries (overrides keywords x locations)"},
                             max_posts={"type": "integer", "minimum": 5, "maximum": 300, "default": 80,
                                        "description": "stop scrolling a query after this many posts"},
                             scrolls={"type": "integer", "minimum": 3, "maximum": 60, "default": 30},
                             max_queries={"type": "integer", "minimum": 1, "maximum": 30, "default": 12},
                             auto_apply={"type": "boolean", "default": False}, dry_run={"type": "boolean"})),
    "career_scan": ("Read open roles from company CAREER PAGES with Firecrawl (find the careers page, extract the jobs, keep "
                    "title-filtered ones) and add them to the job pipeline for scoring + email. Default: known companies not "
                    "scanned yet. Runs in background; poll run_status. Sends nothing.",
                    _s("", companies={"type": "array", "items": {"type": "string"},
                                      "description": "company names or domains; default = known HR-contact domains"},
                       limit={"type": "integer", "minimum": 1, "maximum": 20, "default": 10})),
    "career_page_scan": ("Read open jobs from user-supplied career page links, ATS board links (Greenhouse, Lever, Ashby, Workday, "
                         "SmartRecruiters, Workable), or company domains. Public http(s) only. Saves found jobs without duplicates "
                         "and scores every role against the profile. Runs in background; poll career_page_results(run_id). Sends nothing.",
                         _s("", urls={"type": "array", "items": {"type": "string"},
                                      "description": "career page URLs, ATS board URLs, or company domains"},
                            role={"type": "string", "description": "optional role filter/override (default: profile)"},
                            location={"type": "string", "description": "optional location filter/override (default: profile)"},
                            max_pages={"type": "integer", "minimum": 1, "maximum": 10, "default": 5},
                            max_jobs_per_page={"type": "integer", "minimum": 1, "maximum": 250, "default": 150})),
    "career_page_results": ("Return all jobs found by a career_page_scan run (including score, match status, page errors, and live "
                            "application state).",
                            _s("", run_id={"type": "string"})),
    "career_apply": ("Fill in and submit the APPLICATION FORM of jobs on company career pages (headless browser): opens the job, "
                     "follows Apply, fills fields from profile.yaml + resume, uploads the resume, answers free-text questions "
                     "with the LLM, then submits and requires a confirmation. Stops without submitting on CAPTCHA, login or any "
                     "required question it cannot answer. DRY-RUN by default (fills, screenshots, never submits). "
                     "Background; poll run_status.",
                     _s("", job_ids={"type": "array", "items": {"type": "integer"}, "description": "job ids from list_jobs; "
                                     "default = best eligible career-page jobs"},
                        limit={"type": "integer", "minimum": 1, "maximum": 10, "default": 3},
                        dry_run={"type": "boolean", "default": True})),
    "hiring_post_queries": ("Ready-made search queries to find public LinkedIn/web HIRING POSTS that include an application "
                            "email. Run them with a web search tool, then store hits with add_hr_contact.",
                            _s("", city={"type": "string"})),
    "add_hr_contact": ("Store an HR/recruiter email found in a public hiring post (source_url required). Stored as high confidence "
                       "only if the post explicitly asks candidates to email their resume.",
                       _s("", email={"type": "string"}, company={"type": "string"}, source_url={"type": "string"},
                          role={"type": "string"}, city={"type": "string"}, post_asks_for_resume={"type": "boolean"})),
    "find_hr_emails": ("Discover HR/recruiter emails at companies by country, state and/or city (public sources + MX checks). "
                       "Provide at least one location. Omit industry for a broad search across industries. "
                       "Stored in hub DB. Background; poll run_status.",
                       _s("", country={"type": "string", "maxLength": 100, "description": "Country (optional)"},
                          state={"type": "string", "maxLength": 100, "description": "State or region (optional)"},
                          city={"type": "string", "maxLength": 100, "description": "City (optional)"},
                          industry={"type": "string", "maxLength": 100, "description": "Optional industry, e.g. IT services, or All Industries (default)"},
                          limit={"type": "integer", "minimum": 1, "maximum": 100, "default": 100,
                                 "description": "companies to check"})),
    "list_hr_contacts": ("List stored HR contacts.", _s("", min_confidence={"type": "string", "enum": ["low", "medium", "high"]},
                                                        status={"type": "string"}, limit={"type": "integer"})),
    "send_hr_emails": ("Email the best eligible HR contacts from your Gmail (profile hr_outreach.gmail_user) with resume attached. DRY-RUN by "
                       "default (returns the drafts). Respects daily cap, one-per-company window, min confidence.",
                       _s("", limit={"type": "integer", "minimum": 1, "maximum": 100}, dry_run={"type": "boolean", "default": True})),
    "send_email": ("Send one custom email from the Gmail account. DRY-RUN by default.",
                   _s("", to={"type": "string"}, subject={"type": "string"}, body={"type": "string"},
                      attach_resume={"type": "boolean", "default": True}, dry_run={"type": "boolean", "default": True})),
    "run_status": ("Status + log tail for a background run.", _s("", run_id={"type": "string"}, tail={"type": "integer"})),
    "tracker_report": ("Counts of applications, HR contacts, emails sent; recent activity. Use to write brain notes.", _s("")),
    "autopilot_run": ("END-TO-END: discover jobs on LinkedIn, Naukri and (when chosen or linked) Indeed -> score vs resume -> "
                      "optional LinkedIn/Naukri apply bots (Indeed has no auto-apply: company-site jobs are applied there and the rest go to your phone) -> "
                      "for good jobs find the poster's/company's email (JD, company site, verified role inbox) and send a JD-tailored "
                      "professional email with the resume attached. If a platform shows a restriction it goes on cooldown and email "
                      "takes over. Automated guards instead of prompts (caps, dedupe, suppression, send window, data/STOP). "
                      "Explicit Dry Run selection overrides the profile default; live execution requires confirmed profile. Background; poll run_status.",
                      _s("", platforms={"type": "array", "items": {"type": "string", "enum": ["linkedin", "naukri", "indeed"]}},
                         dry_run={"type": "boolean", "description": "true = preview; false = live (requires confirmed profile)"}, discover={"type": "boolean", "default": True},
                         apply={"type": "boolean", "default": True, "description": "also run the Easy-Apply/Naukri bots"},
                         email={"type": "boolean", "default": True}, max_discover={"type": "integer", "minimum": 1, "maximum": 80})),
    "list_jobs": ("Jobs discovered by the autopilot with score, matched skills, status, chosen contact.",
                  _s("", status={"type": "string"}, min_score={"type": "number"}, limit={"type": "integer", "minimum": 1, "maximum": 100},
                     offset={"type": "integer", "minimum": 0}, needs_review={"type": "boolean"},
                     exclude_failed={"type": "boolean", "description": "with needs_review, leave error/failed jobs out"},
                     active_only={"type": "boolean", "description": "exclude skipped and closed jobs unless filtering by status or review"},
                     ready_only={"type": "boolean", "description": "with status=scored: only jobs with a usable apply route, "
                                                                   "one per vacancy"},
                     statuses={"type": "array", "items": {"type": "string"}, "description": "match any of these statuses"},
                     run_id={"type": "string"}, job_ids={"type": "array", "items": {"type": "integer"}})),
    "job_match": ("Explain resume evidence, recognized skill gaps and stated experience for a saved job. Local analysis; no application is sent.",
                  _s("", job_id={"type": "integer"})),
    "find_contact": ("Find the best email to apply to for a company / job (address in the JD, company site, or SMTP-verified role "
                     "inbox like careers@). Returns candidates with confidence and how each was found.",
                     _s("", company={"type": "string"}, jd_text={"type": "string"}, website={"type": "string"},
                        job_id={"type": "integer", "description": "use a job from list_jobs instead of company/jd_text"},
                        probe={"type": "boolean", "default": True})),
    "verify_email": ("Check an address: syntax, MX, SMTP mailbox probe (or Reacher if REACHER_URL set). "
                     "Result: valid | catch_all | invalid | unknown | no_mx.", _s("", email={"type": "string"})),
    "compose_email": ("Draft the professional application email for a job (job_id from list_jobs, or title+company+jd_text) from the "
                      "JD and your resume. Returns subject/body; the resume PDF is attached automatically on send. Does not send.",
                      _s("", job_id={"type": "integer"}, title={"type": "string"}, company={"type": "string"}, jd_text={"type": "string"},
                         source={"type": "string"}, cold={"type": "boolean", "default": False})),
    "generate_linkedin_pitch": ("Generate a short, tailored LinkedIn connection pitch (max 300 chars) for the candidate, from the profile, resume and JD.",
                                _s("", job_id={"type": "integer"}, title={"type": "string"}, company={"type": "string"}, jd_text={"type": "string"},
                                   recruiter={"type": "string"})),
    "cancel_run": ("Stop a background run (apply / autopilot / find_hr_emails).", _s("", run_id={"type": "string"})),
    "autopilot_stop": ("Kill-switch: on=true creates data/STOP so every autopilot stage stops at its next check; on=false removes it.",
                       _s("", on={"type": "boolean"})),
    "suppress_contact": ("Never email this address or domain again (opt-out / bounce).",
                         _s("", email_or_domain={"type": "string"}, reason={"type": "string"})),
    "guard_job_posting": ("Sanitize a job description and detect prompt-injections, hidden blocks, zero-width characters, or homoglyphs (ai-job-search posting_guard).",
                          _s("", jd_text={"type": "string"}, mode={"type": "string", "enum": ["text", "html"], "default": "text"})),
    "verify_resume_pdf": ("Check extractable text and job keyword coverage in the saved resume. No page-count requirement.",
                          _s("", required_keywords={"type": "array", "items": {"type": "string"}})),
    "find_company_emails": ("Discover and verify company email addresses using multi-source open-source discovery "
                            "(crawling team/about/contact/career pages, ld+json extraction, common prefix probing, "
                            "and pattern inference for decision-makers) with multi-tier verification "
                            "(DNS/MX, catch-all, SMTP probe, and HTTPS soft-signals via M365 and Gravatar). "
                            "Provide either company name or domain, and optional person names.",
                            _s("", company={"type": "string", "description": "e.g. 'Stripe', 'Acme'"},
                               domain={"type": "string", "description": "e.g. 'stripe.com' (resolved automatically if omitted)"},
                               names={"type": "array", "items": {"type": "string"},
                                      "description": "optional person names to find email variants for, e.g. ['Patrick Collison']"},
                               roles={"type": "array", "items": {"type": "string"},
                                      "description": "optional roles to target, e.g. ['founder', 'hr', 'engineering']"},
                               check_prefixes={"type": "boolean", "default": True,
                                               "description": "check standard role inboxes (careers@, hr@, contact@, etc.)"},
                               crawl_depth={"type": "integer", "minimum": 1, "maximum": 15, "default": 8,
                                            "description": "max pages to crawl on company website"},
                               verify={"type": "boolean", "default": True,
                                       "description": "verify deliverability via MX, SMTP, M365, and Gravatar"},
                               limit={"type": "integer", "minimum": 1, "maximum": 100, "default": 100,
                                      "description": "max email addresses returned"})),
    "mailscout_find_emails": ("Find business emails and test deliverability using the MailScout library (batuhanaky/mailscout). "
                              "Generates common role prefixes and person name variants with SMTP deliverability checks.",
                              _s("", domain={"type": "string", "description": "target domain, e.g. 'stripe.com'"},
                                 names={"type": "array", "items": {"type": "string"},
                                        "description": "optional person names, e.g. ['Patrick Collison']"},
                                 check_prefixes={"type": "boolean", "default": True},
                                 check_variants={"type": "boolean", "default": True},
                                 check_catchall={"type": "boolean", "default": True},
                                 normalize={"type": "boolean", "default": True},
                                 smtp_timeout={"type": "integer", "default": 2})),
    "verdict_email_tool": ("Discover, verify, and audit company emails using the Verdict engine (omm9846/verdict). "
                           "Features 15-route public web harvesting, pattern inference, RFC 3463 SMTP gate, "
                           "enterprise gateway checks, HTTPS soft-signals (Gravatar + M365 GetCredentialType), and DNS audit.",
                           _s("", action={"type": "string", "enum": ["discover", "verify", "audit"], "default": "discover"},
                              domain={"type": "string", "description": "e.g. 'stripe.com'"},
                              email={"type": "string", "description": "target address for 'verify' action"},
                              person={"type": "string", "description": "person name for 'discover' pattern inference"},
                              mail_from={"type": "string", "description": "sender address for probe"})),
    "lead_finder_search": ("Discover company leads, decision makers, and HR contacts using Lead Finder (wasaybuilds/lead-finder). "
                           "Crawls company sites (About, Team, Careers, Contact, ld+json schema.org), extracts founders/CEOs/HR, "
                           "infers company email patterns, and categorizes into personal, HR, and generic inboxes.",
                           _s("", domain={"type": "string", "description": "target company domain to crawl directly (e.g. 'stripe.com')"},
                              company={"type": "string", "description": "target company name (optional if domain given)"},
                              industry={"type": "string", "description": "industry for company discovery (e.g. 'fintech', 'devops')"},
                              city={"type": "string", "description": "any city for company discovery"},
                              country={"type": "string", "description": "any country for company discovery"},
                              roles={"type": "array", "items": {"type": "string", "enum": ["founder", "owner", "ceo", "cto", "cmo", "hr"]},
                                     "default": ["founder", "ceo", "hr"]},
                              limit={"type": "integer", "minimum": 1, "maximum": 15, "default": 5},
                              verify={"type": "boolean", "default": True})),
    "multi_board_search": ("Discover jobs on LinkedIn, Indeed, Naukri, Glassdoor and Google Jobs in ONE call via JobSpy "
                           "(speedyapply/JobSpy). Filtered by profile title rules; save=true stores them in the hub so the "
                           "autopilot scores/emails them. No login, read-only towards the boards.",
                           _s("", query={"type": "string", "description": "default: profile keywords[0]"},
                              location={"type": "string", "description": "default: profile locations[0]"},
                              sites={"type": "array", "items": {"type": "string",
                                     "enum": ["linkedin", "indeed", "naukri", "glassdoor", "google", "feeds"]}},
                              hours_old={"type": "integer", "minimum": 1, "maximum": 720, "default": 72},
                              limit={"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
                              fetch_description={"type": "boolean", "default": False},
                              save={"type": "boolean", "default": False})),
    "resume_info": ("Which resume the server is using right now: file name, size, hash, upload time, first line, skills found.",
                    _s("")),
    "resume_to_profile": ("Read the uploaded resume and update the profile from it: contact fields still at placeholder "
                          "values, search.skills, and (replace_search=true, needs an LLM) the job titles and title rules "
                          "used to search. Preview unless apply=true.",
                          _s("", apply={"type": "boolean", "default": False}, replace_search={"type": "boolean", "default": False},
                             use_llm={"type": "boolean", "default": True})),
    "sync_resume": ("Replace the resume on your Naukri profile with the uploaded one (Naukri applies with the resume stored "
                    "on your Naukri profile). DRY-RUN by default. Background; poll run_status.",
                    _s("", dry_run={"type": "boolean"})),
    "unlink_platform": ("Remove a saved LinkedIn / Naukri / Indeed login session from the server.",
                        _s("", platform={"type": "string", "enum": ["linkedin", "naukri", "indeed"]})),
    "scheduler_status": ("Built-in 24/7 scheduler: interval, last and next run for the autopilot and the post scan "
                         "(autopilot.schedule_every_hours / post_scan.schedule_every_hours in the profile).", _s("")),
    "global_search": ("GLOBAL SEARCH: every profile keyword x location (or your own query) across LinkedIn, Indeed, Naukri and Google Jobs; "
                      "matches are filtered by your title rules, saved, scored against the resume and ranked. Read the ranked list with "
                      "search_results(run_id). auto_apply=true queues eligible applications within your caps. Check the linked "
                      "application run for confirmed submissions. Email outreach is separate. Background run.",
                      _s("", query={"type": "string", "description": "one job title; default: all profile keywords"},
                         location={"type": "string", "description": "one city or Remote (or several, comma separated)"},
                         locations={"type": "array", "items": {"type": "string"}, "maxItems": 25,
                                    "description": "any cities (and/or Remote); every one is searched. Default: profile locations"},
                         sites={"type": "array", "items": {"type": "string", "enum": ["linkedin", "indeed", "naukri", "glassdoor", "google", "career", "feeds"]}},
                         career_urls={"type": "array", "items": {"type": "string"}, "maxItems": 10,
                                      "description": "optional company or career-page links to include (used only with 'career')"},
                         hours_old={"type": "integer", "minimum": 1, "maximum": 720, "default": 24,
                                    "description": "only jobs posted in the last N hours (24 = fresh, highest reply rate)"},
                         per_search={"type": "integer", "minimum": 5, "maximum": 50, "default": 20},
                         auto_apply={"type": "boolean", "default": False},
                         apply_limit={"type": "integer", "minimum": 1, "maximum": 100, "default": 10},
                         dry_run={"type": "boolean"})),
    "search_results": ("Ranked jobs found by a finished global_search run (score, matched skills, status, apply link).",
                       _s("", run_id={"type": "string"})),
    "apply_to_jobs": ("Apply only to selected postings using their LinkedIn, Naukri or employer application form. "
                      "Uses your saved platform session and confirmed profile; asks for missing required answers. "
                      "DRY-RUN previews forms without submitting. Live runs enforce daily caps and require submission evidence.",
                      _s("", job_ids={"type": "array", "minItems": 1, "maxItems": 100, "items": {"type": "integer", "minimum": 1}},
                         dry_run={"type": "boolean"},
                         fresh_preview={"type": "boolean", "default": False,
                                        "description": "Preview again today even if this job was previewed in the last 24 hours. Previews only."})),
    "alarm_list": ("Alarms: clock times at which the server runs tasks by itself (find HR emails, send emails, bulk email, LinkedIn "
                   "apply, Naukri apply, post scan, global search, autopilot), with next and last run.", _s("")),
    "alarm_set": ("Create or change an alarm (like a phone alarm). time HH:MM 24h server-local; days empty = every day; tasks any of "
                  "find_emails, send_emails, bulk_email, linkedin_apply, naukri_apply, scan_posts, global_search, autopilot or ['all']. "
                  "Tasks start together and wait in the run queue (3 at a time). dry_run unset = follow the profile safety setting.",
                  _s("", id={"type": "string", "description": "omit to create a new alarm"}, label={"type": "string"},
                     time={"type": "string", "description": "HH:MM"},
                     days={"type": "array", "items": {"type": "string", "enum": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]}},
                     tasks={"type": "array", "items": {"type": "string", "enum": ["find_emails", "send_emails", "bulk_email", "linkedin_apply",
                                                                                 "naukri_apply", "scan_posts", "global_search", "autopilot", "all"]}},
                     enabled={"type": "boolean"}, dry_run={"type": "boolean"}, auto_apply={"type": "boolean"},
                     bulk_limit={"type": "integer", "minimum": 1, "maximum": 100})),
    "alarm_delete": ("Delete an alarm.", _s("", id={"type": "string"})),
    "alarm_run_now": ("Run an alarm's tasks right now (id), or an ad-hoc list (tasks=[...] or ['all']). Tasks queue 3 at a time.",
                      _s("", id={"type": "string"}, tasks={"type": "array", "items": {"type": "string"}}, dry_run={"type": "boolean"},
                         auto_apply={"type": "boolean"}, bulk_limit={"type": "integer", "minimum": 1, "maximum": 100})),
    "whatsapp_status": ("WhatsApp: is the gateway running, is the number linked, settings, contact counts, sent today and the daily cap.", _s("")),
    "whatsapp_link": ("Link your WhatsApp number: returns a QR code (data URL) to scan from the phone (Linked devices). Call again until "
                      "state is linked. With phone (the WhatsApp number, with country code) it returns an 8-character pairing code to "
                      "type in WhatsApp > Linked devices > Link with phone number instead (for when the app and WhatsApp are on the "
                      "same phone); then poll whatsapp_status.",
                      _s("", phone={"type": "string", "description": "WhatsApp number to link with a code instead of a QR"})),
    "whatsapp_unlink": ("Log the linked WhatsApp number out of the gateway.", _s("")),
    "whatsapp_settings": ("Message template ({name} {candidate} {role} {company}), daily cap (max 50), pause range, default country code, and "
                          "recipients_expect_my_message (must be true before any live send).",
                          _s("", template={"type": "string"}, daily_cap={"type": "integer", "minimum": 1, "maximum": 50},
                             delay_sec={"type": "array", "items": {"type": "integer"}}, default_country_code={"type": "string"},
                             recipients_expect_my_message={"type": "boolean"})),
    "whatsapp_import_numbers": ("Add phone numbers to the WhatsApp list from pasted text (one per line, optionally with a name). For a PDF, Word, "
                                "Excel or CSV file use the upload in the app. Nothing is sent by importing.",
                                _s("", text={"type": "string"}, company={"type": "string"}, default_country_code={"type": "string"})),
    "whatsapp_contacts": ("The WhatsApp list with status (new, sent, replied, optout, no_whatsapp, failed).",
                          _s("", status={"type": "string"}, limit={"type": "integer", "minimum": 1, "maximum": 500})),
    "whatsapp_send": ("Send each new number a personal message with your resume attached. DRY-RUN (preview) unless dry_run=false, and live also needs "
                      "the profile's live-actions switch and recipients_expect_my_message=true. Daily cap, pauses and 30-day no-repeat always apply. Background run.",
                      _s("", limit={"type": "integer", "minimum": 1, "maximum": 50}, dry_run={"type": "boolean"})),
    "queue_status": ("Run queue: what is running now, what is waiting (FIFO) and the limit (3 runs at once).", _s("")),
    "attention_list": ("Open 'the bot needs you' requests: a site wants a login, a human check, a code (otp) or an answer "
                       "(question) during a run. Login / human-check rows have a link (open_url) to the remote browser where the "
                       "bot waits; rows with needs_value=true want you to send the code or answer with attention_resolve.", _s("")),
    "attention_history": ("Counts of 'the bot needs you' requests from the last N hours (default 24), by status "
                          "(open, done, skipped, expired), kind and site. Read-only; shows how many went unanswered.",
                          _s("", hours={"type": "integer", "minimum": 1, "maximum": 2160})),
    "form_questions": ("Application-form questions the bot could not answer from your profile (it skipped those forms). "
                       "Answer each once with form_answer and every later form that asks it is filled with your answer. all=true "
                       "also lists answered ones.", _s("", all={"type": "boolean"})),
    "form_answer": ("Save your answer to a form question (id from form_questions). Reused on every later form. "
                    "country is needed only for country-specific questions.",
                    _s("", id={"type": "integer"}, answer={"type": "string", "maxLength": 1000},
                       country={"type": "string", "maxLength": 100})),
    "waiting_decisions": ("What only you can decide: messages that may or may not have been sent (messages), and jobs that failed only "
                          "because mail did not work (outage_jobs). Nothing is sent or retried by looking.", _s("")),
    "decide_message": ("After you looked in the Sent folder or chat: sent=true records the message as sent, sent=false gives its job or "
                       "contact back to the normal queue. Take kind and id from waiting_decisions. Sends nothing itself.",
                       _s("", kind={"type": "string", "enum": ["email", "whatsapp", "reply"]}, id={"type": "integer"}, sent={"type": "boolean"})),
    "retry_outage_jobs": ("Put jobs that failed only because mail did not work back in line; the next run handles them within your limits. "
                          "Give job_ids, or all=true for every one that was certainly not sent.",
                          _s("", job_ids={"type": "array", "items": {"type": "integer"}, "maxItems": 100}, all={"type": "boolean"})),
    "attention_resolve": ("Close a 'needs you' request: skipped = the bot gives up on that job now; done = you finished it; "
                          "value = the code or answer the bot asked for (otp / question rows).",
                          _s("", id={"type": "integer"}, status={"type": "string", "enum": ["done", "skipped"]},
                             value={"type": "string", "maxLength": 1000})),
}
READ = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}
READ_NET = dict(READ, openWorldHint=True)
WRITE = {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False}
ACT = {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": True}  # applies / sends
ANNOT = {"hub_status": READ, "list_hr_contacts": READ, "run_status": READ, "tracker_report": READ, "hiring_post_queries": READ,
         "list_jobs": READ, "job_match": READ, "compose_email": READ, "generate_linkedin_pitch": READ, "tailor_application": READ, "search_jobs": dict(WRITE, openWorldHint=True), "job_detail": READ_NET,
         "find_contact": READ_NET, "verify_email": READ_NET, "guard_job_posting": READ, "verify_resume_pdf": READ,
         "find_company_emails": READ_NET, "mailscout_find_emails": READ_NET, "verdict_email_tool": READ_NET, "lead_finder_search": READ_NET, "multi_board_search": READ_NET,
         "login_platform": WRITE, "prepare_linkedin": WRITE, "add_hr_contact": WRITE,
         "find_hr_emails": dict(WRITE, openWorldHint=True), "career_scan": dict(WRITE, openWorldHint=True),
         "career_page_scan": dict(WRITE, openWorldHint=True), "career_page_results": READ,
         "career_apply": ACT, "apply_jobs": ACT, "send_email": ACT, "send_hr_emails": ACT,
         "autopilot_run": ACT, "cancel_run": dict(WRITE, idempotentHint=True), "autopilot_stop": dict(WRITE, idempotentHint=True),
         "suppress_contact": dict(WRITE, idempotentHint=True), "resume_info": READ, "scheduler_status": READ,
         "resume_to_profile": WRITE, "sync_resume": ACT, "unlink_platform": dict(WRITE, destructiveHint=True),
         "global_search": dict(WRITE, openWorldHint=True), "search_results": READ, "apply_to_jobs": ACT, "review_application": WRITE, "queue_status": READ,
         "whatsapp_status": READ_NET, "whatsapp_link": dict(WRITE, openWorldHint=True), "whatsapp_unlink": dict(WRITE, destructiveHint=True),
         "whatsapp_settings": dict(WRITE, idempotentHint=True), "whatsapp_import_numbers": WRITE, "whatsapp_contacts": READ, "whatsapp_send": ACT,
         "alarm_list": READ, "alarm_set": dict(WRITE, idempotentHint=True), "alarm_delete": dict(WRITE, destructiveHint=True),
         "alarm_run_now": ACT, "attention_list": READ, "attention_history": READ, "waiting_decisions": READ, "form_questions": READ, "form_answer": dict(WRITE, idempotentHint=True), "attention_resolve": dict(WRITE, idempotentHint=True)}

REQUIRED = {"decide_message": ["kind", "id", "sent"], "apply_jobs": ["platform"], "attention_resolve": ["id"], "form_answer": ["id", "answer"], "run_status": ["run_id"], "send_email": ["to", "subject", "body"],
            "login_platform": ["platform"], "add_hr_contact": ["email", "source_url"], "job_detail": ["id"], "tailor_application": ["job_url_or_id"],
            "verify_email": ["email"], "guard_job_posting": ["jd_text"], "cancel_run": ["run_id"], "autopilot_stop": ["on"], "suppress_contact": ["email_or_domain"],
            "mailscout_find_emails": ["domain"], "unlink_platform": ["platform"],
            "search_results": ["run_id"], "career_page_results": ["run_id"], "apply_to_jobs": ["job_ids"], "review_application": ["job_id", "task_id", "outcome"], "job_match": ["job_id"], "alarm_delete": ["id"]}
