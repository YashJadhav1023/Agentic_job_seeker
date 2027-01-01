"""Needs-review inbox: group stalled application attempts by owner action and apply bulk decisions."""
from __future__ import annotations

import json
import re
import time

import career_apply
import conversion
import core
import durable
import form_qa
import indeed_routes
import naukri_routes
import selected_apply

NEED_ORDER = ("answer", "check_sent", "company_site", "human_check", "sign_in", "error")
_NEED_RANK = {name: idx for idx, name in enumerate(NEED_ORDER)}
_ANSWER_CODES = {"ats_unanswered", "input_required", "unresolved", "naukri_question", "answer_pending", "requires_input"}

_PLAIN_REASONS = {
    "external_route_unresolved": "The job link goes to another site the bot could not open.",
    "external_route": "The job link goes to another site that needs a quick look.",
    "company_site_manual": "This company's site needs you to apply yourself.",
    "route_unverified": "The bot could not confirm this is the real application page.",
    "unverified_redirect": "The bot could not prove that the page or form it found belongs to this job. Nothing more was filled.",
    "posting_mismatch": "The page or form switched to a different job posting. Nothing more was filled.",
    "unsupported_control": "The form uses a control the bot cannot fill yet.",
    "captcha": "Human check: apply by hand",
    "human_verification": "Human check: apply by hand",
    "captcha_timeout": "Captcha not answered in time",
    "unconfirmed": "The bot pressed Submit but saw no confirmation.",
    "submission_unconfirmed": "The bot pressed Submit but saw no confirmation.",
    "form_unconfirmed": "The bot pressed Submit but saw no confirmation.",
    "resume_upload_failed": "Your resume did not attach to the employer's form, so the bot did not press Submit and "
                            "nothing was sent. You can retry.",
    "resume_not_selected": "The bot could not confirm your resume on LinkedIn. Check the resume saved in your LinkedIn account, then retry.",
    "apply_yourself": "Naukri did not open this job for the bot. Open it and apply yourself.",
    "account_required": "This company's site asks you to create an account or sign in.",
    "ambiguous_posting": "Several Apply options were found. No single destination matched this job. Check the posting before applying.",
    "resume_upload_required": "Choose your resume on the company site. The first step needs a file before registration.",
    "workday_apply_missing": "Workday showed no usable Apply button. Check the posting on your phone. Nothing was submitted.",
    "login_required": "Your sign-in for this site has expired; sign in again from the app.",
    "login_expired": "Your sign-in for this site has expired; sign in again from the app.",
    "login": "Your sign-in for this site has expired; sign in again from the app.",
    "posting_unavailable": "This job posting is no longer available on the site.",
    "posting_redirected": "This link now opens the employer's jobs list. Find a current link for this exact role.",
    "access_denied": "The site blocked the bot from opening this page.",
    "restricted": "The site blocked the bot from opening this page.",
    "rate_limited": "The site asked the bot to slow down; try again later.",
    "navigation_failed": "The bot could not load this job page.",
    "navigation_stalled": "The job page did not open in time, so nothing was sent. Apply yourself or retry later.",
    "form_not_loaded": "The employer's page opened, but its application form did not load. Nothing was sent. You can retry.",
    "http_error": "The bot could not load this job page.",
    "browser_action_error": "The browser ran into an error while filling this form.",
    "browser_start_failed": "The browser could not start for this attempt. Retry later.",
    "retryable_error": "A temporary error stopped this attempt before submission. You can retry.",
    "consent_required": "The site asks you to accept an agreement first. The bot does not accept it for you. Nothing was sent.",
    "second_confirmation": "After Submit the site asked one more question. The bot did not confirm it, so nothing was sent.",
    "several_forms": "The page shows several forms and it is not clear which one is the application. Nothing was sent.",
    "value_replaced": "The site keeps changing one of your answers to its own value, so the bot did not send the form.",
    "unstable_form": "The form kept changing while the bot was filling it.",
    "step_stuck": "The form got stuck on a step. Open it to see why.",
    "site_refused": "The site did not accept the application. Nothing was sent.",
    "job_site": "This is a job site, not the employer's own page.",
    "apply_unclear": "After Apply it is not clear whether something was sent. Check with the employer.",
    "signup_in_progress": "Another application is creating the account on this site right now. This job can be tried again. Nothing was sent.",
    "job_timeout": "The application took too long and timed out before finishing.",
    "manual_review": "This application needs you to review and finish it yourself.",
    "no_form": "The bot could not find an application form on this page.",
    "failed": "Something went wrong while the bot tried to apply.",
    "error": "Something went wrong while the bot tried to apply.",
}


