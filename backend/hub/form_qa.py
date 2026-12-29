"""Remember explicit candidate answers without sharing employer-specific answers across companies.

Stable candidate facts are reusable. Other questions, including consent, eligibility and motivation, are scoped to
the company that asked them. Legacy answers are migrated without discarding their IDs or answer history.
"""
from __future__ import annotations

import json
import logging
import re
import time
from urllib.parse import unquote, urlparse

import requests

import core
from screening_answers import NEGATION_RX, skill_question, number

_TABLE = """CREATE TABLE IF NOT EXISTS form_qa(
  id INTEGER PRIMARY KEY, qkey TEXT UNIQUE, question TEXT, options TEXT, answer TEXT, company TEXT, seen INTEGER DEFAULT 1,
  asked_at TEXT, answered_at TEXT, scope TEXT NOT NULL DEFAULT '', context TEXT NOT NULL DEFAULT '',
  location TEXT NOT NULL DEFAULT '',
  source_job_id INTEGER, source_job_title TEXT NOT NULL DEFAULT '', source_job_url TEXT NOT NULL DEFAULT '',
  multi INTEGER NOT NULL DEFAULT 0)"""

_CONTEXTUAL = re.compile(r"company|employer|\bus\b|\bour\b|this (role|job|position)|why |consent|agree|privacy|terms|"
                         r"authori[sz]|eligible|permit|visa|sponsor|citizen|relocat|shift|travel|previously|ever worked|"
                         r"certif|declare|confirm|background|criminal|disclos|conflict|non.?compete", re.I)
_CANDIDATE_FACT = re.compile(r"^(?:(?:what (?:is|are)|how many|please (?:enter|provide)) )?(?:your )?(?:"
                            r"(?:first|last|full|given|family) name|name|e ?mail(?: address)?|phone(?: number)?|"
                            r"mobile(?: number)?|(?:linkedin|github|portfolio)(?: (?:profile|url|link))?|"
                            r"notice period|"
                            r"(?:years of )?(?:total |overall |relevant )?(?:work )?experience|"
                            r"(?:highest )?(?:education|qualification|degree)|university|college|graduation year|"
                            r"year of (?:passing|graduation)|(?:c?gpa)|(?:current )?(?:city|location)|"
                            r"state|country|(?:postal|zip|eir|pin) ?code|postcode|skills)(?:\b|$)", re.I)
_POSTAL_EXPLICIT_RX = re.compile(r"\b(?:postal\s*code|postcode|zip\s*code|zipcode|eir\s*code|eircode)\b", re.I)
_PIN_CODE_RX = re.compile(r"\b(?:pin\s*code|pincode)\b", re.I)
_PIN_SECURITY_RX = re.compile(
    r"\b(?:security|atm|upi|otp|debit|credit|bank|card|login|pass|password|passcode|"
    r"verification|mpin|account|one\s+time|secret|cvv|wallet)\b",
    re.I,
)
_SENSITIVE_INTENTS = {"work_auth", "sponsorship", "adult", "prev_employee", "consent", "marketing",
                      "current_ctc", "expected_ctc", "min_ctc", "demographic", "nationality", "f2f_interview"}
_SENSITIVE = re.compile(r"\b(?:visa\w*|sponsor\w*|work (?:permit|authori[sz]ation)|right to work|"
                        r"authori[sz]\w*|citizen\w*|eligib\w*|consent\w*|agree\w*|acknowledg\w*|"
                        r"gdpr|privacy|policy|terms|certif\w*|decl\w*|background|criminal|disclos\w*|"
                        r"conflict|non.?compete|salary|salaries|ctc|compensation|pay|wage\w*|remuneration|"
                        r"previous\w* employ\w*|former employ\w*|(?:previously|ever|formerly) (?:been )?(?:employed|worked)|"
                        r"current(?:ly)? (?:an? )?(?:employ\w*|working)|legal age|at least 18|over 18|"
                        r"\bf2f\b|face[\s-]to[\s-]face|in[\s-]person.{0,30}interview)\b", re.I)


# Questions whose right answer depends on the country of the job, when the question names no country itself.
_LOCATION_DEPENDENT = re.compile(
    r"\b(?:visa|sponsor\w*|work\s+(?:permit|authori[sz]ation)|right\s+to\s+work|"
    r"(?:authori[sz]ed|eligible|legally\s+(?:able|allowed|eligible|authori[sz]ed))\s+to\s+work|relocat\w*|hybrid|"
    r"in[- ]office|on[- ]site|onsite|commut\w*|work(?:ing)?\s+from\s+(?:the\s+)?office|location\s+requirements?|"
    r"country\s+where\s+this\s+(?:role|job|position|vacancy)|"
    r"where\s+this\s+(?:role|job|position|vacancy)\s+is\s+(?:located|posted|based)|in\s+this\s+country)\b", re.I)
