"""Whole-resume ATS readiness checker and grounded role suggester.

Read-only: inspects extractable PDF text, structure, writing quality, layout,
skills depth, optional job keyword match, and suitable job roles.

Scoring ideas adapted from srbhr/Resume-Matcher (Apache-2.0):
- Deterministic 0-100 code-driven breakdown (works without any LLM)
- Section completeness and date consistency checks
- Weak bullet opener detection ("responsible for", "worked on", etc.)
- Action verb and quantified metric checks
- Strict fact-check gate preventing suggested roles from citing unverified skills
"""
from __future__ import annotations

import os
import re
import unicodedata

MAX_BYTES = 5 * 1024 * 1024
ATS_TIMEOUT_SEC = 10
ALIASES = (
    ("kubernetes", "k8s"),
    ("amazon web services", "aws"),
    ("google cloud platform", "gcp"),
)
ALIAS_GROUP = {term: group for group in ALIASES for term in group}

NOTE = (
    "This is a whole-resume ATS readiness check using extractable PDF text, "
    "not an employer's ATS score or hiring decision."
)

# Weights sum to 100 both without keywords (10 parts) and with keywords (11 parts).
BASE_MAX = {
    "readable": 15,
    "contact": 10,
    "sections": 15,
    "dates": 10,
    "bullets": 10,
    "metrics": 10,
    "action_verbs": 8,
    "length": 7,
    "layout": 5,
    "skills": 10,
}
KEYWORD_MAX = {
    "readable": 12,
    "contact": 8,
    "sections": 12,
    "dates": 8,
    "bullets": 8,
    "metrics": 8,
    "action_verbs": 6,
    "length": 6,
    "layout": 4,
    "skills": 8,
    "keywords": 20,
}
LABELS = {
    "readable": "Readable PDF text",
    "contact": "Contact details",
    "sections": "Key sections",
    "dates": "Dates on jobs",
    "bullets": "Bullet points",
    "metrics": "Numbers and results",
    "action_verbs": "Action verbs",
    "length": "Length (pages and words)",
    "layout": "Simple layout",
    "skills": "Skills depth",
    "keywords": "Keyword match",
}

EMAIL_RX = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RX = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-().]{7,16}\d)(?!\d)")
LINK_RX = re.compile(
    r"(?:https?://)?(?:www\.)?(?:linkedin\.com/in/|github\.com/|gitlab\.com/|"
    r"portfolio|[\w-]+\.dev/|[\w-]+\.io/)[\w\-./]*",
    re.I,
)

SECTION_PATTERNS = {
    "summary": re.compile(
        r"^(?:professional\s+|career\s+|executive\s+)?(?:summary|objective|profile|about(?:\s+me)?)\s*:?$",
        re.I,
    ),
    "experience": re.compile(
        r"^(?:work\s+|professional\s+|relevant\s+)?(?:experience|employment(?:\s+history)?|work\s+history)\s*:?$",
        re.I,
    ),
    "skills": re.compile(
        r"^(?:technical\s+|core\s+|key\s+|hard\s+)?(?:skills|technologies|tech\s+stack)(?:\s*(?:&|and)\s*\w+)?\s*:?$",
        re.I,
    ),
    "education": re.compile(
        r"^(?:education|academic(?:\s+background)?|qualifications?)\s*:?$",
        re.I,
    ),
}

_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_END = r"(?:present|current|now|till\s+date|to\s+date)"
_DASH = r"\s*(?:[-–—]|\bto\b)\s*"
DATE_MONTH_YEAR_RX = re.compile(
    rf"\b{_MONTH}\s*,?\s*(?:19|20)\d{{2}}{_DASH}(?:{_MONTH}\s*,?\s*(?:19|20)\d{{2}}|{_END})\b",
    re.I,
)
DATE_NUM_MONTH_RX = re.compile(
    rf"\b(?:0?[1-9]|1[0-2])/(?:19|20)\d{{2}}{_DASH}(?:(?:0?[1-9]|1[0-2])/(?:19|20)\d{{2}}|{_END})\b",
    re.I,
)
DATE_YEAR_ONLY_RX = re.compile(
    rf"\b(?:19|20)\d{{2}}{_DASH}(?:(?:19|20)\d{{2}}|{_END})\b",
    re.I,
)

BULLET_RX = re.compile(r"^\s*(?:[•▪▸◦‣·*\-–—]|\d+[.)])\s+(.+)$")

STRONG_VERBS = {
    "accelerated", "achieved", "administered", "analyzed", "analysed", "architected",
    "automated", "boosted", "built", "collaborated", "configured", "consolidated",
    "containerized", "containerised", "coordinated", "created", "cut", "debugged",
    "decreased", "delivered", "deployed", "designed", "developed", "diagnosed",
    "documented", "drove", "eliminated", "engineered", "enhanced", "established",
    "evaluated", "executed", "expanded", "fixed", "generated", "grew", "implemented",
    "improved", "increased", "installed", "instrumented", "integrated", "launched",
    "led", "maintained", "managed", "mentored", "migrated", "modernized", "monitored",
    "operated", "optimized", "optimised", "orchestrated", "owned", "planned",
    "provisioned", "published", "rebuilt", "reduced", "refactored", "released",
    "remediated", "resolved", "saved", "scaled", "scripted", "secured", "shipped",
    "simplified", "standardized", "standardised", "streamlined", "supported", "tested",
    "trained", "transformed", "troubleshot", "upgraded", "validated", "wrote",
}

