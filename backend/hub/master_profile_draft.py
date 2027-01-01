"""Reconcile AI drafts with facts the application worker can actually use."""
from __future__ import annotations

from datetime import date
import json
import math
import re

from master_profile_facts import (
    GENERATED_HEADINGS, _DRAFT_SENTENCE, _LISTS, _headed_lines, _join, parse_master_facts, parse_work_authorization,
)
from screening_answers import month_skill, number, skill_key, skill_question

# Values rendered here use the same labels as the runtime profile reader.
_LABELS = {
    "title": "Current job title", "company": "Current company", "years": "Total experience",
    "city": "Current city", "state": "State", "country": "Country",
    "degree": "Degree", "university": "University", "grad_year": "Graduation year",
    "degree_level": "Highest qualification", "branch": "Branch",
    "earliest_start_date": "Earliest start date", "last_working_day": "Last working day",
    "willing_to_travel_percent": "Willing to travel", "reason_for_change": "Reason for change",
    "name": "Full name", "headline": "Headline", "linkedin": "LinkedIn",
    "github": "GitHub", "portfolio": "Portfolio",
    "notice_days": "Notice period", "serving_notice": "Serving notice",
    "notice_negotiable": "Notice negotiable", "can_join_immediately": "Can join immediately",
    "relocate": "Willing to relocate", "work_mode": "Work mode",
    "preferred_locations": "Preferred locations", "languages": "Languages",
    "shift_ok": "Shift OK", "night_shift_ok": "Night shift OK",
    "current_ctc": "Current CTC INR", "expected_ctc": "Expected CTC INR", "min_ctc": "Minimum CTC INR",
    "gpa": "GPA", "adult": "At least 18 years old", "has_valid_passport": "Valid passport",
    "driving_licence": "Driving licence", "nationality": "Nationality",
}
_FLAGS = {"serving_notice", "notice_negotiable", "can_join_immediately", "relocate", "shift_ok", "night_shift_ok",
          "adult", "has_valid_passport", "driving_licence"}
RESUME_HEADING = "## Additional details"
SAVED_HEADING = "## Answers I have already given"
WORK_HEADING = "## Work authorization by country"
RULES_HEADING = "## How to answer for me"
# Plain defaults, not facts. An edited version of this section is kept when the draft is regenerated.
ANSWER_RULES = (
    "Write in the first person, in plain and specific English, without filler or exaggeration.",
    "Give the exact stored value for a fact. For open questions use a real example from this profile in 2 to 4 sentences.",
    "Use only employers, tools, dates, numbers and results written in this profile. A listed tool without a duration has no known number of years.",
    "Ask me when a required fact is missing. Consent, legal and work permit questions need my explicit answer.",
)
MAX_DRAFT_CHARS = 24_000
MAX_MISSING_ITEMS = 20
_PROTECTED_CONTACT_FIELDS = frozenset({"phone", "email", "postal_code"})


def _duration(n):
    if 0 < n < 1 and math.isclose(n * 12, round(n * 12)):
        return f"{round(n * 12)} months"
    return f"{n:g} year" + ("" if n == 1 else "s")


def _format_field(key, value):
    if value is None or value == "" or value == []:
        return None
    if key in _FLAGS:
        return {"yes": "Yes", "true": "Yes", "no": "No", "false": "No"}.get(str(value).strip().lower())
    if key in {"languages", "preferred_locations"} and isinstance(value, list):
        return ", ".join(str(v) for v in value if v)
    if key == "years":
        n = number(value, 50)
        return _duration(n) if n is not None else None
    if key == "willing_to_travel_percent":
        n = number(value, 100)
        return f"{n:g}%" if n is not None else None
    if key in {"earliest_start_date", "last_working_day"}:
        s = str(value).strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
            return None
        try:
            return date.fromisoformat(s).isoformat()
        except ValueError:
            return None
    if key == "notice_days" or key.endswith("_ctc"):
        n = number(value, 180 if key == "notice_days" else 999999999)
        if n is None or not n.is_integer():
            return None
        return f"{int(n)} days" if key == "notice_days" else str(int(n))
    return str(value).strip()


