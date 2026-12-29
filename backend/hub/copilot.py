"""In-app Android WebView Autofill Copilot backend helpers.

Serves a safe, authenticated autofill payload for the owner's own phone session:
  * uses profile facts + company/country-matching saved answers from form_qa;
  * lists ONLY auto-tier uploaded Document Vault items (never ask-tier HR docs or blocked KYC docs);
  * builds a self-contained Shadow DOM / ARIA / React event filler JS snippet that:
      - NEVER clicks Submit / Apply / Next / Delete or any button;
      - NEVER fills password, hidden, file, OTP, CAPTCHA, or KYC fields;
      - highlights remaining unfilled required fields in amber so the owner can finish quickly.
Records owner-confirmed manual submissions as `form_unconfirmed` so the existing 30-min Gmail
receipt sweep (`apply_confirm.reconcile`) promotes them to `applied` automatically on confirmation.
"""
from __future__ import annotations

import ipaddress
import json
import uuid
from urllib.parse import urlsplit

import career_apply
import career_apply_fields
import core
import documents
import form_qa
import review_inbox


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


def _company_answers(company: str, location: str) -> list[dict]:
    ck = form_qa.key(company)
    out = []
    for q in form_qa.all_questions():
        ans = str(q.get("answer") or "").strip()
        if not ans or q.get("requires_country"):
            continue
        if review_inbox._scope_matches(q, ck, location):
            out.append({
                "key": form_qa.key(q.get("question") or ""),
                "question": str(q.get("question") or "")[:200],
                "answer": ans[:1000],
            })
    return out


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
    }
    return {k: v for k, v in out.items() if v and v != "None"}