WEAK_OPENERS = (
    "responsible for",
    "worked on",
    "helped with",
    "assisted in",
    "assisted with",
    "duties included",
    "involved in",
    "tasked with",
    "participated in",
    "was responsible",
)

METRIC_RX = re.compile(
    r"(?:"
    r"\b\d+(?:\.\d+)?\s*%"
    r"|[₹$€£]\s*\d[\d,.]*[kKmMbB]?"
    r"|\b\d+(?:\.\d+)?\s*x\b"
    r"|\b\d[\d,]*\+"
    r"|\b99\.\d+\b"
    r"|\b\d+(?:\.\d+)?\s*(?:ms|sec|secs|seconds?|min|mins|minutes?|hrs?|hours?|days?|weeks?|months?|"
    r"users?|customers?|clients?|servers?|nodes?|pods?|clusters?|services?|microservices?|"
    r"pipelines?|apps?|applications?|incidents?|tickets?|requests?|rpm|rps|tb|gb|mb|"
    r"lakh|lakhs|crore|crores|sla|uptime|regions?|environments?|teams?|engineers?|"
    r"deployments?|releases?|builds?|tests?|bugs?|issues?|endpoints?|apis?|containers?|"
    r"vms?|databases?|hosts?|websites?|pages?)\b"
    r")",
    re.I,
)

EXTRA_SKILLS = {
    "JavaScript": r"\bjavascript\b|\bjs\b",
    "TypeScript": r"\btypescript\b",
    "React": r"\breact(?:\.js)?\b",
    "Angular": r"\bangular\b",
    "Vue": r"\bvue(?:\.js)?\b",
    "Node.js": r"\bnode(?:\.js|js)?\b",
    "Java": r"\bjava\b",
    "Spring Boot": r"\bspring\s+boot\b",
    "C++": r"(?<!\w)c\+\+(?!\w)",
    "C#": r"(?<!\w)c#(?!\w)",
    ".NET": r"(?<!\w)\.net\b",
    "Go": r"\bgolang\b",
    "Rust": r"\brust\b",
    "Ruby": r"\bruby\b",
    "PHP": r"\bphp\b",
    "Django": r"\bdjango\b",
    "Flask": r"\bflask\b",
    "FastAPI": r"\bfastapi\b",
    "SQL": r"\bsql\b",
    "MySQL": r"\bmysql\b",
    "MongoDB": r"\bmongodb\b",
    "Snowflake": r"\bsnowflake\b",
    "BigQuery": r"\bbigquery\b",
    "Kafka": r"\bkafka\b",
    "Airflow": r"\bairflow\b",
    "Spark": r"\bspark\b",
    "dbt": r"\bdbt\b",
    "Power BI": r"\bpower\s*bi\b",
    "Tableau": r"\btableau\b",
    "Pandas": r"\bpandas\b",
    "NumPy": r"\bnumpy\b",
    "PyTorch": r"\bpytorch\b",
    "TensorFlow": r"\btensorflow\b",
    "Scikit-learn": r"\bscikit-?learn\b",
    "Selenium": r"\bselenium\b",
    "Playwright": r"\bplaywright\b",
    "Cypress": r"\bcypress\b",
    "JMeter": r"\bjmeter\b",
    "Postman": r"\bpostman\b",
    "Jira": r"\bjira\b",
    "Confluence": r"\bconfluence\b",
    "Figma": r"\bfigma\b",
    "Excel": r"\bexcel\b",
    "SAP": r"\bsap\b",
    "Salesforce": r"\bsalesforce\b",
    "Flutter": r"\bflutter\b",
    "Dart": r"\bdart\b",
    "Kotlin": r"\bkotlin\b",
    "Swift": r"\bswift\b",
    "React Native": r"\breact\s+native\b",
    "REST API": r"\brest\s*(?:apis?|ful)\b",
    "GraphQL": r"\bgraphql\b",
    "gRPC": r"\bgrpc\b",
    "VPC": r"\bvpc\b",
    "EKS": r"\beks\b",
    "AKS": r"\baks\b",
    "GKE": r"\bgke\b",
    "RDS": r"\brds\b",
    "IAM": r"\biam\b",
    "SLA": r"\bsla\b",
    "MTTR": r"\bmttr\b",
    "Quantum Computing": r"\bquantum\s+computing\b",
}