_CITY_COUNTRY = {c: "india" for c in ("pune", "mumbai", "bengaluru", "bangalore", "hyderabad", "chennai", "delhi",
                                      "new delhi", "noida", "gurgaon", "gurugram", "kolkata", "ahmedabad", "kochi")}
_CITY_COUNTRY["london"] = "united kingdom"
_EXTRA_COUNTRY_ALIASES = {"turkiye": "turkey"}
_UK_DOTTED_RX = re.compile(r"\bu\s+k\b")
_AMBIGUOUS_MODIFIED_RX = re.compile(r"\b(?:new\s+jersey|isle\s+of\s+man|west\s+virginia|new\s+mexico)\b")


def _extract_countries(text: str, profile: bool = False) -> set:
    from career_apply_decide import _AMBIGUOUS_COUNTRY_NAMES, _authorization_countries, _UNSUPPORTED_AUTH_COUNTRY_RX, fold
    folded = fold(text)
    cleaned = _AMBIGUOUS_MODIFIED_RX.sub(" ", folded)
    found = _authorization_countries(cleaned, profile=profile) | set(_UNSUPPORTED_AUTH_COUNTRY_RX.findall(cleaned))
    if _UK_DOTTED_RX.search(cleaned):
        found.add("united kingdom")
    normalized = {_EXTRA_COUNTRY_ALIASES.get(c, c) for c in found}
    if not profile:
        # Remove bare ambiguous tokens when only seen inside modified phrases (already stripped above).
        normalized = {c for c in normalized if c not in _AMBIGUOUS_COUNTRY_NAMES or re.search(rf"\b{re.escape(c)}\b", cleaned)}
    return normalized


def _explicit_countries(text: str) -> set:
    return _extract_countries(text, profile=False)


def location_country_key(location: str) -> str:
    """Stable country key of a job location ('Pune, India' -> 'india'); an unrecognised place keeps its own key."""
    from career_apply_decide import fold
    if not str(location or "").strip():
        return ""
    raw_parts = [p.strip() for p in str(location).split(",") if p.strip()]
    # Multi-country locations ("Pune, India / San Jose, Costa Rica") must not collapse to alphabetically first.
    all_found = _extract_countries(location, profile=True)
    if len(all_found) > 1:
        return "/".join(sorted(all_found))[:60]
    for part in reversed(raw_parts):  # "City, Region, Country": the country is last
        folded = fold(part)
        found = _extract_countries(part, profile=True)
        if found:
            return sorted(found)[0]
        if len(raw_parts) == 1 and folded in _CITY_COUNTRY:
            return _CITY_COUNTRY[folded]
    folded = fold(location)
    if folded in ("remote", "remote only"):
        return "remote"
    return key(location)[:60]


def is_location_dependent(question: str) -> bool:
    q = str(question or "")
    return bool(_LOCATION_DEPENDENT.search(q) and not _explicit_countries(q))


def is_sensitive(question: str, intent_name: str = "") -> bool:
    from career_apply_fields import CONSENT_RX, DECLINE_RX, DEMOGRAPHIC_RX, GENDER_RX, intent, is_captcha_text
    inferred = intent({"kind": "text", "label": question})
    return bool(intent_name in _SENSITIVE_INTENTS or inferred in _SENSITIVE_INTENTS or
                is_captcha_text(question) or inferred == "captcha" or
                _SENSITIVE.search(question) or CONSENT_RX.search(question) or GENDER_RX.search(question) or
                DEMOGRAPHIC_RX.search(question) or DECLINE_RX.search(question))


def is_semantic_eligible(question: str, intent_name: str = "") -> bool:
    return bool(question and not is_sensitive(question, intent_name) and not _CONTEXTUAL.search(question))


def guards_pass(query: str, candidate_question: str, query_scope: str, candidate_scope: str) -> bool:
    from career_apply_decide import _authorization_countries, _UNSUPPORTED_AUTH_COUNTRY_RX, fold
    from profile_promote import language_names

    def countries(question):
        return _authorization_countries(question) | set(_UNSUPPORTED_AUTH_COUNTRY_RX.findall(fold(question)))

    if (query_scope != candidate_scope or query_scope == "__unknown_company__" or
            not is_semantic_eligible(query) or not is_semantic_eligible(candidate_question) or
            countries(query) != countries(candidate_question) or
            language_names(query) != language_names(candidate_question)):
        return False
    # Similar embeddings for opposite meanings must never authorize reuse.
    if any(NEGATION_RX.search(s) for s in (query, candidate_question)):
        return key(query) == key(candidate_question)
    qs, cs = skill_question(query), skill_question(candidate_question)
    if qs != cs:
        return False
    numeric = r"\d+(?:\.\d+)?"
    if re.findall(numeric, query) != re.findall(numeric, candidate_question):
        return False
    # Unparsed experience thresholds or compound skills have no safe canonical skill entity.
    if not qs and any(re.search(r"\b(?:years?|yrs?|months?)\b", q, re.I) for q in (query, candidate_question)):
        return key(query) == key(candidate_question)
    # If a language question names no recognized language, do not equate two unknown languages.
    if not language_names(query) and any(re.search(r"\b(?:language|proficiency|fluency)\b", q, re.I)
                                          for q in (query, candidate_question)):
        return key(query) == key(candidate_question)
    return True


