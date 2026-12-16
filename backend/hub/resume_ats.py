"""Read-only PDF text and keyword coverage checks for the mobile resume checker."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024
ALIASES = (
    ("kubernetes", "k8s"),
    ("amazon web services", "aws"),
    ("google cloud platform", "gcp"),
)
ALIAS_GROUP = {term: group for group in ALIASES for term in group}


def _normalize(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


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


def extract_pdf(data: bytes) -> tuple[int, str]:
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
            text = "\n".join(page.get_text() for page in doc)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("This PDF could not be opened. Choose a readable PDF.") from exc
    return pages, text


def analyze(data: bytes, keywords: list[str], *, fallback_keywords: list[str] | None = None) -> dict:
    pages, text = extract_pdf(data)
    keywords = parse_keywords(keywords)
    normalized = _normalize(text)

    def present(keyword: str) -> bool:
        # Avoid false positives such as Java in JavaScript, or Go in Google.
        key = _normalize(keyword)
        return any(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", normalized)
                   for term in ALIAS_GROUP.get(key, (key,)))

    if not keywords and fallback_keywords:
        keywords = [k for k in parse_keywords(fallback_keywords) if present(k)][:4]
    matched = [k for k in keywords if present(k)]
    missing = [k for k in keywords if k not in matched]
    readable = any(c.isalnum() for c in normalized)
    return {
        "valid": readable and not missing,
        "readable": readable,
        "pages": pages,
        "chars": len(text),
        "extractor": "pymupdf",
        "matched_keywords": matched,
        "verified_keywords": matched,
        "missing_keywords": missing,
        "keyword_coverage_pct": round(100 * len(matched) / len(keywords)) if readable and keywords else None,
        "note": "Keyword coverage measures extractable PDF text, not an employer's ATS score or hiring eligibility.",
    }