ROLE_PROFILES: list[tuple[str, tuple[str, ...]]] = [
    ("DevOps Engineer", ("devops", "ci/cd", "docker", "kubernetes", "terraform", "ansible", "jenkins", "github actions", "gitlab", "helm", "argo cd")),
    ("Cloud Engineer", ("cloud", "aws", "azure", "gcp", "vpc", "eks", "aks", "gke", "rds", "iam", "terraform", "ec2", "s3")),
    ("Site Reliability Engineer", ("sre", "site reliability", "prometheus", "grafana", "observability", "monitoring", "slo", "sla", "mttr", "incident", "uptime", "alerting")),
    ("Platform Engineer", ("kubernetes", "terraform", "docker", "helm", "ci/cd", "github actions", "ansible", "microservices", "gitops", "argo cd")),
    ("Cloud Support Engineer", ("cloud support", "support", "aws", "azure", "gcp", "linux", "networking", "incidents", "troubleshooting", "dns", "sla")),
    ("Linux / Systems Engineer", ("linux", "ubuntu", "rhel", "bash", "shell", "nginx", "networking", "dns", "vpn", "ansible", "backup")),
    ("DevSecOps Engineer", ("devsecops", "security", "iam", "rbac", "tls", "trivy", "sonarqube", "key vault", "vault", "ci/cd", "kubernetes")),
    ("Backend Engineer", ("python", "java", "node.js", "go", "django", "flask", "fastapi", "spring boot", "postgresql", "mysql", "redis", "rest api", "microservices")),
    ("Frontend Engineer", ("react", "angular", "vue", "javascript", "typescript", "html", "css", "figma")),
    ("Full Stack Engineer", ("react", "node.js", "python", "javascript", "typescript", "sql", "postgresql", "mongodb", "docker", "rest api")),
    ("Python Developer", ("python", "django", "flask", "fastapi", "pandas", "pytest", "bash", "automation")),
    ("Data Engineer", ("python", "sql", "spark", "airflow", "kafka", "snowflake", "bigquery", "dbt", "etl", "postgresql")),
    ("Data Analyst", ("sql", "excel", "power bi", "tableau", "python", "pandas", "analytics", "dashboards")),
    ("Machine Learning Engineer", ("pytorch", "tensorflow", "scikit-learn", "machine learning", "python", "numpy", "pandas", "nlp")),
    ("QA Automation Engineer", ("selenium", "playwright", "cypress", "jmeter", "postman", "testing", "qa", "ci/cd", "automation")),
    ("Mobile App Developer", ("flutter", "dart", "android", "ios", "kotlin", "swift", "react native")),
    ("Database Administrator", ("postgresql", "mysql", "sql", "mongodb", "redis", "rds", "backup", "failover")),
    ("Network Engineer", ("networking", "tcp/ip", "vlan", "subnet", "vpn", "firewall", "dns", "vpc", "ccna")),
    ("Project Manager", ("jira", "confluence", "sprint", "agile", "scrum", "stakeholder", "roadmap", "project management")),
    ("Business Analyst", ("business analyst", "requirements", "sql", "excel", "power bi", "tableau", "jira", "stakeholder")),
    ("Technical Support Engineer", ("support", "troubleshooting", "incidents", "tickets", "linux", "networking", "sla")),
]

PLACEHOLDER_TITLES = {"job title", "your role", "role title", "title", "position", "n/a", "none"}


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _word_match(term: str, normalized: str) -> bool:
    key = _normalize(term)
    if len(key) < 2 or not any(c.isalnum() for c in key):
        return False
    return any(
        re.search(r"(?<!\w)" + re.escape(candidate) + r"(?!\w)", normalized)
        for candidate in ALIAS_GROUP.get(key, (key,))
    )


def _find_display_term(term: str, raw_text: str, normalized: str) -> str | None:
    """Return the exact casing found in raw_text if term (or an alias) exists, else None."""
    key = _normalize(term)
    if len(key) < 2 or not any(c.isalnum() for c in key):
        return None
    for candidate in ALIAS_GROUP.get(key, (key,)):
        if re.search(r"(?<!\w)" + re.escape(candidate) + r"(?!\w)", normalized):
            m = re.search(r"(?<!\w)" + re.escape(candidate) + r"(?!\w)", raw_text, re.I)
            return m.group(0) if m else term
    return None


def _all_skill_patterns() -> dict[str, re.Pattern]:
    import composer
    merged = {k: re.compile(v, re.I) for k, v in composer.SKILLS.items()}
    for name, pat in EXTRA_SKILLS.items():
        if name not in merged:
            merged[name] = re.compile(pat, re.I)
    return merged


def parse_keywords(value) -> list[str]:
    if isinstance(value, str):
        value = re.split(r"[,;\n]+", value)
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise ValueError("Enter job keywords separated by commas or new lines.")
    result = []
    seen = set()
    for item in value:
        if len(item.strip()) > 100:
            raise ValueError("Each keyword must be 100 characters or fewer.")
        item = " ".join(item.split())
        normalized = _normalize(item)
        if len(normalized) > 100:
            raise ValueError("Each keyword must be 100 characters or fewer.")
        if len(normalized) < 2 or not any(c.isalnum() for c in normalized):
            continue
        key = ALIAS_GROUP.get(normalized, (normalized,))[0]
        if key in seen:
            continue
        result.append(item)
        seen.add(key)
    if len(result) > 100:
        raise ValueError("Enter at most 100 keywords.")
    return result


def saved_bytes(profile: dict) -> bytes:
    import resume
    # Same rule as the resume file endpoints: a PDF inside data/ (raises ValueError otherwise).
    path = resume.safe_resume_path((profile.get("applicant") or {}).get("resume_path"), allow_empty=True)
    if path is None or not path.is_file():
        raise ValueError("No saved resume. Upload a PDF first.")
    with path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    return data