_WORD = re.compile(r"[a-z0-9][a-z0-9+#.%/-]*")
_STOP = frozenset("a an and are as at be by for from has have i in is it my of on or our that the this to was were with "
                  "using used".split())
_NUMBER_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten".split())}
_PRIVATE_LINE = re.compile(
    r"\b(?:date of birth|dob|gender|marital|father'?s? name|mother'?s? name|religion|caste|passport (?:no|number)|"
    r"aadha?ar|pan (?:no|number|card)|ssn|postal code|pin ?code|zip code|(?:home|permanent|current|residential|postal|mailing) address)\b|^(?:- )?address\s*:", re.I)
_EMAIL = re.compile(r"\S+@\S+\.\w+")
_PHONE = re.compile(r"(?<!\w)\+?\(?\d[\d ()-]{8,}\d(?!\w)")
_DATED = re.compile(r"\b(?:19|20)\d\d\b|\bpresent\b", re.I)


def _words(text):
    return [w.strip("./-") for w in _WORD.findall(str(text or "").lower()) if w.strip("./-")]


def _numbers(text):
    return {n.replace(",", "") for n in re.findall(r"\d+(?:[.,]\d+)*", str(text or ""))}


def _covered(line, words, numbers):
    want = {w for w in _words(line) if w not in _STOP}
    return not want or (_numbers(line) <= numbers and len(want & words) >= .85 * len(want))


def _reflow(text):
    """Join lines that a PDF wrapped in the middle of a sentence."""
    out = []
    for raw in str(text or "").splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line:
            continue
        bullet = re.match(r"[-•*▪●–]\s*", line)
        if out and not bullet and len(out[-1]) > 40 and (line[0].islower() or re.search(r"(?:[,&]|\b(?:and|with|to|the|of|for|using|in))$", out[-1])):
            out[-1] += " " + line
        else:
            out.append("- " + line[bullet.end():].strip() if bullet else line)
    return out


def _sections(text):
    """-> [(heading or "", [lines])] in order."""
    out = [("", [])]
    for line in str(text or "").splitlines():
        if re.match(r"\s*#{1,6} ", line):
            out.append((line.strip(), []))
        else:
            out[-1][1].append(line)
    return out


def _section(text, heading):
    return [line.strip() for h, lines in _sections(text) if h == heading for line in lines if line.strip()]


def manual_part(text):
    """The prompt without sections this module rebuilds from stored facts on every run."""
    rebuilt = {*GENERATED_HEADINGS, RESUME_HEADING, SAVED_HEADING, RULES_HEADING}
    parts = [("\n".join([h, *lines]) if h else "\n".join(lines)) for h, lines in _sections(text) if h not in rebuilt]
    return "\n".join(p for p in parts if p.strip()).strip()


def _plain(line):
    return re.sub(r"\W+", " ", str(line).casefold()).strip()


def _own_in_rebuilt(text, heading, rebuilt):
    """Lines he wrote under a heading this module rebuilds: everything the rebuilt lines do not replace."""
    labels = {_plain(line.split(":")[0]) for line in rebuilt}
    out = []
    for line in _section(text, heading):
        fields, years = parse_master_facts(f"{heading}\n{line}")
        if not (years or fields.keys() & (_LABELS.keys() | _PROTECTED_CONTACT_FIELDS) or _plain(line.split(":")[0]) in labels or _DRAFT_SENTENCE.fullmatch(line)):
            out.append(line)
    return out