def _smart_profile():
    profile = core.load_profile()
    if not isinstance(profile, dict) or not profile:
        return None
    import smart_memory
    return profile if smart_memory.is_enabled(profile) else None


def _index_answer(qkey: str, question: str, answer: str, scope: str) -> None:
    if not is_semantic_eligible(question) or scope == "__unknown_company__":
        return
    try:
        profile = _smart_profile()
        if profile is not None:
            import smart_memory
            smart_memory.index_answer(qkey, question, answer, scope, profile=profile)
    except Exception:
        logging.getLogger(__name__).warning("Could not index saved form answer")


def semantic_match(question: str, company: str = "", options: list | None = None,
                   kind: str = "text", intent_name: str = "", location: str = "") -> tuple[str, str] | None:
    from career_apply_decide import explicit_bool, match_option

    if not is_semantic_eligible(question, intent_name):
        return None
    scope = scope_for(question, company, location)
    if scope == "__unknown_company__" or scope.endswith("@__unknown_location__"):
        return None
    try:
        profile = _smart_profile()
        if profile is None:
            return None
        with _db() as c:
            # The index is optional and may be stale. SQLite is the authority for answer, scope and deletion.
            rows = {r["qkey"]: r for r in c.execute(
                "SELECT qkey,question,answer,scope FROM form_qa WHERE scope=? AND answer IS NOT NULL AND answer<>''",
                (scope,))}
        if not rows:
            return None
        import smart_memory
        score = float((profile.get("smart_answers") or {}).get("min_score", .86))
        hits = smart_memory.search_similar(question, company_scope=scope, min_score=score, profile=profile)
        opts = [o if isinstance(o, dict) else {"text": str(o)} for o in (options or [])]
        for hit in hits:
            if hit.get("score", 0) < score:
                continue
            row = rows.get((hit.get("metadata") or {}).get("qkey"))
            if not row or not guards_pass(question, row["question"], scope, row["scope"]):
                continue
            answer = row["answer"]
            if skill_question(question) and number(answer, 50) is None:
                continue
            if kind == "checkbox" and explicit_bool(answer) is None:
                continue
            if opts and match_option(opts, answer) is None:
                continue
            return answer, row["question"]
    except Exception:
        logging.getLogger(__name__).warning("Could not search saved form answers")
    return None


def key(question: str) -> str:
    q = re.sub(r"[^a-z0-9+#]+", " ", str(question or "").lower().split("|")[0])
    return re.sub(r"\s+", " ", q).strip()[:200]


