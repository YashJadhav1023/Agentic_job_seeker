"""job-hub composer: read a job description, match it to the resume, write a professional application email.

Deterministic on purpose: every claim in the email is lifted from the resume (bullets are quoted from the PDF text)
or from profile.yaml, so it cannot invent experience. An optional local LLM (Ollama) may polish the wording, but its
output is discarded unless it adds no new numbers, links or addresses (see `polish`).
The resume PDF is always attached by core.send_via_gmail.
"""
import json, re, subprocess
from functools import lru_cache
from pathlib import Path

# canonical skill -> regex of spellings. Used on both the resume and the JD.
SKILLS = {
    "Kubernetes": r"kubernetes|\bk8s\b|\baks\b|\beks\b|\bgke\b", "Docker": r"docker|container(?:s|ization|isation)?",
    "Terraform": r"terraform|\bopentofu\b", "Ansible": r"ansible", "Helm": r"\bhelm\b", "Jenkins": r"jenkins",
    "Azure DevOps": r"azure devops|\bado\b|azure pipelines", "GitHub Actions": r"github actions",
    "GitLab CI": r"gitlab(?: ci)?", "CI/CD": r"ci\s*/?\s*cd|continuous (?:integration|delivery|deployment)|pipelines?",
    "Azure": r"\bazure\b", "AWS": r"\baws\b|amazon web services|\bec2\b|\bs3\b", "GCP": r"\bgcp\b|google cloud",
    "Linux": r"\blinux\b|ubuntu|rhel|red hat", "Bash": r"\bbash\b|shell script", "Python": r"\bpython\b",
    "Git": r"\bgit\b", "Prometheus": r"prometheus", "Grafana": r"grafana", "OpenTelemetry": r"opentelemetry|\botel\b",
    "Monitoring & Observability": r"monitoring|observability|application insights|azure monitor|cloudwatch|log analytics|\bkql\b",
    "ELK": r"\belk\b|elasticsearch|kibana|logstash", "Argo CD": r"argo\s*cd|gitops", "Nginx": r"nginx",
    "IaC": r"infrastructure as code|\biac\b|arm templates?|bicep|cloudformation",
    "Key Vault / Secrets": r"key vault|secrets? manage|vault\b|ssm parameter", "Security": r"devsecops|trivy|sonarqube|vulnerabilit|\biam\b|rbac",
    "FinOps": r"finops|cost optimi[sz]ation|cost reduction", "Networking": r"networking|tcp/ip|subnet|vlan|\bvpn\b|firewall|\bvpc\b|ccna|\bdns\b",
    "SRE": r"\bsre\b|site reliability|incident|on-?call|\bslo\b", "Redis": r"redis", "PostgreSQL": r"postgres(?:ql)?",
    "Serverless": r"serverless|azure functions|lambda", "Microservices": r"microservices?", "Helm Charts": r"helm chart",
}
SKILL_RX = {k: re.compile(v, re.I) for k, v in SKILLS.items()}
SKILL_WEIGHT = {"Kubernetes": 3, "Terraform": 3, "Azure": 3, "AWS": 3, "CI/CD": 2, "Docker": 2, "Azure DevOps": 2,
                "GitHub Actions": 2, "Jenkins": 2, "Ansible": 2, "Linux": 2, "Python": 2, "Monitoring & Observability": 2, "Prometheus": 2, "Grafana": 2}
GENERIC = {"CI/CD", "Monitoring & Observability", "IaC", "Security", "Networking", "SRE", "Microservices", "Serverless", "FinOps"}
BAD_SUBJECT = re.compile(r"[\r\n]")
_cache = {}


# ---------------------------------------------------------------- resume
def resume_text(path: str) -> str:
    p = Path(path)
    key = (str(p), p.stat().st_mtime if p.exists() else 0, p.stat().st_size if p.exists() else 0)
    if key not in _cache:
        text = ""
        # 1. Try pymupdf (pure Python, installed via requirements.txt, zero external binary dependency)
        try:
            import pymupdf
            doc = pymupdf.open(str(p))
            text = "\n".join(page.get_text() for page in doc)
        except Exception:
            try:
                import fitz
                doc = fitz.open(str(p))
                text = "\n".join(page.get_text() for page in doc)
            except Exception:
                pass

        # 2. Subprocess pdftotext fallback if pymupdf was unavailable
        if not text.strip():
            try:
                r = subprocess.run(["pdftotext", str(p), "-"], capture_output=True, text=True, timeout=30)
                text = r.stdout if r.returncode == 0 else ""
            except Exception:
                pass

        _cache[key] = text
    return _cache[key]


_custom_rx: dict = {}


@lru_cache(maxsize=8)
def _listed_skills(prompt: str) -> tuple:
    from master_profile_facts import parse_master_facts
    return tuple(parse_master_facts(prompt)[0].get("master_skills") or ())


def prompt_skills(profile: dict | None) -> tuple:
    """The skills his Master Prompt lists."""
    return _listed_skills(str(((profile or {}).get("applicant") or {}).get("master_prompt") or ""))