def _with_own_sections(result, existing, base):
    """The draft with every section and line of his own text that it lost. A model may add to it, never take away from it."""
    sections = [(h, [x for x in lines]) for h, lines in _sections(result)]
    there = {_plain(line) for _, lines in sections for line in lines}
    words, numbers = set(_words(result)), _numbers(result)
    for heading, lines in _sections(manual_part(existing)):
        if not heading:
            continue  # loose lines: _uncovered_details
        lost = []
        for raw in lines:
            line = raw.strip()
            fields, years = parse_master_facts(f"{heading}\n{line}")
            stale = any(base.get(k) not in (None, "") for k in fields.keys() & _PROTECTED_CONTACT_FIELDS)
            if not line or _plain(line) in there or years or stale or fields.keys() & _LABELS.keys():
                continue  # there already, or shown with the verified facts
            if not re.match(r"[-*\s]*[^:.]{2,60}:\s", line) and _covered(line, words, numbers):
                continue  # the same said in other words
            lost.append(line)
        if not lost:
            continue
        home = next((body for h, body in sections if h.casefold() == heading.casefold()), None)
        if home is None:
            sections.append((heading, lost))
        else:
            while home and not home[-1].strip():
                home.pop()
            home += lost
    return "\n".join("\n".join([h, *lines] if h else lines) for h, lines in sections).strip()


def reusable_answers(limit=60):
    """Answered questions about the candidate that also hold for other employers, including those first asked by one.

    Consent, eligibility, pay, motivation for one employer, location-dependent and contact answers stay scoped to
    that employer in form_qa and are never copied here."""
    import form_qa
    from career_apply_fields import NO_LLM, intent, is_captcha_text
    out, seen = [], set()
    for row in form_qa.all_questions():
        question = str(row.get("question") or "").split("|")[0].strip(" *✱")
        answer = str(row.get("answer") or "").strip()
        company = form_qa.key(row.get("company"))
        text = form_qa.key(question + " " + answer)
        if (not answer or len(form_qa.key(question)) < 3 or is_captcha_text(question) or form_qa.is_raw_field_key(question)
                or form_qa.is_sensitive(question) or form_qa._CONTEXTUAL.search(question)
                or form_qa.is_location_dependent(question) or month_skill(question) or skill_question(question)
                or not re.search(r"[a-z]{3}", question, re.I) or re.match(r"[\s$€£₹\d]", question)
                or re.search(r"\b(?:title|address|start date|available|interview|location|source|based (?:in|out))\b", question, re.I)
                or _PRIVATE_LINE.search(question) or _EMAIL.search(answer) or _PHONE.search(answer)
                or (company and re.search(rf"\b{re.escape(company)}\b", text))):
            continue
        it = intent({"kind": "text", "label": question})
        if it in NO_LLM - {"skill_years"} or it in {"marketing", "consent", "demographic", "website"}:
            continue  # held as a profile fact, or not reusable
        if answer.startswith("["):
            try:
                values = json.loads(answer)
                answer = ", ".join(map(str, values)) if isinstance(values, list) else answer
            except ValueError:
                pass
        context = str(row.get("context") or "").strip(" *✱")
        if re.fullmatch(r"yes|no", answer, re.I) and len(question.split()) < 4:
            if not context:
                continue  # a bare option such as "Other: Yes" means nothing without its question
            if form_qa.is_sensitive(context) or form_qa._CONTEXTUAL.search(context):
                continue
            question = f"{context} {question}"
        key = form_qa.key(question)
        if key not in seen:
            seen.add(key)
            out.append({"question": re.sub(r"\s+", " ", question)[:240], "answer": re.sub(r"\s+", " ", answer)[:800]})
        if len(out) >= limit:
            break
    return out


def _unsupported(line, words, numbers):
    """A generated sentence with a number, tool, credential or employer that no source contains."""
    own = {_NUMBER_WORDS.get(w, w) for w in words} | numbers
    if not _numbers(line) <= own:
        return True
    allowed = {"iac", "sre", "ci", "cd", "it", "ci/cd", "i", "a", "api", "apis", "devops", "ok", "us", "my", "the"}
    names = re.findall(r"\b(?:[A-Z][A-Z0-9+#/-]+|[A-Z][a-z]+[A-Z]\w*)\b", line)
    names += re.findall(r"\b(?:at|for|with|using|joined|from|by)\s+([A-Z][\w+#-]+)", line)
    for name in names:
        w = name.lower().strip("./-")
        if w not in allowed and w not in words and not set(_words(skill_key(w))) <= words and not all(
                part in words for part in re.split(r"[/-]", w)):
            return True
    return False