def _full_norm(question: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+#]+", " ", str(question or "").lower())).strip()


def _is_postal_fact(question: str) -> bool:
    full = _full_norm(question)
    if _PIN_SECURITY_RX.search(full):
        return False
    return bool(_POSTAL_EXPLICIT_RX.search(full) or _PIN_CODE_RX.search(full))


def scope_for(question: str, company: str = "", location: str = "") -> str:
    if skill_question(question):
        return ""
    q = key(question)
    full = _full_norm(question)
    if re.fullmatch(r"(?:do you have|have you got) a valid passport", q):
        return ""  # possession of a passport is a candidate fact, not permission to work for an employer
    if (_POSTAL_EXPLICIT_RX.search(full) or _PIN_CODE_RX.search(full)) and _PIN_SECURITY_RX.search(full):
        return key(company) or "__unknown_company__"
    if is_location_dependent(question):
        comp = key(company)
        if not comp:
            return "__unknown_company__"
        return f"{comp}@{location_country_key(location) or '__unknown_location__'}"
    if not _CONTEXTUAL.search(q) and (_is_postal_fact(question) or _CANDIDATE_FACT.match(q)):
        return ""
    return key(company) or "__unknown_company__"


def answer_key(question: str) -> str:
    """All equivalent skill-amount and postal-code questions share one canonical key."""
    skill = skill_question(question)
    if skill:
        return "skill experience years:" + skill
    if _is_postal_fact(question) and not _CONTEXTUAL.search(key(question)):
        return "postal code"
    return key(question)


def _storage_key(question: str, company: str = "", location: str = "") -> tuple[str, str]:
    scope = scope_for(question, company, location)
    return (answer_key(question) + ("\x1f" + scope if scope else ""), scope)


def _db():
    c = core.db()
    c.execute(_TABLE)
    if "context" not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
        # Additive: the group prompt of a checkbox option. Concurrent workers migrate under the write lock.
        c.execute("BEGIN IMMEDIATE")
        if "context" not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
            c.execute("ALTER TABLE form_qa ADD COLUMN context TEXT NOT NULL DEFAULT ''")
        c.commit()
    if "location" not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
        # Additive: the job location a question was asked for. Concurrent workers migrate under the write lock.
        c.execute("BEGIN IMMEDIATE")
        if "location" not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
            c.execute("ALTER TABLE form_qa ADD COLUMN location TEXT NOT NULL DEFAULT ''")
        c.commit()
    for col, ddl in (("source_job_id", "INTEGER"), ("source_job_title", "TEXT NOT NULL DEFAULT ''"),
                     ("source_job_url", "TEXT NOT NULL DEFAULT ''"), ("multi", "INTEGER NOT NULL DEFAULT 0")):
        if col not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
            # Additive: the exact job a question was first asked for. Concurrent workers migrate under the write lock.
            c.execute("BEGIN IMMEDIATE")
            if col not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
                c.execute(f"ALTER TABLE form_qa ADD COLUMN {col} {ddl}")
            c.commit()
    if "scope" not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
        # Acquire the SQLite write lock before checking again; concurrent workers can migrate safely.
        c.execute("BEGIN IMMEDIATE")
        if "scope" not in {r[1] for r in c.execute("PRAGMA table_info(form_qa)")}:
            c.execute("ALTER TABLE form_qa ADD COLUMN scope TEXT NOT NULL DEFAULT ''")
            for row in c.execute("SELECT id,question,company FROM form_qa").fetchall():
                stored, scope = _storage_key(row["question"], row["company"])
                c.execute("UPDATE form_qa SET qkey=?,scope=? WHERE id=?", (stored, scope, row["id"]))
    return c


def greenhouse_slug(url: str) -> str:
    """Board slug from a Greenhouse board URL, else '' (host must be greenhouse.io or a subdomain of it)."""
    try:
        parsed = urlparse(str(url or ""))
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.username or parsed.password:
            return ""
    except ValueError:
        return ""
    if not (host == "greenhouse.io" or host.endswith(".greenhouse.io")):
        return ""
    parts = [unquote(p) for p in parsed.path.split("/") if p]
    if not parts:
        return ""
    slug = parts[0].strip().lower()
    return slug if re.fullmatch(r"[a-z0-9][a-z0-9_-]*", slug) else ""


def _alnum(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


_BOARD_NAME_MISSES: dict[str, float] = {}
_BOARD_NAME_MISS_TTL_SEC = 300.0


def greenhouse_board_name(url: str, http=None) -> str:
    """Display name of the Greenhouse board in `url`, cached in kv; '' on any failure (short negative cache in memory)."""
    slug = greenhouse_slug(url)
    if not slug:
        return ""
    cache_key = f"greenhouse:board_name:{slug}"
    try:
        cached = core.kv_get(cache_key)
    except Exception:
        cached = None
    if isinstance(cached, str) and cached.strip():
        return cached
    now = time.monotonic()
    if http is None:
        exp = _BOARD_NAME_MISSES.get(slug)
        if exp is not None and exp > now:
            return ""
    getter = http or requests.get
    try:
        resp = getter(f"https://boards-api.greenhouse.io/v1/boards/{slug}", timeout=8)
    except Exception:
        if http is None:
            _BOARD_NAME_MISSES[slug] = now + _BOARD_NAME_MISS_TTL_SEC
        return ""
    if getattr(resp, "status_code", None) != 200:
        if http is None:
            _BOARD_NAME_MISSES[slug] = now + _BOARD_NAME_MISS_TTL_SEC
        return ""
    try:
        data = resp.json()
    except Exception:
        if http is None:
            _BOARD_NAME_MISSES[slug] = now + _BOARD_NAME_MISS_TTL_SEC
        return ""
    name = data.get("name") if isinstance(data, dict) else None
    if not isinstance(name, str) or not name.strip():
        if http is None:
            _BOARD_NAME_MISSES[slug] = now + _BOARD_NAME_MISS_TTL_SEC
        return ""
    name = name.strip()
    _BOARD_NAME_MISSES.pop(slug, None)
    try:
        core.kv_set(cache_key, name)
    except Exception:
        pass
    return name


def _job_value(job, field: str) -> str:
    try:
        value = job.get(field, "") if hasattr(job, "get") else job[field]
    except (KeyError, IndexError, TypeError):
        return ""
    return str(value or "")


def greenhouse_company_aliases(job, http=None) -> tuple[str, ...]:
    """(slug, board_name) when `job` is a Greenhouse URL whose company is that slug or board name, else ()."""
    if job is None:
        return ()
    url = _job_value(job, "url")
    slug = greenhouse_slug(url)
    if not slug:
        return ()
    company = _job_value(job, "company")
    company_key = _alnum(company)
    board_name = greenhouse_board_name(url, http=http)
    if not board_name:
        return ()
    if not company_key or company_key in {_alnum(slug), _alnum(board_name)}:
        return (slug, board_name)
    return ()


def canonical_company(company: str, job_url: str = "", http=None) -> str:
    """A Greenhouse board URL whose company is empty or just the board slug gets the board display name, so one
    employer is not split into `madisonlogicinc` and `Madison Logic`. Anything else is returned unchanged."""
    slug = greenhouse_slug(job_url) if job_url else ""
    if not slug or (company and _alnum(company) != _alnum(slug)):
        return company
    return greenhouse_board_name(job_url, http=http) or company


def answers(company: str = "", aliases: tuple[str, ...] = (), location: str = "") -> dict:
    """Answers permitted for this company; omitting company returns stable candidate facts only.

    `aliases` (e.g. the Greenhouse slug and board display name for one employer) widen the scope to those
    alias scopes only; the primary company scope takes precedence over alias scopes, which take precedence
    over global candidate facts. Location-dependent answers (visa, relocation, office attendance) are read only
    from the `company@country` scope of this job's location. Unrelated companies never match."""
    from career_apply_fields import SALARY_INTENTS, intent
    scopes, rank = _answer_scopes(company, aliases, location)
    with _db() as c:
        if scopes:
            placeholders = ",".join("?" for _ in scopes)
            rows = c.execute("SELECT question,answer,scope FROM form_qa WHERE answer IS NOT NULL AND answer<>'' "
                             f"AND (scope='' OR scope IN ({placeholders})) ORDER BY scope", scopes)
        else:
            rows = c.execute("SELECT question,answer,scope FROM form_qa WHERE answer IS NOT NULL AND answer<>'' "
                             "AND scope='' ORDER BY scope")
        rows = sorted(rows, key=lambda r: rank.get(r["scope"] or "", 0))
        # A salary amount is reused only for the employer it was given to, never as a global fact.
        return {answer_key(r["question"]): r["answer"] for r in rows
                if (r["scope"] or intent({"kind": "text", "label": r["question"]}) not in SALARY_INTENTS)
                and not (r["scope"] and "@" not in r["scope"] and is_location_dependent(r["question"]))
                and (not skill_question(r["question"]) or number(r["answer"], 50) is not None)}


def answer_contexts(company: str = "", aliases: tuple[str, ...] = (), location: str = "") -> dict:
    """answer_key -> key of the checkbox group prompt the saved answer was given under, for answered rows of the
    same scopes as answers(). Lets two groups that share option labels keep their own per-option answers."""
    scopes, rank = _answer_scopes(company, aliases, location)
    if not scopes:
        return {}
    placeholders = ",".join("?" for _ in scopes)
    with _db() as c:
        rows = c.execute("SELECT question,scope,context FROM form_qa WHERE answer IS NOT NULL AND answer<>'' "
                         f"AND context<>'' AND scope IN ({placeholders})", scopes).fetchall()
    rows = sorted(rows, key=lambda r: rank.get(r["scope"] or "", 0))
    return {answer_key(r["question"]): key(r["context"]) for r in rows}


def _answer_scopes(company: str = "", aliases: tuple[str, ...] = (), location: str = "") -> tuple[list, dict]:
    company_scope = key(company)
    alias_scopes = []
    for alias in aliases or ():
        scope = key(alias or "")
        if scope and scope != "__unknown_company__" and scope != company_scope and scope not in alias_scopes:
            alias_scopes.append(scope)
    scopes = ([company_scope] if company_scope and company_scope != "__unknown_company__" else []) + alias_scopes
    rank = {"": 0}
    for i, scope in enumerate(alias_scopes):
        rank[scope] = i + 1
    if scopes and company_scope and company_scope != "__unknown_company__":
        rank[company_scope] = len(alias_scopes) + 1
    loc = location_country_key(location)
    if loc:
        base = len(alias_scopes) + 2
        for i, scope in enumerate(alias_scopes):
            rank[f"{scope}@{loc}"] = base + i
        if company_scope and company_scope != "__unknown_company__":
            rank[f"{company_scope}@{loc}"] = base + len(alias_scopes)
        scopes = scopes + [f"{s}@{loc}" for s in scopes]
    return scopes, rank


def claim_skill_question(question: str, company: str = "") -> bool:
    """Atomically register a missing skill question before asking the user once."""
    skill = skill_question(question)
    if not skill:
        return False
    canonical = f"Skill experience years: {skill}"
    k, scope = _storage_key(canonical, company)
    with _db() as c:
        return bool(c.execute("INSERT OR IGNORE INTO form_qa(qkey,question,options,company,asked_at,scope) VALUES(?,?,?,?,?,?)",
                              (k, canonical, "[]", "", core.now_iso(), scope)).rowcount)


_RAW_FIELD_KEY_RX = re.compile(r"[a-z_]+\[[0-9a-f-]{20,}\](?:\[[a-z]*\d+\])*", re.I)


def is_raw_field_key(label: str) -> bool:
    """True for unreadable internal field IDs such as Lever's `cards[<uuid>][field0]*`."""
    cleaned = re.sub(r"[\s*:\u2731]+$", "", str(label or "").split("|")[0].strip())
    return bool(_RAW_FIELD_KEY_RX.fullmatch(cleaned))


def _clean_provenance(job_id: int | None, job_title: str, job_url: str, *, is_skill: bool) -> tuple[int | None, str, str]:
    if is_skill:
        return None, "", ""
    src_id = job_id if type(job_id) is int and job_id > 0 else None
    raw_url = str(job_url or "").strip()
    try:
        parsed = urlparse(raw_url)
        valid_url = (len(raw_url) <= 500 and parsed.scheme in ("http", "https")
                     and bool(parsed.hostname) and not any(ch.isspace() for ch in raw_url))
    except ValueError:
        valid_url = False
    return src_id, str(job_title or "").strip()[:200], raw_url if valid_url else ""


def record_unanswered(question: str, options: list, company: str = "", group: str = "", location: str = "",
                      job_url: str = "", job_id: int | None = None, job_title: str = "", multi: bool = False) -> None:
    """Remember a question the bot could not answer. `group` is the prompt a checkbox option belongs to
    (shown by the app); it never changes the saved key, so answers keep matching on the option text."""
    from career_apply_fields import is_captcha_text
    if is_raw_field_key(question) or is_captcha_text(question):
        return
    company = canonical_company(company, job_url)
    skill = skill_question(question)
    if skill:
        question, options, company, group, location = f"Skill experience years: {skill}", [], "", "", ""
    location = str(location or "").strip()[:120]
    src_id, src_title, src_url = _clean_provenance(job_id, job_title, job_url, is_skill=bool(skill))
    k, scope = _storage_key(question, company, location)
    if len(key(question)) < 3:
        return
    group = str(group or "").strip()[:300]
    if group and key(group) == key(question):
        group = ""
    inserted = False
    with _db() as c:
        if c.execute("UPDATE form_qa SET seen=seen+1 WHERE qkey=?", (k,)).rowcount:
            if location:
                c.execute("UPDATE form_qa SET location=? WHERE qkey=? AND location=''", (location, k))
            if src_id:
                c.execute("UPDATE form_qa SET source_job_id=? WHERE qkey=? AND source_job_id IS NULL", (src_id, k))
            if src_title:
                c.execute("UPDATE form_qa SET source_job_title=? WHERE qkey=? AND source_job_title=''", (src_title, k))
            if src_url:
                c.execute("UPDATE form_qa SET source_job_url=? WHERE qkey=? AND source_job_url=''", (src_url, k))
            if group:
                # Fill an empty context. If a different group asks the same option text (e.g. "Yes"), the context is
                # ambiguous, so clear it and let the app show the bare option rather than the wrong prompt.
                c.execute("UPDATE form_qa SET context=CASE WHEN context='' THEN ? WHEN context=? THEN context ELSE '' END "
                          "WHERE qkey=?", (group, group, k))
            if multi:
                c.execute("UPDATE form_qa SET multi=1 WHERE qkey=?", (k,))
            if options:
                existing = c.execute("SELECT options FROM form_qa WHERE qkey=?", (k,)).fetchone()
                cur_opts = []
                if existing and existing["options"]:
                    try:
                        cur_opts = json.loads(existing["options"]) or []
                    except (ValueError, TypeError):
                        cur_opts = []
                if not cur_opts:
                    c.execute("UPDATE form_qa SET options=? WHERE qkey=?",
                              (json.dumps([str(o)[:120] for o in options][:30]), k))
            return
        c.execute("INSERT INTO form_qa(qkey,question,options,company,asked_at,scope,context,location,"
                  "source_job_id,source_job_title,source_job_url,multi) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (k, str(question)[:300], json.dumps([str(o)[:120] for o in (options or [])][:30]), str(company)[:120],
                   core.now_iso(), scope, group, location, src_id, src_title, src_url, int(bool(multi))))
        inserted = True
    if inserted:
        try:
            import notify
            opts_str = f" (Options: {', '.join(options[:4])})" if options else ""
            comp_str = f" for {company}" if company else ""
            loc_str = f"Location: {location}\n" if location else ""
            notify.push(core.load_profile(), "NextRole: answer needed",
                        f"❓ Missing Candidate Field{comp_str}:\n"
                        f"{loc_str}\"{question}\"{opts_str}\n\n"
                        f"Save your answer in the app (Questions). Employer and country-specific answers stay scoped to that company/country.",
                        kind="form_question")
        except Exception:
            pass


def _needs_country(row) -> bool:
    scope = row["scope"] or ""
    return (bool(row["company"]) and ("@" not in scope or scope.endswith("@__unknown_location__"))
            and is_location_dependent(row["question"]))


def _public_question(row) -> dict:
    item = dict(row, options=json.loads(row["options"] or "[]"), multi=bool(row["multi"] if "multi" in row.keys() else 0))
    if _needs_country(row):
        item["requires_country"] = True
    return item


def pending() -> list:
    with _db() as c:
        rows = c.execute("SELECT * FROM form_qa WHERE answer IS NULL OR answer='' ORDER BY seen DESC, id").fetchall()
    return [_public_question(r) for r in rows]


def _attach_english(rows: list) -> list:
    """Render English alongside the original, without changing matching keys or choices."""
    import question_english
    cached = {}
    if rows:
        with _db() as c:
            if {"qkey", "expect"} <= {r[1] for r in c.execute("PRAGMA table_info(attention)")}:
                for key, raw in c.execute(
                    "SELECT qkey,expect FROM attention WHERE kind='question' AND expect LIKE '%\"english\"%' "
                    "ORDER BY id DESC LIMIT 300"
                ):
                    try:
                        en = json.loads(raw).get("english")
                    except (ValueError, TypeError, AttributeError):
                        continue
                    if key and en:
                        cached.setdefault(key, en)
    for row in rows:
        original = row.get("question") or ""
        en = question_english.english(original) or cached.get(original)
        if en:
            row["original_question"] = original
            row["question"] = question_english.display(original, en)
    return rows


def pending_for_display() -> list:
    """Render English alongside pending prompts, without changing matching keys or choices."""
    return _attach_english(pending())


def all_questions() -> list:
    with _db() as c:
        rows = c.execute("SELECT * FROM form_qa ORDER BY id DESC").fetchall()
    return [_public_question(r) for r in rows]


def all_questions_for_display() -> list:
    """Render English alongside saved/pending prompts for UI display only."""
    return _attach_english(all_questions())


def verified_additions(company: str = "", location: str = "", *, global_only: bool = False,
                       limit: int = 80) -> list[dict]:
    """Read-only view of answered, non-CAPTCHA rows scoped safely for Master Prompt QA.

    SQLite remains the single authority for edits and deletions. Company- and country-scoped rows
    are returned ONLY when they match `company` (and `location` country when location-scoped),
    never across employers or countries.
    """
    from career_apply_fields import is_captcha_text

    comp_key = key(company)
    country_key = location_country_key(location)
    cap = max(1, min(int(limit or 80), 200))
    allowed_scopes = {""}
    if not global_only and comp_key and comp_key != "__unknown_company__":
        allowed_scopes.add(comp_key)
        if country_key and country_key != "__unknown_location__":
            allowed_scopes.add(f"{comp_key}@{country_key}")
    placeholders = ",".join("?" for _ in allowed_scopes)
    with _db() as c:
        rows = c.execute(
            f"SELECT id, question, answer, scope, company, location, answered_at "
            f"FROM form_qa WHERE answer IS NOT NULL AND TRIM(answer)<>'' AND scope IN ({placeholders}) "
            f"ORDER BY CASE WHEN scope='' THEN 1 ELSE 0 END, answered_at DESC, id DESC LIMIT ?",
            (*sorted(allowed_scopes), cap),
        ).fetchall()
    out: list[dict] = []
    for row in rows:
        q = str(row["question"] or "").strip()
        a = str(row["answer"] or "").strip()
        scope = str(row["scope"] or "")
        if not q or not a or is_captcha_text(q):
            continue
        if global_only and is_sensitive(q):
            continue
        out.append({
            "id": row["id"],
            "question": q[:240],
            "answer": a[:800],
            "scope": scope,
            "scope_label": "global" if not scope else scope,
            "answered_at": row["answered_at"] or "",
        })
    return out


def delete_question(qid: int) -> bool:
    """Remove a saved or pending question, then discard its optional search index entry."""
    with _db() as c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT qkey,question,answer FROM form_qa WHERE id=?", (qid,)).fetchone()
        if row is None:
            return False
        c.execute("DELETE FROM form_qa WHERE id=?", (qid,))
    if row["answer"]:
        _demote_answer(row["question"], row["answer"], row["qkey"])
    try:
        import smart_memory
        smart_memory.remove_answer(row["qkey"], profile=core.load_profile())
    except Exception:
        logging.getLogger(__name__).warning("Could not remove saved form answer from search index")
    return True


def save_answer(qid: int, answer: str, *, country: str = "") -> bool:
    from career_apply_fields import is_captcha_text
    answer = str(answer or "").strip()[:1000]
    if not answer:
        raise ValueError("answer is empty")
    with _db() as c:
        if not c.in_transaction:
            c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM form_qa WHERE id=?", (qid,)).fetchone()
        if row and is_captcha_text(row["question"]):
            raise ValueError("Captcha answers cannot be saved or reused.")
        if row and _needs_country(row):
            if not isinstance(country, str) or len(country) > 100 or len(_extract_countries(country, profile=True)) != 1:
                raise ValueError("Enter one recognized country of employment before saving this answer.")
            country = country.strip()
            new_key, scope = _storage_key(row["question"], row["company"], country)
            dup = c.execute("SELECT id FROM form_qa WHERE qkey=? AND id<>?", (new_key, qid)).fetchone()
            if dup:
                raise ValueError(f"This question already exists for that country (#{dup['id']}). "
                                 f"Delete this duplicate or review #{dup['id']} instead.")
            c.execute("UPDATE form_qa SET qkey=?, scope=?, location=? WHERE id=?", (new_key, scope, country, qid))
            row = c.execute("SELECT * FROM form_qa WHERE id=?", (qid,)).fetchone()
        elif row and country:
            raise ValueError("This question has changed. Refresh before saving.")
        if row and skill_question(row["question"]) and number(answer, 50) is None:
            raise ValueError("Skill experience must be a number between 0 and 50 years")
        saved = bool(c.execute("UPDATE form_qa SET answer=?, answered_at=? WHERE id=?", (answer, core.now_iso(), qid)).rowcount)
    if saved:
        if "@" not in (row["scope"] or ""):
            _replace_promoted(row["question"], row["answer"], answer, row["qkey"])
        _index_answer(row["qkey"], row["question"], answer, row["scope"])
    return saved


def _replace_promoted(question: str, old: str | None, new: str, qkey: str) -> None:
    """Promote the new answer; if it cannot be promoted, the old answer's promoted value must not stay in force."""
    if _promote_answer(question, new, qkey) is None and old and old != new:
        _demote_answer(question, old, qkey)


def _promote_answer(question: str, answer: str, qkey: str):
    # The explicit SQLite answer remains saved even if the optional profile update fails.
    try:
        from profile_promote import promote_to_profile
        return promote_to_profile(question, answer, qkey=qkey)  # the stored key keeps employers apart
    except Exception:
        logging.getLogger(__name__).warning("Could not promote saved form answer to profile")
    return None


def _demote_answer(question: str, answer: str, qkey: str) -> None:
    try:
        from profile_promote import demote
        demote(question, answer, qkey)
    except Exception:
        logging.getLogger(__name__).warning("Could not remove promoted form answer from profile")


def remember(question: str, answer: str, company: str = "", location: str = "", group: str = "",
             job_url: str = "", job_id: int | None = None, job_title: str = "", multi: bool = False) -> None:
    """Save an answer the user typed while a form was waiting (the question may or may not have been seen before)."""
    from career_apply_fields import is_captcha_text
    if is_captcha_text(question):
        return
    company = canonical_company(company, job_url)
    skill = skill_question(question)
    group = str(group or "").strip()[:300]
    if skill:
        if number(answer, 50) is None:
            raise ValueError("Skill experience must be a number between 0 and 50 years")
        question, company, location, group = f"Skill experience years: {skill}", "", "", ""
    if group and key(group) == key(question):
        group = ""
    location = str(location or "").strip()[:120]
    src_id, src_title, src_url = _clean_provenance(job_id, job_title, job_url, is_skill=bool(skill))
    k, scope = _storage_key(question, company, location)
    answer = str(answer or "").strip()[:1000]
    if len(key(question)) < 3 or not answer:
        return
    with _db() as c:
        old = c.execute("SELECT answer FROM form_qa WHERE qkey=?", (k,)).fetchone()
        if c.execute("UPDATE form_qa SET answer=?, answered_at=? WHERE qkey=?", (answer, core.now_iso(), k)).rowcount:
            if location:
                c.execute("UPDATE form_qa SET location=? WHERE qkey=? AND location=''", (location, k))
            if group:
                c.execute("UPDATE form_qa SET context=? WHERE qkey=? AND context=''", (group, k))
            if src_id:
                c.execute("UPDATE form_qa SET source_job_id=? WHERE qkey=? AND source_job_id IS NULL", (src_id, k))
            if src_title:
                c.execute("UPDATE form_qa SET source_job_title=? WHERE qkey=? AND source_job_title=''", (src_title, k))
            if src_url:
                c.execute("UPDATE form_qa SET source_job_url=? WHERE qkey=? AND source_job_url=''", (src_url, k))
            if multi:
                c.execute("UPDATE form_qa SET multi=1 WHERE qkey=?", (k,))
        else:
            c.execute("INSERT INTO form_qa(qkey,question,options,answer,company,asked_at,answered_at,scope,context,location,"
                      "source_job_id,source_job_title,source_job_url,multi) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (k, str(question)[:300], "[]", answer, str(company)[:120], core.now_iso(), core.now_iso(), scope,
                       group, location, src_id, src_title, src_url, int(bool(multi))))
    if "@" not in scope:
        _replace_promoted(question, old["answer"] if old else None, answer, k)
    _index_answer(k, question, answer, scope)
