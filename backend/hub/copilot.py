"""In-app Android WebView Autofill Copilot backend helpers.

Serves a safe, authenticated autofill payload for the owner's own phone session:
  * uses profile facts + company/country-matching saved answers from form_qa;
  * lists ONLY auto-tier uploaded Document Vault items (never ask-tier HR docs or blocked KYC docs);
  * builds self-contained page scripts (copilot_js.py) that:
      - run only on the posting, or on this job in an applicant system named in the server-made allow list;
      - NEVER press Submit / Apply / Next / Save / Delete, NEVER tick a consent box, NEVER overwrite a typed value;
      - NEVER fill password, OTP, CAPTCHA or KYC fields;
      - read the page with the same text as the server (page_reader_js.py) and decide nothing about the meaning of a question:
        a complete, unmistakable label ("First name") gets the server's finished answer at once, every other field is listed
        in `questions` and answered by career_apply_decide.decide(), the same rules as on the server;
      - list a value the page itself put into a field. Only the server's answer may replace it, never one the owner typed;
      - highlight remaining unfilled required fields in amber so the owner can finish quickly.

What the app does with the payload (older versions use only url, probe_js and js):
  allowed_origins  origins on which probe_js may run. probe_js still decides: anything but this job is foreign/other_job.
                   state "embedded" can now carry `next`, the same job's own form page.
  js               returns {state, filled, missing, missingLabels, filledLabels, drafted, manual, questions, resume, pending}
                   at once, then keeps filling custom dropdowns and late fields for at most 20 s.
  status_js        the current result of js (and of resume_js). Poll about every 500 ms while `pending`.
  questions        unanswered fields. `title` is the question in words for the owner: show that one. `label` also carries where the field stands and what is printed beside it:
                   "Reference 1 > Name | as on ID | unit: INR | now: Asha Rao" (question_meaning.join_label). `manual` lists
                   what only the owner can do (reason private, consent or control); `more` counts what did not fit in the lists.
                   POST the questions unchanged to /copilot/draft-answers. Its `js` fills the grounded answers.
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
from functools import lru_cache
from urllib.parse import parse_qs, urlsplit

import career_apply
import career_apply_decide
import career_apply_fields
import copilot_js
import core
import documents
import form_qa
import page_reader_js
import question_meaning
import question_standing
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


def _aliases(company: str, url: str) -> tuple:
    """A Greenhouse employer's answers can be saved under its board name. Only names already looked up: no request here."""
    return tuple(form_qa.greenhouse_company_aliases({"url": url, "company": company}, http=lambda *a, **k: None))


def _company_answers(company: str, location: str, url: str = "") -> list[dict]:
    keys = {form_qa.key(name) for name in (company, *_aliases(company, url))}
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


# What the reader returns to the phone script: the controls themselves with their description. Nothing is marked in the page.
_READER = page_reader_js.script(True, "({list: offered.map(c => ({d: c.d, el: c.el, box: c.box, members: c.members})), "
                                      "best: m ? RD.chosenForm(controls, top) : null})", tag=False)
# The keys of _safe_fields and the facts they come from.
_FACT_OF = {"full_name": "name", "first_name": "first", "last_name": "last", "current_company": "company", "current_title": "title",
            "experience_years": "years", "notice_period_days": "notice_days", "current_ctc_inr": "current_ctc", "expected_ctc_inr": "expected_ctc",
            "willing_to_relocate": "relocate", "graduation_year": "grad_year", "field_of_study": "branch"}


@lru_cache(maxsize=1)
def _words_for_the_page() -> dict:
    """Word lists the phone needs to see that a label may NOT be answered at once. They are the lists of question_meaning."""
    qm = question_meaning
    labels = {topic: [qm.quick_key(x) for x in qm.QUICK_LABELS[topic]] for topic in ("name", "first", "last", "email", "phone")}

    def known(label):  # a box that shows an ordinary form of the applicant: nothing beside it changes whose data is asked
        return all(qm.understand({"kind": "text", "label": x, "peers": [label]}, {}).subject == "me" for x in ("Full name", "City"))

    def steady(label):  # "Notice period" means the same beside any other box, "Name" does not
        alone, *beside = (qm.understand({"kind": "text", "label": label, "peers": p}, {}) for p in ([], ["Dosage", "Frequency"], ["Company", "Job title", "From", "To"]))
        return all((a.topic, a.subject) == (alone.topic, alone.subject) for a in beside)
    return {"neutral": sorted(w for w in qm._NEUTRAL - qm._JOB_WORDS if not qm._SECTION_THING.search(w)),
            "known": sorted(qm.quick_key(x) for of_topic in qm.QUICK_LABELS.values() for x in of_topic if known(x)),
            "steady": sorted(qm.quick_key(x) for of_topic in qm.QUICK_LABELS.values() for x in of_topic if steady(x)),
            "identity": sorted(k for keys in labels.values() for k in keys), "surname": sorted(labels["first"] + labels["last"]),
            "signs": "<>%" + "".join(form_qa._SIGNS), "elsewhere": json.loads(page_reader_js._ELSEWHERE),
            "others": rf"\b(?:{qm._PEOPLE})\b|\b(?:relation|relationship|how do you know)\b|^(?:{qm._ENDS.pattern})$"}