def _count_multicolumn_pairs(lines: list[tuple[float, float, float, float, str]]) -> int:
    """Count side-by-side non-trivial text lines on the same page (multi-column or table hint)."""
    clean = [ln for ln in lines if len(ln[4].strip()) >= 3]
    rows_with_cols: set[int] = set()
    for i in range(len(clean)):
        x0a, y0a, x1a, y1a, _ = clean[i]
        ha = max(1.0, y1a - y0a)
        for j in range(i + 1, len(clean)):
            x0b, y0b, x1b, y1b, _ = clean[j]
            hb = max(1.0, y1b - y0b)
            overlap = min(y1a, y1b) - max(y0a, y0b)
            if overlap <= 0.4 * min(ha, hb):
                continue
            gap = max(x0b - x1a, x0a - x1b)
            if gap >= 20:
                rows_with_cols.add(round((y0a + y0b) / 8.0))
    return len(rows_with_cols)


def extract_pdf_layout(data: bytes) -> tuple[int, str, dict]:
    """Extract page count, text, and cheap ATS layout signals via PyMuPDF."""
    import pymupdf

    if len(data) > MAX_BYTES:
        raise ValueError("Resume must be 5 MB or smaller.")
    if not data.startswith(b"%PDF-"):
        raise ValueError("Choose a valid PDF resume.")
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                raise ValueError("Choose a PDF without password protection.")
            pages = len(doc)
            if not pages or doc.is_repaired:
                raise ValueError("This PDF is damaged or contains no pages. Choose a valid PDF.")
            texts = []
            image_count = 0
            multicolumn_pairs = 0
            fonts: set[str] = set()
            for page in doc:
                texts.append(page.get_text())
                try:
                    image_count += len(page.get_images(full=True))
                except Exception:  # noqa: BLE001
                    pass
                try:
                    info = page.get_text("dict")
                    page_lines: list[tuple[float, float, float, float, str]] = []
                    for blk in info.get("blocks") or []:
                        if blk.get("type") != 0:
                            continue
                        for line in blk.get("lines") or []:
                            spans = line.get("spans") or []
                            line_text = "".join(str(s.get("text") or "") for s in spans)
                            bbox = line.get("bbox")
                            if bbox and len(bbox) == 4 and line_text.strip():
                                page_lines.append((bbox[0], bbox[1], bbox[2], bbox[3], line_text))
                            for span in spans:
                                font = str(span.get("font") or "").strip()
                                if font:
                                    fonts.add(font)
                    multicolumn_pairs += _count_multicolumn_pairs(page_lines)
                except Exception:  # noqa: BLE001
                    pass
            text = "\n".join(texts)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("This PDF could not be opened. Choose a readable PDF.") from exc

    garbled = len(re.findall(r"\(cid:\d+\)|\ufffd", text))
    layout = {
        "image_count": image_count,
        "multicolumn_pairs": multicolumn_pairs,
        "font_count": len(fonts),
        "garbled_count": garbled,
    }
    return pages, text, layout


def extract_pdf(data: bytes) -> tuple[int, str]:
    pages, text, _ = extract_pdf_layout(data)
    return pages, text


def _detect_sections(text: str) -> set[str]:
    found = set()
    for line in text.splitlines():
        clean = " ".join(line.strip().split())
        if not clean or len(clean) > 45:
            continue
        for key, rx in SECTION_PATTERNS.items():
            if rx.match(clean):
                found.add(key)
    return found


def _detect_dates(text: str) -> tuple[int, list[str]]:
    spans: list[tuple[int, int, str]] = []
    for style, rx in (
        ("month_year", DATE_MONTH_YEAR_RX),
        ("num_month", DATE_NUM_MONTH_RX),
        ("year_only", DATE_YEAR_ONLY_RX),
    ):
        for m in rx.finditer(text):
            s, e = m.start(), m.end()
            if any(not (e <= ps or s >= pe) for ps, pe, _ in spans):
                continue
            spans.append((s, e, style))
    styles = sorted({st for _, _, st in spans})
    return len(spans), styles


def _extract_bullets(text: str) -> list[str]:
    bullets = []
    for line in text.splitlines():
        m = BULLET_RX.match(line)
        if m:
            body = " ".join(m.group(1).strip().split())
            if len(body) >= 8:
                bullets.append(body)
    return bullets


def _strip_noise_for_metrics(line: str) -> str:
    s = DATE_MONTH_YEAR_RX.sub(" ", line)
    s = DATE_NUM_MONTH_RX.sub(" ", s)
    s = DATE_YEAR_ONLY_RX.sub(" ", s)
    s = PHONE_RX.sub(" ", s)
    return s


def _extract_skills(text: str) -> list[str]:
    import resume
    found = []
    seen = set()
    for name, rx in _all_skill_patterns().items():
        if rx.search(text):
            key = _normalize(name)
            if key not in seen:
                found.append(name)
                seen.add(key)
    for item in resume.section_skills(text):
        key = _normalize(item)
        if len(key) >= 2 and any(c.isalnum() for c in key) and key not in seen:
            found.append(item)
            seen.add(key)
    return found


def _make_item(key: str, points: int, max_pts: int, reason: str, fix: str | None = None) -> tuple[dict, str | None]:
    points = max(0, min(max_pts, int(points)))
    item = {
        "key": key,
        "part": LABELS[key],
        "points": points,
        "max": max_pts,
        "reason": reason,
    }
    return item, (fix if points < max_pts and fix else None)