# (fact key or None, words that show the profile already covers it, question for the owner). Most common first.
_GAPS = (
    ("current_ctc", None, "What is your current annual CTC, with currency?"),
    ("expected_ctc", None, "What annual CTC do you expect, with currency?"),
    ("notice_days", None, "What is your notice period in days?"),
    ("years", None, "How many years of total work experience do you have?"),
    ("work_auth", None, "In which countries are you authorized to work, and where do you need sponsorship?"),
    ("relocate", None, "Are you willing to relocate, and to which cities?"),
    ("work_mode", None, "Which work mode do you accept: remote, hybrid, on-site or any?"),
    ("earliest_start_date", None, "What is the earliest date you can start?"),
    ("last_working_day", None, "What is your last working day, if you have resigned?"),
    ("adult", None, "Are you at least 18 years old?"),
    ("degree", None, "What is your degree, field of study and university?"),
    ("grad_year", None, "In which month and year did you graduate?"),
    ("gpa", None, "What was your GPA, CGPA or percentage?"),
    ("languages", None, "Which languages do you speak, and at what level?"),
    ("shift_ok", None, "Do you accept rotational shifts, night shifts or US hours?"),
    ("reason_for_change", None, "Why are you looking for a change?"),
    (None, r"customer|client|stakeholder", "Describe your work with customers, clients or stakeholders."),
    (None, r"incident|outage|troubleshoot|challenge|root cause|resolved", "Describe a hard problem or incident you solved, and the result."),
    (None, r"strength", "What are your main strengths, with one example?"),
    (None, r"looking for|career goal|interested in|motivat", "What kind of role do you want next, and why?"),
    (None, r"conflict|disagree|teamwork|collaborat|mentor", "Describe a time you worked through a disagreement in a team."),
    (None, r"certif", "Which certifications do you hold, with issuer and year? Say none if none."),
    (None, r"home ?lab|side project|personal project|open source|github", "Do you have personal, open source or self-hosted projects?"),
    ("willing_to_travel_percent", None, "How much business travel do you accept, in percent?"),
    ("has_valid_passport", None, "Do you have a valid passport?"),
    ("portfolio", None, "Do you have a portfolio or website link?"),
)


def profile_gaps(known, skills_without_years, text, unanswered=()):
    """Concrete questions common on application forms that the stored facts cannot answer, most common first."""
    out = []
    if skills_without_years:
        out.append(("How many years have you used: " + ", ".join(skills_without_years))[:158].rsplit(", ", 1)[0] + "?"
                   if len(", ".join(skills_without_years)) > 125 else
                   "How many years have you used: " + ", ".join(skills_without_years) + "?")
    gaps = [q for key, words, q in _GAPS
            if (key not in known if key else not re.search(words, text, re.I))]
    return [*gaps[:4], *out, *(f"Answer the waiting question: {q}"[:160] for q in unanswered), *gaps[4:]]


def _waiting_questions():
    """Questions real forms already asked that still have no answer and are about the candidate."""
    import form_qa
    return [q for row in form_qa.pending()[:40] if (q := str(row.get("question") or "").split("|")[0].strip(" *✱"))
            and len(q.split()) >= 3 and form_qa.is_semantic_eligible(q) and not skill_question(q)][:3]