def _facts_for(profile: dict, job: dict) -> dict:
    """Everything decide() reads for this job: the profile and the owner's saved answers that count for this employer."""
    where = {"location": job.get("location") or "", "aliases": _aliases(job.get("company") or "", job.get("url") or "")}
    return {**career_apply_fields.facts(profile), "qa": form_qa.answers(job.get("company") or "", **where),
            "qa_context": form_qa.answer_contexts(job.get("company") or "", **where)}


def _instant(F: dict, job: dict) -> dict:
    """Complete labels with their finished answers, decided exactly like every other field."""
    out, known = {}, question_meaning.quick_table(F, job)
    for topic, labels in question_meaning.QUICK_LABELS.items():
        for label in labels:
            key = question_meaning.quick_key(label)
            if key in known or form_qa.saved(F, label, job) is not None:
                act, value, _ = career_apply_decide.decide({"kind": "text", "type": "text", "label": label, "required": True, "need": "yes"}, F, job)
                if act == "fill" and str(value).strip():
                    out[key] = {"topic": topic, "value": str(value)}
    return out


def _instant_from(fields: dict, saved_answers: list[dict], title: str) -> dict:
    """The same table from the plain values of the payload."""
    F, given = {_FACT_OF.get(k, k): v for k, v in fields.items()}, {}
    for a in saved_answers:
        given.setdefault(a["key"], set()).add(str(a["answer"]))
    out = {k: {"topic": v["topic"], "value": v["value"]} for k, v in question_meaning.quick_table(F, {"title": title}).items()}
    for topic, labels in question_meaning.QUICK_LABELS.items():
        for label in labels:
            if own := given.get(form_qa.key(label)):
                out.pop(question_meaning.quick_key(label), None)
                if len(own) == 1:  # two different answers: only the owner knows
                    out[question_meaning.quick_key(label)] = {"topic": topic, "value": next(iter(own))}
    for label, own in given.items():
        if len(own) == 1 and label not in out:
            out[question_meaning.quick_key(label)] = {"topic": "", "value": next(iter(own))}
    return out


def _build_autofill_js(fields: dict, saved_answers: list[dict], *, posting: str | None = None, sites: list[dict] | None = None,
                       title: str = "", drafts: dict | None = None, own: str = "", also: dict | None = None, quick: dict | None = None, questions: dict | None = None) -> str:
    """`questions`: the label each draft answers, exactly as it was listed. A draft is filled only where the page still asks that.
    `own`: a new value for each answer the owner gave himself; it may go into a field he had cleared.
    `quick`: the finished answers of _instant; without it they are made from `fields` and `saved_answers`."""
    guard = _surface_js(posting, sites, title) if posting is not None else _Raw("{state:'form'}")
    if quick is None:
        quick = _instant_from(fields, saved_answers, title)
    import locale_options
    data = {"quick": quick, "dial": locale_options.calling_code(fields.get("phone"), fields.get("country")) or "", **_words_for_the_page(), "drafts": drafts or {}, "questions": questions or {}, "also": also or {}, "own": own}
    return _render(copilot_js.FILL, GUARD=guard, READER=_Raw(_READER), DATA=data, SITES=sites or [], TITLE=title)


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
        "probe_js": f"(() => {{ try {{ {copilot_js.WATCH} }} catch (_) {{}} return JSON.stringify({_surface_js(url, page['sites'], page['title'])}); }})()",
        "js": _build_autofill_js(fields, saved, quick=_instant(_facts_for(prof, dict(job)), dict(job)), **page),
        # Read by app versions that know them; older versions ignore the keys below.
        "allowed_origins": _origins(page),
        "status_js": copilot_js.STATUS,
        "resume": (meta := _resume_meta(prof)),
        "resume_js": _build_resume_js(meta["name"], **page) if meta["available"] else "",
        **({"duplicate_of": copy} if (copy := _other_listing(job)) else {}),
        "features": ["late_fields", "questions", "resume_attach", "ats_origins", "embedded_next"],
    }