def _scale_pts(raw: int, raw_max: int, target_max: int) -> int:
    if raw_max <= 0 or target_max <= 0:
        return 0
    return max(0, min(target_max, round(raw * target_max / raw_max)))


def _score_resume(
    pages: int,
    text: str,
    layout: dict,
    keywords: list[str],
    matched: list[str],
    missing: list[str],
    readable: bool,
) -> tuple[int, list[dict], list[str], int, list[str], list[str]]:
    weights = KEYWORD_MAX if keywords else BASE_MAX
    words_list = re.findall(r"[A-Za-z0-9]+(?:[+'#/-][A-Za-z0-9]+)*", text)
    word_count = len(words_list)
    layout_issues: list[str] = []

    if not readable:
        breakdown = []
        for key, max_pts in weights.items():
            reason = (
                "No readable text was found in this PDF. It looks like a scanned image."
                if key == "readable"
                else "Cannot check until the PDF has readable text."
            )
            breakdown.append({"key": key, "part": LABELS[key], "points": 0, "max": max_pts, "reason": reason})
        fixes = ["Save your resume as a text-based PDF instead of a scanned image."]
        return 0, breakdown, fixes, 0, [], ["no_extractable_text"]

    candidates: list[tuple[int, int, str]] = []  # (gap, priority, fix_text)
    breakdown: list[dict] = []

    def add(key: str, raw: int, raw_max: int, reason: str, fix: str | None, priority: int = 50):
        max_pts = weights[key]
        pts = _scale_pts(raw, raw_max, max_pts)
        item, active_fix = _make_item(key, pts, max_pts, reason, fix)
        breakdown.append(item)
        if active_fix:
            candidates.append((max_pts - pts, priority, active_fix))

    # 1. Readable PDF text
    garbled = layout["garbled_count"]
    if len(text.strip()) < 150:
        add("readable", 5, 15, f"PDF text is readable but very short ({len(text.strip())} characters).",
            "Make sure all resume content is selectable text, not embedded in images.", 100)
    elif garbled >= 5:
        layout_issues.append("garbled_text")
        add("readable", 10, 15, f"PDF text is readable, but {garbled} garbled symbols were detected.",
            "Re-export your resume with standard fonts so ATS parsers read every word.", 90)
    else:
        add("readable", 15, 15, "All text can be read cleanly by an ATS parser.", None, 100)

    # 2. Contact details
    has_email = bool(EMAIL_RX.search(text))
    has_phone = bool(PHONE_RX.search(text))
    has_link = bool(LINK_RX.search(text))
    c_raw = (4 if has_email else 0) + (3 if has_phone else 0) + (3 if has_link else 0)
    c_missing = [lbl for ok, lbl in ((has_email, "email"), (has_phone, "phone number"), (has_link, "LinkedIn or GitHub link")) if not ok]
    if not c_missing:
        c_reason = "Found email, phone number, and profile link."
        c_fix = None
    else:
        c_reason = "Missing " + ", ".join(c_missing) + "."
        c_fix = "Add your " + ", ".join(c_missing) + " near the top of your resume."
    add("contact", c_raw, 10, c_reason, c_fix, 85)

    # 3. Key sections
    sections = _detect_sections(text)
    s_raw = (
        (3 if "summary" in sections else 0)
        + (5 if "experience" in sections else 0)
        + (4 if "skills" in sections else 0)
        + (3 if "education" in sections else 0)
    )
    s_missing = [name for name in ("summary", "experience", "skills", "education") if name not in sections]
    if not s_missing:
        s_reason = "Found Summary, Experience, Skills, and Education headings."
        s_fix = None
    else:
        s_reason = "Missing standard heading(s): " + ", ".join(m.title() for m in s_missing) + "."
        s_fix = "Add clear section headings for " + ", ".join(m.title() for m in s_missing) + "."
    add("sections", s_raw, 15, s_reason, s_fix, 80)

    # 4. Dates on jobs
    date_count, date_styles = _detect_dates(text)
    if date_count >= 2 and len(date_styles) == 1:
        d_raw, d_reason, d_fix = 10, f"Found {date_count} consistent date ranges.", None
    elif date_count >= 2:
        d_raw = 8
        d_reason = f"Found {date_count} date ranges, but formats are mixed."
        d_fix = "Use one date format everywhere (for example: Jan 2022 - Present)."
    elif date_count == 1:
        d_raw = 6
        d_reason = "Found 1 date range. Add dates for every job and degree."
        d_fix = "Add start and end dates (month and year) on each job."
    else:
        d_raw = 0
        d_reason = "No job date ranges found."
        d_fix = "Add start and end dates (month and year) on every role."
    add("dates", d_raw, 10, d_reason, d_fix, 70)

    # 5. Bullet points
    bullets = _extract_bullets(text)
    b_count = len(bullets)
    long_bullets = sum(1 for b in bullets if len(b.split()) > 40)
    if b_count >= 6:
        b_raw = 10 if long_bullets <= 1 else 9
        b_reason = f"Found {b_count} bullet points" + (f" ({long_bullets} are longer than 40 words)." if long_bullets else ".")
        b_fix = "Shorten very long bullets to 1-2 crisp lines." if long_bullets > 1 else None
    elif b_count >= 3:
        b_raw = 7
        b_reason = f"Found {b_count} bullet points. Aim for 6 or more across recent roles."
        b_fix = "Add concise bullet points describing what you built or achieved in each role."
    elif b_count >= 1:
        b_raw = 4
        b_reason = f"Only {b_count} bullet point(s) found."
        b_fix = "Replace dense paragraphs with clear bullet points under each job."
    else:
        b_raw = 0
        b_reason = "No bullet points found."
        b_fix = "Use bullet points to list achievements under each job."
    add("bullets", b_raw, 10, b_reason, b_fix, 68)

    # 6. Numbers and results in bullets
    scan_lines = bullets if bullets else [ln.strip() for ln in text.splitlines() if ln.strip()]
    metric_hits = sum(1 for ln in scan_lines if METRIC_RX.search(_strip_noise_for_metrics(ln)))
    if metric_hits >= 3:
        m_raw, m_reason, m_fix = 10, f"Found numbers or results in {metric_hits} line(s).", None
    elif metric_hits == 2:
        m_raw = 7
        m_reason = "Found numbers or results in 2 lines. Aim for 3 or more."
        m_fix = "Add numbers or results to more bullets (for example: cut deploy time by 30%)."
    elif metric_hits == 1:
        m_raw = 4
        m_reason = "Found numbers or results in only 1 line."
        m_fix = "Add numbers, percentages, or scale to at least 3 bullet points."
    else:
        m_raw = 0
        m_reason = "No numbers or measurable results found."
        m_fix = "Add numbers or results to at least 3 bullet points (time saved, %, scale)."
    add("metrics", m_raw, 10, m_reason, m_fix, 72)

    # 7. Action verbs
    strong_count = 0
    weak_count = 0
    for b in bullets:
        lower = b.casefold().lstrip()
        if any(lower.startswith(w) for w in WEAK_OPENERS):
            weak_count += 1
            continue
        first_word = re.match(r"([a-z]+)", lower)
        if first_word and first_word.group(1) in STRONG_VERBS:
            strong_count += 1
    if not bullets:
        av_raw = 0
        av_reason = "No bullet points to check for action verbs."
        av_fix = "Start job bullets with action verbs like Built, Automated, Reduced, or Led."
    else:
        ratio = strong_count / len(bullets)
        if strong_count >= 3 and ratio >= 0.6:
            av_raw = 8
        elif strong_count >= 2 and ratio >= 0.3:
            av_raw = 5
        elif strong_count >= 1:
            av_raw = 3
        else:
            av_raw = 0
        if weak_count > 0:
            av_raw = max(0, av_raw - (2 if weak_count >= 2 else 1))
            av_reason = (
                f"{strong_count} of {len(bullets)} bullets start with strong action verbs; "
                f"{weak_count} use weak openers like 'responsible for' or 'worked on'."
            )
            av_fix = "Replace weak openers ('responsible for', 'worked on') with strong action verbs."
        elif av_raw == 8:
            av_reason = f"{strong_count} of {len(bullets)} bullets start with strong action verbs."
            av_fix = None
        else:
            av_reason = f"{strong_count} of {len(bullets)} bullets start with strong action verbs."
            av_fix = "Start more bullets with action verbs like Built, Automated, Reduced, or Led."
    add("action_verbs", av_raw, 8, av_reason, av_fix, 60)

    # 8. Length (pages and words)
    if 1 <= pages <= 2 and 250 <= word_count <= 1000:
        l_raw, l_reason, l_fix = 7, f"{pages} page(s), {word_count} words — ideal length.", None
    elif 1 <= pages <= 2 and (150 <= word_count < 250 or 1000 < word_count <= 1300):
        l_raw = 5
        l_reason = f"{pages} page(s), {word_count} words — slightly short or long."
        l_fix = "Aim for 250-1000 words across 1-2 pages."
    elif pages == 3 and word_count <= 1400:
        l_raw = 4
        l_reason = f"3 pages, {word_count} words — a bit long for most roles."
        l_fix = "Trim older details to fit cleanly on 1-2 pages."
    else:
        l_raw = 2
        l_reason = f"{pages} page(s), {word_count} words — outside the typical 1-2 page range."
        l_fix = "Aim for 1-2 pages and 250-1000 words so key experience stands out."
    add("length", l_raw, 7, l_reason, l_fix, 55)

    # 9. Simple layout
    lay_notes = []
    if layout["multicolumn_pairs"] >= 3:
        layout_issues.append("multi_column_or_table")
        lay_notes.append("multi-column or table layout detected")
    if layout["image_count"] >= 3:
        layout_issues.append("many_images")
        lay_notes.append(f"{layout['image_count']} images found")
    if layout["font_count"] > 6:
        layout_issues.append("many_fonts")
        lay_notes.append(f"{layout['font_count']} different fonts used")
    if garbled >= 5:
        lay_notes.append(f"{garbled} garbled symbols found")
    if not lay_notes:
        lay_raw, lay_reason, lay_fix = 5, "Clean single-column layout that ATS tools parse easily.", None
    elif len(lay_notes) == 1:
        lay_raw = 2 if layout["multicolumn_pairs"] >= 3 else 3
        lay_reason = "Layout warning: " + lay_notes[0] + "."
        lay_fix = "Use a simple single-column layout with minimal tables, images, and fonts."
    else:
        lay_raw = 1
        lay_reason = "Layout warnings: " + ", ".join(lay_notes) + "."
        lay_fix = "Switch to a clean single-column template without tables or heavy graphics."
    add("layout", lay_raw, 5, lay_reason, lay_fix, 58)

    # 10. Skills depth
    skills_found = _extract_skills(text)
    sk_count = len(skills_found)
    if sk_count >= 10:
        sk_raw, sk_reason, sk_fix = 10, f"Found {sk_count} distinct skills and tools.", None
    elif sk_count >= 6:
        sk_raw = 8
        sk_reason = f"Found {sk_count} distinct skills. Adding more relevant tools can help."
        sk_fix = "List your core tools, languages, and platforms clearly in a Skills section."
    elif sk_count >= 3:
        sk_raw = 6
        sk_reason = f"Found {sk_count} distinct skills."
        sk_fix = "Expand your Skills section with concrete tools and technologies you use."
    elif sk_count >= 1:
        sk_raw = 3
        sk_reason = f"Only {sk_count} skill(s) recognized."
        sk_fix = "Add a clear Skills section listing the tools and technologies you know."
    else:
        sk_raw = 0
        sk_reason = "No recognizable skills listed."
        sk_fix = "Add a Skills section with the specific tools and skills for your target role."
    add("skills", sk_raw, 10, sk_reason, sk_fix, 75)

    # 11. Optional keyword match
    if keywords:
        if not missing:
            k_reason = f"All {len(keywords)} job keyword(s) found in your resume."
            k_fix = None
        else:
            shown = ", ".join(missing[:4])
            k_reason = f"Matched {len(matched)} of {len(keywords)} job keywords. Missing: {shown}."
            k_fix = f"If you actually have experience with them, mention: {shown}."
        add("keywords", len(matched), len(keywords), k_reason, k_fix, 95)

    total = sum(item["points"] for item in breakdown)
    candidates.sort(key=lambda t: (-t[0], -t[1]))
    seen_fix = set()
    fixes = []
    for _, _, f in candidates:
        if f not in seen_fix:
            fixes.append(f)
            seen_fix.add(f)
        if len(fixes) >= 5:
            break
    return total, breakdown, fixes, word_count, skills_found, layout_issues