def reconcile(draft, profile, existing, brief, resume, additions, saved=()):
    """Validate runtime-readable facts, including values omitted by the model."""
    from career_apply_fields import facts
    import resume as resume_rules
    clean = resume_rules.without_placeholders(profile)
    base = facts({**clean, "applicant": {**(clean.get("applicant") or {}), "master_prompt": ""}})
    missing = []
    recorded = {}

    def record(skill, value):
        n = number(value, 50)
        if n is not None:
            recorded.setdefault(skill, set()).add(n)

    for label, value in ((profile.get("screening") or {}).get("skill_years") or {}).items():
        record(skill_key(label), value)
    for row in additions:
        if row.get("scope"):
            continue
        q = str(row.get("question") or "")
        months = month_skill(q)
        skill = months or skill_question(q)
        n = number(row.get("answer"), 600 if months else 50)
        if skill and n is not None:
            record(skill, n / 12 if months else n)

    explicit = {}
    historical = {}
    said = {}  # key -> the different values his own texts give
    # Generated lines in the old prompt are a snapshot: they fill gaps but never conflict with a newer profile value.
    notes, snapshot = [], []
    for heading, lines in _sections(existing):
        (snapshot if heading in GENERATED_HEADINGS else notes).append(heading)
        for line in lines:
            (snapshot if heading in GENERATED_HEADINGS or _DRAFT_SENTENCE.fullmatch(line) else notes).append(line)
    for text, is_resume, is_snapshot in (("\n".join(notes), False, False), (brief, False, False),
                                         (resume, True, False), ("\n".join(snapshot), False, True)):
        for heading, line in _headed_lines(text):
            fields, years = parse_master_facts(f"{heading}\n{line}")
            for name, duration in years.items():
                if not (is_snapshot and name in recorded):
                    record(name, duration)
            for key, value in fields.items():
                if key not in _LABELS or value is None or str(value).strip().lower() in resume_rules.PLACEHOLDERS:
                    continue
                if not (is_snapshot or is_resume or key in _LISTS):
                    shown = _format_field(key, value) or value
                    said.setdefault(key, {}).setdefault(str(shown).casefold(), str(shown))
                if is_snapshot:
                    explicit.setdefault(key, value)
                elif not is_resume:
                    explicit[key] = _join(key, explicit.get(key), value) if key in _LISTS else value
                elif key in {"degree", "university", "grad_year", "degree_level", "branch",
                             "name", "linkedin", "github", "portfolio"}:
                    historical[key] = value if historical.get(key, value) == value else None

    # Two answers to one fact and no setting of the profile that decides: he is asked, none is called verified.
    conflicts = {key for key, values in said.items() if len(values) > 1 and base.get(key) in (None, "", [])}
    for key in sorted(conflicts):
        missing.append(f"Conflicting values for {_LABELS[key].lower()}: {' / '.join(said[key].values())}. Confirm one.")

    verified = {}
    for key, label in _LABELS.items():
        value = base.get(key)
        if value in (None, "", []) and key not in conflicts:
            value = explicit.get(key, historical.get(key))
        display = _format_field(key, value)
        if not display or "\n" in display or "\r" in display:
            continue
        line = f"{label}: {display}"
        parsed, _ = parse_master_facts(line)
        if parsed.get(key) is not None:
            verified[key] = line

    sources = "\n".join([str(existing or ""), str(brief or ""), str(resume or ""), json.dumps(profile, default=str),
                         *(f"{r.get('question')} {r.get('answer')}" for r in [*additions, *saved] if not r.get("scope"))])
    source_words = set(_words(sources.replace("_", " ")))
    source_numbers = _numbers(sources) | {_NUMBER_WORDS[w] for w in source_words & _NUMBER_WORDS.keys()}
    removed = 0
    prose = []
    heading = ""
    for raw in manual_part(draft["master_prompt"]).splitlines():
        line = raw.strip()
        heading = line if line.startswith("#") else heading
        if re.match(r"^(?:[-*] )?\[missing\b|^## (?:Verified profile facts|Verified skill durations)$", line, re.I):
            continue
        if re.match(r"^(?:[-*] )?(?:(?:phone |telephone )?device type|phone type|referral source|"
                    r"how did you (?:hear|find)[^:]*|previously employed here|which application source[^:]*)"
                    r"\s*[:?]", line.replace("**", ""), re.I):
            continue
        fields, years = parse_master_facts(f"{heading}\n{line}")
        segments = [seg.strip() for seg in re.split(r"[;|]", line) if seg.strip()]
        if (len(segments) >= 2
                and any(parse_master_facts(seg)[0].keys() & _PROTECTED_CONTACT_FIELDS for seg in segments)):
            items = [(seg, *parse_master_facts(seg)) for seg in segments]
        else:
            items = [(raw, fields, years)]
        for item_raw, item_fields, item_years in items:
            # Contact details stay in their existing profile fields. A generated
            # address or number must never replace the address used for sign-in.
            stripped_contact = bool(item_fields.keys() & _PROTECTED_CONTACT_FIELDS)
            if stripped_contact:
                item_fields = {k: v for k, v in item_fields.items() if k not in _PROTECTED_CONTACT_FIELDS}
            if item_years:
                for name in item_years:
                    if name not in recorded:
                        missing.append(f"Confirm experience with {name} in years or months.")
            if item_fields.keys() & _LABELS.keys():
                for key in item_fields.keys() & _LABELS.keys():
                    if key not in verified:
                        missing.append(f"Confirm {_LABELS[key].lower()}.")
            if stripped_contact or item_years or (item_fields.keys() & _LABELS.keys()):
                continue
            if not item_raw.lstrip().startswith("#") and _unsupported(item_raw, source_words, source_numbers):
                # Drop only the sentences the sources do not support, keep the rest of the paragraph.
                sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", item_raw)
                item_raw = " ".join(s for s in sentences if not _unsupported(s, source_words, source_numbers))
                removed += 1
                if not item_raw.strip():
                    continue
            prose.append(item_raw)
    if removed:
        missing.append(f"{removed} draft statement(s) not found in your resume or facts were left out.")

    countries = {}
    home = str(base.get("country") or "").strip()
    for label, value in ((("Authorized to work in", base.get("work_auth")), ("Requires sponsorship in", base.get("sponsorship")))):
        if not isinstance(value, dict):
            value = {home: value} if home else {}
        if label.startswith("Authorized"):
            value = {**{c.title(): a for c, a in parse_work_authorization(existing).items()
                        if c not in {str(k).strip().lower() for k in value}}, **value}
        for country, answer in value.items():
            answer = {True: "Yes", False: "No"}.get(answer) if isinstance(answer, bool) else _format_field("relocate", answer)
            if answer and re.fullmatch(r"[A-Za-z][A-Za-z .&-]{1,50}", str(country).strip()):
                countries[f"{label} {str(country).strip()}"] = answer

    lines = []

    def section(heading, rebuilt):
        body = [*(f"- {x}" for x in rebuilt), *_own_in_rebuilt(existing, heading, rebuilt)]
        if body:
            lines.extend([heading, *body])
    section(WORK_HEADING, [f"{k}: {v}" for k, v in countries.items()])
    section("## Verified profile facts", list(verified.values()))
    durations = []
    for skill, values in sorted(recorded.items()):
        if len(values) != 1:
            missing.append(f"Conflicting durations for {skill}. Confirm one value.")
            continue
        n = next(iter(values))
        if not re.fullmatch(r"[a-z0-9.+#/_ -]{1,60}", skill):
            continue
        line = f"{skill}: {_duration(n)}"
        _, parsed = parse_master_facts(line)
        if parsed.get(skill) == n:
            durations.append(line)
        else:
            missing.append(f"Review the experience duration for {skill}.")
    section("## Verified skill durations", durations)
    result = _with_own_sections("\n".join(prose).strip(), existing, base)
    rules = _section(existing, RULES_HEADING) or ["- " + rule for rule in ANSWER_RULES]
    tail = "\n".join([*lines, RULES_HEADING, *rules])
    if len(result) + len(tail) + 10 > MAX_DRAFT_CHARS:  # his own text comes before what a model added to it
        result = _with_own_sections("", existing, base)
    extra = _uncovered_details(result, profile, existing, brief, resume, additions, saved,
                               MAX_DRAFT_CHARS - len(result) - len(tail) - 10)
    result = "\n\n".join(p for p in (result, extra, tail) if p)
    facts_known = {k for k, v in base.items() if v not in (None, "", [], {})} | set(verified)
    listed = [s.strip() for s in str(base.get("skills") or "").split(",") if s.strip()]
    story_text = "\n".join([result.split(RULES_HEADING)[0], *(str(r.get("question")) for r in saved)])
    gaps = profile_gaps(facts_known, [s for s in listed if skill_key(s) not in recorded][:8], story_text, _waiting_questions())
    if "serving_notice" not in verified or verified["serving_notice"].endswith("No"):
        gaps = [g for g in gaps if "last working day" not in g]
    known = {re.sub(r"\W+", " ", _LABELS[k].lower()).strip() for k in verified}
    pending = []
    seen = set()
    for note in [*missing, *gaps[:16], *draft["missing_items"]]:
        key = re.sub(r"\W+", " ", note.lower()).strip()
        if key and key not in seen and key not in known:
            pending.append(note)
            seen.add(key)
    return {"master_prompt": result, "missing_items": pending[:MAX_MISSING_ITEMS]}