def custom_skills(profile: dict | None) -> dict:
    """search.skills from the profile (filled from the resume) as {name: regex}, so scoring works for any field,
    not only the built-in cloud/DevOps vocabulary."""
    out = {}
    for s in [*(((profile or {}).get("search") or {}).get("skills") or []), *prompt_skills(profile)]:
        name = str(s).strip()
        if not name or name in SKILL_RX or len(name) > 40:
            continue
        if name not in _custom_rx:
            _custom_rx[name] = re.compile(r"(?<![\w])" + re.escape(name).replace(r"\ ", r"\s+") + r"(?![\w])", re.I)
        out[name] = _custom_rx[name]
    return out


def skills_in(text: str, profile: dict | None = None) -> list:
    rx = {**SKILL_RX, **custom_skills(profile)}
    return [k for k, r in rx.items() if r.search(text or "")]


HEADINGS = ("PROFESSIONAL", "TECHNICAL", "FEATURED", "EDUCATION", "CERTIFICATIONS")


BULLET = ("•", "●", "▪", "■", "◦", "–", "- ", "* ", "➢", "✓")


def resume_bullets(text: str, profile: dict | None = None) -> list:
    """[{text, skills}] - each resume bullet, label prefix dropped ('Keyless CI/CD Automation: Built ...' -> 'Built ...')."""
    bullets, cur = [], None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith(BULLET):
            if cur:
                bullets.append(cur)
            cur = s.lstrip("•●▪■◦–-*➢✓ ").strip()
        elif cur is not None and s and not s.upper().startswith(HEADINGS) and not re.match(r".+\|.+", s) and len(cur) < 400:
            cur += " " + s
        else:
            if cur:
                bullets.append(cur)
            cur = None
    if cur:
        bullets.append(cur)
    out = []
    for b in bullets:
        if len(b) < 40:
            continue
        head, sep, rest = b.partition(": ")
        if sep and len(head) < 48 and rest[:1].isupper():
            b = rest
        out.append({"text": b.strip(), "skills": skills_in(b, profile)})
    return out


def resume_profile(profile: dict) -> dict:
    t = resume_text(profile["applicant"]["resume_path"])
    own = ", ".join(prompt_skills(profile))  # a skill he states counts also when the resume does not spell it out
    return {"text": t, "skills": set(skills_in(f"{t}\n{own}", profile)), "bullets": resume_bullets(t, profile)}


def sanitize_posting(text: str) -> tuple:
    """Sanitize job posting text using ai-job-search posting_guard."""
    try:
        import sys
        from pathlib import Path
        aijs_tools = Path(__file__).resolve().parent.parent / "ai-job-search" / "tools"
        if str(aijs_tools) not in sys.path:
            sys.path.insert(0, str(aijs_tools))
        import posting_guard
        return posting_guard.guard(text or "", "text")
    except Exception:
        return text or "", {}


# ---------------------------------------------------------------- JD parsing
_EXP_UNITS = r"(?:years?|yrs?|months?|mos?)"
_EXP_BETWEEN_RX = re.compile(
    rf"\bbetween\s+(?P<a>\d{{1,2}}(?:\.\d+)?)\s+and\s+(?P<b>\d{{1,2}}(?:\.\d+)?)\s*(?P<unit>{_EXP_UNITS})\b",
    re.I,
)
_EXP_RANGE_RX = re.compile(
    rf"(?<![\d.])(?P<a>\d{{1,2}}(?:\.\d+)?)\s*\+?\s*(?:-|–|—|\bto\b)\s*(?P<b>\d{{1,2}}(?:\.\d+)?)\s*(?P<plus>\+)?\s*(?P<unit>{_EXP_UNITS})\b\.?",
    re.I,
)
_EXP_UPTO_RX = re.compile(
    rf"\b(?:up\s*to|max(?:imum)?\.?)\s+(?P<b>\d{{1,2}}(?:\.\d+)?)\s*(?P<unit>{_EXP_UNITS})\b",
    re.I,
)
_EXP_MIN_RX = re.compile(
    rf"(?:(?P<prefix>\b(?:minimum|min\.?|at\s+least)\s+))?(?<![\d.])(?P<a>\d{{1,2}}(?:\.\d+)?)\s*(?P<plus>\+|\bor\s+more\b)?\s*(?P<unit>{_EXP_UNITS})\b\.?(?P<post_plus>\+)?",
    re.I,
)
_EXP_FRESHER_RX = re.compile(
    r"\bfreshers?\b|\bno\s+(?:prior\s+)?experience\s+(?:required|needed)\b|\bentry[- ]?level\b",
    re.I,
)
_EXP_CUE_RX = re.compile(
    r"\b(?:experience|exp\.?|hands[- ]?on|proven\s+track|background|fresher|entry[- ]?level|minimum|min\.?|at\s+least|"
    r"required|requirements?|qualifications?|must\s+have|preferred|looking\s+for|seeking|total\s+exp|relevant\s+exp)\b",
    re.I,
)
_EXP_DIRECT_RX = re.compile(r"\b(?:experience|exp\.?|hands[- ]?on|relevant|total|overall)\b", re.I)
_EXP_OPTIONAL_RX = re.compile(
    r"\b(?:preferred|preferably|optional|desirable|nice[- ]to[- ]have|good[- ]to[- ]have|a bonus|a plus)\b", re.I
)
_EXP_AFTER_DURATION_RX = re.compile(
    r"\s+(?:of\s+)?(?:(?!(?:degree|diploma|and|or)\b)(?:[a-z0-9][a-z0-9+#./-]*|/)\s+){0,4}(?:experience|exp)\b", re.I
)
_EXP_CLAUSE_RX = re.compile(
    r",|\b(?:and|but)\s+(?=(?:(?:minimum|at least)\s+)?\d)", re.I
)
_EXP_REQUIRED_RX = re.compile(r"\b(?:required|mandatory|must have)\b", re.I)