_NOTE = re.compile(r"(unit|format|after|beside|part|autocomplete): (.+)")


def _field(item: dict) -> dict:
    """The field as the page reader described it, from one listed question. The place on the page and what stands beside
    the box travel in the label: `Reference 1 > Name | as on ID | unit: ... | now: Asha Rao`."""
    at = question_meaning.split_label(str(item.get("question") or item.get("label") or "")[:1000])
    notes, hint = {}, []
    for part in re.split(r"\s[|\u00a6]\s", at["hint"]):
        if m := _NOTE.fullmatch(part.strip()):
            notes[m[1]] = m[2].strip()
        elif part.strip():
            hint.append(part.strip())
    kind, limit = str(item.get("kind") or "text").strip().lower(), item.get("max_chars")
    options = [str(o)[:200] for o in item.get("options") or [] if str(o).strip()]
    d = {"kind": "text" if kind in ("number", "date", "url", "email") else kind, "type": kind if kind in ("number", "date", "url", "email", "tel") else "",
         "label": at["question"], "question": at["question"], "section": at["section"], "entry": at["entry"], "hint": " | ".join(hint),
         "unit": notes.get("unit", ""), "format": notes.get("format", ""), "parent": notes.get("after", ""),
         "peers": [p.strip() for p in notes.get("beside", "").split(";") if p.strip()], "autocomplete": notes.get("autocomplete", ""),
         "options": [{"text": o, "value": o} for o in options], "multi": bool(item.get("multi")), "value": at["now"],
         "origin": "page" if at["now"] else "empty", "maxlength": limit if type(limit) is int and limit > 0 else 0, "required": True, "need": "yes"}
    m = re.fullmatch(r"([\w -]+) \(([\w/ -]+)\)", notes.get("part", ""))
    if m and not (m[1] == "code" and question_meaning.understand(d, {}).topic == "phone_code"):  # "Country code" is a whole question
        d["parts"] = [{"role": role, "i": f"p{n}"} for n, role in enumerate(m[2].split("/"))]
        d["i"] = next((p["i"] for p in d["parts"] if p["role"] == m[1]), "p-")
    if kind == "checkbox" and not options:
        d["checked"] = bool(at["now"])
    return d


def _spelled(d: dict, answer: str, F: dict, job: dict) -> list[str]:
    """The same answer in full, for a list that shows its entries only while typing. Each spelling is complete, so equal text is enough."""
    if d["options"] or d["kind"] not in ("text", "select"):
        return []
    topic, out = question_meaning.understand(d, job).topic, []
    state, country = str(F.get("state") or ""), str(F.get("country") or "")
    names = [country, *_country_names(country)] if country else []
    if topic == "city" and career_apply_fields.norm(answer) == career_apply_fields.norm(F.get("city")):
        out = [f"{answer}, {state}, {n}" for n in names if state] + [f"{answer}, {n}" for n in names] + ([f"{answer}, {state}"] if state else [])
    elif topic == "state":
        out = [f"{answer}, {n}" for n in names]
    elif topic in ("country", "phone_code"):
        import locale_options
        code = locale_options.calling_code(F.get("phone"), country)
        out = names + ([x for n in names for x in (f"{n} (+{code})", f"{n} +{code}", f"+{code} {n}", f"+{code} ({n})")] + ([f"+{code}"] if topic == "phone_code" else []) if code else [])
    return [x for x in dict.fromkeys(out) if x != answer][:40]


def _country_names(country: str) -> list[str]:
    import locale_options as lo
    iso = lo._country(country)
    return sorted({n.title() if len(n) > 3 else n.upper() for n, codes in lo._ALIASES.items() if iso and codes == {iso}})


def _job_beside(d: dict, job: dict) -> dict:
    """The job as this block may be read with. A heading that is the whole job title names the job. One word of the title does
    not: "Emergency > Name" on the form for an "Emergency Nurse" is still about somebody else."""
    qm, title = question_meaning, question_meaning._plain(job.get("title") or "")
    section = qm._plain(d["section"])
    if " " in title:
        section = re.sub(rf"(?<!\S){re.escape(title)}(?!\S)", " ", section)
    plain = {**job, "title": "", "location": ""}
    return plain if qm._OF_SOMEBODY.search(section) and qm.understand(d, plain).subject != "me" else job


