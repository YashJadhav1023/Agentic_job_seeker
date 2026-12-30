"""In-app Android WebView Autofill Copilot backend helpers.

Serves a safe, authenticated autofill payload for the owner's own phone session:
  * uses profile facts + company/country-matching saved answers from form_qa;
  * lists ONLY auto-tier uploaded Document Vault items (never ask-tier HR docs or blocked KYC docs);
  * builds self-contained page scripts (copilot_js.py) that:
      - run only on the posting, or on this job in an applicant system named in the server-made allow list;
      - NEVER press Submit / Apply / Next / Save / Delete, NEVER tick a consent box, NEVER overwrite a typed value;
      - NEVER fill password, OTP, CAPTCHA or KYC fields;
      - highlight remaining unfilled required fields in amber so the owner can finish quickly.

What the app does with the payload (older versions use only url, probe_js and js):
  allowed_origins  origins on which probe_js may run. probe_js still decides: anything but this job is foreign/other_job.
                   state "embedded" can now carry `next`, the same job's own form page.
  js               returns {state, filled, missing, missingLabels, filledLabels, drafted, manual, questions, resume, pending}
                   at once, then keeps filling custom dropdowns and late fields for at most 20 s.
  status_js        the current result of js (and of resume_js). Poll about every 500 ms while `pending`.
  questions        unanswered fields: POST them unchanged to /copilot/draft-answers. Its `js` fills the grounded answers.
  window.__nrCopilot.show(id)   scrolls to a listed question, a `manual` field or 'resume'.
  window.__nrCopilot.peek()     {fresh, left, resume}: fresh > 0 means fields appeared after js stopped (the next step of the
                   same page), so offer autofill again; left = listed ids that are still empty.
  /copilot/answer  the owner's own answer to one of `questions`; optionally saved. Its `js` fills it.
  resume           {available, name, type, bytes, url, max_bytes, reason}; GET url returns the PDF.
  resume_js        after the owner's tap run `(<resume_js>)("<base64 of the PDF>")` when resume.status is "needed" or the
                   page state is "upload". Then poll status_js: resume = {status, reason, message?, pending}, status is
                   attaching | attached | uploaded | already_attached | failed | no_field | unclear | blocked | unconfirmed.

Records owner-confirmed manual submissions as `form_unconfirmed` so the existing 30-min Gmail
receipt sweep (`apply_confirm.reconcile`) promotes them to `applied` automatically on confirmation.
"""
from __future__ import annotations

import ipaddress
import json
import re
import uuid
from datetime import date
from urllib.parse import parse_qs, urlsplit

import career_apply
import career_apply_fields
import copilot_js
import core
import documents
import form_qa
import resume
import review_inbox
from posting_identity import SHARED_ATS

RESUME_MAX_BYTES = 5 * 1024 * 1024  # the same limit as the resume upload
MAX_OPTIONS = 400