def _exp_clause_spans(s: str) -> list[tuple[int, int]]:
    """Boundaries between experience clauses.

    Commas always split. "and"/"but" before a number splits too, unless the right side
    carries a trailing optional modifier ("... and 5 years of DevOps experience preferred")
    that the left side shares: then both members are optional and stay together.
    """
    paren_spans = [p.span() for p in re.finditer(r"\([^()]*\)", s)]
    bounds = [
        (m.span(), m.group(0) != ",")
        for m in _EXP_CLAUSE_RX.finditer(s)
        if not (m.group(0) == "," and any(pa <= m.start() < pb for pa, pb in paren_spans))
    ]
    kept: list[tuple[int, int]] = []
    prev_end = 0
    for i, ((a, b), is_word) in enumerate(bounds):
        if is_word:
            nxt = bounds[i + 1][0][0] if i + 1 < len(bounds) else len(s)
            left = re.sub(r"\([^()]*\)", " ", s[prev_end:a])
            right = re.sub(r"\([^()]*\)", " ", s[b:nxt])
            if (_EXP_OPTIONAL_RX.search(right) and not _EXP_REQUIRED_RX.search(right)
                    and not _EXP_OPTIONAL_RX.search(left) and not _EXP_REQUIRED_RX.search(left)):
                continue
        kept.append((a, b))
        prev_end = b
    return kept


_COMPANY_HISTORY_TERMS = (
    "profitability", "in business", "established", "founded", "history", "legacy", "celebrating",
    "anniversary", "market leader", "serving clients", "trusted for", "our journey", "we have been",
    "since 19", "since 20", "years strong", "years of excellence", "over the past", "for over",
)
_NON_EXP_TERMS = (
    "notice period", "probation", "service agreement", "warranty", "guarantee",
    "bachelor", "master's", "masters", "b.tech", "b.e.", "diploma", "degree",
    "visa", "validity", "retention", "lock-in", "lock in",
)


def _norm_years(val: float) -> int | float:
    r = round(float(val), 1)
    return int(r) if r.is_integer() else r


def _fmt_years(val: int | float) -> str:
    n = _norm_years(val)
    return str(n)


def _to_years(raw: str, unit: str) -> float:
    val = float(raw)
    if unit.lower().startswith("mo"):
        val /= 12.0
    return val


def _format_exp_label(min_y, max_y, *, plus: bool = False, fresher: bool = False) -> str:
    if min_y is None:
        return ""
    if fresher and min_y == 0 and (max_y is None or max_y == 0):
        return "Fresher"
    if max_y is not None:
        if min_y == 0 and max_y == 0:
            return "Fresher"
        return f"{_fmt_years(min_y)}-{_fmt_years(max_y)} years"
    if plus:
        return f"{_fmt_years(min_y)}+ years"
    return f"{_fmt_years(min_y)} year" if min_y == 1 else f"{_fmt_years(min_y)} years"


def _is_non_exp_snippet(snippet: str) -> bool:
    low = snippet.lower()
    if any(term in low for term in _COMPANY_HISTORY_TERMS):
        return True
    if any(term in low for term in _NON_EXP_TERMS):
        return True
    if re.search(r"\bnotice\b", low) and "experience" not in low:
        return True
    if re.search(r"\bbond\b", low) and "experience" not in low:
        return True
    if re.search(r"\bcontract\b", low) and "experience" not in low:
        return True
    return False