def _suggest_roles_rules(text: str, normalized: str) -> list[dict]:
    scored = []
    for idx, (title, terms) in enumerate(ROLE_PROFILES):
        evidence: list[str] = []
        seen_ev = set()
        for term in terms:
            found = _find_display_term(term, text, normalized)
            if found:
                key = _normalize(found)
                if key not in seen_ev:
                    evidence.append(found)
                    seen_ev.add(key)
        if evidence:
            # Prefer roles with exact title match inside the resume too.
            title_bonus = 2 if _word_match(title, normalized) else 0
            scored.append((len(evidence) + title_bonus, len(evidence), -idx, title, evidence))
    scored.sort(reverse=True)

    # First keep strong matches (2+ evidence terms); fall back to 1-term hits only if needed to reach 3.
    picked = [row for row in scored if row[1] >= 2][:6]
    if len(picked) < 3:
        used = {row[3] for row in picked}
        for row in scored:
            if row[3] not in used:
                picked.append(row)
                used.add(row[3])
            if len(picked) >= 3:
                break

    roles = []
    for _, _, _, title, evidence in picked:
        ev = evidence[:4]
        roles.append({
            "title": title,
            "why": f"Matches {', '.join(ev)} in your resume.",
            "evidence": ev,
        })
    return roles


def _hallucinated_skill_in_why(why: str, resume_normalized: str) -> bool:
    """Reject any role explanation that names a known technical skill absent from the resume."""
    for name, rx in _all_skill_patterns().items():
        if rx.search(why):
            # If the skill appears in resume (by regex or alias), it is grounded.
            if not rx.search(resume_normalized) and not _word_match(name, resume_normalized):
                return True
    return False