def _surface_js(posting: str) -> str:
    """A read-only probe, also run synchronously inside the filler to guard page changes."""
    return r"""(() => {
  const stop = state => ({state});
  let job;
  try { job = new URL(__POSTING__); } catch (_) { return stop('foreign'); }
  const here = new URL(location.href);
  if (job.protocol !== 'https:' || here.origin !== job.origin || here.username || here.password)
    return stop('foreign');
  const avature = job.hostname.endsWith('.avature.net');
  const jobId = u => u.searchParams.get('jobId') ||
      u.pathname.match(/\/(?:JobDetail|ApplicationMethods)\/(?:[^/]+\/)?(\d+)\/?$/i)?.[1];
  const id = avature && jobId(job);
  const site = u => u.pathname.replace(/^\/[a-z]{2}[_-][a-z]{2}\//i, '/').split('/')[1]?.toLowerCase();
  if (avature && (!id || id !== jobId(here) || site(job) !== site(here) ||
      here.searchParams.getAll('jobId').length > 1)) return stop('other_job');
  if (job.hostname.endsWith('.myworkdayjobs.com')) {
    const req = u => u.pathname.match(/_([\w-]*\d[\w-]*)(?:\/apply(?:\/.*)?)?\/?$/i)?.[1];
    if (req(job) && req(here) && req(job) !== req(here)) return stop('other_job');
  }
  const text = (document.body?.innerText || '').trim();
  const title = document.title.trim();
  if (/^(?:429\b|too many requests\b)/i.test(text) || /^(?:429\b|too many requests\b)/i.test(title))
    return stop('rate_limited');
  if (/^(?:403\b|access denied\b|request blocked\b|forbidden\b)/i.test(text)) return stop('denied');
  const visible = el => el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden' &&
    !el.closest('[hidden],[inert],[aria-hidden=true]');
  const all = [];
  const scan = (node, depth) => {
    for (const el of node.querySelectorAll('*')) {
      if (el.shadowRoot && depth < 8) scan(el.shadowRoot, depth + 1);
      if (el.matches('a,button,[role=button],input,textarea,select,iframe') && visible(el)) all.push(el);
    }
  };
  scan(document, 0);
  if (/^security check$/i.test(title) || /^security check\s+support id:/i.test(text) ||
      /^(?:verify (?:that )?you are human|complete the security check)\b/i.test(text) ||
      all.some(el => el.matches('iframe[src*="captcha-delivery.com/captcha"],input[autocomplete="one-time-code"]')))
    return stop('verification');
  // Avature's first-time path can be a hidden file input next to an unrelated returning-user login.
  if (id && jobId(here) === id && /\/ApplicationMethods\/?$/i.test(here.pathname) &&
      document.querySelectorAll('form#manualRegisterMethodsForm input#resumeFile[type=file]:enabled').length === 1 &&
      all.some(el => el.matches('.uploadResumeTriggerFile,#methodButton--file'))) return stop('upload');
  if (/\/(?:login|signin|sign-in|auth|register|signup)(?:[/.]|$)/i.test(here.pathname) ||
      all.some(el => el.matches('input[type=password]'))) return stop('login');
  if (/^(?:thank you for applying|your application (?:was submitted|has been (?:received|submitted))|application submitted successfully)\b/im.test(text))
    return stop('receipt');
  const controls = all.filter(el => el.matches('input,textarea,select') &&
    !['hidden','button','image','submit','reset','search'].includes(el.type) &&
    !el.closest('header,footer,nav,[role=search],[role=searchbox]') && !el.disabled && !el.readOnly);
  const candidate = controls.filter(el => /first.?name|last.?name|given.?name|family.?name|full.?name|phone|linkedin|cover.?letter|mobile/i.test(
    [el.name,el.id,el.autocomplete,el.placeholder,el.getAttribute('aria-label'),el.labels?.[0]?.innerText].join(' ')));
  const buttons = all.filter(el => el.matches('a,button,[role=button],input[type=submit],input[type=button]') &&
    !el.disabled && el.getAttribute('aria-disabled') !== 'true');
  const label = el => (el.innerText || el.value || el.getAttribute('aria-label') || '').trim();
  const apply = buttons.filter(el => /^(?:apply(?: now| manually| for this (?:job|position))?|start application)$/i.test(label(el)));
  const application = buttons.some(el => /^(?:submit|send|complete) application$/i.test(label(el)));
  const upload = controls.some(el => el.type === 'file');
  if (upload && controls.every(el => el.type === 'file')) return stop('upload');
  if (!upload && !application && /^(?:sign in|log in|create (?:an? )?account) to (?:apply|continue)/im.test(text))
    return stop('login');
  if (candidate.length || application && controls.length || upload && controls.length > 1 ||
      (controls.length && /\/(?:apply|applicationform|applymanually)(?:[/.]|$)/i.test(here.pathname) &&
       !apply.length && !buttons.some(el => /^(?:sign in|log in|create account)$/i.test(label(el)) && !el.closest('header,nav'))))
    return {state:'form', upload};
  if (apply.length) {
    // Related jobs load after the listing. Count only verified destinations for this requisition.
    const targets = new Set();
    if (id && /\/JobDetail(?:\/|$)/i.test(here.pathname)) {
      for (const el of apply) {
        if (el.tagName !== 'A' || !el.href) continue;
        let link;
        try { link = new URL(el.href, here); } catch (_) { continue; }
        if (link.origin === job.origin && site(link) === site(job) && !link.username && !link.password &&
            jobId(link) === id && /\/(?:Login|ApplicationMethods)(?:\/\d+)?\/?$/i.test(link.pathname) &&
            [...link.searchParams.keys()].every(k => k === 'jobId') &&
            link.searchParams.getAll('jobId').length <= 1 && !link.hash) targets.add(link.href);
      }
      if (targets.size === 1) return {state:'listing', next:[...targets][0]};
    }
    return stop('listing');
  }
  if (buttons.some(el => /^(?:sign in|log in|create account)$/i.test(label(el)) &&
      !el.matches('[data-automation-id=utilityButtonSignIn]') && !el.closest('header,nav'))) return stop('login');
  if (all.some(el => el.matches('iframe') && el.clientHeight > 180)) return stop('embedded');
  return stop('empty');
})()""".replace("__POSTING__", json.dumps(posting))