def parse_experience(text: str) -> dict:
    """Parse job experience requirement into {min_years, max_years, label}.

    Prefers sentences explicitly about experience over company history/general text,
    handles ranges, minimum/at least, N+, fresher/0-1, and months, and keeps the >15y artifact cap.
    """
    import logging
    text = text or ""
    # ATS feeds can store HTML, including ranges split across inline tags
    # and entities. Preserve list boundaries so "preferred" in one bullet
    # doesn't make an adjacent requirement optional.
    if re.search(r"<(?:p|div|ul|ol|li|br|span|b|strong|em|h[1-6]|section|table)\b", text, re.I):
        from bs4 import BeautifulSoup
        doc = BeautifulSoup(re.sub(r"\s+", " ", text), "html.parser")
        for block in doc.find_all(["p", "div", "li", "br", "tr", "section", "h1", "h2", "h3", "h4"]):
            block.insert_before("\n")
            block.insert_after("\n")
        text = doc.get_text(" ")
    elif "&" in text:
        from html import unescape
        text = unescape(text)
    if not text.strip():
        return {"min_years": None, "max_years": None, "label": ""}
    candidates: list[tuple] = []
    offset = 0
    for seg in re.split(r"[\n;!?]+|\.(?!\d)", text):
        seg_start = offset
        offset += len(seg) + 1
        s = seg.strip()
        if not s:
            continue
        s_low = s.lower()
        seg_has_history = any(t in s_low for t in _COMPANY_HISTORY_TERMS)
        cue_count = len(_EXP_CUE_RX.findall(s))
        clauses = _exp_clause_spans(s)
        consumed: list[tuple[int, int]] = []

        def _overlaps(a: int, b: int) -> bool:
            return any(not (b <= x or a >= y) for x, y in consumed)

        def _add(m, min_raw: float, max_raw: float | None, *, plus: bool = False, fresher: bool = False, numeric: bool = True):
            if _overlaps(m.start(), m.end()):
                return
            snippet = s[max(0, m.start() - 40):min(len(s), m.end() + 40)]
            # A degree or notice period can be adjacent to a genuine requirement.
            # Only override the exclusion when this duration itself describes experience.
            if _is_non_exp_snippet(snippet):
                if seg_has_history or not _EXP_AFTER_DURATION_RX.match(s[m.end():]):
                    return
            if seg_has_history and not _EXP_DIRECT_RX.search(snippet):
                return
            if min_raw > 15:
                logging.getLogger("jobhub").info(
                    "Experience parser artifact: %g years in '%s' -> treating as unparseable", min_raw, m.group(0)
                )
                consumed.append((m.start(), m.end()))
                return
            if max_raw is not None and max_raw > 15:
                max_raw = None
            if max_raw is not None and max_raw < min_raw:
                min_raw, max_raw = max_raw, min_raw
            score = cue_count * 2
            if _EXP_DIRECT_RX.search(snippet):
                score += 4
            if re.search(r"\b(?:total|overall|relevant)\s+(?:work\s+)?(?:experience|exp)\b", s_low):
                score += 2
            if numeric:
                score += 1
            if plus or max_raw is not None:
                score += 1
            if seg_has_history:
                score -= 3
            consumed.append((m.start(), m.end()))
            min_y = _norm_years(min_raw)
            max_y = _norm_years(max_raw) if max_raw is not None else None
            label = _format_exp_label(min_y, max_y, plus=plus, fresher=fresher)
            # Only a requirement can set a hard cutoff. A preferred skill must
            # neither replace the main requirement nor disqualify on its own.
            left = next((b for _, b in reversed(clauses) if b <= m.start()), 0)
            right = next((a for a, _ in clauses if a >= m.end()), len(s))
            clause = s[left:right]
            # A parenthetical that does not hold this duration (e.g. "(Kubernetes is a plus)")
            # must not decide whether the duration is optional.
            clause = re.sub(
                r"\([^()]*\)",
                lambda p: p.group(0) if left + p.start() <= m.start() and m.end() <= left + p.end() else " ",
                clause,
            )
            if _EXP_OPTIONAL_RX.search(clause) and not re.search(r"\b(required|mandatory|must have)\b", clause, re.I):
                return
            candidates.append((score, numeric, -(seg_start + m.start()), min_y, max_y, label))

        for m in _EXP_BETWEEN_RX.finditer(s):
            _add(m, _to_years(m.group("a"), m.group("unit")), _to_years(m.group("b"), m.group("unit")))
        for m in _EXP_RANGE_RX.finditer(s):
            _add(m, _to_years(m.group("a"), m.group("unit")), _to_years(m.group("b"), m.group("unit")))
        for m in _EXP_UPTO_RX.finditer(s):
            _add(m, 0.0, _to_years(m.group("b"), m.group("unit")))
        for m in _EXP_MIN_RX.finditer(s):
            val = _to_years(m.group("a"), m.group("unit"))
            has_plus = bool(m.group("prefix") or m.group("plus") or m.group("post_plus"))
            _add(m, val, None, plus=has_plus)
        for m in _EXP_FRESHER_RX.finditer(s):
            _add(m, 0.0, 0.0, fresher=True, numeric=False)

    if not candidates:
        return {"min_years": None, "max_years": None, "label": ""}
    _, _, _, min_y, max_y, label = max(candidates, key=lambda item: item[:3])
    return {"min_years": min_y, "max_years": max_y, "label": label}


def parse_jd(title: str, company: str, jd: str, profile: dict | None = None) -> dict:
    jd = jd or ""
    clean_jd, _ = sanitize_posting(jd)
    jd = clean_jd
    skills = skills_in(jd, profile)
    exp = parse_experience(jd)
    subj = None
    m = re.search(r"(?:subject(?:\s+line)?|mention|quote|title)[^\"“”'\n]{0,50}[\"“']([^\"”'\n]{3,90})[\"”']", jd, re.I)
    if m:
        subj = m.group(1).strip()
    ref = re.search(r"\b(?:job\s*(?:id|code)|req(?:uisition)?\s*(?:id|no\.?|number)|ref(?:erence)?\s*(?:no\.?|number|id|code))\s*[:#\-]\s*([A-Z0-9][A-Z0-9\-_/]{2,20})", jd, re.I)
    return {"title": (title or "the open position").strip(), "company": (company or "").strip(), "skills": skills,
            "min_years": exp["min_years"], "max_years": exp["max_years"], "experience_label": exp["label"],
            "required_subject": subj, "ref": ref.group(1) if ref else None}


