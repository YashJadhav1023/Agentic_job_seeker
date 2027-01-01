"""The uploaded resume is the single source of truth for scoring, email attachments and the apply bots.

* `save_upload()` writes it to applicant.resume_path (atomically), keeps the last few versions in data/resumes/,
  remembers the original filename (used as the email attachment name) and clears the text cache.
* `info()` tells the app exactly which file the server is using (size, hash, upload time, first line, skills).
* `suggest_profile()` reads the resume and proposes profile values: contact details, skills and, with an LLM,
  the job titles to search for. `apply_suggestion()` merges them so job search follows the uploaded resume.
"""
from __future__ import annotations

import copy
import hashlib
import os
import re
from datetime import datetime
from pathlib import Path

import core

HISTORY_KEEP = 5
# What the old profile.example.yaml held. Profiles seeded before it was blanked still say it: none of it is a fact about him.
SAMPLE_VALUES = {
    "applicant.name": "your name", "applicant.email": "you@example.com", "applicant.phone": "+91xxxxxxxxxx",
    "applicant.linkedin": "https://linkedin.com/in/your-handle", "applicant.github": "https://github.com/your-handle",
    "applicant.portfolio": "https://your-portfolio.com",
    "applicant.education.university": "your college", "experience.current_company": "your company",
    "hr_outreach.gmail_user": "you@gmail.com",
}
# Real values for many people: a sample only while the neighbour still holds its sample.
_SAMPLE_BESIDE = {
    **{field: (value, "experience.current_company") for field, value in (
        ("experience.current_title", "devops engineer"), ("experience.role_label", "devops & cloud engineer"),
        ("applicant.headline", "devops & cloud engineer"))},
    **{f"applicant.education.{key}": (value, "applicant.education.university") for key, value in (
        ("degree", "b.tech computer science"), ("branch", "computer science"), ("highest_level", "bachelor's"),
        ("graduation_year", "2025"), ("gpa", "8.0"))},
}
# Numbers he may well have meant: the sample only as the whole seeded block beside the seeded employer.
_SAMPLE_PAY = {"expected_ctc_inr": 600000, "min_ctc_inr": 450000, "current_ctc_inr": 0, "notice_period_days": 30}
PLACEHOLDERS = {*SAMPLE_VALUES.values(), ""}


def _value(profile: dict, field: str) -> str:
    at = profile
    for step in field.split("."):
        at = at.get(step) if isinstance(at, dict) else None
    return "" if at is None else str(at).strip().lower()


def is_placeholder(profile: dict, field: str) -> bool:
    """The field holds the sample value of the old example file."""
    sample, beside = SAMPLE_VALUES.get(field), None
    if field in _SAMPLE_BESIDE:
        sample, beside = _SAMPLE_BESIDE[field]
    return bool(sample) and _value(profile, field) == sample and (beside is None or is_placeholder(profile, beside))


def without_placeholders(profile: dict) -> dict:
    """A copy in which every sample value is empty, for reading facts."""
    out = copy.deepcopy(profile)
    for field in (*SAMPLE_VALUES, *_SAMPLE_BESIDE):
        if is_placeholder(profile, field):
            *way, last = field.split(".")
            at = out
            for step in way:
                at = at[step]
            at[last] = ""
    pay = profile.get("compensation")
    if is_placeholder(profile, "experience.current_company") and isinstance(pay, dict) and all(pay.get(k) == v for k, v in _SAMPLE_PAY.items()):
        out["compensation"].update(dict.fromkeys(_SAMPLE_PAY))
    return out


def history_dir() -> Path:
    d = core.ROOT / "data" / "resumes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name or "resume").stem).strip("._") or "resume"
    return stem[:60] + ".pdf"