def _parse_result(raw: str | None) -> dict:
    try:
        parsed = json.loads(raw or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _need_for(state: str, result: dict) -> str:
    if state == "form_unconfirmed" or result.get("status") == "unconfirmed":
        return "check_sent" if result.get("submission_attempted") is not False else "error"
    if state == "login_required":
        return "sign_in"
    code = result.get("reason_code")
    if state == "human_check" or result.get("status") == "captcha" or code == "human_verification":
        return "human_check"
    if code == "apply_yourself":  # Naukri preview: the owner applies on the job page himself
        return "company_site"
    if code in ("step_stuck", "resume_not_selected") + core.NOT_SENT_CODES:  # R-24: nothing to answer; the reason says what to check
        return "error"
    if core.application_display(state, result)["state"] == "company_site":
        return "company_site"
    if result.get("status") == "unresolved" or code in ("ats_unanswered", "input_required"):
        return "answer"
    return "error"


def _answer_count(questions: list[dict], detail: str) -> int:
    """Known number of missing answers, or 0 when the bot did not say which questions blocked it."""
    if questions:
        return len(questions)
    if ":" in detail:
        listed = [part.strip() for part in detail.split(":", 1)[1].split(";") if part.strip()]
        if listed:
            return len(listed)
    return 0


def _plain_reason(state: str, result: dict, questions: list[dict], detail: str) -> str:
    code = str(result.get("reason_code") or "").strip()
    if not code and str(result.get("reason") or "").lower().startswith("several apply buttons"):
        return _PLAIN_REASONS["ambiguous_posting"]
    if (code == "account_required" and result.get("submission_attempted") is False
            and "Workday portal shows Sign In only" in str(result.get("reason") or "")):
        # Legacy attempts could only see the utility header, which does not prove a login wall.
        return _PLAIN_REASONS["workday_apply_missing"]
    status = str(result.get("status") or "").strip()
    if (code in _ANSWER_CODES or (not code and status in _ANSWER_CODES)
            or (_need_for(state, result) == "answer" and missing_labels(result))):
        if questions and all(str(q.get("answer") or "").strip() for q in questions):
            if any(isinstance(f, dict) and f.get("required") for f in (result.get("field_failure_detail") or [])):
                return "Your saved answer could not be filled on this form (the page did not accept it). Open the posting or retry."
            return f"Check your saved answer{'s' if len(questions) != 1 else ''} for this form, then retry."
        missing = missing_labels(result)
        n = len(missing) or _answer_count(questions, detail)
        if result.get("submission_attempted") is False and n:
            return f"Not sent: {n} answer{'s' if n != 1 else ''} missing."
        if not n:
            return "The bot needs your answers to finish this form."
        return f"The bot needs {n} answer{'s' if n != 1 else ''} to finish this form."
    receipt = result.get("maybe_receipt")
    if _need_for(state, result) == "check_sent" and isinstance(receipt, dict):
        also = ", ".join(f'"{o.get("title")}"' for o in receipt.get("also") or [] if isinstance(o, dict))
        return (f'Is this for this job? {receipt.get("from")} wrote on {str(receipt.get("at"))[:10]}: "{receipt.get("subject")}". '
                "If yes, mark it applied." + (f" It could also be for {also}: say Yes only if you are sure." if also else ""))
    if _need_for(state, result) == "check_sent" and selected_apply.likely_not_sent(result):
        return ("The form still asked for required answers after Submit, so this was most likely not sent. "
                "Check your mail, then choose Not sent to try again.")
    if _need_for(state, result) == "check_sent" and code == "unsupported_control":
        return "The bot hit an unsupported control and may have submitted — check on the employer site."
    if code == "site_refused" and str(result.get("reason") or "").strip():
        return f"The site did not accept the application. {result['reason']}"  # its own sentence, quoted by the form filler
    if code == "route_unverified" and (why := _route_reason(result)):
        return why
    for key in (code, status, state):
        if key in _PLAIN_REASONS:
            return _PLAIN_REASONS[key]
    return "Something went wrong while the bot tried to apply."


def missing_labels(result: dict) -> list[str]:
    """The questions the form still needed when the attempt stopped, as the form words them."""
    out = []
    for field in result.get("missing_fields") or result.get("missing_questions") or []:
        text = (field.get("label") or field.get("group")) if isinstance(field, dict) else field
        label = " ".join(str(text or "").split())
        if label and label not in out:
            out.append(label[:300])
    return out


def _route_reason(result: dict) -> str:
    """Why the bot did not trust the employer page it found: the detail that differs, or what the check ran into."""
    why = (selected_apply.mismatch_text(result.get("route_check"))
           or selected_apply._VERIFY_DETAIL_MESSAGES.get(str(result.get("verify_detail") or ""))
           or str(result.get("fallback_reason") or "").strip())
    return f"{why} The bot did not apply. If it is the right job, apply there yourself." if why else ""


def _detail_parts(detail: str) -> list[str]:
    text = str(detail or "").strip()
    if ":" not in text:
        return []
    parts = []
    for raw in text.split(":", 1)[1].split(";"):
        cleaned = re.split(
            r"\s+\((?:experience unknown|answer in the app|needs |checkbox question|radio question|required|no verified|"
            r"skill |cannot answer|notice period |experience years |calling code |negated or |[^()]*is not in the profile)",
            raw, maxsplit=1, flags=re.I,
        )[0].strip()
        pk = form_qa.key(cleaned)
        if len(pk) >= 3:
            parts.append(pk)
    return parts


def _location_scope_matches(scope: str, company_key: str, location: str) -> bool:
    """A `company@country` scope applies only to that company's jobs in that country."""
    scope_comp, _, scope_loc = scope.partition("@")
    if not company_key or scope_comp != company_key:
        return False
    return scope_loc in ("", "__unknown_location__") or form_qa.location_country_key(location) == scope_loc


def live_questions() -> list[dict]:
    """The questions a form waits for right now, first and with a negative id, in the shape of the saved ones: an alert
    about one opens this list."""
    import attention
    out = []
    for r in attention.pending():
        if r["kind"] != "question" or r.get("has_image") or (r.get("qtype") or "") == "captcha":
            continue
        try:
            expect = json.loads(r.get("expect") or "{}")
        except ValueError:
            expect = {}
        job = str(r.get("job") or "")
        choices = [str(c) for c in (expect.get("choices") or [])] if isinstance(expect, dict) else []
        out.append({"id": -r["id"], "live": True, "attention_id": r["id"], "question": r["reason"], "original_question": r.get("qkey") or r["reason"], "options": choices,
                    "company": job.rpartition(" @ ")[2] or r.get("site") or "", "answer": None, "scope": "", "location": "",
                    "context": "", "multi": bool(r.get("multi")), "qtype": r.get("qtype") or "", "max_chars": attention.MAX_ANSWER,
                    "seconds_left": max(0, int(float(r["expires"]) - time.time()))})
    return out


def waiting_questions() -> list[dict]:
    """Every question without an answer. One that is live and saved is shown once, where the answer still reaches the form."""
    def words(q):
        return " ".join(re.sub(r"[*:?]", " ", str(q.get("original_question") or q.get("question") or "")).casefold().split())
    live = live_questions()
    asked = {(words(q), q["company"].casefold()) for q in live} | {words(q) for q in live}
    return live + [q for q in form_qa.pending_for_display()
                   if ((words(q), str(q.get("company") or "").casefold()) if q.get("scope") else words(q)) not in asked]


def answer_live(rid: int, value: str) -> dict:
    """The answer to a live question, in the reply shape of a saved one."""
    import attention
    if (row := attention.get(rid)) is None or row["kind"] != "question":
        raise ValueError("id must be a positive integer")
    res = attention.answer_or_remember(rid, value)
    if res.get("invalid"):
        raise ValueError(res.get("message") or "This answer does not fit the question.")
    return {**res, "saved": bool(res.get("closed") or res.get("saved_for_next_time") or res.get("already_answered"))}


def _question_dict(q: dict) -> dict:
    if q.get("suggestion") and not q.get("answer"):  # shown as the confirmation the server will read the reply as
        import question_guard
        q = question_guard.for_display([dict(q)])[0]
    opts = q.get("options") or []
    is_multi = bool(q.get("multi"))
    qtype = str(q.get("qtype") or "")
    if not qtype and is_multi:
        qtype = "checkbox_group" if opts else "chip_list"
    return {
        "id": q["id"],
        "question": q["question"],
        "context": q.get("context") or "",
        "options": opts,
        "answer": q.get("answer") or None,
        "scope": q.get("scope") or "",
        "location": q.get("location") or "",
        "multi": is_multi,
        "qtype": qtype,
        **({"suggestion": q["suggestion"], "original_question": q["original_question"]} if q.get("suggestion") else {}),
    }


def _scope_matches(q: dict, company_key: str, location: str = "") -> bool:
    scope = q.get("scope") or ""
    if not scope or company_key in (q.get("also_for") or ()):
        return True
    if "@" in scope:
        return _location_scope_matches(scope, company_key, location)
    if q.get("answer") and form_qa.is_location_dependent(q.get("question") or ""):
        return False  # legacy answer given for one country; never show it as this job's answer
    return bool(company_key) and (scope == company_key or form_qa.key(q.get("company") or "") == company_key)


def _questions_for(
    pending_rows: list[dict],
    company: str,
    detail: str,
    *,
    need: str = "answer",
    all_rows: list[dict] | None = None,
    location: str = "",
    groups: list[tuple[str, list[str]]] | None = None,
    urls: tuple = (),
) -> list[dict]:
    if urls:  # "Please specify" belongs to the form it stood on
        pending_rows, all_rows = ([q for q in rows or [] if form_qa.belongs_to(q, *urls)] for rows in (pending_rows, all_rows))
    matched = _matched_questions(pending_rows, company, detail, need=need, all_rows=all_rows, location=location)
    return matched + _group_option_questions(groups or [], all_rows or [], form_qa.key(company), location,
                                             {q["id"] for q in matched})


def _group_option_questions(groups, all_rows, company_key: str, location: str, seen: set) -> list[dict]:
    """Saved per-option answers of each checkbox group the run waited on, labelled with that group's prompt.
    An option row saved under a different group's prompt is never shown as this group's answer."""
    out = []
    for group, choices in groups:
        gkey = form_qa.key(group)
        for choice in choices:
            ckey = form_qa.answer_key(choice)
            fits = [q for q in all_rows
                    if q["id"] not in seen and str(q.get("answer") or "").strip()
                    and form_qa.answer_key(q.get("question") or "") == ckey
                    and form_qa.key(q.get("context") or "") in ("", gkey)
                    and (q.get("scope") or "") and _scope_matches(q, company_key, location)]
            fits.sort(key=lambda q: form_qa.key(q.get("context") or "") != gkey)  # this group's own row first
            if fits:
                seen.add(fits[0]["id"])
                out.append({**_question_dict(fits[0]), "context": group})
    return out


_GROUP_PROMPT_RX = re.compile(r"select at least one option for\s+(.+)", re.I | re.S)
_WAITED_PROMPT_RX = re.compile(r'waited for your answer to "([^"]+)"', re.I)


def _matched_questions(
    pending_rows: list[dict],
    company: str,
    detail: str,
    *,
    need: str = "answer",
    all_rows: list[dict] | None = None,
    location: str = "",
) -> list[dict]:
    company_key = form_qa.key(company)
    detail_key = form_qa.key(detail)
    waited_match = _WAITED_PROMPT_RX.search(str(detail or ""))
    waited_prompt = waited_match.group(1).strip() if waited_match else ""
    waited_akey = form_qa.answer_key(waited_prompt) if waited_prompt else ""
    matched = []
    for q in pending_rows:
        if q.get("requires_country"):
            continue  # resolve the country explicitly in Pending questions before reusing
        scope = q.get("scope") or ""
        if "@" in scope:
            if not _location_scope_matches(scope, company_key, location):
                continue
        elif scope:
            if form_qa.is_location_dependent(q.get("question") or ""):
                continue  # legacy bare-company location-dependent row; never leak across countries
            if not company_key or (scope != company_key and form_qa.key(q.get("company") or "") != company_key
                                   and company_key not in (q.get("also_for") or ())):
                continue
        else:
            q_key = form_qa.key(q.get("question") or "")
            parts = _detail_parts(detail)
            if len(q_key) < 3:
                continue
            waited_hit = bool(waited_akey and form_qa.answer_key(q.get("question") or "") == waited_akey)
            if not waited_hit:
                if parts:
                    matched_part = any(
                        p == q_key or (len(p) >= 12 and (p in q_key or q_key.startswith(p)))
                        for p in parts
                    )
                    if not matched_part and not (len(q_key) >= 12 and q_key in detail_key):
                        continue
                elif len(q_key) < 12 or q_key not in detail_key:
                    continue
        matched.append(_question_dict(q))
    if matched or need != "answer" or not all_rows:
        return matched
    parts = _detail_parts(detail)
    seen_ids = set()
    for q in all_rows:
        if not str(q.get("answer") or "").strip():
            continue
        if q.get("requires_country") or q["id"] in seen_ids or not _scope_matches(q, company_key, location):
            continue
        q_key = form_qa.key(q.get("question") or "")
        if len(q_key) < 3:
            continue
        if q_key in detail_key or any(len(p) >= 12 and p in q_key for p in parts):
            seen_ids.add(q["id"])
            matched.append(_question_dict(q))
    if matched:
        return matched
    group_match = _GROUP_PROMPT_RX.search(str(detail or ""))
    prompt_key = form_qa.key(group_match.group(1)) if group_match else ""
    if len(prompt_key) >= 40:
        candidates = []
        for q in all_rows:
            if q.get("requires_country") or not (q.get("scope") or "") or not _scope_matches(q, company_key, location):
                continue
            ctx_key = form_qa.key(q.get("context") or "")
            if ctx_key == prompt_key or ctx_key.startswith(prompt_key):
                candidates.append((ctx_key, q))
        distinct_ctx = {ck for ck, _ in candidates}
        # Accept prefix matching only when one distinct group prompt matches; otherwise require exact match
        # so a truncation before "(US Dollars)" never mixes INR and USD options from the same employer.
        group_rows = [q for _, q in candidates] if len(distinct_ctx) == 1 else [q for ck, q in candidates if ck == prompt_key]
        group_rows.sort(key=lambda q: q["id"])
        for q in group_rows:
            if q["id"] not in seen_ids:
                seen_ids.add(q["id"])
                matched.append(_question_dict(q))
    return matched


def _waiting_groups(run_id) -> list[tuple[str, list[str]]]:
    """Checkbox group questions (prompt, options) this run asked the owner."""
    if not run_id:
        return []
    import attention
    out = []
    with attention._db() as c:
        for r in c.execute("SELECT qkey, expect FROM attention WHERE run_id=? AND qtype='checkbox_group' ORDER BY id",
                           (str(run_id),)):
            try:
                choices = (json.loads(r["expect"] or "{}") or {}).get("choices") or []
            except (ValueError, TypeError, AttributeError):
                continue
            if r["qkey"] and isinstance(choices, list):
                out.append((str(r["qkey"]), [str(x) for x in choices if isinstance(x, str)]))
    return out


def items() -> list[dict]:
    """Return the latest reviewable application attempt per job, sorted by need then newest first."""
    placeholders = ",".join("?" for _ in selected_apply.REVIEW_STATES)
    with core.db() as db:
        rows = db.execute(
            "SELECT t.*, j.title, j.company, j.location, j.url, j.apply_url, j.apply_type, j.resolve_note, j.score, "
            "j.status AS job_status, j.reason AS job_reason, j.description AS job_description "
            "FROM application_tasks t "
            "JOIN jobs j ON j.id = t.job_id "
            "WHERE t.id IN (SELECT MAX(id) FROM application_tasks GROUP BY job_id) "
            f"AND t.state IN ({placeholders}) AND (j.status!='closed' OR t.state='form_unconfirmed')",
            selected_apply.REVIEW_STATES,
        ).fetchall()
    if not rows:
        return []
    pending_rows = form_qa.pending()
    all_rows = form_qa.all_questions()
    try:
        profile = core.load_profile()
    except Exception:  # noqa: BLE001 - the list itself needs no profile
        profile = None
    out = []
    descs: dict[int, str] = {}
    with core.db() as db:
        copies = selected_apply.elsewhere(db, [{**dict(r), "id": r["job_id"], "description": r["job_description"]} for r in rows])
        for row in rows:
            result = _parse_result(row["result"])
            detail = str(result.get("reason") or row["job_reason"] or "")
            need = _need_for(row["state"], result)
            phone = (
                naukri_routes.phone_url(row["method"], row["state"], row["url"], result)
                or indeed_routes.phone_url(row["method"], row["state"], row["url"], result)
            )
            cool = None
            out_of_reach = "" if need == "check_sent" or phone else selected_apply.never_retried(profile, dict(row))
            manual_link = ""
            if need != "check_sent" and not phone:
                job = {**dict(row), "id": row["job_id"]}
                try:
                    route = selected_apply.route(job)
                except ValueError:
                    route = {"application_method": row["method"], "target_url": row["target_url"]}
                cool = selected_apply.active_retry_cooldown(
                    db, route["application_method"], route["target_url"], job=job)
                if route["application_method"] != "career":
                    # Owner-only destination. Do not promote an unverified redirect to jobs.apply_url.
                    manual_link = selected_apply.advertised_employer_page(row["method"], result, row["url"])
            questions = _questions_for(
                pending_rows,
                row["company"] or "",
                detail,
                need=need,
                all_rows=all_rows,
                location=row["location"] or "",
                groups=_waiting_groups(row["run_id"]) if need == "answer" else None,
                urls=(row["url"] or "", row["apply_url"] or ""),
            )
            # Older clients could time out before the missing question was saved.
            # An explicit retry can recapture it, but only before any submission.
            reopen = (need == "answer" and not questions and not phone and not cool and not out_of_reach and not manual_link
                      and row["job_id"] not in copies
                      and row["state"] == "requires_input" and result.get("status") == "unresolved"
                      and result.get("reason_code") == "answer_pending"
                      and result.get("submission_attempted") is False
                      and result.get("submission_confirmed") is False
                      and row["job_status"] not in ("applied", "emailed", "form_submitted", "form_unconfirmed", "skip", "queued"))
            apply_dest = phone or manual_link or row["apply_url"] or None
            raw_score = row["score"]
            import funnel as _funnel
            fit = _funnel.fit_band(raw_score)
            copy = copies.get(row["job_id"]) if need != "check_sent" else None
            copilot_ok = bool(
                not copy and (apply_dest or row["url"] or "").startswith(("http://", "https://"))
                and result.get("reason_code") != "posting_redirected"
                and need in ("company_site", "human_check", "sign_in", "error")
            )
            out.append({
                "job_id": row["job_id"],
                "task_id": row["id"],
                "title": row["title"] or "",
                "company": row["company"] or "",
                "location": row["location"] or "",
                "platform": row["method"],
                "url": row["url"] or "",
                "apply_url": apply_dest,
                "score": raw_score if isinstance(raw_score, (int, float)) else None,
                "fit_band": fit,
                "copilot_eligible": copilot_ok,
                # The employer page to open, and the board posting it came from, each under its own name.
                **({"manual_employer_link": True, "employer_url": manual_link, "board_url": row["url"] or ""}
                   if manual_link else {}),
                **({"route_check": result["route_check"]} if manual_link and result.get("route_check") else {}),
                **({"duplicate_of": copy} if copy else {}),
                **({"not_sent": True, "missing": missing} if (missing := missing_labels(result)) and need == "answer"
                   and result.get("submission_attempted") is False else {}),
                **({"handoff_url": phone} if phone else {}),
                **({"retry_blocked_reason": cool["reason"], "retry_after": cool["until"]} if cool else
                   {"retry_blocked_reason": out_of_reach} if out_of_reach else {}),  # without retry_after: no Retry at all
                "need": need,
                **({"can_reopen_form": True} if reopen else {}),
                **({"stopped": result["stopped"]} if isinstance(result.get("stopped"), dict) else {}),
                **({"maybe_receipt": result["maybe_receipt"]} if need == "check_sent" and result.get("maybe_receipt") else {}),
                **({"likely_not_sent": True} if need == "check_sent" and selected_apply.likely_not_sent(result) else {}),
                # B46: the same state, label and next action as Jobs and Runs show for this task.
                "display": core.application_display(row["state"], result, url=manual_link or row["target_url"] or ""),
                "reason": copy["message"] if copy else (detail or (indeed_routes.PHONE_REASON if row["method"] == "indeed" else _plain_reason(row["state"], result, questions, detail)))
                if phone
                else _plain_reason(row["state"], result, questions, detail),
                "detail": detail,
                "questions": questions,
                "screenshot": (
                    (result.get("after_submit_screenshot") or result.get("screenshot"))
                    if (need == "check_sent" or row["state"] == "form_unconfirmed" or result.get("status") == "unconfirmed")
                    else result.get("screenshot")
                ) or None,
                "updated_at": row["updated_at"],
            })
            descs[row["job_id"]] = row["job_description"] or ""
    selected_apply.attach_experience(out, descs)
    out.sort(key=lambda item: (item["updated_at"], item["task_id"]), reverse=True)
    out.sort(key=lambda item: _NEED_RANK[item["need"]])
    return out


def counts(inbox_items: list[dict] | None = None) -> dict[str, int]:
    """Return item counts keyed by every need category."""
    rows = items() if inbox_items is None else inbox_items
    out = {k: 0 for k in NEED_ORDER}
    for row in rows:
        need = row.get("need")
        if need in out:
            out[need] += 1
    return out


def _close_review_tasks(db, job_id: int, new_state: str, now: str) -> None:
    placeholders = ",".join("?" for _ in selected_apply.REVIEW_STATES)
    db.execute(
        f"UPDATE application_tasks SET state=?, updated_at=? WHERE job_id=? AND state IN ({placeholders})",
        (new_state, now, job_id, *selected_apply.REVIEW_STATES),
    )


BEING_SENT = "This application is already being sent. Its result appears in a moment."


def _decide(db, job_id: int, decision: str, now: str) -> bool:
    """Keep the owner's decision and take the job's waiting application out of the queue; a running one reads the
    decision before it sends anything. False when Submit was already pressed (durable stage): too late to decide."""
    task = db.execute("SELECT * FROM application_tasks WHERE job_id=? AND state='running' AND dry_run=0", (job_id,)).fetchone()
    if task and durable.may_be_sent(durable.attempt(task["stage"])):
        return False
    durable.decide_job(db, job_id, decision)
    db.execute("UPDATE application_tasks SET state='cancelled',result=?,updated_at=? WHERE job_id=? AND state='queued'",
               (json.dumps({"status": "cancelled", "reason_code": "owner_decided", "submission_attempted": False, "submission_confirmed": False,
                            "reason": "You decided about this job before it was opened. Nothing was sent."}), now, job_id))
    return True


def _undo(db, job_id: int) -> str:
    """Take back the owner's last answer about this job. -> why not, or ''."""
    tap = durable.last_tap(db, job_id) or selected_apply.old_tap(db, job_id)
    reason = durable.cannot_take_back(db, job_id, tap) if tap else ""
    if not tap or reason:
        row = db.execute("SELECT state,result FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
        result = _parse_result(row["result"]) if row else {}
        if row and row["state"] == "applied" and result.get("submission_confirmed") is True:
            who = "The employer's mail" if result.get("confirmed_by") == "email" else "The site"
            return f"{who} confirmed this application, so it stays applied."
        return reason or "There is no answer of yours to take back for this job."
    durable.take_back(db, job_id, tap)
    return ""


def _platform_for(job: dict, task: dict | None) -> str:
    if task and task.get("method") in ("career", "linkedin", "naukri", "indeed"):
        return task["method"]
    try:
        return selected_apply.route(job)["application_method"]
    except ValueError:
        return "career"


def act(action: str, job_ids, dry_run: bool | None = None, *, task_ids: dict | None = None) -> dict:
    """Apply an owner review action to up to 100 job IDs. not_this_mail: the offered receipt mail belongs to another job.
    undo: take back the last mark_applied or not_applied; the job then waits for the owner's own Apply or Retry."""
    if action not in ("retry", "skip", "mark_applied", "not_applied", "not_this_mail", "undo"):
        raise ValueError("action must be retry, skip, mark_applied, not_applied, not_this_mail, or undo")
    ids = selected_apply.job_ids(job_ids)
    placeholders = ",".join("?" for _ in ids)
    with core.db() as db:
        jobs = {r["id"]: dict(r) for r in db.execute(f"SELECT * FROM jobs WHERE id IN ({placeholders})", ids)}
        tasks = {
            r["job_id"]: dict(r)
            for r in db.execute(
                f"SELECT * FROM application_tasks WHERE job_id IN ({placeholders}) "
                "AND id IN (SELECT MAX(id) FROM application_tasks GROUP BY job_id)",
                ids,
            )
        }

    done: list[int] = []
    skipped: list[dict] = []
    known_ids: list[int] = []
    for jid in ids:
        if jid not in jobs:
            skipped.append({"job_id": jid, "reason": "unknown job"})
        else:
            known_ids.append(jid)

    if action == "not_this_mail":
        import apply_confirm
        with core.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for jid in known_ids:
                if apply_confirm.refuse_receipt(db, jid):
                    done.append(jid)
                else:
                    skipped.append({"job_id": jid, "reason": "no mail is waiting for an answer"})
        return {"done": done, "skipped": skipped, "run_id": None}

    if action == "undo":
        with core.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for jid in known_ids:
                if reason := _undo(db, jid):
                    skipped.append({"job_id": jid, "reason": reason})
                else:
                    done.append(jid)
        return {"done": done, "skipped": skipped, "run_id": None}

    if action == "skip":
        now = core.now_iso()
        with core.db() as db:
            db.execute("BEGIN IMMEDIATE")
            for jid in known_ids:
                if not _decide(db, jid, "skip", now):
                    skipped.append({"job_id": jid, "reason": BEING_SENT})
                    continue
                db.execute("UPDATE jobs SET status='skip', reason=?, updated_at=? WHERE id=?",
                           ("Skipped by owner in review inbox", now, jid))
                _close_review_tasks(db, jid, "cancelled", now)
                done.append(jid)
        return {"done": done, "skipped": skipped, "run_id": None}

    if action == "mark_applied":
        import selected_apply as _sa
        for jid in known_ids:
            job = jobs[jid]
            if job.get("status") == "applied":
                skipped.append({"job_id": jid, "reason": "already applied"})
                continue
            outcome = {"status": "applied", "submission_confirmed": True,
                       "reason": _sa.OWNER_MARK}
            platform = _platform_for(job, tasks.get(jid))
            now = core.now_iso()
            with core.db() as db:
                db.execute("BEGIN IMMEDIATE")
                live_job = db.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
                if live_job and live_job["status"] == "applied":
                    skipped.append({"job_id": jid, "reason": "already applied"})
                    continue
                latest = db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (jid,)).fetchone()
                latest_task = dict(latest) if latest else None
                platform = _platform_for(dict(live_job) if live_job else job, latest_task)
                hold = _sa._hold_key(platform, job["url"], False)
                with durable.owner_tap(db, jid, "applied", urls=[job["url"], job.get("apply_url")], keys=[hold]):
                    decided = _decide(db, jid, "applied", now)
                    if decided:
                        career_apply.record(dict(live_job) if live_job else job, outcome, dry=False, platform=platform, db=db)
                        if latest_task:
                            conversion.record(db, latest_task["id"], "confirmed", review_states=selected_apply.REVIEW_STATES)
                        _close_review_tasks(db, jid, "applied", now)
                        db.execute("DELETE FROM kv WHERE key=?", (hold,))
                if not decided:
                    db.rollback()
                    skipped.append({"job_id": jid, "reason": BEING_SENT})
                    continue
            done.append(jid)
        return {"done": done, "skipped": skipped, "run_id": None}

    if action == "not_applied":
        for jid in known_ids:
            task = tasks.get(jid)
            if not task or _need_for(task["state"], _parse_result(task["result"])) != "check_sent":
                skipped.append({"job_id": jid, "reason": "only check_sent jobs can be marked not_applied"})
                continue
            inspected = task_ids.get(str(jid)) if isinstance(task_ids, dict) else None
            if type(inspected) is not int or inspected != task["id"]:
                skipped.append({"job_id": jid, "reason": "Refresh review and check the latest attempt first."})
                continue
            try:
                selected_apply.review(jid, inspected, "not_submitted")
                done.append(jid)
            except ValueError as exc:
                skipped.append({"job_id": jid, "reason": str(exc)})
        return {"done": done, "skipped": skipped, "run_id": None}

    # action == "retry"
    profile = core.load_profile()
    dry = selected_apply.dry_mode(dry_run, profile)
    retry_ids: list[int] = []
    for jid in known_ids:
        task = tasks.get(jid)
        is_check_sent = bool(task and _need_for(task["state"], _parse_result(task["result"])) == "check_sent")
        if is_check_sent or jobs[jid].get("status") == "form_unconfirmed":
            skipped.append({"job_id": jid, "reason": "The bot may already have sent this application. Check the "
                            "employer site or your email; if nothing arrived, tap Not sent, then retry."})
            continue
        retry_ids.append(jid)
    if not retry_ids:
        return {"done": [], "skipped": skipped, "run_id": None}

    res = selected_apply.enqueue(profile, retry_ids, dry, fresh_preview=dry, owner_retry=True)
    if "routes" in res:
        done = [r["job_id"] for r in res["routes"]]
        skipped.extend(res.get("skipped", []))
        out = {"done": done, "skipped": skipped, "run_id": res.get("run_id")}
        for key in ("run_ids", "lanes", "job_run_ids"):
            if key in res and res[key] is not None:
                out[key] = res[key]
        return out
    if res.get("skipped"):
        skipped.extend(res["skipped"])
    else:
        reason = str(res.get("error") or "retry failed")
        for jid in retry_ids:
            skipped.append({"job_id": jid, "reason": reason})
    return {"done": [], "skipped": skipped, "run_id": None}