def _build_autofill_js(fields: dict, saved_answers: list[dict], *, posting: str | None = None) -> str:
    data_json = json.dumps({"fields": fields, "answers": saved_answers}, ensure_ascii=False)
    guard = _surface_js(posting) if posting is not None else "{state:'form'}"
    # Self-contained ES6 filler: walks open Shadow DOM, fires React/Angular/Vue events,
    # NEVER clicks any button/link, NEVER touches passwords/files/OTP/CAPTCHA/KYC,
    # and highlights remaining empty required inputs in amber.
    return f"""(() => {{
  const surface = {guard};
  if (surface.state !== 'form') return JSON.stringify({{...surface,filled:0,missing:0}});
  const DATA = {data_json};
  const norm = s => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  const skipRx = /\\b(password|passcode|otp|one.?time|verification code|captcha|recaptcha|pan\\b|aadhaar|aadhar|passport|form ?16|uan|bank account|ifsc|cvv|card number|ssn|social security)\\b/i;
  const vis = el => !!(el && (el.offsetWidth || el.offsetHeight || el.getClientRects().length)
    && !el.closest('[hidden],[aria-hidden=true],[inert]') && getComputedStyle(el).visibility !== 'hidden');

  const queryDeep = (root, sel) => {{
    const out = [];
    const seen = new Set();
    const walk = (node, depth) => {{
      if (!node || depth > 8 || seen.has(node)) return;
      seen.add(node);
      try {{
        node.querySelectorAll(sel).forEach(el => out.push(el));
        node.querySelectorAll('*').forEach(el => {{ if (el.shadowRoot) walk(el.shadowRoot, depth + 1); }});
      }} catch (_) {{}}
    }};
    walk(root, 0);
    return out;
  }};

  const labelFor = el => {{
    const parts = [];
    if (el.getAttribute('aria-label')) parts.push(el.getAttribute('aria-label'));
    const lb = el.getAttribute('aria-labelledby');
    if (lb) lb.split(/\\s+/).forEach(id => {{
      const node = (el.getRootNode() || document).getElementById?.(id) || document.getElementById(id);
      if (node) parts.push(node.innerText || node.textContent || '');
    }});
    if (el.id) {{
      const root = el.getRootNode() || document;
      const lbl = root.querySelector?.('label[for="' + CSS.escape(el.id) + '"]') || document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
      if (lbl) parts.push(lbl.innerText || lbl.textContent || '');
    }}
    const wrap = el.closest?.('label');
    if (wrap) parts.push(wrap.innerText || wrap.textContent || '');
    if (el.placeholder) parts.push(el.placeholder);
    if (el.name) parts.push(el.name.replace(/[_\\-.]+/g, ' '));
    if (el.id) parts.push(el.id.replace(/[_\\-.]+/g, ' '));
    if (el.autocomplete) parts.push(el.autocomplete);
    return parts.join(' ').trim();
  }};

  const rules = [
    ['first_name', /\\b(first|given|fname)\\s*name\\b|^first$/],
    ['last_name', /\\b(last|family|sur|lname)\\s*name\\b|^last$/],
    ['full_name', /\\b(full\\s*name|your\\s*name|candidate\\s*name|^name$)\\b/],
    ['email', /\\be[- ]?mail\\b/],
    ['phone', /\\b(phone|mobile|telephone|contact\\s*number|cell|whatsapp)\\b/],
    ['linkedin', /\\blinkedin\\b/],
    ['github', /\\bgithub\\b/],
    ['portfolio', /\\b(portfolio|website|personal\\s*site|blog)\\b/],
    ['postal_code', /\\b(postal|zip|pin\\s*code|pincode)\\b/],
    ['city', /\\b(city|town|current\\s*location|location)\\b/],
    ['state', /\\b(state|province|region)\\b/],
    ['country', /\\bcountry\\b/],
    ['current_company', /\\b(current|present|latest)\\s*(company|employer|organization)\\b/],
    ['current_title', /\\b(current|present|latest)\\s*(title|role|designation|position)\\b/],
    ['notice_period_days', /\\bnotice\\s*period\\b/],
    ['expected_ctc_inr', /\\bexpected\\s*(ctc|salary|compensation)\\b/],
    ['current_ctc_inr', /\\bcurrent\\s*(ctc|salary|compensation)\\b/],
    ['experience_years', /\\b(total|years?\\s+of)\\s+experience\\b|\\bexperience\\s*\\(?years?\\)?\\b/],
    ['university', /\\b(university|college|school|institution)\\b/],
    ['graduation_year', /\\b(graduation|passing)\\s*year\\b/],
    ['degree', /\\b(degree|qualification|major)\\b/],
    ['gpa', /\\b(gpa|cgpa|percentage|grade)\\b/],
    ['cover_note', /\\b(cover\\s*letter|cover\\s*note|why\\s*(us|this\\s*role|join))\\b/],
    ['headline', /\\b(headline|summary|bio)\\b/],
  ];

  const pickValue = (rawLabel, el) => {{
    const nl = norm(rawLabel);
    if (!nl || skipRx.test(rawLabel)) return null;
    const label = norm(el.getAttribute('aria-label') || el.labels?.[0]?.innerText || el.placeholder);
    const answers = new Set(DATA.answers.filter(a => a.key && (nl === a.key || label === a.key)).map(a => a.answer));
    if (answers.size) return answers.size === 1 ? [...answers][0] : null;
    for (const [k, rx] of rules) {{
      if (DATA.fields[k] && rx.test(rawLabel.toLowerCase())) return DATA.fields[k];
    }}
    return null;
  }};

  const setVal = (el, val) => {{
    if (el.tagName === 'SELECT') {{
      const want = norm(val);
      const opts = [...el.options];
      const matches = opts.filter(o => want && o.value && !o.disabled &&
        (norm(o.text) === want || norm(o.value) === want));
      if (matches.length !== 1) return false;
      const hit = matches[0];
      el.value = hit.value;
      el.dispatchEvent(new Event('input', {{ bubbles: true }}));
      el.dispatchEvent(new Event('change', {{ bubbles: true }}));
      return el.value === hit.value;
    }}
    const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
    el.focus?.();
    if (setter) setter.call(el, String(val)); else el.value = String(val);
    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
    el.dispatchEvent(new Event('blur', {{ bubbles: true }}));
    return el.value === String(val);
  }};

  let filled = 0;
  let missing = 0;
  let firstMissing = null;
  const missingLabels = [];
  const controls = queryDeep(document, 'input,textarea,select');
  for (const el of controls) {{
    if (!vis(el) || el.disabled || el.readOnly) continue;
    const t = (el.type || '').toLowerCase();
    if (['hidden', 'password', 'file', 'submit', 'button', 'reset', 'image', 'checkbox', 'radio', 'search'].includes(t)) continue;
    if (el.closest('header,footer,nav,[role=search],[role=searchbox]')) continue;
    const rawLabel = labelFor(el);
    if (skipRx.test(rawLabel) || /\\b(search|newsletter|subscribe|job alerts?|referral|referrer|emergency|reference|phone type|country code)\\b/i.test(rawLabel)) continue;
    const req = el.required || el.getAttribute('aria-required') === 'true' || /\\*/.test(rawLabel);
    const cur = String(el.value || '').trim();
    if (!cur) {{
      const val = pickValue(rawLabel, el);
      if (val !== null && setVal(el, val)) {{
        filled += 1;
        el.style.outline = '2px solid #16a34a';
        el.style.outlineOffset = '1px';
        continue;
      }}
      if (req) {{
        missing += 1;
        el.style.outline = '2px solid #f59e0b';
        el.style.outlineOffset = '2px';
        if (!firstMissing) firstMissing = el;
        if (missingLabels.length < 8) missingLabels.push(rawLabel.slice(0, 60));
      }}
    }}
  }}
  if (firstMissing) firstMissing.scrollIntoView?.({{ behavior: 'smooth', block: 'center' }});
  return JSON.stringify({{ ...surface, filled, missing, missingLabels }});
}})();"""