def _settle(d: dict, F: dict, job: dict, ask=None):
    """(answer, note) from decide(), the one place where an answer is chosen; (None, why) when only the owner can answer."""
    job = _job_beside(d, job)
    if d["multi"]:  # one question, several boxes: each box is decided under its question
        picked, why = [], ""
        for o in d["options"]:
            act, _, why = career_apply_decide.decide({**d, "kind": "checkbox", "type": "checkbox", "label": o["text"], "group": d["label"], "options": [], "value": "", "multi": False}, F, job, ask)
            if act not in ("check", "uncheck"):
                return None, why
            picked += [o["text"]] if act == "check" else []
        return (picked, why) if picked else (None, "Choose the answers yourself.")
    act, value, note = career_apply_decide.decide(d, F, job, ask)
    code = question_meaning.clean(d["unit"]).strip("()")
    if act == "fill" and re.fullmatch(r"\+\d{1,3}", code) and str(value).startswith("+"):  # the page prints "+91" before the box
        value = question_meaning._national(str(value)) if str(value).startswith(code) else ""
    if act == "skip" and note.startswith("prefilled"):
        return d["value"], "The page shows the right answer."
    if act in ("choose", "select"):
        return d["options"][value]["text"], note
    if act in ("check", "uncheck"):
        return "Yes" if act == "check" else "No", note
    return (str(value), note) if act == "fill" and str(value).strip() else (None, note)


def _part(d: dict, answer: str) -> str:
    """What the owner gave for one box of a date: "5 March 2031" and "5" both answer the box for the day. "" when it can not be read."""
    role = next((p["role"] for p in d.get("parts") or [] if p["i"] == d["i"]), "")
    import career_apply_decide
    if career_apply_decide._DIGITS_RX.fullmatch(role):
        return career_apply_decide._digits(role, answer) or ""
    if role not in ("day", "month", "year") or d["options"]:
        return answer
    if day := question_meaning._date(answer):
        return {"day": f"{day.day:02}", "month": f"{day.month:02}", "year": str(day.year)}[role]
    fits = re.fullmatch(r"\d{4}" if role == "year" else r"\d{1,2}", answer) and int(answer) <= {"day": 31, "month": 12, "year": 2200}[role]
    return answer if fits else ""


def _for_box(d: dict, answer: str) -> str:
    """The owner's words as this box takes them: only the asked part of a date, and a date in the order the page prints.
    A date is turned round only when it can be read in one way; every other answer stays as he wrote it."""
    if d.get("parts"):
        return _part(d, answer)
    if question_meaning.ADDRESS_START.fullmatch(start := question_meaning.clean(d["unit"])):
        return question_meaning.after_printed_start(start, answer) or ""
    day = question_meaning._date(answer) if not d["options"] and (d["type"] == "date" or question_meaning._form(d)) else None
    return day and question_meaning._write_date(d, day) or answer


def _model_may_write(d: dict, F: dict, job: dict) -> bool:
    """A model sees only the words of the question, so it is asked only when they say everything."""
    a = question_meaning.understand(d, _job_beside(d, job))
    if question_standing.read(d, _job_beside(d, job)):
        return False  # what he has not decided for every employer is asked; a model may not decide it for him
    return a.subject == "me" and a.negated is not None and _says_all(d, F, job)


def _says_all(d: dict, F: dict, job: dict) -> bool:
    """False when something around the box changes what its words mean: decide() has no answer here, but would have one without it."""
    if d["value"] or d.get("parts"):
        return False
    if not any(d[k] for k in ("section", "entry", "unit", "format", "parent", "peers", "autocomplete", "hint")):
        return True
    alone = {**d, **dict.fromkeys(("section", "unit", "format", "parent", "autocomplete", "hint"), ""), "entry": 0, "peers": []}
    return _settle(alone, F, job)[0] is None


