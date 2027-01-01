"""Career-page form filler (career_apply.py): page regexes, facts about the candidate and field understanding.

Pure functions (unit tested). career_apply re-exports every name.
"""
from __future__ import annotations

import re
from master_profile_facts import answer_rules, apply_master_facts, effective_stored_rules
from screening_answers import BOOL_FIELDS, month_skill, skill_key, skill_question, skill_threshold, total_threshold, number


ALREADY_APPLIED_RX = re.compile(r"\b(?:you(?:'ve| have)? already applied|already applied to this (?:job|position|role)|"
                                r"application (?:was |has been )?already (?:submitted|received)|you applied (?:on|for this))\b", re.I)

APPLY_RX = re.compile(r"^(apply( now| here| today| manually| for (this |the )?(job|position|role|vacancy)| to (this |the )?(job|position|role|vacancy)| online| with resume)?|i'?m interested|"
                      r"start (your )?application|quick apply|easy apply(?: (?:to|for) .{1,200})?|apply on (the )?(company|employer)(?:'s)? (site|website)|external apply|apply externally)\W*$", re.I)
NEXT_RX = re.compile(r"^(next( step)?|continue( to (review|application|next step))?|save (and|&) (continue|next)|"
                     r"proceed( to (review|next step))?|review( (your )?application)?)\W*$", re.I)
SUBMIT_RX = re.compile(r"^(submit( (my |your )?application)?|send( (my |your )?application)?|apply( now)?|finish|"
                       r"complete( application)?|confirm( and submit)?)\W*$", re.I)
COOKIE_RX = re.compile(r"^(accept( all)?( cookies)?|allow all( cookies)?|i agree|agree|got it|ok(ay)?)\W*$", re.I)
SUCCESS_RX = re.compile(r"thanks for applying|thank you for (applying|your application)|"
                        r"\b(?:wir haben (?:deine|ihre) bewerbung (?:erfolgreich )?erhalten|"
                        r"(?:deine|ihre) bewerbung wurde erfolgreich (?:übermittelt|versendet))\b|"
                        r"(?:your )?application (?:has been |was |is )?(?:successfully )?(?:received|submitted|sent|complete(?:d)?)\b|"
                        r"(?:successfully applied|applied successfully)|(?:we(?:'ve| have)|has been) received your application|"
                        r"(?:you(?:'ve| have) (?:successfully )?applied|application (?:is )?under review)|your response has been recorded", re.I)
LOGIN_WALL_RX = re.compile(
    r"(?:sign|log)[ -]?in to (?:apply|continue|proceed|submit|start)|"
    r"create (?:an |your )?account (?:or sign[ -]?in )?to (?:apply|continue|proceed)|"
    r"(?:sign|log)[ -]?in or (?:create (?:an |your )?account|register) to (?:apply|continue)|"
    r"register to (?:apply|continue)|"
    r"you (?:must|need to) (?:be )?(?:logged|signed) ?in|"
    r"enter your e-?mail to (?:sign[ -]?in|log[ -]?in|continue|get a (?:code|link)|receive a (?:code|link))",
    re.I,
)
CLOSED_RX = re.compile(r"no longer (accepting|available|open|active)|not currently accepting applications|position (has been |is )?(filled|closed)|job (is |has been )?(closed|expired|removed)|"
                       r"this (job|position|role|posting) (is|has) (closed|expired|been (filled|removed))|(page|job) not found|"
                       r"(?:\b(?:http|error|status)\s*404\b|\b404\s*(?:error|not found|page not found)\b|\A\s*404\s*\Z)", re.I)
SUCCESS_URL_RX = re.compile(r"thank|confirm|success|submitted|applied|complete|formresponse", re.I)
# Hosted form builders: the form is the whole page and rarely repeats the job title (posts link straight to them).
FORM_HOST_RX = re.compile(r"^(forms\.gle|docs\.google\.com/forms|forms\.office\.com|[\w-]+\.typeform\.com|form\.jotform\.com|"
                          r"forms\.zohopublic\.\w+|tally\.so|airtable\.com/app\w+/shr|[\w-]+\.paperform\.co)", re.I)
GENDER_RX = re.compile(r"gender|\bsex\b", re.I)


def is_form_host(url: str) -> bool:
    return bool(FORM_HOST_RX.match(re.sub(r"^https?://(www\.)?", "", url or "")))


# ---------------------------------------------------------------- facts about the candidate
STOPWORDS = {"and", "the", "for", "with", "of", "in", "at", "a", "an", "to", "ii", "i", "iii", "-", "|", "/", "&"}


def title_matches(title: str, page_text: str, need: float = 0.5) -> bool:
    """Most core words of the job title appear on the page (guards against applying through a wrong or generic page)."""
    clean_title = re.sub(r"\b(walk[\s-]*in|urgent|hiring|immediate\s+opening|apply\s+now)\b", "", title, flags=re.I)
    clean_title = re.sub(r"(@|at)\s+[\w\s.-]+$", "", clean_title, flags=re.I)
    clean_title = re.sub(r"\([^)]*\)", "", clean_title)
    words = [w for w in re.findall(r"[a-z0-9+#.]+", norm(clean_title or title)) if w not in STOPWORDS and len(w) > 1]
    if not words:
        return True
    t = norm(page_text)
    return sum(1 for w in words if w in t) / len(words) >= need