def safe_resume_path(raw: str | Path | None, *, allow_empty: bool = False) -> Path | None:
    """Resolve applicant.resume_path and ensure it is a .pdf inside core.ROOT / 'data'."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if allow_empty:
            return None
        raise ValueError("applicant.resume_path is not set")
    if not isinstance(raw, (str, Path)):
        raise ValueError("applicant.resume_path must be a .pdf path inside data/")
    data_dir = (core.ROOT / "data").resolve()
    try:
        resolved = Path(raw).resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValueError("applicant.resume_path must be a .pdf path inside data/") from exc
    if resolved == data_dir or not resolved.is_relative_to(data_dir) or resolved.suffix.lower() != ".pdf":
        raise ValueError("applicant.resume_path must be a .pdf path inside data/")
    return resolved


def pdf_problem(data: bytes) -> str:
    """Why these bytes can not be sent as a PDF, in words; "" when they can."""
    if not data:
        return "is empty"
    if b"%PDF-" not in data[:1024]:
        return "is not a PDF"
    if b" obj" in data:  # a file with content: it must open, and an end that is cut off is not repaired in silence
        import pymupdf
        try:
            with pymupdf.open(stream=data, filetype="pdf") as doc:
                broken = not doc.needs_pass and (not len(doc) or doc.is_repaired and b"%%EOF" not in data[-2048:])
        except Exception:  # noqa: BLE001 - whatever the reader says: nobody else could open it either
            broken = True
        if broken:
            return "is damaged"
    return ""


_checked: dict = {}  # path -> (time and size of the file, answer)


def problem(path) -> str:
    """One check before a run, a form and a mail: "" when this saved file can be sent, else why not, in words. A resume that is
    byte for byte the uploaded one was checked at the upload."""
    try:
        p = Path(path)
        stat = p.stat()
        mark = (stat.st_mtime_ns, stat.st_size)
        if (known := _checked.get(str(p))) and known[0] == mark:
            return known[1]
        data = p.read_bytes()
    except (OSError, TypeError, ValueError):
        return "is missing on the server"
    meta = core.kv_get("resume:meta") or {}
    why = "" if data and hashlib.sha256(data).hexdigest() == meta.get("sha256") else pdf_problem(data)
    _checked[str(p)] = (mark, why)
    return why


def tell_damage(profile: dict) -> None:
    """The owner is told once about a saved resume that can not be sent any more."""
    path = (profile.get("applicant") or {}).get("resume_path")
    if not path or not Path(path).is_file() or not (why := problem(path)):
        return
    import alerts
    alerts.queue(f"resume_damaged:{Path(path).stat().st_mtime_ns}", "Your resume must be uploaded again",
                 f"The saved resume {why}. Nothing is sent with it: applications and emails wait until you upload it again.")


def save_upload(profile: dict, data: bytes, filename: str) -> dict:
    import composer
    dest = safe_resume_path((profile.get("applicant") or {}).get("resume_path"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".upload")
    with tmp.open("wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())  # a power cut right after the upload must not leave an empty file
    tmp.replace(dest)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    (history_dir() / f"{ts}_{_safe_name(filename)}").write_bytes(data)
    for old in sorted(history_dir().glob("*.pdf"))[:-HISTORY_KEEP]:
        old.unlink(missing_ok=True)
    core.kv_set("resume:meta", {"original_filename": _safe_name(filename), "uploaded_at": core.now_iso(),
                                "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)})
    composer._cache.clear()
    return info(profile)


def attachment_name(profile: dict) -> str:
    meta = core.kv_get("resume:meta") or {}
    if meta.get("original_filename"):
        return meta["original_filename"]
    name = re.sub(r"[^A-Za-z0-9]+", "_", profile["applicant"].get("name") or "").strip("_")
    return f"{name}_Resume.pdf" if name and name.lower() != "your_name" else "Resume.pdf"


def info(profile: dict) -> dict:
    import composer
    try:  # a stored path outside data/ (saved before the rule existed) is never read
        p = safe_resume_path((profile.get("applicant") or {}).get("resume_path"), allow_empty=True)
    except ValueError as exc:
        return {"exists": False, "path": "", "hint": str(exc)}
    if p is None or not p.exists():
        return {"exists": False, "path": str(p or ""), "hint": "upload your resume PDF in Settings > Resume"}
    data = p.read_bytes()
    text = composer.resume_text(str(p))
    meta = core.kv_get("resume:meta") or {}
    first = next((l.strip() for l in text.splitlines() if l.strip()), "")
    return {"exists": True, "path": str(p), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()[:16],
            "modified": datetime.fromtimestamp(p.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
            "uploaded_at": meta.get("uploaded_at"), "original_filename": meta.get("original_filename"),
            "attachment_name": attachment_name(profile), "first_line": first[:120], "text_chars": len(text),
            "readable": len(text) > 200 or bool(EMAIL.search(text) or find_phone(text) or section_skills(text)), "skills": composer.skills_in(text, profile),
            "experience": composer.estimate_resume_experience(text),
            "history": [f.name for f in sorted(history_dir().glob("*.pdf"), reverse=True)]}


# ---------------------------------------------------------------- resume -> profile
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<!\d)(?:\+\d[\d ]{0,3}\d(?:[\d ]|-(?=\d)){6,15}\d|\d(?:[\d ]|-(?=\d)){7,14}\d)(?!\d)")


_DATES = re.compile(r"(?<!\d)(?:(?:19|20)\d\d[- ]\d\d[- ]\d\d|\d\d[- ]\d\d[- ](?:19|20)\d\d|(?:19|20)\d\d *- *(?:19|20)\d\d)(?!\d)")
# A label stands right before its number; "mobile app with 10 000 000 users" labels nothing.
_PHONE_LABEL = re.compile(r"\b(?:tel|telephone|telefon|phone|mobile|mob|cell|whatsapp|contact)\b\.?(?:\s*(?:no\.?|number))?\s*[:\-]?\s*(?=[+(\d])", re.I)
_HEADING = re.compile(
    r"(?:(?:work|professional|technical|key|core|personal|employment)\s+)?(?:contact(?:\s+(?:details|information|info))?|profile|"
    r"summary|objective|about(?:\s+me)?|skills(?:\s*(?:&|and)\s*\w+)?|experience|volunteer\s+work|education|qualifications|languages|certifications?|"
    r"licen[cs]es|projects|achievements|awards|interests|hobbies|references|details|publications|training|volunteering|history|activities)\s*:?", re.I)
_SKILLS_HEADING = re.compile(r"(?:technical\s+|key\s+|core\s+)?skills(?:\s*(?:&|and)\s*\w+)?:?", re.I)
_DOCUMENT_TITLE = re.compile(r"(?:resume|r\u00e9sum\u00e9|cv|curriculum vitae)", re.I)
_COLUMN_END = "\x00"


def find_phone(text: str) -> str:
    """The phone number: one on a labelled line first. A date or a span of years is no number."""
    lines = sorted(text.splitlines(), key=lambda line: not _PHONE_LABEL.search(line))  # stable: labelled lines first
    for line in lines:
        if m := PHONE.search(_DATES.sub("|", line)):
            return re.sub(r"[\s-]", "", m.group(0))
    return ""


def _columns(path: str, text: str) -> list:
    """The resume as columns of (line, font size) in reading order: a full-width head, then left, then right."""
    try:
        import pymupdf
        out = []
        with pymupdf.open(path) as doc:
            for page in doc:
                blocks = []
                for b in page.get_text("dict")["blocks"]:
                    lines = [("".join(s["text"] for s in l["spans"]), max(s["size"] for s in l["spans"]))
                             for l in b.get("lines", []) if l["spans"]]
                    if lines:
                        blocks.append((*b["bbox"], lines))
                out += [[line for b in column for line in b[4]] for column in _split(blocks)]
        known = {line.strip() for line in text.splitlines()}
        if any(out) and all(line.strip() in known for column in out for line, _ in column):  # the same reading of the same file
            return out
    except Exception:  # noqa: BLE001 - no layout to be had: the plain text is one column
        pass
    return [[(line, 0) for line in text.splitlines()]]


def _split(blocks: list) -> list:
    """Blocks (x0, y0, x1, y1, lines) of one page as columns, when a gutter runs through it below any full-width head."""
    for gutter in sorted({b[0] for b in blocks}):
        left, right = [b for b in blocks if b[2] <= gutter], [b for b in blocks if b[0] >= gutter]
        across = [b for b in blocks if b not in left and b not in right]
        if not left or not right or min(sum(len(b[4]) for b in side) for side in (left, right)) < 2:
            continue
        top = min(b[1] for b in left + right)
        side_by_side = min(b[1] for b in right) < max(b[3] for b in left) and min(b[1] for b in left) < max(b[3] for b in right)
        if side_by_side and all(b[3] <= top + 1 for b in across):
            return [sorted(group, key=lambda b: (b[1], b[0])) for group in (across, left, right) if group]
    return [blocks]


def _name(columns: list) -> str:
    """The largest of the first lines that stand above any section heading."""
    found = []
    for column in columns:
        head = []
        for line, size in column:
            s = line.strip()
            if _HEADING.fullmatch(s):
                break
            if s and len(s) <= 40 and not _DOCUMENT_TITLE.fullmatch(s) and not re.search(r"[\d@|:/]", s):
                head.append((round(size, 1), s))
        found += head[:3]
    return max(found, key=lambda x: x[0])[1] if found else ""


def section_skills(text: str) -> list:
    """Items listed under a 'Skills' heading (comma / pipe / bullet separated), no LLM needed."""
    out, on, mixed = [], False, False
    for line in text.split("\n"):
        s = line.strip()
        if _SKILLS_HEADING.fullmatch(s):
            on = True
            continue
        listed = re.search(r"[,|\u2022\u00b7;]", s)
        # A heading ends the list. An unknown one in capitals only after skills written normally: a list in capitals stays.
        # "Languages:" or "Cloud:" inside the list is a group of it.
        if on and (s == _COLUMN_END or not s.endswith(":") and (_HEADING.fullmatch(s) or s.isupper() and len(s) > 4 and not listed and mixed)):
            on = mixed = False
            continue
        if on and s and not s.endswith(":"):
            mixed = mixed or not s.isupper()
            body = s.split(":", 1)[1] if ":" in s and len(s.split(":", 1)[0]) < 40 else s
            for item in re.split(r"[,|•·;/]| - ", body):
                item = item.strip(" .\t")
                if 2 <= len(item) <= 30 and not re.search(r"\d{4}", item):
                    out.append(item)
    return list(dict.fromkeys(out))[:60]


def suggest_profile(profile: dict, use_llm: bool = True) -> dict:
    import composer
    import llm
    text = composer.resume_text(profile["applicant"]["resume_path"])
    if not text.strip():
        return {"error": "resume has no readable text (scanned image PDF?)"}
    columns = _columns(profile["applicant"]["resume_path"], text)
    sugg = {"applicant": {}, "search": {}, "via": "rules"}
    if name := _name(columns):
        sugg["applicant"]["name"] = name.title() if name.isupper() else name
    if (m := EMAIL.search(text)):
        sugg["applicant"]["email"] = m.group(0)
    if phone := find_phone(text):
        sugg["applicant"]["phone"] = phone
    if (m := re.search(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w-]+", text, re.I)):
        sugg["applicant"]["linkedin"] = "https://" + re.sub(r"^https?://", "", m.group(0))
    if (m := re.search(r"(?:https?://)?github\.com/[\w-]+", text, re.I)):
        sugg["applicant"]["github"] = "https://" + re.sub(r"^https?://", "", m.group(0))
    sugg["search"]["skills"] = section_skills(f"\n{_COLUMN_END}\n".join("\n".join(line for line, _ in c) for c in columns))
    exp_est = composer.estimate_resume_experience(text)
    sugg["resume_experience"] = exp_est
    if exp_est.get("estimated_years") is not None:
        sugg["applicant"]["experience_years"] = composer._fmt_years(exp_est["estimated_years"])
    c = llm.cfg(profile)
    if use_llm and llm.available(c)[0]:
        prompt = ("Read this resume and return ONE JSON object: {\"headline\": str, \"experience_years\": number, "
                  "\"current_location\": str|null, \"skills\": [str, max 40], \"job_titles\": [5-10 job titles this person "
                  "should search for, matching their level], \"title_keywords\": [6-15 lowercase single words or short phrases "
                  "that appear in suitable job titles], \"exclude_title_words\": [lowercase seniority words to exclude, "
                  "e.g. senior, lead, manager, only if the person is junior]}.\n\nDATA:\n<resume>\n" + text[:8000] + "\n</resume>")
        try:
            out = llm.chat_json(prompt, c)
            if isinstance(out, dict):
                sugg["via"] = f"llm:{c['provider']}"
                if out.get("headline"):
                    sugg["applicant"]["headline"] = str(out["headline"])[:120]
                if isinstance(out.get("experience_years"), (int, float)):
                    sugg["applicant"]["experience_years"] = str(out["experience_years"])
                if out.get("current_location"):
                    sugg["applicant"]["current_location"] = str(out["current_location"])[:60]
                skills = [str(s)[:40] for s in out.get("skills") or [] if s]
                sugg["search"]["skills"] = list(dict.fromkeys(skills + sugg["search"]["skills"]))[:60]
                titles = [str(t)[:60] for t in out.get("job_titles") or [] if t][:10]
                if titles:
                    sugg["search"]["keywords"] = titles
                words = [re.escape(str(w).lower()[:40].strip()) for w in out.get("title_keywords") or [] if str(w or "").strip()][:15]
                if words:
                    sugg["search"]["title_include"] = "|".join(words)
                excl = [str(w).strip().lower() for w in out.get("exclude_title_words") or [] if str(w or "").strip()][:15]
                if excl or out.get("exclude_title_words") == []:  # it says: nothing to exclude
                    sugg["search"]["title_exclude"] = "|".join(r"\b" + re.escape(w) + r"\b" for w in excl)
        except llm.LLMError as e:
            sugg["llm_error"] = str(e)[:200]
    if use_llm and not sugg["search"].get("keywords"):
        sugg.setdefault("llm_error", "No job titles could be read from the resume, because the AI is not available or named none. "
                                     "Choose your target job titles in the profile.")
    return sugg


def apply_suggestion(profile: dict, sugg: dict, replace_search: bool) -> dict:
    """Merge a suggestion into the profile dict (returns what changed). Contact fields are only filled when they still
    hold the example placeholders; search.skills is always refreshed; keywords / title rules only with replace_search."""
    import profile_settings
    changed = {}
    a = profile.setdefault("applicant", {})
    for k, v in (sugg.get("applicant") or {}).items():
        field = f"applicant.{k}"
        if v and (not _value(profile, field) or is_placeholder(profile, field)) and str(a.get(k, "")) != str(v):
            a[k] = v
            changed[f"applicant.{k}"] = v
    s = profile.setdefault("search", {})
    ss = sugg.get("search") or {}
    if ss.get("skills") and ss["skills"] != s.get("skills"):
        s["skills"] = ss["skills"]
        changed["search.skills"] = len(ss["skills"])
    if replace_search:
        for k in ("keywords", "title_include", "title_exclude"):
            if k in ss and not ss[k] and s.get(k) not in (profile_settings.SAMPLE_EXCLUDE, s.get(f"{k}_from_resume")):
                continue  # nothing to exclude, says the AI; his own words stay
            if k in ss and ss[k] != s.get(k):
                s[k] = ss[k]
                changed[f"search.{k}"] = ss[k]
            if k != "keywords" and k in ss:
                s[f"{k}_from_resume"] = ss[k]  # read from the resume, not set by him: it follows when he chooses other titles
    return changed


def update_profile(sugg: dict, replace_search: bool) -> dict:
    """Merge a suggestion into the profile as it is now: reload it under the lock, so edits saved while the
    suggestion was being made (such as the owner's switch back to preview) are kept. Returns what changed."""
    target = core.PROFILE_PATH
    if target.name == "profile.example.yaml":
        target = target.with_name("profile.yaml")
    with core.profile_lock(target):
        profile = core.stored_profile()
        changed = apply_suggestion(profile, sugg, replace_search)
        if changed:
            write_profile(profile)
    return changed


def write_profile(profile: dict) -> None:
    import yaml
    target = core.PROFILE_PATH
    if target.name == "profile.example.yaml":  # never overwrite the template
        target = target.with_name("profile.yaml")
    with core.profile_lock(target):
        tmp = target.with_suffix(".tmp")
        tmp.write_text(yaml.safe_dump(profile, sort_keys=False, allow_unicode=True))
        tmp.replace(target)
        core.PROFILE_PATH = target