def draft_answers(job_id: int, questions: list[dict], profile: dict | None = None) -> dict:
    """Answers to the listed fields: from decide() like on the server, then from a model with proof. Nothing is submitted."""
    if type(job_id) is not int or job_id <= 0:
        raise ValueError("Invalid job_id")
    if not isinstance(questions, list) or not questions:
        raise ValueError("questions must be a non-empty list")
    ids = set()
    for i, item in enumerate(questions):
        if not isinstance(item, dict) or not isinstance(item.get("options", []), list):
            raise ValueError("Each question must have a valid field and optional list of choices")
        if len(item.get("options") or []) > MAX_OPTIONS:
            raise ValueError(f"A question can have at most {MAX_OPTIONS} choices")
        qid = str(item.get("id") if item.get("id") not in ("", None) else i)
        if qid in ids:
            raise ValueError("Each question needs a unique field ID")
        ids.add(qid)
    prof = profile if profile is not None else core.load_profile()
    job, task = _job_and_task(job_id)
    page_job = {k: job[k] for k in ("id", "title", "company", "location", "description", "url", "apply_url")}
    import answer_sources
    import master_profile_qa
    import question_guard
    F, found, asked, fields, translated = _facts_for(prof, dict(job)), {}, [], {}, False
    for n, item in enumerate(questions):
        qid = str(item.get("id") if item.get("id") not in ("", None) else n)
        d = fields[qid] = _field(item)
        label = d["label"]
        his_alone = career_apply_fields.CONSENT_RX.search(label) or career_apply_fields.is_captcha_text(label)
        gated = master_profile_qa.is_hard_gated(label, d["kind"]) or his_alone
        # One tick box that states a fact ("I am willing to relocate") is a yes/no question. Consent stays gated.
        single = item.get("kind") == "checkbox" and not d["options"]
        if single and not gated:
            d.update(kind="radio", type="", options=[{"text": "Yes", "value": "Yes"}, {"text": "No", "value": "No"}], multi=False)
        # Even a question no model may see can have the owner's own saved answer; decide() knows which.
        answer, note = _settle(d, F, page_job) if not single or not gated else (None, "Only you can tick this box.")
        if answer is None and not his_alone and not (single and gated) and not d["value"]:  # the same saved question in words that only a model can compare
            if not translated:  # all labels of the page in one request, like the form filler of the server
                translated = True
                form_qa.translate_saved_questions([(str(q.get("label") or q.get("question") or ""), job["company"] or "") for q in questions])
            answer, note = _settle(d, F, page_job, career_apply_decide.comparing)
        if answer is not None and not (gated and note.startswith("consent")):
            found[qid] = {"id": qid, "status": "answered", "mode": "mapped" if d["options"] else "direct", "answer": answer, "confidence": 1.0,
                          "source_quote": note[:200], "missing_reason": "", "blocked": False, "source": answer_sources.classify(d, F, page_job, note)}
        elif _says_all(d, F, page_job) if gated else _model_may_write(d, F, page_job):
            where = question_meaning.join_label(d["section"], d["entry"], label, d["hint"])
            asked.append({"id": qid, "question": where, "kind": d["kind"], "options": [o["text"] for o in d["options"]], "multi": d["multi"],
                          "max_chars": d["maxlength"] or None})
        else:
            found[qid] = master_profile_qa._abstain(qid, f'The page shows "{d["value"][:80]}". Check it.' if d["value"] else "Only you can answer this question.")
    if asked:
        found.update({a["id"]: a for a in master_profile_qa.answer_questions(asked, profile=prof, job=page_job, retries=0)})
    answers = [found[qid] for qid in fields]
    # A question left to the owner names the similar one he answered before, so he does not have to write it again.
    for a in answers:
        d = fields[a["id"]]
        if a.get("status") == "needs_user" and not a.get("blocked"):
            similar = question_guard.suggest(d["label"], [o["text"] for o in d["options"]], job["company"] or "", job["location"] or "",
                                             kind=d["kind"], multi=d["multi"])
            if similar:
                a["suggestion"] = {"question": similar["question"], "answer": similar["answer"]}
    # The same page script again, with the answers added. It finds each field by the id the page gave it.
    ready = {a["id"]: a["answer"] for a in answers
             if a.get("status") == "answered" and a.get("answer") and re.fullmatch(r"q[0-9a-z]{4,20}", str(a["id"]))}
    for a in answers:
        if a["id"] in ready:  # the page script fills these
            answer_sources.record(fields[a["id"]], "fill", str(a.get("source") or ""), page_job, "phone")
    sent = {str(q.get("id")): str(q.get("label") or q.get("question") or "") for q in questions}
    also = {qid: more for qid, answer in ready.items() if isinstance(answer, str) and (more := _spelled(fields[qid], answer, F, page_job))}
    page = _context(job, task)
    js = (_build_autofill_js(_safe_fields(prof), [], drafts=ready, questions={qid: sent[qid] for qid in ready}, also=also, quick=_instant(F, page_job), **page)
          if ready and page["posting"] else "")
    return {"job_id": job["id"], "answers": answers, "js": js}