def digits(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


def _as_dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def education_from_text(text) -> dict:
    """The resume import stores education as one line, e.g. "B.Tech Computer Science, VVP Institute, Solapur
    (2022-2025), CGPA 6.84". Split it into the fields the form filler uses."""
    s = " ".join(str(x) for x in text) if isinstance(text, list) else str(text or "")
    if not s.strip():
        return {}
    parts = [p.strip() for p in re.split(r",|\|", s) if p.strip()]
    years = re.findall(r"\b(?:19|20)\d{2}\b", s)
    gpa = re.search(r"(?:c?gpa|cpi|percentage)[:\s]*([\d.]+%?)", s, re.I)
    low = s.lower()
    level = ("Doctorate" if re.search(r"\bph\.?d", low) else
             "Master's" if re.search(r"\b(m\.?tech|m\.?e\b|m\.?sc|mca|mba|master)", low) else
             "Bachelor's" if re.search(r"\b(b\.?tech|b\.?e\b|b\.?sc|bca|bachelor|b\.?com)", low) else
             "Diploma" if "diploma" in low else "")
    uni = next((p for p in parts[1:] if re.search(r"institut|universit|college|iit|nit|school", p, re.I)),
               parts[1] if len(parts) > 1 else "")
    return {"highest_level": level, "degree": parts[0] if parts else "", "university": re.sub(r"\(.*?\)", "", uni).strip(),
            "graduation_year": years[-1] if years else "", "gpa": gpa.group(1) if gpa else ""}


DEGREE_ALIASES = [
    (r"\bb\.?\s?tech\b|bachelor of technology", ["B.Tech", "BTech", "B. Tech", "Bachelor of Technology"]),
    (r"\bb\.?\s?e\b\.?|bachelor of engineering", ["BE", "B.E", "B.E.", "Bachelor of Engineering"]),
    (r"\bm\.?\s?tech\b|master of technology", ["M.Tech", "MTech", "Master of Technology"]),
    (r"\bm\.?\s?e\b\.?|master of engineering", ["ME", "M.E", "Master of Engineering"]),
    (r"\bb\.?\s?sc\b|bachelor of science", ["B.Sc", "BSc", "Bachelor of Science"]),
    (r"\bm\.?\s?sc\b|master of science", ["M.Sc", "MSc", "Master of Science"]),
    (r"\bbca\b", ["BCA"]), (r"\bmca\b", ["MCA"]), (r"\bmba\b", ["MBA"]),
    (r"\bb\.?\s?com\b", ["B.Com", "BCom"]),
    (r"\bll\.?\s?b\.?\b|bachelor of laws", ["LLB", "LL.B.", "Bachelor of Laws"]),
    (r"\bll\.?\s?m\.?\b|master of laws", ["LLM", "LL.M.", "Master of Laws"]),
    (r"\bj\.?\s?d\.?\b|juris doctor", ["JD", "J.D.", "Juris Doctor"]),
    (r"\biti\b", ["ITI"]),
    (r"diploma", ["Diploma"]),
]


def degree_wants(degree: str) -> list:
    """Ways a form may list the candidate's degree: 'B.Tech Computer Science' -> ['B.Tech Computer Science', 'B.Tech', ...]."""
    out = [degree] if degree else []
    for rx, names in DEGREE_ALIASES:
        if re.search(rx, degree or "", re.I):
            out += names
            break
    return out


def branch_of(degree: str) -> str:
    """'B.Tech Computer Science' -> 'Computer Science'; 'Bachelor of Engineering (Computer)' -> 'Computer'.
    Returns '' when no recognized degree prefix matched, so a whole qualification name is never misreported as a major."""
    s = degree or ""
    matched = False
    for rx, _ in DEGREE_ALIASES:
        updated = re.sub(rx, " ", s, flags=re.I)
        if updated != s:
            matched = True
            s = updated
    if not matched:
        return ""
    s = re.sub(r"[()\[\],:|-]", " ", s)
    s = re.sub(r"^\s*(in|of)\b", " ", s.strip(), flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


def _wish(profile: dict, name: str):
    """A yes/no preference of the owner from `answer_rules` or `screening`; None when he never said."""
    for section in ("answer_rules", "screening"):
        said = norm(_as_dict(profile.get(section)).get(name))
        if said in ("true", "yes", "1", "on"):
            return True
        if said in ("false", "no", "0", "off"):
            return False
    return None


def facts(profile: dict, resume_text: str = "") -> dict:
    """Everything a form may ask for, taken from profile.yaml. Missing facts are simply absent (-> field unresolved)."""
    a = _as_dict(profile.get("applicant"))
    comp = _as_dict(profile.get("compensation"))
    exp = _as_dict(profile.get("experience"))
    loc = _as_dict(a.get("location"))
    edu = a.get("education")
    edu = edu if isinstance(edu, dict) else education_from_text(edu)
    _PLACEHOLDER_VALS = {
        "your name", "you@example.com", "+91xxxxxxxxxx", "https://linkedin.com/in/your-handle",
        "https://github.com/your-handle", "https://your-portfolio.com", "your company",
        "your college", "you@gmail.com",
    }

    def _real(v):
        return "" if str(v or "").strip().lower() in _PLACEHOLDER_VALS else v

    name = str(_real(a.get("name")) or "").strip()
    parts = name.split()
    f = {
        "name": name, "first": parts[0] if parts else "", "last": " ".join(parts[1:]) if len(parts) > 1 else "",
        "email": _real(a.get("email", "")), "phone": str(_real(a.get("phone", ""))), "linkedin": _real(a.get("linkedin", "")),
        "github": _real(a.get("github", "")), "portfolio": _real(a.get("portfolio") or a.get("website", "")),
        "city": loc.get("city") or a.get("current_location", ""),
        "state": loc.get("state", ""), "country": loc.get("country", ""), "postal_code": loc.get("postal_code", ""),
        "headline": a.get("headline", ""), "years": a.get("experience_years", ""),
        "relocate": str(a.get("willing_to_relocate", "")), "company": _real(exp.get("current_company", "")),
        "title": exp.get("current_title", ""), "expected_ctc": comp.get("expected_ctc_inr"),
        "current_ctc": comp.get("current_ctc_inr"), "current_fixed_ctc": comp.get("current_fixed_ctc_inr"), "min_ctc": comp.get("min_ctc_inr"),
        "notice_days": comp.get("notice_period_days"),
        "serving_notice": comp.get("serving_notice"),
        "last_working_day": comp.get("last_working_day"),
        "work_auth": a.get("work_authorization"),
        "sponsorship": a.get("requires_sponsorship"),
        "adult": a.get("at_least_18"),
        "employer_answers": a.get("employer_answers") or {},
        "degree_level": edu.get("highest_level", ""), "degree": edu.get("degree", ""), "university": _real(edu.get("university", "")),
        "grad_year": edu.get("graduation_year", ""), "gpa": edu.get("gpa", ""),
        "branch": edu.get("branch") or branch_of(edu.get("degree", "")), "gender": str(a.get("gender") or "").strip(),
        "disability": str(a.get("disability") or "").strip(), "veteran": str(a.get("veteran") or "").strip(),
        "resume_path": a.get("resume_path", ""), "cover_note": (a.get("cover_note") or "").strip(),
        "cover_note_custom": bool((a.get("cover_note") or "").strip()),
        "master_prompt": str(a.get("master_prompt") or "").strip(),
        "skills": ", ".join((profile.get("search") or {}).get("skills") or []), "resume_text": resume_text,
    }
    s = _as_dict(profile.get("screening"))
    # Prefer existing single-source profile facts, but accept screening aliases
    # for profiles imported from other clients.
    for fact_name, alias in (("years", "total_experience_years"), ("notice_days", "notice_period_days"),
                        ("company", "current_company"), ("title", "current_title"),
                        ("city", "current_location"), ("relocate", "willing_to_relocate"),
                        ("adult", "is_18_or_older")):
        if f.get(fact_name) in (None, ""):
            f[fact_name] = s.get(alias)
    f["preferred_locations"] = (profile.get("search") or {}).get("locations") or s.get("preferred_locations") or []
    search = _as_dict(profile.get("search"))
    f["job_types"] = search.get("job_types") or search.get("job_type") or []
    history = exp.get("history") or []
    f["past_employers"] = [entry.get("company") or entry.get("employer") or "" if isinstance(entry, dict) else entry
                           for entry in history if isinstance(entry, (dict, str))] if isinstance(history, list) else []
    f["skill_years"] = {skill_key(k): number(v, 50) for k, v in _as_dict(s.get("skill_years")).items()
                        if number(v, 50) is not None}
    for k in (*BOOL_FIELDS, "earliest_start_date", "work_mode", "willing_to_travel_percent",
              "nationality", "how_did_you_hear", "languages", "reason_for_change"):
        f[k] = s.get(k)
    f["driving_licence"] = s.get("driving_licence")
    apply_master_facts(f)
    # How the owner decided cases a fact alone does not settle, and what he wants done on employer sites. Missing = he is asked.
    f["answer_rules"] = answer_rules(profile)
    stored = effective_stored_rules(profile)
    f["past_employers"] = [*f["past_employers"], *(x for x in f.get("employers_named") or [] if x not in f["past_employers"])]
    # His own text says that he worked for no employer before, and it names no job at all: then no list is missing.
    f["worked_nowhere"] = f["answer_rules"].get("worked_at_company_before") is False and "worked_at_company_before" not in stored and not f["past_employers"] and not f.get("company")
    f["asked_each_time"] = {rule for rule in ("fixed_term_contract", "night_or_overseas_shift") if rule in stored and rule not in f["answer_rules"]}
    for choice in ("replace_old_resume", "follow_company"):
        wish = f["answer_rules"].get(choice)
        f[choice] = wish if wish is not None else _wish(profile, choice)
    if not f["cover_note"] and name:
        bits = [f"Hello, I am {name}" + (f", a {f['headline']}" if f["headline"] else "") +
                (f" with {f['years']} years of experience" if f["years"] else "") + "."]
        if f["skills"]:
            bits.append(f"My skills include {f['skills']}.")
        bits.append("I would be glad to contribute to your team. My resume is attached.")
        f["cover_note"] = " ".join(bits)
    return f


# ---------------------------------------------------------------- field understanding (pure functions: unit tested)
def norm(s) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower()).strip()


def blob(d: dict) -> str:
    return norm(" ".join([d.get("label", ""), d.get("name", ""), d.get("id", ""),
                          str(d.get("autocomplete") or "")]))


def has_calling_code_autocomplete(d: dict) -> bool:
    return str(d.get("autocomplete") or "").lower().split()[-1:] == ["tel-country-code"]


SKILL_EXP_RX = re.compile(r"(experience|exp\.?) (?:do you have )?(with|in|using|on|(?:of )?working (?:with|on))\s+(?!total\b|overall\b|relevant\b|work\b|professional\b|the industry|years?\b|yrs?\b|months?\b)\w|"
                          r"years? of (?!total\b|overall\b|relevant\b|work\b|professional\b|related\b|industry\b|experience\b|exp\b)[a-z+#.\\-]+(?: [a-z+#.\\-]+)? (experience|exp)\b", re.I)
SALARY_INTENTS = {"expected_ctc", "current_ctc", "min_ctc"}
CAPTCHA_RX = re.compile(
    r"captcha|\banti[- ]?bot\b|\bspam\s+check\b|\bhuman\s+(?:verification|check)\b|"
    r"\bprove\s+you(?:'re|\s+are)\s+human\b|"
    r"\b(?:type|enter|re-?enter)\s+(?:the\s+)?(?:characters|text|code|letters|numbers|digits|words)\s+(?:shown|above|below|in\s+the\s+image)\b|"
    r"\bimage\s+verification\b|"
    r"\bwhat\s+is\s+\d+\s*[+\-*/x×]\s*\d+\s*\?|"
    r"^\s*\d+\s*[+\-*/x×]\s*\d+\s*=\s*\??\s*$",
    re.I,
)
_SECURITY_CHECK_RX = re.compile(r"\bsecurity\s+check\b", re.I)
_SECURITY_CHECK_CONTEXT_RX = re.compile(
    r"\b(?:background|pre[- ]?employment|employment|criminal|reference|security\s+(?:check\s+(?:\(sc\)\s+)?)?clearance|"
    r"vetting|screening|undergo|consent|willing\s+to|agree\s+to|authori[sz]e)\b",
    re.I,
)


def is_captcha_text(text) -> bool:
    """True when a field label/name/id clearly names a captcha or arithmetic puzzle box."""
    s = str(text or "")
    if CAPTCHA_RX.search(s):
        return True
    return bool(_SECURITY_CHECK_RX.search(s) and not _SECURITY_CHECK_CONTEXT_RX.search(s))


NO_LLM = {"captcha", "first", "last", "name", "middle", "email", "phone", "linkedin", "github", *SALARY_INTENTS, "notice", "grad_year",
          "gpa", "state", "country", "city", "postal_code", "current_company", "current_title", "university", "degree", "degree_level", "branch",
          "work_auth", "sponsorship", "adult", "prev_employee", "relocate", "hear", "years", "skill_years",
          "preferred_locations", "can_join_immediately", "notice_negotiable", "serving_notice", "last_working_day", "earliest_start_date",
          "work_mode", "willing_to_travel_percent", "shift_ok", "night_shift_ok", "nationality",
          "languages", "reason_for_change", "has_valid_passport", "relocate_and_shifts", "full_time_interest", "language_skill", "f2f_interview", "based_in"}

SHIFT_WORK = (r"shifts\b|(?:rotational|rotating|flexible|night|day|evening|general|uk|us|late|early|morning|afternoon) shift\b"
              r"|\bshift (?:timings?|hours|schedules?|work|basis|patterns?|duty|duties)\b|\bwork(?:ing)? (?:in )?(?:a |the )?shift\b")
SHIFT_WORK_RX = re.compile(SHIFT_WORK)
RELOCATE_RX = re.compile(r"relocat|\bshift(?:ing)? (?:to|your base|base|location)\b")

SCREENING_BOOLEAN_INTENTS = {"can_join_immediately", "notice_negotiable", "shift_ok", "night_shift_ok",
                             "has_valid_passport", "adult", "prev_employee", "relocate", "full_time_interest", "f2f_interview"}
# "a current employee" means of the hiring company; "currently employed" only counts with a named employer, since
# "Are you currently employed?" asks about employment anywhere.
CURRENT_EMPLOYMENT_RX = re.compile(r"\bcurrent(?:ly)?\s+(?:an?\s+)?employee\b|"
                                   r"\bcurrent(?:ly)?\s+(?:employed|working)\s+(?:for|at|by|with)\b")
SCREENING_RULES = [
    ("prev_employee", CURRENT_EMPLOYMENT_RX),
    ("f2f_interview", re.compile(
        r"\b(?:f2f|face[\s-]to[\s-]face|in[\s-]person)\b.{0,40}\b(?:interview|discussion|round|meeting)\b|"
        r"\b(?:interview|discussion|round|meeting)\b.{0,30}\b(?:f2f|face[\s-]to[\s-]face|in[\s-]person)\b")),
    ("language_skill", re.compile(r"\blanguage (?:skills?|proficiency|level)\s*[(（]\s*[\w -]+|"
                                  r"\b(?:proficiency|fluency|skill level) (?:in|of) [\w -]+")),
    ("full_time_interest", re.compile(
        r"\b(?:interested in (?:a )?full[- ]time (?:employment|contract|position|role|job)\b|"
        r"full[- ]time (?:employment )?contract\s*\(not b2b\))")),
    ("nationality", re.compile(r"\bnationality\b")),
    ("preferred_locations", re.compile(r"\b(?:prefer(?:red)?|desired|target) (?:work |job )?(?:locations?|cities|city)\b")),
    ("notice_negotiable", re.compile(r"notice(?: period)?.{0,30}negotiab|negotiab.{0,20}notice")),
    ("last_working_day", re.compile(r"^(?:(?:what is|what was|when is|when was) (?:your )?)?last working (?:day|date)[? :*]*$")),
    ("can_join_immediately", re.compile(r"(?:can|could|able to|available to|ready to|willing to|i can) .{0,15}(?:join|start)(?: work)? (?:immediately|right away)|immediate joiner")),
    ("earliest_start_date", re.compile(r"(?:earliest|available|preferred|expected|potential|desired) (?:start|joining) date|(?:date|day) (?:can|could) you (?:start|join)|(?:joining|start) date")),
    ("work_mode", re.compile(r"(?:prefer(?:red)?|desired|what).{0,20}(?:work mode|work arrangement|working model|work setup|work location type)|\bwork mode\b")),
    ("willing_to_travel_percent", re.compile(r"(?:percent(?:age)?|%|how much).{0,45}travel|travel.{0,45}(?:percent(?:age)?|%)")),
    ("night_shift_ok", re.compile(r"(?:willing|able|available|comfortable|okay|can you|i can|i am).{0,45}night shifts?")),
    # Shift WORK only: "willing to shift to Hyderabad" is a relocation question (the relocate rule below).
    ("shift_ok", re.compile(r"(?:willing|able|available|comfortable|okay|can you|i can|i am).{0,45}(?:" + SHIFT_WORK + ")")),
    ("has_valid_passport", re.compile(r"^(?:do you have|have you got|do you hold|i have|i hold|valid passport(?: available)?)\s*(?:a )?(?:valid passport)?[? *]*$")),
    ("languages", re.compile(r"languages? (?:spoken|known|you speak|proficienc(?:y|ies))|(?:what|which) languages|^languages?$")),
    ("reason_for_change", re.compile(r"reason (?:for|of) (?:a )?(?:job |career )?change|why (?:are you|do you want to) (?:leav|chang|switch|looking for a change)")),
]


DEMOGRAPHIC_RX = re.compile(r"gender|\bsex\b|\brace\b|racial|ethnic|veteran|disabilit|sexual orientation|pronoun|religio|caste|marital|"
                            r"date of birth|\bdob\b|\bage\b|nationality|citizenship status|transgender", re.I)
# A refusal to tell something about oneself. "I do not wish to relocate" and "I decline night shifts" are answers, not refusals.
_TELL = r"(?:say|answer|disclose|identify|self[- ]?identify|specify|state|share|provide|respond|reply|report|tell)\b"
DECLINE_RX = re.compile(
    r"(?:\bdeclin(?:e|es|ed)|\bprefer not|\b(?:do not|don['’]?t) (?:wish|want)|\bnot (?:wish|want)|\brather not|\b(?:choose|chose) not)(?:[ -]to)?[ -]" + _TELL
    + r"|\bnot to " + _TELL + r"|(?:\bdecline[ds]?|\bprefer not(?: to)?|\brather not)\W*$|\bno response\b|\bnot specified\b|\bundisclosed\b", re.I)
MARKETING_RX = re.compile(r"newsletter|marketing|promotion|subscribe|sms|text messages|talent (community|network|pool)|"
                          r"future (opportunit|roles|openings|positions)|job alerts?|keep me (posted|updated)|stay in touch|updates|"
                          r"follow (?:this |the )?company|follow[-_ ]company", re.I)
DATA_CONSENT_RX = re.compile(r"privacy|terms|\bgdpr\b|data (processing|protection)|"
                             r"(?:store and )?process my (?:personal )?data|"
                             r"(?:processing|storage) of my (?:personal )?data", re.I)
CONSENT_RX = re.compile(r"agree|consent|acknowledg|certif|accurate|true and (correct|complete)|read and understood|"
                        r"gdpr|policy|i confirm|i declare|authori[sz]e|" + DATA_CONSENT_RX.pattern, re.I)

# "privacy notice", "cookie notice"...: a legal notice, never a notice period.
LEGAL_NOTICE_RX = re.compile(r"\b(?:privacy|data[\s-]+protection|recruitment|candidate|legal|cookie|copyright|disclaimer|terms)\s+notices?\b")

# Ordered rules: first match wins. Intent names are consumed by value_for().
PHONE_CODE_RX = re.compile(r"(?:phone|mobile|telephone|cell)(?:[\s_-]*(?:number|no))?[\s_-]*country[\s_-]*code|"
                           r"country[\s_-]*calling[\s_-]*code|"
                           r"\b(?:dial(?:ling|ing)? code|calling code|indicatif|(?:länder|landes)?vorwahl|"
                           r"c[oó]digo (?:de|do) pa[ií]s|c[oó]digo telef[oó]nico|prefisso(?: internazionale| telefonico)?|"
                           r"landnummer|landcode)\b|国番号|國碼|国家区号|國家區號")
# Questions about other people: no fact about the candidate answers them ("first degree/blood relatives", "family members").
_RELATIVES_RX = re.compile(r"\brelatives?\b|\bblood relat|\bfamily members?\b|\bnext of kin\b|\bin-laws?\b")
# "To what degree", "degree of comfort", "first degree relation": a measure, not an education.
_NOT_EDUCATION_RX = re.compile(r"\bto (?:what|which|any|some) degree\b|\b(?:first|second|third|1st|2nd|3rd)[ -]degree (?:relat|cousin|connection|kin)\w*|"
                               r"\bdegree of (?:relat\w*|kinship|travel\w*|comfort|confidence|familiarity|fluency|proficiency|expertise|experience|"
                               r"knowledge|interest|autonomy|flexibility|involvement|responsibility)\b|\bof course\b")
_MIN_SALARY = r"(?:min(?:imum)?\.?|lowest)"
ADULT_RX = re.compile(r"(at least|over|above) (the age of )?18|18 years|legal age|\b18 ?(\+|(or|and) (older|over|above)\b)")
_ADULT_PHRASE_RX = re.compile(r"\b18\b(?: years?)?(?: old| of age)?(?: ?\+| (?:or|and) (?:older|over|above|up)\b)?(?: years?)?(?: old| of age)?")
_MORE_THAN_ADULT_RX = re.compile(r"\b(?:and|but|with|under|below|younger|less than|not|no|until|when|gender|race|disabilit\w*|veteran|nationality|"
                                 r"consent|agree|accept|authori[sz]\w*|eligible|sponsor\w*|visa|citizen\w*|licen[cs]\w*|relocat\w*|convict\w*)\b|&")


def adult_only(label: str) -> bool:
    """The question asks for adulthood and nothing else: "over 18 and authorized to work in the US" is two questions, and
    "under 18" is the opposite one. The profile's 18+ fact answers neither."""
    return not _MORE_THAN_ADULT_RX.search(_ADULT_PHRASE_RX.sub(" ", norm(label)))


RULES = [
    ("demographic", DEMOGRAPHIC_RX),
    ("resume", re.compile(r"resume|\bcv\b|curriculum")),
    ("cover_file", re.compile(r"cover[ _-]?letter.*(upload|file|attach)|(upload|file|attach).*cover[ _-]?letter")),
    ("first", re.compile(r"first[\s_-]*name|given[\s_-]*name|\bfname\b|forename")),
    ("last", re.compile(r"last[\s_-]*name|sur[\s_-]*name|family[\s_-]*name|\blname\b")),
    ("email", re.compile(r"e-?mail")),
    ("linkedin", re.compile(r"linked ?in")),
    ("github", re.compile(r"git ?hub")),
    ("website", re.compile(r"portfolio|personal (site|website)|website|\burl\b|\blink\b")),
    ("phone", re.compile(r"phone|mobile|contact (number|no)|whats ?app|\btel\b|cell|" + PHONE_CODE_RX.pattern)),
    ("current_company", re.compile(r"current (company|employer|organi[sz]ation)|present (company|employer)|employer name|company name")),
    ("current_title", re.compile(r"current (job )?(title|role|position|designation)|present (title|role|designation)|job title|designation")),
    # before expected_ctc: "minimum expected salary" asks for the floor, not the expectation
    ("min_ctc", re.compile(r"\b" + _MIN_SALARY + r"\s+(?:\w+\s+){0,2}(?:ctc|salary|compensation|pay)\b")),
    ("expected_ctc", re.compile(r"expected (\w+ ){0,2}(ctc|salary|compensation|pay)|salary expectation|desired (\w+ ){0,2}(salary|ctc|compensation|pay)|expected annual|ctc expectation")),
    ("current_ctc", re.compile(r"current (\w+ ){0,2}(ctc|salary|compensation|pay)|present (ctc|salary)|last drawn|current annual")),
    # "available to start" counts only as a when-question: "are you available to start at 2 PM?" is not a notice period.
    ("notice", re.compile(r"notice|how soon|earliest (start|join)|availability to (start|join)|when can you (start|join)|"
                          r"when (are|will|would) you (be )?available to (start|join)|"
                          # B49 (job 901): a joining time counted in days is the notice period.
                          r"available to join \(?(in )?days?\b|joining (time|period)\b.{0,12}\bdays?\b|"
                          r"\b(number of )?days? (required|needed) to join\b|in how many days (can|will|would) you join")),
    ("years", re.compile(r"(total|overall|relevant|years of|how many years).*(experience|exp)|experience.*(years|yrs)|\byears of exp")),
    ("work_auth", re.compile(r"(legally |currently )?(authori[sz]ed|eligible|permitted|right|allowed) to work|work (permit|authori[sz]ation)|work in (india|the country)")),
    ("sponsorship", re.compile(r"sponsor|visa")),
    ("relocate", RELOCATE_RX),
    ("adult", ADULT_RX),
    ("prev_employee", re.compile(r"(previously|ever|formerly) (been )?(employed|worked)(?! (?:as|in|on|inside|within) (?!.*\b(?:our|us|here|this|company|group)\b))|worked (for|at|with) us|former employee|"
                                r"\bhave you (been )?(worked|employed) (for|at|by) .{1,80}\b(in the past|before|previously)\b|\bex[- ][\w&. -]{2,40} employee\b")),
    ("hear", re.compile(r"how did you (first )?(hear|find|learn|discover|come (across|to know)|get to know)|(application|referral|job) source\b|where did you (hear|find)|source of|referr?ed by|referral")),
    ("degree_level", re.compile(r"highest (level of )?(education|qualification|degree)|education level|qualification")),
    ("branch", re.compile(r"\bbranch\b|speciali[sz]ation|\bstream\b|\bmajor\b|field of study|discipline")),
    ("degree", re.compile(r"degree|course")),
    ("university", re.compile(r"universit|college|school|institut")),
    ("grad_year", re.compile(r"graduat|passing year|year of (passing|completion)")),
    ("gpa", re.compile(r"gpa|cgpa|percentage|grade")),
    ("postal_code", re.compile(r"\b(?:postal|zip|pin|eir|post)[\s_-]*code\b|\bpincode\b|\bpostcode\b")),
    ("state", re.compile(r"\bstate\b|province")),
    ("country", re.compile(r"country|\b(?:pays|land|pa[ií]s|paese|nation)\b|"
                           r"(?:^|\s)(?:国|國|国名|國名|国家|國家|国家/地区|國家/地區)(?=$|[\s*：:|])")),
    ("city", re.compile(r"\bcity\b|current location|location|where are you (based|located)|residence(?! (?:permit|card|title|status|certificate))|town")),
    ("name", re.compile(r"full[\s_-]*name|your name|candidate name|applicant name|^name\b|\bname\b(?!.*(company|employer|school|college|universit|reference|referr))")),
    ("skills", re.compile(r"skills|technolog|tools|tech stack")),
    ("cover", re.compile(r"cover ?letter|why .*(join|interested|want|apply|this role|us)|motivat|tell us about yourself|about yourself|additional information|anything else|message to|note to")),
]


_FILE_DOC_RULES = [
    ("kyc", re.compile(r"\b(?:pan\s*card|aadha?ar|passport(?!\s*(?:size\s*)?photo)|form[\s_-]*16|\buan\b|cancelled\s+cheque|bank\s+(?:details|statement|passbook))\b", re.I)),
    ("payslips", re.compile(r"\b(?:pay\s*slips?|salary\s*slips?|pay\s*stubs?)\b", re.I)),
    ("offer_letter", re.compile(r"\b(?:offer|appointment|appraisal|hike|increment)\s+letter\b", re.I)),
    ("relieving_letter", re.compile(r"\b(?:relieving|experience)\s+letter\b", re.I)),
    ("photo", re.compile(r"\b(?:passport[\s_-]*size\s+photo|headshot|candidate\s+photo|profile\s+photo|upload\s+photo|your\s+photo)\b", re.I)),
    ("certifications", re.compile(r"\b(?:certifications?|certificates?)\b", re.I)),
    ("degree", re.compile(r"\b(?:degree|mark\s*sheets?|transcripts?|provisional\s+certificate|diploma)\b", re.I)),
    ("portfolio", re.compile(r"\b(?:portfolio|case\s+study|architecture\s+(?:pdf|doc))\b", re.I)),
    ("cover_letter", re.compile(r"\bcover[\s_-]*letter\b", re.I)),
]


# The names of the two documents in every language the forms are read in, written without accents. The name decides, not
# the wording around it: "Lebenslauf", "Ihr Lebenslauf (PDF)", "Sube tu currículum vitae".
_RESUME_DOC = (r"resume|\bcv\b|\bcurricul(?:um|o|os)\b|\bvitae\b|\bbio[ -]?data\b|lebenslauf|hoja de vida|zyciorys|zivotopis|\bozgecmis\b|"
               r"बायोडाटा|बायोडेटा|रिज्यूमे|रेज़्यूमे|履歴書|職務経歴書|レジュメ|简历|簡歷|履歷|이력서|резюме")
_COVER_DOC = (r"cover\s*letter|covering\s*letter|motivation(?:al)? letter|motivationsschreiben|anschreiben|bewerbungsschreiben|lettre de motivation|"
              r"carta de (?:presentacion|motivacion|apresentacao|motivacao)|lettera (?:di (?:presentazione|motivazione)|motivazionale)|"
              r"motivatiebrief|sollicitatiebrief|list motywacyjny|कवर लेटर|आवरण पत्र")
_OTHER_DOC = (r"zeugnis|\bausweis|personalausweis|reisepass|passeport|pasaporte|passaporte|paszport|paspoort|certificad|certificat[is]?\b|certificaz|certyfikat|"
              r"swiadectw|\bfotos?\b|bewerbungsfoto|fotografia|lichtbild|\bdiplom")


def _without_accents(text: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", text.replace("ł", "l").replace("ı", "i")) if not unicodedata.combining(c))


def file_doc_intent(label: str) -> str:
    """Classify a file-upload control into a Document Vault type (or 'kyc' / ''). Never called on text fields."""
    text = str(label or "")
    for name, rx in _FILE_DOC_RULES:
        if rx.search(text):
            return name
    return ""


def _relocate_and_shifts(label: str) -> bool:
    """One yes/no that asks about moving AND shift work: neither profile fact answers it alone (a saved answer can)."""
    return bool(RELOCATE_RX.search(label) and SHIFT_WORK_RX.search(label))


def _screening_intent(label: str, boolean_only: bool = False) -> str | None:
    sentences = re.split(r"(?<=[.!?])\s+", label.rstrip(" *"))
    asking_clause = next((part for part in reversed(sentences) if part.endswith("?")), sentences[-1])
    for name, rx in SCREENING_RULES:
        if boolean_only and name not in SCREENING_BOOLEAN_INTENTS:
            continue
        if name == "full_time_interest" and re.search(
            r"\b(?:visa (?:sponsorship|status)|(?:need|require|hold|have) a visa|sponsor(?:ship|ed)?|"
            r"work (?:visa|permit|authori[sz]ation)|permit to work|authori[sz]ed to work|eligible to work)\b",
            asking_clause,
        ):
            continue
        if rx.search(asking_clause if name == "full_time_interest" else label):
            return name
    return None


def intent(d: dict) -> str | None:
    if d.get("kind") not in ("file", "checkbox") and has_calling_code_autocomplete(d):
        return "phone"
    b = blob(d)
    if d.get("kind") == "file":
        # A file field is not a general text question. In particular, a resume must not
        # be attached to a cover letter, identity document or unrelated attachment slot.
        raw = " ".join(str(d.get(k) or "") for k in ("label", "name", "id"))
        b = norm(re.sub(r"([a-z])([A-Z])", r"\1 \2", raw).replace("_", " ").replace("-", " "))
        b = f"{_without_accents(b)} {b}"  # both spellings: in Hindi a "mark" is part of the letter
        if re.search(rf"(?:{_RESUME_DOC})\s*(?:\(.{{0,20}}\)\s*)?(?:and|&|\+|,|/|und|sowie|et|y|e|en|i|oraz|और)\s*(?:an? |your |ihr |votre |tu |su |il tuo )?(?:{_COVER_DOC})", b):
            return "resume"  # one slot for both documents
        if re.search(_COVER_DOC, b):
            return "cover_file"
        if re.search(r"\b(?:passport|identity|certificate|transcript|photograph|photo|portfolio)\b|" + _OTHER_DOC, b):
            return None
        return "resume" if re.search(_RESUME_DOC, b) else None
    if d.get("kind") == "checkbox":
        if re.fullmatch(r"send (?:emails?|sms messages?|whatsapp(?: messages?)?)", norm(d.get("label")).strip("* ")):
            return "marketing"
        if MARKETING_RX.search(b):
            return "marketing"
        if CONSENT_RX.search(b):
            return "consent"
        label = norm(d.get("label"))
        if _relocate_and_shifts(label):
            return "relocate_and_shifts"
        return _screening_intent(label, boolean_only=True)
    label = norm(d.get("label") or d.get("name"))
    if is_captcha_text(b) or is_captcha_text(label):
        return "captcha"
    german_field = re.fullmatch(r"(verfügbar ab|gehaltsvorstellung)\s*\*?\s*(?:\(erforderlich\))?", label.split("|")[0].strip())
    if german_field:
        return "earliest_start_date" if german_field[1] == "verfügbar ab" else "expected_ctc"
    if d.get("kind") == "text":
        from question_english import field_intent
        localized = field_intent(label)
        if localized in {"name", "first", "last", "email", "phone"}:
            return localized
    if d.get("kind") == "text" and (re.search(r"\bmiddle[\s_-]*(?:name|initial)s?\b", b)
                                    or "additional-name" in str(d.get("autocomplete") or "").lower().split()):
        return "middle"  # optional: leave blank; required: ask instead of inventing a name
    if re.search(r"\b(?:security|verification|one[- ]time|access)\s+pin\b", label):
        return None
    if re.fullmatch(r"zip\s*[:*]?", label):
        return "postal_code"
    # A request for an example is a writing task, even if it says "experience with AWS".
    if (re.match(r"^(?:please )?(?:briefly )?(?:describe|explain|outline|summari[sz]e|tell us about) your (?:own )?"
                 r"(?:(?:(?:work|professional|hands.on|practical|relevant) )*(?:experience|knowledge) (?:with|in|on|using|of) |current (?:role|job|position)\b)", label)
            and not re.search(r"\b(?:years?|yrs?|months?|duration|how long)\b", label)):
        return None
    if total_threshold(label) or re.fullmatch(r"(?:what is your )?(?:total|overall)(?: work| professional)? experience \(?(?:in )?months?\)?[?* ]*", label):
        return "years"
    if skill_question(label) or month_skill(label) or skill_threshold(label) or SKILL_EXP_RX.search(label):
        return "skill_years"
    if _relocate_and_shifts(label):
        return "relocate_and_shifts"
    # These specific questions must beat generic demographic, date and location
    # rules, but not reinterpret unrelated compound legal/consent questions.
    if ADULT_RX.search(label) and (
        re.search(r"^(?:are you|i am|i confirm|you are|do you confirm)\b", label)
        or re.search(r"[.?!]\s*(?:are you|do you confirm)\b", label)
    ) and adult_only(label):
        return "adult"  # "18 years of age" is not a question about the exact age
    if re.search(r"\b(?:require|need)\b.{0,40}\bsponsor\w* to work in\b", label):
        return "sponsorship"
    if (re.search(r"\bstart date\b", label) and re.search(r"\b(?:previous|last|recent|current) (?:job|role|position|employe\w*|company)\b|"
                                                          r"\b(?:employment|education|school|degree|university|college|course)\b", label)
            and not re.search(r"\b(?:earliest|available|preferred|expected|desired)\b", label)):
        return None  # a date from the work or study history, not when the candidate can start
    screening = _screening_intent(label)
    if screening is not None:
        return screening
    b_no_legal = LEGAL_NOTICE_RX.sub(" ", b)
    has_notice_period = any(rx.search(b_no_legal) for n, rx in RULES if n == "notice")
    if LEGAL_NOTICE_RX.search(b) and CONSENT_RX.search(b) and not has_notice_period:
        return "consent"
    about_relatives = bool(_RELATIVES_RX.search(label))
    for name, rx in RULES:
        if name != "demographic" and about_relatives:
            return None
        target = b_no_legal if name == "notice" else _NOT_EDUCATION_RX.sub(" ", b) if name == "degree" else b
        if name == "email" and d.get("type") == "email":
            return name
        if rx.search(target):
            return name
    if d.get("type") == "email":
        return "email"
    if d.get("type") == "tel":
        return "phone"
    return None


def parse_days(text: str):
    t = norm(text)
    if re.search(r"immediate|asap|right away|now\b|no notice", t):
        return 0
    m = re.search(r"(\d+(?:\.\d+)?)\s*(day|week|month|mo\b|yr|year)", t)
    if not m:
        m2 = re.fullmatch(r"\D*(\d+)\D*", t)
        # "3 Monate": a unit this table does not know is not a number of days.
        known = r"(?:notice|period|official|serving|within|less|fewer|more|than|up|to|over|under|above|below|or|and|max|maximum|about|approx)"
        return int(m2.group(1)) if m2 and not re.search(r"[^\W\d_]", re.sub(rf"\b{known}\b", "", t)) else None
    n, unit = float(m.group(1)), m.group(2)
    return n * {"day": 1, "week": 7, "month": 30, "mo": 30, "yr": 365, "year": 365}[unit]


def parse_years_range(text: str):
    t = norm(text)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)", t)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r"(?:more than|over|above|>)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*\+", t)
    if m:
        return float(m.group(1) or m.group(2)), 99.0
    m = re.search(r"(?:less than|under|below|<)\s*(\d+(?:\.\d+)?)", t)
    if m:
        return 0.0, float(m.group(1))
    m = re.fullmatch(r"\D*(\d+(?:\.\d+)?)\D*", t)
    if m:
        return float(m.group(1)), float(m.group(1))
    return None


_FOREIGN_CURRENCY_RX = re.compile(
    r"\b(?:eur|cad|aud|sgd|aed|jpy|chf|nzd|hkd|sek|nok|dkk|pln|zar|myr|cny|rmb|krw|brl|mxn|"
    r"dollar|dollars|euro|euros|pound|pounds|yen|dirham|dirhams|ringgit|franc|francs)\b|usd|gbp|[$€£¥]"
)
# Whole words only ("workplace", "placement", "lack", "inrush" are not rupee signs); digits may touch them ("12LPA").
_LAKH_UNIT_RX = re.compile(r"(?<![a-z])(?:lpa|lakhs?|lacs?)(?![a-z])")
_EXPLICIT_INR_UNIT_RX = re.compile(r"(?<![a-z])(?:lpa|lakhs?|lacs?|inr|rupees?)(?![a-z])|\brs(?:\b|\.(?=\s*\d|\s|$))|₹")
_TIME_UNIT_RX = re.compile(r"month|annum|annual|yearly|per year|p\.a")
_UNSUPPORTED_SALARY_UNIT_RX = re.compile(
    r"\b(?:hour(?:s|ly)?|hrs?|daily|days?|(?:bi)?week(?:s|ly)?|wks?|fortnight(?:s|ly)?|quarter(?:s|ly)?|"
    r"shifts?|diem|bi[- ]?monthly|semi[- ]?(?:monthly|annually|annual)|half[- ]?yearly|"
    r"hundreds?|thousands?|millions?|billions?|crores?|percent(?:age)?|p\.?[hdw]|qtr)\b|%"
    r"|(?<![a-z])(?:cr|k|m|mn|bn)\b|(?<![\w,])(?:10{2,}|000)s?\b"
    r"|/\s*[hdw]\b|\bper\s+(?!(?:annum|year|month)\b)\w+"
)
_PLAIN_SALARY_RX = re.compile(
    rf"\b(?:(?:current|present|last drawn|existing|expected|desired|target|{_MIN_SALARY})\s+"
    r"(?:\w+\s+){0,2}(?:ctc|salary|compensation|pay)|(?:ctc|salary)\s+expectations?)\b"
)
_NON_INDIA_COUNTRY_RX = re.compile(
    r"\b(?:u\.?s\.?a?\.?|united states(?: of america)?|u\.?k\.?|united kingdom|great britain|england|scotland|"
    r"canada|germany|france|australia|singapore|japan|netherlands|ireland|switzerland|sweden|norway|denmark|"
    r"finland|spain|italy|portugal|poland|belgium|austria|new zealand|hong kong|south korea|china|taiwan|"
    r"uae|united arab emirates|dubai|saudi arabia|qatar|malaysia|indonesia|philippines|thailand|vietnam|"
    r"brazil|mexico|israel|south africa)\b"
)


def money(value, label: str, job: dict | None = None, location: str = "", country: str = "", page_text: str = ""):
    """INR amount formatted the way the question asks (LPA / monthly / plain rupees). None when the currency is not INR."""
    import math
    if value in (None, ""):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v < 0:
        return None
    b = norm(label)
    if _FOREIGN_CURRENCY_RX.search(b) or _UNSUPPORTED_SALARY_UNIT_RX.search(b):
        return None
    if "month" in b and (_LAKH_UNIT_RX.search(b) or re.search(r"annum|annual|year|p\.a", b)):
        return None
    job_d = job if isinstance(job, dict) else {}
    loc_text = norm(" ".join(str(x or "") for x in (job_d.get("location"), job_d.get("country"), location, country)))
    country_text = norm(country or job_d.get("country") or "")
    page_norm = norm(page_text or job_d.get("page_text") or job_d.get("description") or "")
    explicit_inr = bool(_EXPLICIT_INR_UNIT_RX.search(b))
    time_unit = bool(_TIME_UNIT_RX.search(b))
    foreign_posting = (bool(country_text and not re.search(r"\bindia\b", country_text))
                       or (bool(_NON_INDIA_COUNTRY_RX.search(loc_text)) and not re.search(r"\bindia\b", loc_text))
                       or bool(_FOREIGN_CURRENCY_RX.search(page_norm)))
    if not explicit_inr:
        if time_unit:
            if foreign_posting:
                return None
        else:
            if not _PLAIN_SALARY_RX.search(b) or foreign_posting:
                return None
            if not (re.search(r"\bindia\b", loc_text) or _EXPLICIT_INR_UNIT_RX.search(page_norm)):
                return None  # unitless question without an India/INR signal: do not guess
    if _LAKH_UNIT_RX.search(b):
        x = v / 100000
        return str(int(x)) if x == int(x) else f"{x:.1f}"
    if "month" in b:
        return str(int(v / 12))
    return str(int(v))