def _uncovered_details(result, profile, existing, brief, resume, additions, saved, budget):
    """Stored details the draft left out: resume lines with their job heading, owner notes and saved answers."""
    applicant = profile.get("applicant") or {}
    private = [str(v) for v in (applicant.get("email"), applicant.get("phone"),
                                (applicant.get("location") or {}).get("postal_code")) if v]
    words, numbers = set(_words(result)), _numbers(result)

    def usable(line):
        line = _PHONE.sub("", _EMAIL.sub("", line)).strip(" |,•")
        if len(_words(line)) < 2 or _PRIVATE_LINE.search(line) or any(p in line for p in private):
            return ""
        fields, years = parse_master_facts(line)
        return "" if years or fields.keys() & (_LABELS.keys() | _PROTECTED_CONTACT_FIELDS) else line

    details, heading, seen = [], "", set()
    notes = [line for line in _section(existing, RESUME_HEADING)] + str(brief or "").splitlines()
    manual = [line for h, lines in _sections(manual_part(existing)) for line in lines]
    for source in (manual, notes, _reflow(resume)):
        heading = ""
        for raw in source:
            line = usable(re.sub(r"\s+", " ", raw.strip()))
            if not line or line.startswith("#"):
                continue
            is_heading = bool(_DATED.search(line)) and len(line) < 140 and not line.startswith("- ")
            if is_heading:
                heading = line
            if line in seen or _covered(line, words, numbers):
                continue
            if heading and heading != line and heading not in seen:
                details.append(heading)
                seen.add(heading)
            details.append(line)
            seen.add(line)
    answers, keys = [], set()
    for row in [*saved, *(r for r in additions if not r.get("scope"))]:
        question, answer = str(row.get("question") or "").strip(), str(row.get("answer") or "").strip()
        if not question or not answer or skill_question(question) or month_skill(question):
            continue
        fields, _ = parse_master_facts(f"{question}: {answer}")
        line = f"- {question.rstrip('?:* ')}? {answer}"
        if fields or not usable(line) or question.lower() in keys:
            continue
        keys.add(question.lower())
        answers.append(line)
    for line in _section(existing, SAVED_HEADING):
        if line.startswith("- ") and line[2:].split("?")[0].lower() not in {k.rstrip("?:* ") for k in keys}:
            answers.append(line)

    parts = []
    for title, body in ((SAVED_HEADING, answers), (RESUME_HEADING, details)):
        kept, size = [], len(title) + 1
        for line in body:
            if size + len(line) + 1 > budget:
                break
            kept.append(line)
            size += len(line) + 1
        if kept:
            parts.append("\n".join([title, *kept]))
            budget -= size + 2
    return "\n\n".join(parts)