def owner_answer(job_id: int, question: dict, answer, *, save: bool = False) -> dict:
    """The page script with the owner's own answer to one of the listed `questions`; optionally kept for next time.

    The script itself still refuses password, OTP, KYC and consent fields."""
    if type(job_id) is not int or job_id <= 0:
        raise ValueError("Invalid job_id")
    qid, label = str(question.get("id") or ""), " ".join(str(question.get("label") or "").split())[:1000]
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
    d = _field(question)
    label, (asked, context) = d["label"], form_qa.place(d, dict(job))
    typed = picked  # kept as he wrote it: "03/05/2031" means another day on the next page
    if not multi:
        picked = [_for_box(d, picked[0])]
        if not picked[0]:
            raise ValueError("Enter only this part, for example 05")
    if save:
        import master_profile_qa
        value = json.dumps(typed, ensure_ascii=False) if multi else typed[0]
        if re.search(rf"\b(?:{copilot_js.ID_WORDS})\b", re.sub(r"[^a-z0-9]+", " ", label.lower())) \
                or master_profile_qa._HARD_BLOCK_RX.search(label) or career_apply_fields.CONSENT_RX.search(label) \
                or career_apply_fields.is_captcha_text(label) or form_qa.owner_only(asked, value):
            note = "This kind of answer is never saved. Fill it in each time."
        elif len(form_qa.key(label)) < 3 or form_qa.is_raw_field_key(label):
            note = "The page gives this field no clear question, so it cannot be saved."
        elif d.get("parts"):
            note = "This is one part of an answer. Fill it in each time."
        elif len(value) > 1000:
            note = "Only answers of up to 1000 characters can be saved."
        else:
            try:
                form_qa.remember(asked, value, job["company"] or "", location=job["location"] or "", job_url=job["url"] or "",
                                 job_id=job["id"], job_title=job["title"] or "", multi=multi, options=options, context=context)
                saved = True
                import question_guard
                question_guard.release_answered(label, job["company"] or "", job["location"] or "", job["url"] or "")
            except ValueError as exc:
                note = str(exc)
    page, prof = _context(job, task), core.load_profile()
    F = _facts_for(prof, dict(job))
    js = (_build_autofill_js(_safe_fields(prof), [], drafts={qid: picked if multi else picked[0]}, questions={qid: str(question.get("label") or "")}, own=uuid.uuid4().hex,
                             also={} if multi else {qid: _spelled(d, picked[0], F, dict(job))}, quick=_instant(F, dict(job)), **page) if page["posting"] else "")
    if js:
        import answer_sources
        answer_sources.record(d, "fill", "owner", dict(job), "phone")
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
        now = core.now_iso()
        active_task = next((t for t in live if t["state"] in ("queued", "running")), None)
        if active_task:
            if active_task["state"] == "running":
                target = _posting_url(active_task["target_url"], job["apply_url"], job["url"])
                if not target:
                    raise ValueError("Job has no valid posting URL")
            import review_inbox
            if not review_inbox._decide(db, job_id, "mark_applied", now):
                raise ValueError(review_inbox.BEING_SENT)
            if active_task["state"] == "running":
                # Keep the running task row intact so its worker exits cleanly on owner_decided
                # without overwriting form_unconfirmed on the job row.
                db.execute("UPDATE jobs SET status='form_unconfirmed' WHERE id=?", (job_id,))
                career_apply.record(
                    {**dict(job), "board_url": job["url"], "url": target},
                    {"status": "unconfirmed", "submission_attempted": True, "submission_confirmed": False,
                     "reason": "Submitted by owner in WebView Copilot — waiting for email confirmation."},
                    False,
                    platform="career",
                    db=db,
                )
                return {"ok": True, "task_id": active_task["id"], "state": "form_unconfirmed"}
        if task and task["state"] == "form_unconfirmed" and old.get("copilot"):
            return {"ok": True, "task_id": task["id"], "state": "form_unconfirmed"}
        target = _posting_url(task["target_url"] if task else "", job["apply_url"], job["url"])
        if not target:
            raise ValueError("Job has no valid posting URL")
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