def _validate_ollama_roles(reply, raw_text: str, normalized: str) -> list[dict]:
    if not isinstance(reply, dict):
        return []
    raw_roles = reply.get("roles")
    if not isinstance(raw_roles, list):
        return []
    out = []
    seen_titles = set()
    for item in raw_roles:
        if not isinstance(item, dict):
            continue
        title = " ".join(str(item.get("title") or "").split())
        if not (3 <= len(title) <= 60) or "\n" in title or title.casefold() in PLACEHOLDER_TITLES:
            continue
        title_key = title.casefold()
        if title_key in seen_titles:
            continue
        raw_ev = item.get("evidence")
        if not isinstance(raw_ev, list):
            continue
        evidence = []
        seen_ev = set()
        for ev in raw_ev:
            if not isinstance(ev, str):
                continue
            ev_clean = " ".join(ev.split())
            if not (2 <= len(ev_clean) <= 50):
                continue
            matched = _find_display_term(ev_clean, raw_text, normalized)
            if matched:
                ev_key = _normalize(matched)
                if ev_key not in seen_ev:
                    evidence.append(matched)
                    seen_ev.add(ev_key)
        if not evidence:
            continue
        evidence = evidence[:4]
        why = " ".join(str(item.get("why") or "").split())
        if len(why) < 5 or len(why) > 180:
            why = f"Matches {', '.join(evidence)} in your resume."
        if _hallucinated_skill_in_why(why, normalized):
            continue
        if not any(_word_match(ev, _normalize(why)) for ev in evidence):
            why = f"{why.rstrip('.')}. Evidence: {', '.join(evidence)}."
        out.append({"title": title, "why": why, "evidence": evidence})
        seen_titles.add(title_key)
        if len(out) >= 6:
            break
    return out