def payload(job_id: int, profile: dict | None = None) -> dict:
    """Build the safe autofill payload for one job (authenticated owner only)."""
    if type(job_id) is not int or job_id <= 0:
        raise ValueError("Invalid job_id")
    prof = profile if profile is not None else core.load_profile()
    with core.db() as db:
        job = db.execute(
            "SELECT id, title, company, location, url, apply_url FROM jobs WHERE id=?",
            (job_id,),
        ).fetchone()
        task = db.execute(
            "SELECT id, target_url FROM application_tasks WHERE job_id=? AND dry_run=0 ORDER BY id DESC LIMIT 1",
            (job_id,),
        ).fetchone()
    if not job:
        raise LookupError("Job not found")
    url = _posting_url(task["target_url"] if task else "", job["apply_url"], job["url"])
    fields = _safe_fields(prof)
    saved = _company_answers(job["company"] or "", job["location"] or "")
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
        "probe_js": f"JSON.stringify({_surface_js(url)})",
        "js": _build_autofill_js(fields, saved, posting=url),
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
    with core.db() as db:
        job = db.execute(
            "SELECT id, title, company, location, description FROM jobs WHERE id=?",
            (job_id,),
        ).fetchone()
    if not job:
        raise LookupError("Job not found")
    import master_profile_qa
    answers = master_profile_qa.answer_questions(
        questions,
        profile=prof,
        job=dict(job),
        retries=0,
    )
    return {"job_id": job["id"], "answers": answers}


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