EMPTY_YEARS = frozenset({"", "none", "null", "unknown", "n/a", "na", "?", "-"})
_MONTH_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_MON_NAME = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_PRESENT = r"(?:present|current|now|till\s+date|to\s+date|ongoing|today)"
_DATE_TOKEN = rf"(?:(?P<m1>{_MON_NAME})[.,]?\s*['’]?(?P<y1>(?:19|20)\d{{2}}|\d{{2}})|(?P<nm1>0?[1-9]|1[0-2])\s*/\s*(?P<ny1>(?:19|20)\d{{2}})|(?P<yo1>(?:19|20)\d{{2}}))"
_END_TOKEN = rf"(?:(?P<present>{_PRESENT})|(?P<m2>{_MON_NAME})[.,]?\s*['’]?(?P<y2>(?:19|20)\d{{2}}|\d{{2}})|(?P<nm2>0?[1-9]|1[0-2])\s*/\s*(?P<ny2>(?:19|20)\d{{2}})|(?P<yo2>(?:19|20)\d{{2}}))"
_DATE_RANGE_RX = re.compile(rf"(?<![\d/]){_DATE_TOKEN}\s*(?:-|–|—|\bto\b)\s*{_END_TOKEN}(?![\d/])", re.I)
_EXP_HEADING_RX = re.compile(
    r"^(?:professional\s+|work\s+|relevant\s+)?(?:experience|employment(?:\s+history)?|career\s+history|work\s+history)\s*:?$",
    re.I,
)
_INTERN_HEADING_RX = re.compile(
    r"^(?:internships?|internship\s+experience|industrial\s+training)\s*:?$",
    re.I,
)
_OTHER_HEADING_RX = re.compile(
    r"^(?:education|academic(?:\s+background|\s+history|\s+qualifications?)?|certifications?|skills?|technical\s+skills?|"
    r"projects?|featured\s+projects?|awards?|achievements?|publications?|languages?|interests?|references?|"
    r"summary|objective|profile|courses?|training|volunteer(?:ing)?)\s*:?$",
    re.I,
)
_INTERN_RX = re.compile(r"\bintern(?:ships?)?\b|\btrainee\b", re.I)
_EDU_LINE_RX = re.compile(
    r"\b(?:b\.?tech|b\.?e\.?|m\.?tech|bachelor|master|b\.?sc|m\.?sc|bca|mca|mba|ph\.?d|university|college|school|cgpa|gpa|diploma|high\s+school)\b",
    re.I,
)
_RESUME_STATED_LABEL_RX = re.compile(
    r"\b(?:total|overall|relevant)?\s*(?:work\s+)?(?:experience|exp\.?)\s*[:\-]\s*(?P<val>\d{1,2}(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b",
    re.I,
)
_RESUME_STATED_RX = re.compile(
    r"(?<![\d.])(?P<val>\d{1,2}(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:[a-z/+#&-]+\s+){0,4}(?:experience|exp\.?)\b",
    re.I,
)
_RESUME_STATED_SKIP_RX = re.compile(
    r"\b(?:seeking|looking\s+for|requiring|required|requirements?|minimum|min\.?|at\s+least|must\s+have|"
    r"founded|established|in\s+business|celebrating|history|legacy|program|degree)\b",
    re.I,
)


def _parse_year_num(raw: str, max_year: int) -> int | None:
    y = int(raw)
    if y < 100:
        y += 2000 if y <= (max_year % 100) + 1 else 1900
    return y if 1970 <= y <= max_year + 1 else None


def _merge_intervals(intervals: list[tuple[int, int]]) -> tuple[list[tuple[int, int]], int]:
    if not intervals:
        return [], 0
    ordered = sorted(intervals)
    merged = [ordered[0]]
    for s_i, e_i in ordered[1:]:
        prev_s, prev_e = merged[-1]
        if s_i <= prev_e:
            merged[-1] = (prev_s, max(prev_e, e_i))
        else:
            merged.append((s_i, e_i))
    return merged, sum(e_i - s_i for s_i, e_i in merged)