def _refine_roles_with_ollama(
    raw_text: str,
    normalized: str,
    skills_found: list[str],
    rule_roles: list[dict],
    profile: dict | None,
) -> tuple[list[dict], str]:
    """Refine rule-based roles using ONLY the hosted Ollama server (never Groq/external LLMs)."""
    import llm

    c = llm.cfg(profile or {})
    ollama_url = (
        os.environ.get("JOBHUB_OLLAMA_URL")
        or ((profile or {}).get("llm") or {}).get("ollama_url")
        or ""
    ).strip()
    if not ollama_url:
        return rule_roles, "rules"
    model = (
        os.environ.get("JOBHUB_ATS_MODEL")
        or c.get("ats_model")
        or llm.DEFAULTS["ats_model"]
    )
    # Hard-pin provider to Ollama and disable fallback so resume text never leaves to Groq/OpenAI.
    ats_cfg = {
        "provider": "ollama",
        "fallback_provider": "none",
        "ollama_url": ollama_url,
        "model": model,
        "timeout_sec": ATS_TIMEOUT_SEC,
    }
    excerpt = raw_text[:3500]
    skills_str = ", ".join(skills_found[:25]) or "(none detected)"
    rule_titles = ", ".join(r["title"] for r in rule_roles) or "(none)"
    prompt = (
        "Suggest 3 to 6 job titles this candidate can apply for, based ONLY on the resume below.\n"
        "Strict rules:\n"
        "- Never invent skills, tools, employers, or experience not in the resume.\n"
        "- Each role must have \"evidence\": 1 to 4 exact words copied from the resume.\n"
        "- Each \"why\" must be one short plain sentence mentioning those evidence words.\n"
        "Reply with ONE JSON object only:\n"
        "{\"roles\": [{\"title\": \"...\", \"why\": \"...\", \"evidence\": [\"...\", \"...\"]}]}\n\n"
        f"SKILLS FOUND: {skills_str}\n"
        f"INITIAL IDEAS: {rule_titles}\n\n"
        f"RESUME:\n{excerpt}"
    )
    try:
        reply = llm.chat_json(prompt, ats_cfg, retries=0)
    except Exception:  # noqa: BLE001 - any Ollama failure falls back to rule-based roles
        return rule_roles, "rules"

    validated = _validate_ollama_roles(reply, raw_text, normalized)
    if not validated:
        return rule_roles, "rules"
    if len(validated) >= 3:
        return validated[:6], "ollama"
    # Supplement with non-duplicate rule-based roles to reach 3 when Ollama returned only 1-2 valid ones.
    merged = list(validated)
    seen = {r["title"].casefold() for r in merged}
    for r in rule_roles:
        if r["title"].casefold() not in seen:
            merged.append(r)
            seen.add(r["title"].casefold())
        if len(merged) >= 3:
            break
    return merged, "ollama+rules"


def analyze(
    data: bytes,
    keywords: list[str] | str = (),
    *,
    fallback_keywords: list[str] | None = None,
    profile: dict | None = None,
    use_llm: bool = False,
) -> dict:
    pages, text, layout = extract_pdf_layout(data)
    parsed_keywords = parse_keywords(keywords) if keywords else []
    normalized = _normalize(text)

    def present(keyword: str) -> bool:
        # Avoid false positives such as Java in JavaScript, or Go in Google.
        return _word_match(keyword, normalized)

    if not parsed_keywords and fallback_keywords:
        parsed_keywords = [k for k in parse_keywords(fallback_keywords) if present(k)][:4]
    matched = [k for k in parsed_keywords if present(k)]
    missing = [k for k in parsed_keywords if k not in matched]
    readable = any(c.isalnum() for c in normalized)

    score, breakdown, fixes, words, skills_found, layout_issues = _score_resume(
        pages=pages,
        text=text,
        layout=layout,
        keywords=parsed_keywords,
        matched=matched,
        missing=missing,
        readable=readable,
    )

    if readable:
        rule_roles = _suggest_roles_rules(text, normalized)
        if use_llm:
            roles, roles_source = _refine_roles_with_ollama(text, normalized, skills_found, rule_roles, profile)
        else:
            roles, roles_source = rule_roles, "rules"
    else:
        roles, roles_source = [], "rules"

    return {
        "valid": readable and not missing,
        "readable": readable,
        "score": score,
        "pages": pages,
        "words": words,
        "chars": len(text),
        "extractor": "pymupdf",
        "breakdown": breakdown,
        "fixes": fixes,
        "roles": roles,
        "roles_source": roles_source,
        "skills_found": skills_found[:30],
        "layout_issues": layout_issues,
        "matched_keywords": matched,
        "verified_keywords": matched,
        "missing_keywords": missing,
        "keyword_coverage_pct": round(100 * len(matched) / len(parsed_keywords)) if readable and parsed_keywords else None,
        "note": NOTE,
    }