def safe_url(raw: str) -> str:
    """Allow only public-looking http(s) URLs without credentials or literal/local IPs."""
    url = str(raw or "").strip()
    if not url or len(url) > 2048 or any(ch.isspace() for ch in url):
        return ""
    try:
        p = urlsplit(url)
        host = (p.hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    if p.scheme not in ("http", "https") or not host or p.username or p.password:
        return ""
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid")):
        return ""
    try:
        ipaddress.ip_address(host)
        return ""
    except ValueError:
        return url if "." in host else ""


def _company_answers(company: str, location: str, url: str = "") -> list[dict]:
    # A Greenhouse employer's answers can be saved under its board name. Only names already looked up: no request here.
    aliases = form_qa.greenhouse_company_aliases({"url": url, "company": company}, http=lambda *a, **k: None)
    keys = {form_qa.key(name) for name in (company, *aliases)}
    out = []
    for q in form_qa.all_questions():
        ans = str(q.get("answer") or "").strip()
        if not ans or q.get("requires_country"):
            continue
        if any(review_inbox._scope_matches(q, ck, location) for ck in keys):
            out.append({
                "key": form_qa.key(q.get("question") or ""),
                "question": str(q.get("question") or "")[:200],
                "answer": ans[:1000],
            })
    return out


def _future_date(value) -> str:
    try:
        day = date.fromisoformat(str(value or ""))
    except ValueError:
        return ""
    return day.isoformat() if day >= date.today() else ""


def _safe_fields(profile: dict) -> dict:
    f = career_apply_fields.facts(profile)
    # Only expose clean scalar fields needed by client-side form autofill.
    out = {
        "full_name": str(f.get("name") or ""),
        "first_name": str(f.get("first") or ""),
        "last_name": str(f.get("last") or ""),
        "email": str(f.get("email") or ""),
        "phone": str(f.get("phone") or ""),
        "linkedin": str(f.get("linkedin") or ""),
        "github": str(f.get("github") or ""),
        "portfolio": str(f.get("portfolio") or ""),
        "city": str(f.get("city") or ""),
        "state": str(f.get("state") or ""),
        "country": str(f.get("country") or ""),
        "postal_code": str(f.get("postal_code") or ""),
        "current_company": str(f.get("company") or ""),
        "current_title": str(f.get("title") or ""),
        "experience_years": str(f.get("years") or ""),
        "notice_period_days": str(f.get("notice_days") or ""),
        "current_ctc_inr": str(f.get("current_ctc") or ""),
        "expected_ctc_inr": str(f.get("expected_ctc") or ""),
        "willing_to_relocate": str(f.get("relocate") or ""),
        "degree": str(f.get("degree") or ""),
        "degree_level": str(f.get("degree_level") or ""),
        "university": str(f.get("university") or ""),
        "graduation_year": str(f.get("grad_year") or ""),
        "gpa": str(f.get("gpa") or ""),
        "cover_note": str(f.get("cover_note") or ""),
        "headline": str(f.get("headline") or ""),
        "field_of_study": str(f.get("branch") or ""),
        "earliest_start_date": _future_date(f.get("earliest_start_date")),
    }
    return {k: v for k, v in out.items() if v and v != "None"}


# Used here on the stored links and in the page on the current address.
_SHARED = SHARED_ATS
# Job boards: only used to keep the owner's saved details off a different vacancy on the same board.
_BOARDS = [
    (re.compile(r"(?:^|\.)naukri\.com$"), r"^/job-listings-()(?:.*-)?(\d{8,})"),
    (re.compile(r"(?:^|\.)linkedin\.com$"), r"^/jobs/view/()(?:[^/]*-)?(\d{6,})"),
    (re.compile(r"(?:^|\.)indeed\.com$"), r"^/viewjob/?\?(?:.*&)?()jk=([0-9a-f]+)"),
]
_WORKDAY_REQ = re.compile(r"_([\w-]*\d[\w-]*)(?:/apply(?:/.*)?)?/?$", re.I)


def _site(url: str, *, posting: bool = False) -> list[dict]:
    """Where one server-known job link may be filled. [] when it does not name a job."""
    import ats
    from ats import portals
    url = safe_url(url)
    if not url.startswith("https://"):
        return []
    u = urlsplit(url)
    origin = f"https://{u.netloc.lower()}"
    where = u.path + (f"?{u.query}" if u.query else "")
    kind = ats.detect(url)
    if kind in _SHARED:
        for rx in _SHARED[kind]:
            if m := re.search(rx, where, re.I):
                origins = [origin]
                if kind == "greenhouse":  # both hosts serve the same boards and redirect to each other
                    eu = ".eu" if ".eu." in u.netloc else ""
                    origins = [f"https://{h}{eu}.greenhouse.io" for h in ("boards", "job-boards")]
                return [{"origin": o, "rx": _SHARED[kind], "tenant": m[1].lower(), "job": m[2].lower()} for o in origins]
        return []
    if kind:
        ident = portals.identity(kind, url) if kind != "workday" else None
        req = _WORKDAY_REQ.search(u.path) if kind == "workday" else None
        job = ident[1] if ident else req[1].lower() if req else ""
        return [{"origin": origin, "job": job}] if job else []
    if posting:
        return [{"origin": origin, "rx": [rx], "tenant": "", "job": m[2].lower()}
                for host, rx in _BOARDS if host.search(u.hostname or "") and (m := re.search(rx, where, re.I))]
    from career_apply_select import is_company_page
    path = u.path.rstrip("/")
    return [{"origin": origin, "path": path}] if path and is_company_page(url) else []


def _employer_boards(company: str, urls: list[str]) -> list[dict]:
    """The employer's own applicant system from the bundled directory. The page must also show this job's title or number."""
    import ats
    import ats_directory
    numbers = {n for u in urls for n in parse_qs(urlsplit(u).query).get("gh_jid", []) if n.isdigit()}
    out = []
    for name, board in ats_directory.lookup(company)[:6] if ats_directory.norm(company) else []:
        board = safe_url(board).replace("https://careers.smartrecruiters.com/", "https://jobs.smartrecruiters.com/")
        kind = ats.detect(board)
        if kind != name:
            continue
        u = urlsplit(board)
        if kind in _SHARED:
            tenant = u.path.strip("/").split("/")[0].lower()
            job = next(iter(numbers)) if kind == "greenhouse" and len(numbers) == 1 else ""
            origins = [f"https://{u.netloc.lower()}"]
            if kind == "greenhouse":
                eu = ".eu" if ".eu." in u.netloc else ""
                origins = [f"https://{h}{eu}.greenhouse.io" for h in ("boards", "job-boards")]
            if tenant:
                out += [{"origin": o, "rx": _SHARED[kind], "tenant": tenant, "job": job} for o in origins]
        else:
            out.append({"origin": f"https://{u.netloc.lower()}", "job": ""})
    return out


def _job_sites(job: dict, posting: str, target_url: str = "") -> list[dict]:
    """Strict allow list for this job: its posting, its resolved apply link and the employer's known applicant system."""
    links = [target_url or "", job.get("apply_url") or ""]
    out = _site(posting, posting=True)
    for link in links:
        if link != posting and _posting_url(link):
            out += _site(link)
    if (url := job.get("url") or "") != posting:  # the first listing counts only when it is itself an applicant system
        out += [s for s in _site(url) if "path" not in s]
    out += _employer_boards(job.get("company") or "", [safe_url(x) for x in (*links, url) if safe_url(x)])
    seen: list[dict] = []
    for site in out:
        if site not in seen:
            seen.append(site)
    return seen[:12]


class _Raw(str):
    """A script that is already rendered."""


def _render(script: str, **values) -> str:
    """Insert each value once, as JSON, or as it is when it is a finished script."""
    def put(m):
        value = values[m[1]]
        return str(value) if isinstance(value, _Raw) else json.dumps(value)
    return re.sub(r"__(" + "|".join(values) + r")__", put, script)


def _surface_js(posting: str, sites: list[dict] | None = None, title: str = "") -> str:
    """A read-only probe, also run synchronously inside the filler to guard page changes."""
    if sites is None:
        sites = _site(posting, posting=True)
    return _Raw(_render(copilot_js.SURFACE, POSTING=posting, SITES=sites, TITLE=title))


def _place_and_phone(fields: dict) -> tuple[dict, dict]:
    """The owner's country as forms may name it, and the phone number with and without its calling code."""
    import locale_options as lo
    country, phone = str(fields.get("country") or ""), str(fields.get("phone") or "").strip()
    iso = lo._country(country)
    dial = lo.calling_code(phone, country) or ""
    names = {lo._fold(n) for n, codes in lo._ALIASES.items() if iso and codes == {iso}} | ({lo._fold(country)} if country else set())
    digits = re.sub(r"\D", "", phone)
    national = digits[len(dial):] if dial and phone.startswith("+") and digits.startswith(dial) else digits
    return (
        {"names": sorted(names), "iso": sorted(k.lower() for k, v in lo._ISO.items() if iso and v == iso), "dial": dial},
        {"full": phone, "national": national if len(national) >= 6 else "", "dial": dial},
    )


def _build_autofill_js(fields: dict, saved_answers: list[dict], *, posting: str | None = None,
                       sites: list[dict] | None = None, title: str = "", drafts: dict | None = None, own: str = "") -> str:
    """`own`: a new value for each answer the owner gave himself; it may go into a field he had cleared."""
    guard = _surface_js(posting, sites, title) if posting is not None else _Raw("{state:'form'}")
    country, phone = _place_and_phone(fields)
    data = {"fields": fields, "answers": saved_answers, "drafts": drafts or {}, "own": own, "country": country, "phone": phone}
    return _render(copilot_js.FILL, GUARD=guard, DATA=data, SITES=sites or [], TITLE=title)


def _build_resume_js(name: str, *, posting: str, sites: list[dict] | None = None, title: str = "") -> str:
    """A function expression. The app calls it once with the base64 bytes: `(<resume_js>)("<base64>")`."""
    return _render(copilot_js.RESUME, GUARD=_surface_js(posting, sites, title), NAME=name, TYPE="application/pdf",
                   LIMIT=RESUME_MAX_BYTES, SITES=sites or [], TITLE=title)


def _resume_meta(profile: dict) -> dict:
    """The saved resume the app may attach. The bytes come from the existing authenticated GET /api/v1/resume/file."""
    out = {"available": False, "url": "/api/v1/resume/file", "max_bytes": RESUME_MAX_BYTES}
    try:
        path = resume.safe_resume_path((profile.get("applicant") or {}).get("resume_path"), allow_empty=True)
        size = path.stat().st_size if path and path.is_file() else 0
    except (OSError, ValueError):
        size = 0
    if not size:
        return {**out, "reason": "Upload your resume in Settings first."}
    if size > RESUME_MAX_BYTES:
        return {**out, "reason": "Your saved resume is larger than 5 MB."}
    return {**out, "available": True, "name": resume.attachment_name(profile), "type": "application/pdf", "bytes": size}


def _context(job: dict, task) -> dict:
    """What every page script for this job is built from."""
    posting = _advertised_page(job, task) or _posting_url(task["target_url"] if task else "", job["apply_url"], job["url"])
    return {"posting": posting, "title": str(job["title"] or "")[:200],
            "sites": _job_sites(dict(job), posting, task["target_url"] if task else "") if posting else []}


def _advertised_page(job: dict, task) -> str:
    """The employer page the bot found for this job but could not confirm. The owner confirms it by opening it here,
    so it counts as this job's page for this payload only; the address comes from the server, never from the app."""
    import selected_apply
    if not task:
        return ""
    try:
        if selected_apply.route(dict(job))["application_method"] == "career":
            return ""  # this job already has its confirmed employer address
    except ValueError:
        pass
    page = selected_apply.advertised_employer_page(task["method"], review_inbox._parse_result(task["result"]), job["url"] or "")
    return _posting_url(selected_apply.expand_short_link(page)) if page else ""


def _job_and_task(job_id: int):
    with core.db() as db:
        job = db.execute(
            "SELECT id, title, company, location, url, apply_url, resolve_note, description FROM jobs WHERE id=?",
            (job_id,),
        ).fetchone()
        task = db.execute(
            "SELECT id, target_url, method, result FROM application_tasks WHERE job_id=? AND dry_run=0 ORDER BY id DESC LIMIT 1",
            (job_id,),
        ).fetchone()
    if not job:
        raise LookupError("Job not found")
    return job, task


def _other_listing(job) -> dict | None:
    """The other listing of this vacancy that already has an application, so the owner is told before filling a second."""
    import selected_apply
    with core.db() as db:
        return selected_apply.elsewhere(db, [dict(job)]).get(job["id"])


def _origins(page: dict) -> list[str]:
    if not page["posting"]:
        return []
    own = urlsplit(page["posting"])
    return list(dict.fromkeys([f"{own.scheme}://{own.netloc.lower()}", *(s["origin"] for s in page["sites"])]))


def payload(job_id: int, profile: dict | None = None) -> dict:
    """Build the safe autofill payload for one job (authenticated owner only)."""
    if type(job_id) is not int or job_id <= 0:
        raise ValueError("Invalid job_id")
    prof = profile if profile is not None else core.load_profile()
    job, task = _job_and_task(job_id)
    page = _context(job, task)
    url = page["posting"]
    fields = _safe_fields(prof)
    saved = _company_answers(job["company"] or "", job["location"] or "", job["url"] or "")
    all_docs = documents.list_all().get("documents") or []
    auto_docs = [
        {"doc_type": d["doc_type"], "label": d["label"], "filename": d.get("filename") or ""}
        for d in all_docs
        if d.get("tier") == "auto" and d.get("exists")
    ]
    return {
        "job_id": job["id"],
        "task_id": task["id"] if task else None,
        "title": job["title"] or "",
        "company": job["company"] or "",
        "url": url,
        "fields": fields,
        "saved_answers": saved,
        "auto_docs": auto_docs,
        "probe_js": f"JSON.stringify({_surface_js(url, page['sites'], page['title'])})",
        "js": _build_autofill_js(fields, saved, **page),
        # Read by app versions that know them; older versions ignore the keys below.
        "allowed_origins": _origins(page),
        "status_js": copilot_js.STATUS,
        "resume": (meta := _resume_meta(prof)),
        "resume_js": _build_resume_js(meta["name"], **page) if meta["available"] else "",
        **({"duplicate_of": copy} if (copy := _other_listing(job)) else {}),
        "features": ["late_fields", "questions", "resume_attach", "ats_origins", "embedded_next"],
    }


def draft_answers(job_id: int, questions: list[dict], profile: dict | None = None) -> dict:
    """Draft grounded Copilot answers from Master Profile Prompt without auto-submitting or touching sensitive fields."""
    if type(job_id) is not int or job_id <= 0:
        raise ValueError("Invalid job_id")
    if not isinstance(questions, list) or not questions:
        raise ValueError("questions must be a non-empty list")
    ids = set()
    for i, item in enumerate(questions):
        if not isinstance(item, dict) or not isinstance(item.get("options", []), list):
            raise ValueError("Each question must have a valid field and optional list of choices")
        qid = str(item.get("id") if item.get("id") not in ("", None) else i)
        if qid in ids:
            raise ValueError("Each question needs a unique field ID")
        ids.add(qid)
    prof = profile if profile is not None else core.load_profile()
    job, task = _job_and_task(job_id)
    import master_profile_qa
    asked = []
    for item in questions:
        options = item.get("options") or []
        if len(options) > MAX_OPTIONS:
            raise ValueError(f"A question can have at most {MAX_OPTIONS} choices")
        q = {**item, "options": [str(o)[:200] for o in options]}
        label = str(q.get("question") or q.get("label") or "")[:400]
        q["question"] = label
        # One tick box that states a fact ("I am willing to relocate") is a yes/no question. Consent stays gated.
        if (str(q.get("kind") or "").lower() == "checkbox" and not options
                and not master_profile_qa.is_hard_gated(label, "checkbox") and not career_apply_fields.CONSENT_RX.search(label)):
            q.update(kind="radio", options=["Yes", "No"], multi=False)
        asked.append(q)
    answers = master_profile_qa.answer_questions(
        asked,
        profile=prof,
        job={k: job[k] for k in ("id", "title", "company", "location", "description")},
        retries=0,
    )
    # A question left to the owner names the similar one he answered before, so he does not have to write it again.
    import question_guard
    asked = {str(q.get("id") if q.get("id") not in ("", None) else i): q for i, q in enumerate(questions)}
    for a in answers:
        q = asked.get(str(a.get("id")))
        if a.get("status") == "needs_user" and not a.get("blocked") and q:
            similar = question_guard.suggest(str(q.get("question") or q.get("label") or ""), q.get("options"), job["company"] or "",
                                             job["location"] or "", kind=str(q.get("kind") or "text"), multi=bool(q.get("multi")))
            if similar:
                a["suggestion"] = {"question": similar["question"], "answer": similar["answer"]}
    # The same page script again, with the grounded answers added. It finds each field by the id the page gave it.
    ready = {a["id"]: a["answer"] for a in answers
             if a.get("status") == "answered" and a.get("answer") and re.fullmatch(r"q[0-9a-z]{4,20}", str(a["id"]))}
    page = _context(job, task)
    js = (_build_autofill_js(_safe_fields(prof), _company_answers(job["company"] or "", job["location"] or "", job["url"] or ""),
                             drafts=ready, **page)
          if ready and page["posting"] else "")
    return {"job_id": job["id"], "answers": answers, "js": js}


def owner_answer(job_id: int, question: dict, answer, *, save: bool = False) -> dict:
    """The page script with the owner's own answer to one of the listed `questions`; optionally kept for next time.

    The script itself still refuses password, OTP, KYC and consent fields."""
    if type(job_id) is not int or job_id <= 0:
        raise ValueError("Invalid job_id")
    qid, label = str(question.get("id") or ""), " ".join(str(question.get("label") or "").split())[:400]
    options = question.get("options") or []
    if not re.fullmatch(r"q[0-9a-z]{4,20}", qid) or not label:
        raise ValueError("Invalid question")
    if not isinstance(options, list) or len(options) > MAX_OPTIONS:
        raise ValueError(f"A question can have at most {MAX_OPTIONS} choices")
    options = [str(o)[:200] for o in options]
    multi = question.get("multi") is True and isinstance(answer, list)
    picked = answer if multi else [answer]
    if not picked or len(picked) > MAX_OPTIONS or not all(isinstance(a, str) and a.strip() for a in picked):
        raise ValueError("Enter an answer")
    picked = [a.strip() for a in picked]
    if any(len(a) > 5000 for a in picked):
        raise ValueError("The answer is too long")
    if options and not set(picked) <= {o.strip() for o in options}:
        raise ValueError("Choose one of the listed answers")
    job, task = _job_and_task(job_id)
    saved, note = False, ""
    if save:
        import master_profile_qa
        value = json.dumps(picked, ensure_ascii=False) if multi else picked[0]
        if re.search(rf"\b(?:{copilot_js.ID_WORDS})\b", re.sub(r"[^a-z0-9]+", " ", label.lower())) \
                or master_profile_qa._HARD_BLOCK_RX.search(label) or career_apply_fields.CONSENT_RX.search(label) \
                or career_apply_fields.is_captcha_text(label):
            note = "This kind of answer is never saved. Fill it in each time."
        elif len(form_qa.key(label)) < 3 or form_qa.is_raw_field_key(label):
            note = "The page gives this field no clear question, so it cannot be saved."
        elif len(value) > 1000:
            note = "Only answers of up to 1000 characters can be saved."
        else:
            try:
                form_qa.remember(label, value, job["company"] or "", location=job["location"] or "", job_url=job["url"] or "",
                                 job_id=job["id"], job_title=job["title"] or "", multi=multi, options=options)
                saved = True
                import question_guard
                question_guard.release_answered(label, job["company"] or "", job["location"] or "", job["url"] or "")
            except ValueError as exc:
                note = str(exc)
    page = _context(job, task)
    js = (_build_autofill_js(_safe_fields(core.load_profile()),
                             _company_answers(job["company"] or "", job["location"] or "", job["url"] or ""),
                             drafts={qid: picked if multi else picked[0]}, own=uuid.uuid4().hex, **page) if page["posting"] else "")
    return {"job_id": job["id"], "saved": saved, "note": note, "js": js}


def mark_submitted(job_id: int, *, url: str = "", task_id: int | None = None) -> dict:
    """Record an owner-submitted Copilot application as `form_unconfirmed` for Gmail confirmation.

    Safe to repeat. `url` is accepted from the caller but never stored; only server-known URLs are.
    """
    if type(job_id) is not int or job_id <= 0:
        raise ValueError("Invalid job_id")
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")  # two concurrent taps must not both insert
        job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not job:
            raise LookupError("Job not found")
        tasks = db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC", (job_id,)).fetchall()
        live = [t for t in tasks if not t["dry_run"]]
        task = live[0] if live else None
        done = next((t for t in live if t["state"] in _APPLIED_TASK_STATES), None)
        if done or job["status"] in _APPLIED_JOB_STATUSES:
            return {"ok": True, "already_applied": True,
                    "task_id": done["id"] if done else task["id"] if task else None,
                    "state": done["state"] if done else job["status"]}
        if any(t["state"] in ("queued", "running") for t in live):
            raise ValueError("An application attempt for this job is still active")
        try:
            old = json.loads(task["result"] or "{}") if task else {}
        except ValueError:
            old = {}
        if not isinstance(old, dict):
            old = {}
        if task_id is not None:
            valid = {task["id"]} if task else set()
            # Older clients can supply the last preview id.
            dry = next((t["id"] for t in tasks if t["dry_run"]), None)
            if dry and (not task or dry > task["id"] or old.get("copilot")):
                valid.add(dry)
            if task_id not in valid:
                raise ValueError("task_id does not match this job's current task")
        if task and task["state"] == "form_unconfirmed" and old.get("copilot"):
            return {"ok": True, "task_id": task["id"], "state": "form_unconfirmed"}
        target = _posting_url(task["target_url"] if task else "", job["apply_url"], job["url"])
        if not target:
            raise ValueError("Job has no valid posting URL")
        now = core.now_iso()
        result_obj = {
            **old,
            "status": "unconfirmed",
            "state": "form_unconfirmed",
            "submission_attempted": True,
            "submission_confirmed": False,
            "copilot": True,
            "owner_help": True,
            "owner_submitted_at": old.get("owner_submitted_at") or now,
            "reason": "Submitted by owner in WebView Copilot — waiting for email confirmation.",
        }
        if "reason_code" in result_obj:  # the earlier stop is no longer the current outcome
            result_obj["prior_reason_code"] = result_obj.pop("reason_code")
        if task:
            tid = task["id"]
            db.execute(
                "UPDATE application_tasks SET state='form_unconfirmed', target_url=?, result=?, updated_at=? WHERE id=?",
                (target, json.dumps(result_obj), now, tid),
            )
        else:
            tid = db.execute(
                "INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,"
                "created_at,updated_at,result) VALUES(?,?,?,?,0,'form_unconfirmed',?,?,?,?)",
                (uuid.uuid4().hex, job_id, "career", target, job["status"] or "new", now, now, json.dumps(result_obj)),
            ).lastrowid
        db.execute("UPDATE jobs SET status='form_unconfirmed' WHERE id=?", (job_id,))
    career_apply.record(
        {**dict(job), "board_url": job["url"], "url": target},
        {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False,
         "reason": result_obj["reason"]},
        False,
        platform="career",
    )
    return {"ok": True, "task_id": tid, "state": "form_unconfirmed"}


_APPLIED_TASK_STATES = ("applied", "already_applied")
_APPLIED_JOB_STATUSES = ("applied", "already_applied", "interview", "offer")
_GATE_WORDS = {"login", "log-in", "signin", "sign-in", "sign_in", "signup", "sign-up", "register", "auth",
               "authwall", "oauth", "oauth2", "sso", "saml", "redirect", "redir"}


def _posting_url(*urls: str) -> str:
    """First safe URL that does not look like a login or redirect page."""
    for raw in urls:
        url = safe_url(raw or "")
        if not url:
            continue
        p = urlsplit(url)
        segments = {s.split(".")[0] for s in p.path.lower().split("/")}
        if segments & _GATE_WORDS or p.hostname.split(".")[0] in _GATE_WORDS | {"accounts"}:
            continue
        return url
    return ""