def _clean_role_name(line: str, match_span: tuple[int, int] | None = None) -> str:
    text = line
    if match_span is not None:
        text = (line[:match_span[0]] + " " + line[match_span[1]:]).strip()
    text = text.lstrip("•●▪■◦–-*➢✓ ").strip()
    text = re.sub(r"\s*[|•·\-–—,:]+\s*$", "", text)
    text = re.sub(r"^\s*[|•·\-–—,:]+\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:80]


def _parse_stated_resume_years(lines: list[str]) -> int | float | None:
    best: tuple[int, float] | None = None
    for line in lines:
        if _EDU_LINE_RX.search(line) or _RESUME_STATED_SKIP_RX.search(line):
            continue
        if any(t in line.lower() for t in _COMPANY_HISTORY_TERMS):
            continue
        for rx, bonus in ((_RESUME_STATED_LABEL_RX, 2), (_RESUME_STATED_RX, 1)):
            for m in rx.finditer(line):
                val = float(m.group("val"))
                if 0 <= val <= 50:
                    score = bonus + (1 if re.search(r"\b(?:total|overall)\b", line, re.I) else 0)
                    if best is None or score > best[0]:
                        best = (score, val)
    return _norm_years(best[1]) if best is not None else None


def _fmt_year_phrase(val: int | float) -> str:
    n = _norm_years(val)
    return f"{_fmt_years(n)} year" if n == 1 else f"{_fmt_years(n)} years"


def estimate_resume_experience(text: str, today=None) -> dict:
    """Estimate work experience from resume text with internships separated and named.

    - Prefers experience/internship sections and ignores education sections/lines.
    - Counts overlapping intervals once.
    - Treats 'Present'/'Current'/etc. as `today`.
    - Also extracts an explicit 'X years of experience' line as `stated_years`.
    """
    from datetime import date
    empty = {
        "work_years": None,
        "internship_years": 0,
        "total_years": None,
        "stated_years": None,
        "estimated_years": None,
        "source": "none",
        "internships": [],
        "summary": "",
    }
    text = text or ""
    if not text.strip():
        return empty
    ref = today or date.today()
    ref_idx = ref.year * 12 + (ref.month - 1)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    section_entries: list[tuple[str, bool, str]] = []
    saw_heading = False
    section_mode = ""  # "" | "work" | "intern"
    prev_line = ""
    for line in lines:
        if len(line) <= 45 and _INTERN_HEADING_RX.fullmatch(line):
            saw_heading = True
            section_mode = "intern"
            prev_line = ""
            continue
        if len(line) <= 45 and _EXP_HEADING_RX.fullmatch(line):
            saw_heading = True
            section_mode = "work"
            prev_line = ""
            continue
        if len(line) <= 45 and _OTHER_HEADING_RX.fullmatch(line):
            section_mode = ""
            prev_line = ""
            continue
        if section_mode:
            section_entries.append((line, section_mode == "intern", prev_line))
            prev_line = line

    if not saw_heading:
        prev_line = ""
        for line in lines:
            if not _EDU_LINE_RX.search(line):
                section_entries.append((line, False, prev_line))
                prev_line = line
            else:
                prev_line = ""

    work_intervals: list[tuple[int, int]] = []
    intern_intervals: list[tuple[int, int]] = []
    internships: list[dict] = []

    for line, in_intern_section, prev in section_entries:
        for m in _DATE_RANGE_RX.finditer(line):
            if m.group("m1"):
                y1 = _parse_year_num(m.group("y1"), ref.year)
                m1 = _MONTH_MAP.get(m.group("m1").lower())
            elif m.group("nm1"):
                y1 = _parse_year_num(m.group("ny1"), ref.year)
                m1 = int(m.group("nm1"))
            else:
                y1 = _parse_year_num(m.group("yo1"), ref.year)
                m1 = 1
            if not y1 or not m1:
                continue
            start_idx = y1 * 12 + (m1 - 1)
            if m.group("present"):
                end_idx = ref_idx
            elif m.group("m2"):
                y2 = _parse_year_num(m.group("y2"), ref.year)
                m2 = _MONTH_MAP.get(m.group("m2").lower())
                end_idx = (y2 * 12 + (m2 - 1)) if (y2 and m2) else None
            elif m.group("nm2"):
                y2 = _parse_year_num(m.group("ny2"), ref.year)
                m2 = int(m.group("nm2"))
                end_idx = (y2 * 12 + (m2 - 1)) if y2 else None
            else:
                y2 = _parse_year_num(m.group("yo2"), ref.year)
                end_idx = (y2 * 12) if y2 else None
            if end_idx is None:
                continue
            end_idx = min(end_idx, ref_idx)
            if end_idx <= start_idx:
                continue
            months = end_idx - start_idx
            prev_is_title = bool(prev) and not prev.startswith(BULLET) and not _DATE_RANGE_RX.search(prev)
            is_intern = in_intern_section or bool(_INTERN_RX.search(line)) or (prev_is_title and bool(_INTERN_RX.search(prev)))
            if is_intern:
                intern_intervals.append((start_idx, end_idx))
                name = _clean_role_name(line, (m.start(), m.end()))
                if len(name) < 3 and prev_is_title:
                    name = _clean_role_name(prev)
                if len(name) < 3:
                    name = "Internship"
                internships.append({
                    "name": name,
                    "months": months,
                    "years": _norm_years(months / 12.0),
                    "range": m.group(0).strip(),
                })
            else:
                work_intervals.append((start_idx, end_idx))

    _, work_months = _merge_intervals(work_intervals)
    _, intern_months = _merge_intervals(intern_intervals)
    _, total_months = _merge_intervals(work_intervals + intern_intervals)
    stated_years = _parse_stated_resume_years(lines)

    work_years = _norm_years(work_months / 12.0) if work_months > 0 else (0 if intern_months > 0 else None)
    internship_years = _norm_years(intern_months / 12.0) if intern_months > 0 else 0
    total_years = _norm_years(total_months / 12.0) if total_months > 0 else None

    if work_months > 0:
        estimated_years, source = work_years, "dates"
    elif stated_years is not None:
        estimated_years, source = stated_years, "stated"
    elif intern_months > 0:
        estimated_years, source = internship_years, "internships"
    else:
        estimated_years, source = None, "none"

    intern_names = ", ".join(dict.fromkeys(item["name"] for item in internships if item.get("name")))
    if work_months > 0 and intern_months > 0:
        summary = (
            f"About {_fmt_year_phrase(work_years)} of work experience "
            f"(+ {_fmt_year_phrase(internship_years)} internship: {intern_names})"
        )
    elif work_months > 0:
        summary = f"About {_fmt_year_phrase(work_years)} of work experience"
    elif intern_months > 0:
        summary = f"{_fmt_year_phrase(internship_years)} internship ({intern_names})"
    elif stated_years is not None:
        summary = f"States about {_fmt_year_phrase(stated_years)} of experience"
    else:
        summary = ""

    return {
        "work_years": work_years,
        "internship_years": internship_years,
        "total_years": total_years,
        "stated_years": stated_years,
        "estimated_years": estimated_years,
        "source": source,
        "internships": internships,
        "summary": summary,
    }


def estimate_resume_years(text: str, today=None) -> int | float | None:
    """Estimate total non-overlapping work experience years from date ranges (or stated line) in resume text."""
    info = estimate_resume_experience(text, today=today)
    if info["total_years"] is not None:
        return info["total_years"]
    return info["stated_years"]


def candidate_experience_years(profile: dict | None, resume_text: str = "", today=None) -> int | float | None:
    """Owner's years from applicant.experience_years; only when empty, estimate from resume date ranges.

    Never modifies the profile. Ambiguous/ranged profile values (e.g. '1-3') return None rather than
    being overwritten by a resume estimate.
    """
    raw = ((profile or {}).get("applicant") or {}).get("experience_years")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return _norm_years(raw) if raw >= 0 else None
    text = "" if raw is None else str(raw).strip()
    if text.lower() in EMPTY_YEARS:
        return estimate_resume_years(resume_text, today=today)
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return _norm_years(float(text))
    return None


def experience_summary(exp: dict | None, owner_years=None) -> str:
    """Human-facing one-line requirement summary, e.g. 'Asks 3+ years - you have 1', or '' if no years stated."""
    if not exp or exp.get("min_years") is None:
        return ""
    label = str(exp.get("label") or exp.get("experience_label") or "").strip()
    if not label:
        label = _format_exp_label(exp.get("min_years"), exp.get("max_years"))
    if not label:
        return ""
    if owner_years is None:
        return f"Asks {label}"
    return f"Asks {label} - you have {_fmt_years(owner_years)}"


# ---------------------------------------------------------------- composing
def _pick_bullets(rp: dict, jd_skills: list, n: int = 3) -> list:
    want = set(jd_skills)
    scored = []
    for i, b in enumerate(rp["bullets"]):
        s = sum(SKILL_WEIGHT.get(k, 1) for k in b["skills"] if k in want)
        scored.append((s, -i, b["text"]))
    scored.sort(reverse=True)
    picked = [t for s, _, t in scored if s > 0][:n]
    return picked or [b["text"] for b in rp["bullets"][:2]]


def _join(items: list) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _short(bullet: str, limit: int = 230) -> str:
    if len(bullet) <= limit:
        return bullet
    cut = bullet[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + "..."


def compose(profile: dict, job: dict, source: str = "", recruiter: str = "", cold: bool = False) -> dict:
    """Build {subject, body, matched, bullets} for a job dict (title, company, description). Pure text, no sending."""
    a = profile["applicant"]
    rp = resume_profile(profile)
    jd = parse_jd(job.get("title", ""), job.get("company", ""), job.get("description", ""), profile)
    matched = [s for s in jd["skills"] if s in rp["skills"]]
    matched.sort(key=lambda k: -SKILL_WEIGHT.get(k, 1))
    top = matched[:3]
    bullets = [_short(b) for b in _pick_bullets(rp, matched)]
    exp = profile.get("experience") or {}
    cur_title = exp.get("current_title") or ""
    cur_co = (exp.get("current_company") or "").rstrip(".")
    name_first = (recruiter or "").split(" ")[0]
    greet = f"Dear {name_first}," if name_first.isalpha() else "Dear Hiring Team,"
    where = f" as advertised on {source}" if source else ""
    role = jd["title"]
    co = jd["company"] or "your organisation"
    label = exp.get("role_label") or a.get("headline") or cur_title or "professional"
    label = label.split("|")[0].strip()
    article = "an" if label[:1].lower() in "aeiou" else "a"
    intro = (f"I am writing to apply for the {role} position at {co}{where}. I am {article} {label}"
             + (f" based in {a['current_location']}" if a.get("current_location") else "")
             + (f", currently working as {cur_title} at {cur_co}" if cur_co and cur_title and cur_co.lower() != "your company" else "") + ".")
    fit = (f" Your requirements around {_join(top)} match the work I do." if top else
           " The role aligns closely with the experience described in my resume.")
    lines = [greet, "", intro + fit, "", "Relevant experience from my resume:"]
    lines += [f"- {b}" for b in bullets]
    covered = {k for b in rp["bullets"] if _short(b["text"]) in bullets for k in b["skills"]} | set(top)
    extra = [s for s in matched if s not in covered and s not in GENERIC][:4]
    if extra:
        lines += ["", f"My toolset also includes {_join(extra)}, which your description mentions."]
    c = profile.get("compensation", {})
    avail = []
    if c.get("notice_period_days") == 0:
        avail.append("I can join immediately")
    if str(a.get("willing_to_relocate", "")).lower().startswith("y"):
        avail.append("I am open to relocation")
    if avail:
        lines += ["", " and ".join(avail) + "."]
    lines += ["", "My resume is attached for your review"
              + (f" (LinkedIn: {a['linkedin']}" + (f", GitHub: {a['github']})" if a.get("github") else ")") if a.get("linkedin") else "") + ".",
              f"I would welcome the opportunity to discuss how I can contribute to {co}."]
    if cold:
        lines += ["", "If I have reached the wrong contact, please let me know and I will not follow up."]
    lines += ["", "Thank you for your time and consideration.", "", "Kind regards,", a["name"], f"{a['phone']} | {a['email']}"]
    body = "\n".join(lines)

    if jd["required_subject"] and not BAD_SUBJECT.search(jd["required_subject"]):
        subject = jd["required_subject"]
    else:
        tag = f" ({', '.join(top)})" if top else ""
        ref = f" [{jd['ref']}]" if jd["ref"] else ""
        subject = f"Application for {role}{ref} - {a['name']}{tag}"[:150]
    missing = [s for s in jd["skills"] if s not in rp["skills"]]
    return {"subject": subject, "body": body, "matched": matched, "bullets": bullets, "jd": jd,
            "pitch": bullets[:3],      # 3 resume bullets that best match this JD (quoted from the resume)
            "missing": missing}        # JD keywords NOT in the resume: shown to you, never claimed in the email


# ---------------------------------------------------------------- optional local-LLM polish (Ollama), fact-guarded
def _facts(s: str) -> set:
    return set(re.findall(r"\d[\d,.%+]*", s)) | set(re.findall(r"https?://\S+|[\w.+-]+@[\w-]+\.[\w.]+", s))


def polish_ok(original: str, polished: str) -> bool:
    """Accept an LLM rewrite only if it invents no numbers/links/addresses and keeps a similar length."""
    if not polished or not (0.7 * len(original) <= len(polished) <= 1.3 * len(original)):
        return False
    return _facts(polished) <= _facts(original)


def polish(body: str, url: str = "", model: str = "") -> str:
    if not model:
        return body
    import llm
    try:
        c = dict(llm.cfg())
        c["model"] = model
        if url:
            c["ollama_url"] = url
        out = str(llm.chat(
            "Improve the tone and flow of this job application email. Keep every fact, number, name and link "
            "exactly as is; add nothing new; keep the same structure and bullet list. Return only the email body.\n\n" + body,
            c) or "").strip()
        return out if polish_ok(body, out) else body
    except Exception:  # noqa: BLE001 - provider unavailable: keep the deterministic version
        return body


def _identity(profile: dict) -> str:
    """'<title> at <company>' or the profile headline, e.g. 'Data Analyst at Acme' - nothing hardcoded."""
    exp, a = profile.get("experience") or {}, profile.get("applicant") or {}
    title = exp.get("current_title") or exp.get("role_label") or a.get("headline") or ""
    co = (exp.get("current_company") or "").rstrip(".")
    if co and co.lower() != "your company" and title:
        return f"{title.split('/')[0].strip()} at {co}"
    return title.split("|")[0].strip() or "professional"


def compose_linkedin_pitch(profile: dict, jd_text: str = "", role: str = "", company: str = "", recruiter: str = "") -> str:
    """Short, tailored LinkedIn connection note (<= 300 chars) built from the profile and the resume skills the JD asks for."""
    name_first = (recruiter or "").strip().split(" ")[0]
    greet = f"Hi {name_first}," if name_first.isalpha() else "Hello,"
    role_str = role.strip() or ((profile.get("search") or {}).get("keywords") or ["this"])[0]
    co_str = f" at {company.strip()}" if company else ""
    try:
        rp_skills = resume_profile(profile)["skills"]
    except Exception:  # noqa: BLE001 - no resume yet
        rp_skills = set()
    jd_sk = skills_in(jd_text, profile) if jd_text else []
    top = [k for k in jd_sk if k in rp_skills][:3] or sorted(rp_skills, key=lambda k: -SKILL_WEIGHT.get(k, 1))[:3]
    skills = f" working with {_join(top)}" if top else ""
    c = profile.get("compensation") or {}
    join = " I can join immediately and" if c.get("notice_period_days") == 0 else ""
    me = _identity(profile)
    pitch = (f"{greet} I came across the {role_str} role{co_str}. I'm a {me}{skills}.{join} would love to connect "
             f"to discuss how I can contribute.").replace(". would", ". I would")
    if len(pitch) > 300:
        pitch = f"{greet} Saw the {role_str} opening{co_str}. I'm a {me}{skills}. Would love to connect."
    if len(pitch) > 300:
        pitch = pitch[:297] + "..."
    return pitch
