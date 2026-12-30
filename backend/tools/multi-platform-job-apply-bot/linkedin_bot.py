"""
╔══════════════════════════════════════════════════════════════╗
║        LinkedIn Easy Apply Bot — Rayees Yousuf               ║
║        Selenium-based Job Application Automation             ║
╚══════════════════════════════════════════════════════════════╝

Requirements:
    pip install selenium webdriver-manager

Run:
    python job_bot.py
"""

import time
import random
import logging
from datetime import datetime
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    NoSuchElementException, TimeoutException,
    ElementNotInteractableException, StaleElementReferenceException
)
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options

import config  # apna config.py

try:
    import hub_answers
except ImportError:  # loaded by file path (tests, one-off runs): the module sits next to this file
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).resolve().parent))
    import hub_answers

# ─── Logging Setup ────────────────────────────────────────────
log_file = f"applications_{datetime.now().strftime('%Y%m%d_%H%M')}.log"
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler(log_file),
        logging.StreamHandler()
    ]
)
log = logging.getLogger(__name__)


# ─── Helper: Human-like delay ─────────────────────────────────
def sleep(min_s=1.0, max_s=3.0):
    time.sleep(random.uniform(min_s, max_s))


# ─── Helper: Type like a human ────────────────────────────────
def human_type(element, text):
    element.clear()
    for char in str(text):
        element.send_keys(char)
        time.sleep(random.uniform(0.03, 0.12))


# ─── Browser Setup ────────────────────────────────────────────
HEADLESS = __import__("os").getenv("JOBHUB_HEADLESS", "1") == "1"


def get_driver():
    import os, re, subprocess
    options = Options()
    # job-hub patch: return once the DOM is ready; LinkedIn keeps connections open so "load" can hang
    options.page_load_strategy = "eager"
    if HEADLESS:
        # job-hub patch: run fully in the background (no window), normal desktop UA so LinkedIn serves the real UI
        options.add_argument("--headless=new")
        options.add_argument("--window-size=1366,900")
        # job-hub patch: Chrome exits at start-up inside the non-root Docker container without these
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        major = "156"
        try:
            out = subprocess.run([os.getenv("JOBHUB_CHROME", ""), "--version"], capture_output=True, text=True,
                                 timeout=10).stdout
            major = re.search(r"(\d+)\.", out).group(1)
        except Exception:
            pass
        options.add_argument(f"--user-agent=Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                             f"(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36")
    else:
        options.add_argument("--start-maximized")
    
    # ── PERSISTENT PROFILE TO REMEMBER LOGINS AND FORMS ──
    user_data_dir = os.getenv("JOBHUB_LINKEDIN_PROFILE") or os.path.join(os.getcwd(), "chrome_profile")
    options.add_argument(f"user-data-dir={user_data_dir}")

    if os.getenv("JOBHUB_CHROME"):
        options.binary_location = os.getenv("JOBHUB_CHROME")
    options.add_argument("--password-store=basic")
    driver = webdriver.Chrome(options=options)  # job-hub patch: Selenium Manager picks the matching driver

    return driver


# ─── LinkedIn Login ───────────────────────────────────────────
def linkedin_login(driver):
    """job-hub patch: no stdin. Reuse the saved session, else wait for the user to log in manually."""
    log.info("Opening LinkedIn feed...")
    driver.get("https://www.linkedin.com/feed/")
    waited = 0
    while any(x in driver.current_url for x in ("login", "authwall", "checkpoint", "signup")):
        if HEADLESS:
            log.error("Saved LinkedIn session expired or missing - run login_platform('linkedin'), then re-run.")
            return False
        if waited == 0:
            log.info("Not logged in - log in manually in the Chrome window (Google/OTP ok). Waiting up to 10 min...")
        if waited >= 600:
            return False
        time.sleep(5); waited += 5
    log.info("Logged-in session found")
    return True


# ─── Search Jobs ──────────────────────────────────────────────
# job-hub patch (B48): LinkedIn geoIds for the profile's preferred country (config SEARCH["location"]), and the
# worldwide one for the remote search. A country not listed keeps LinkedIn's free-text location only.
GEO_IDS = {"india": "102713980", "united states": "103644278", "usa": "103644278", "united kingdom": "101165590",
           "uk": "101165590", "canada": "101174742", "germany": "101282230", "australia": "101452733",
           "singapore": "102454443", "united arab emirates": "104305776", "uae": "104305776",
           "netherlands": "102890719", "ireland": "104738515", "france": "105015875"}
WORLDWIDE_GEO_ID = "92000000"


def search_plan():
    """(keyword, remote_worldwide) for each search: every preferred-country search first, then the worldwide remote
    ones, so remote searches never use the run's allowance before a country search (B48 review L4)."""
    return [(k, w) for w in (False, True) for k in config.SEARCH["keywords"]]


def search_jobs(driver, keyword, remote_worldwide=False):
    log.info(f"🔍 Searching: {keyword}")

    url = (
        f"https://www.linkedin.com/jobs/search/?"
        f"keywords={keyword.replace(' ', '%20')}"
        f"&location={('Worldwide' if remote_worldwide else config.SEARCH['location']).replace(' ', '%20')}"
        f"&f_AL=true"    # Easy Apply filter
        f"&f_TPR=r604800" # Past Week (7 Days)
        f"&sortBy=DD"    # Latest first
    )
    # job-hub patch (B46/B48): /jobs/search-results/ drops location=; the geoId keeps the search in the profile's
    # preferred country, or worldwide for the remote search (remote jobs are open from any country).
    geo = WORLDWIDE_GEO_ID if remote_worldwide else GEO_IDS.get(str(config.SEARCH.get("location", "")).strip().lower())
    if geo:
        url += f"&geoId={geo}"
    if remote_worldwide or config.SEARCH.get("remote_only"):
        url += "&f_WT=2"


    # Experience level filter
    exp_map = {
        "Entry Level": "1",
        "Associate": "2",
        "Mid-Senior Level": "3",
        "Director": "4",
    }
    exp_codes = [
        exp_map[e] for e in config.SEARCH["experience_level"] if e in exp_map
    ]
    if exp_codes:
        url += "&f_E=" + "%2C".join(exp_codes)

    driver.get(url)
    sleep(3, 5)


# ─── Get Job Cards ────────────────────────────────────────────
# job-hub patch (B46): LinkedIn now redirects /jobs/search/ to /jobs/search-results/, whose cards have no CSS
# classes; each card is a div[componentkey="job-card-component-ref-<id>"] (nested twice, the outer one counts).
CARD_XPATH = ("//*[contains(concat(' ', normalize-space(@class), ' '), ' job-card-container ')"
              " or contains(concat(' ', normalize-space(@class), ' '), ' jobs-search-results__list-item ')]"
              " | //div[starts-with(@componentkey, 'job-card-component-ref-')"
              " and not(ancestor::div[starts-with(@componentkey, 'job-card-component-ref-')])]")


def find_job_cards(driver):
    return driver.find_elements(By.XPATH, CARD_XPATH)


def card_facts(card):
    """(title, company, location) from a result card's text; '' when a part is missing."""
    lines = []
    for ln in (getattr(card, "text", "") or "").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("Selected,"):
            continue
        ln = ln.replace("(Verified job)", "").strip()
        if not lines or lines[-1] != ln:
            lines.append(ln)
    lines += ["", "", ""]
    return lines[0], lines[1], lines[2]


def location_skip(location):
    """Skip reason for a card location the owner's search does not cover ('' = apply). The new search page drops
    the location filter, so every card is checked; an unknown location is never applied to blind."""
    import os, re, sys
    loc = (location or "").strip()
    if not loc:
        return "location unknown"
    try:
        hub = os.environ.get("JOBHUB_HUB_DIR") or str(Path(__file__).resolve().parents[2] / "hub")
        if hub not in sys.path:
            sys.path.insert(0, hub)
        import autopilot
        import core
        profile = core.load_profile()
        reason = autopilot.location_mismatch(profile, {"location": loc})
        # B48: a remote job is open from any country; any other card must be a place the hub's rule accepts
        # (home country, its cities and their other names, APAC, worldwide, a preferred city's state).
        known_place = (autopilot.is_remote_location(loc) or autopilot.names_home_place(profile, loc)
                       or autopilot.state_only_preferred(profile, loc))
    except Exception:  # noqa: BLE001 - without the owner's rules nothing is applied
        return "location rules unavailable"
    if reason:
        return reason
    return "" if known_place else "location outside search preferences"


# The detail pane must show the card that passed the checks before anything is clicked (B46 review M2).
PANE_WAIT_SEC = 6
_CARD_ID_RX = __import__("re").compile(r"(\d{6,})")


def card_job_id(card):
    """LinkedIn job id of a result card (new layout componentkey, old layout data-job-id), or ''."""
    for attr in ("componentkey", "data-job-id", "data-occludable-job-id"):
        try:
            value = card.get_attribute(attr) or ""
        except Exception:  # noqa: BLE001 - a stale card has no id
            value = ""
        m = _CARD_ID_RX.search(value)
        if m:
            return m.group(1)
    return ""


def pane_shows(driver, job_id):
    """True once the page URL names this job (currentJobId=<id> or /jobs/view/<id>)."""
    import re as _re
    deadline = time.time() + PANE_WAIT_SEC
    rx = _re.compile(rf"(?:[?&]currentJobId={job_id}(?!\d)|/jobs/view/{job_id}(?!\d))")
    while True:
        try:
            if job_id and rx.search(driver.current_url or ""):
                return True
        except Exception:  # noqa: BLE001 - the page is navigating
            pass
        if time.time() >= deadline:
            return False
        time.sleep(0.25)


def get_job_cards(driver):
    try:
        wait = WebDriverWait(driver, 10)
        cards = wait.until(lambda d: find_job_cards(d) or False)
        return cards
    except TimeoutException:
        log.warning("Job cards nahi mile.")
        return []


# ─── Smart Answer Engine ──────────────────────────────────────
def _clean_answer(val):
    if val is None or isinstance(val, dict):
        return ""
    s = str(val).strip()
    return s


def _legal_answer(question_text, personal, work_auth):
    """Work authorization, visa and sponsorship answers come from the hub's shared country-aware rules
    (career_apply_decide), fed with the profile values in this config. Anything they cannot prove stays empty."""
    try:
        import os
        import sys
        hub = os.environ.get("JOBHUB_HUB_DIR") or str(Path(__file__).resolve().parents[2] / "hub")
        if hub not in sys.path:
            sys.path.insert(0, hub)
        from career_apply_decide import decide_question
        from career_apply_fields import facts
    except Exception:  # noqa: BLE001 - without the shared rules, a legal question is never guessed
        return ""
    auth = work_auth.get("authorized_to_work")
    sponsorship = work_auth.get("require_sponsorship")
    profile = {"applicant": {
        "work_authorization": auth if isinstance(auth, dict) else _clean_answer(auth),
        "requires_sponsorship": sponsorship if isinstance(sponsorship, dict) else _clean_answer(sponsorship),
        "location": {"city": _clean_answer(personal.get("city")), "country": _clean_answer(personal.get("country"))},
    }}
    try:
        return _clean_answer(decide_question(question_text, ["Yes", "No"], facts(profile)))
    except Exception:  # noqa: BLE001
        return ""


def find_answer(question_text):
    """
    Answer questions strictly from profile-derived config values.
    Unknown or missing facts stay unanswered (""), never guessed.
    """
    q = (question_text or "").lower().strip()
    if not q:
        return ""

    for keyword, answer in (getattr(config, "SAVED_ANSWERS", {}) or {}).items():
        if keyword.lower() in q:
            cleaned = _clean_answer(answer)
            if cleaned:
                return cleaned

    personal = getattr(config, "PERSONAL", {}) or {}
    work_auth = getattr(config, "WORK_AUTH", {}) or {}
    edu = getattr(config, "EDUCATION", {}) or {}
    exp = getattr(config, "EXPERIENCE", {}) or {}

    if any(w in q for w in ["sponsor", "visa", "authorized", "authorised", "authorization", "authorisation",
                            "legally", "eligible to work", "work permit", "right to work"]):
        return _legal_answer(question_text, personal, work_auth)
    if "relocat" in q:
        return _clean_answer(work_auth.get("willing_to_relocate"))
    if "remote" in q:
        return _clean_answer(work_auth.get("remote_work"))
    if any(w in q for w in ["salary", "ctc", "compensation", "pay"]):
        if any(w in q for w in ["current", "present"]):
            return _clean_answer(exp.get("current_salary"))
        if any(w in q for w in ["min", "minimum"]):
            return _clean_answer(exp.get("min_salary"))
        return _clean_answer(exp.get("expected_salary"))
    if any(w in q for w in ["notice", "join", "start", "available"]):
        return _clean_answer(work_auth.get("notice_period"))
    if any(w in q for w in ["year", "experience", "how long", "how many"]):
        return _clean_answer(exp.get("total_years"))
    if any(w in q for w in ["city", "location", "reside", "based in", "where do you live"]):
        return _clean_answer(personal.get("city") or personal.get("location"))
    if "degree" in q:
        return _clean_answer(edu.get("degree") or edu.get("highest_level"))
    if any(w in q for w in ["university", "college", "school"]):
        return _clean_answer(edu.get("university"))
    if any(w in q for w in ["graduation", "graduat"]):
        return _clean_answer(edu.get("graduation_year"))
    if any(w in q for w in ["gpa", "cgpa", "grade"]):
        return _clean_answer(edu.get("gpa"))
    if any(w in q for w in ["education", "qualification", "highest level"]):
        return _clean_answer(edu.get("highest_level") or edu.get("degree"))
    if any(w in q for w in ["phone", "mobile"]):
        return _clean_answer(personal.get("phone"))
    if "email" in q:
        return _clean_answer(personal.get("email"))

    log.warning(f"⚠️  Unknown question: {question_text[:60]}... → leaving unanswered")
    return ""


# ─── Fill Form Fields ─────────────────────────────────────────
def fill_field(field, answer):
    ans = _clean_answer(answer)
    if not ans:
        return
    tag = field.tag_name.lower()
    field_type = field.get_attribute("type") or ""

    try:
        if tag == "select":
            sel = Select(field)
            try:
                sel.select_by_visible_text(ans)
            except Exception:
                # Partial match try karo
                for opt in sel.options:
                    if ans.lower() in opt.text.lower():
                        sel.select_by_visible_text(opt.text)
                        break

        elif field_type == "checkbox":
            if ans.lower() in ("yes", "true", "1") and not field.is_selected():
                try:
                    parent_label = field.find_element(By.XPATH, "./following-sibling::label")
                    parent_label.click()
                except Exception:
                    field.click()

        elif field_type == "radio":
            if not field.is_selected():
                try:
                    parent_label = field.find_element(By.XPATH, "./following-sibling::label")
                    if ans.lower() in (parent_label.text or "").lower():
                        parent_label.click()
                except Exception:
                    pass

        elif tag in ["input", "textarea"]:
            if field_type not in ["file", "submit", "button"]:
                field.clear()
                human_type(field, ans)

    except (ElementNotInteractableException, StaleElementReferenceException) as e:
        log.debug(f"Field fill error: {e}")


# ─── job-hub patch: one-shot form filling ─────────────────────
_BLOCK_SEL = (".jobs-easy-apply-form-section__grouping, .fb-form-element, .jobs-easy-apply-form-element")

# One entry per block: its question, control kind, choices, and whether it already holds an answer (LinkedIn prefills
# contact details and earlier answers, so an unknown question that is already answered needs nothing from us).
_LABELS_JS = r"""
const text = el => (el && (el.innerText || el.textContent) || '').trim();
return [...document.querySelectorAll(arguments[0])].map(b => {
  let label = '';
  for (const s of ['legend', 'label', '.fb-dash-form-element__label', '.t-bold', 'span']) {
    const el = b.querySelector(s); if (el) { label = text(el); break; }
  }
  const forLabel = el => text(el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`)) || text(el.closest('label')) || el.value || '';
  const sel = b.querySelector('select');
  if (sel) return {label, kind: 'select', options: [...sel.options].slice(1).map(o => text(o)), filled: sel.selectedIndex > 0};
  const radios = [...b.querySelectorAll("input[type='radio']")];
  if (radios.length) return {label, kind: 'radio', options: radios.map(forLabel), filled: radios.some(r => r.checked)};
  const boxes = [...b.querySelectorAll("input[type='checkbox']")];
  if (boxes.length) return {label, kind: 'checkbox', options: [], filled: boxes.some(c => c.checked)};
  const f = b.querySelector("textarea, input:not([type='file']):not([type='hidden']):not([type='submit']):not([type='button'])");
  if (!f) return {label, kind: '', options: [], filled: true};
  return {label, kind: f.tagName === 'TEXTAREA' ? 'textarea' : 'text', type: f.type || '',
          options: [], filled: !!(f.value || '').trim() || f.disabled || f.readOnly};
});
"""

# The open application step: its text (changes when the step advances) and the messages LinkedIn shows on it.
_STEP_JS = r"""
const m = document.querySelector("[role='dialog'], .jobs-easy-apply-modal");
if (!m) return {text: '', errors: []};
const seen = el => el.getClientRects().length > 0;
return {text: (m.innerText || '').trim(),
        errors: [...m.querySelectorAll(".artdeco-inline-feedback--error, [role='alert']")].filter(seen)
                .map(e => (e.innerText || '').trim()).filter(Boolean),
        resume: !!m.querySelector(".jobs-document-upload-redesign-card__container--selected, [aria-label^='Selected'][aria-label*='resume' i]")};
"""

# Fills every block in a single call. Already-filled fields (LinkedIn prefills email/phone) are left alone.
# Uses the native value setter + input/change events so LinkedIn's React form registers the values.
_FILL_JS = r"""
const blocks = document.querySelectorAll(arguments[0]); const answers = arguments[1]; let n = 0;
const setVal = (el, v) => {
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype
              : el instanceof HTMLSelectElement ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
  Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, v);
  for (const t of ['input', 'change', 'blur']) el.dispatchEvent(new Event(t, {bubbles: true}));
};
const labelText = (el) => {
  const l = (el.id && document.querySelector(`label[for="${CSS.escape(el.id)}"]`)) || el.closest('label');
  return ((l && l.innerText) || el.value || '').trim().toLowerCase();
};
blocks.forEach((b, i) => {
  const ans = String(answers[i] ?? '').trim();
  if (!ans) return;
  const a = ans.toLowerCase();
  const sel = b.querySelector('select');
  if (sel) {
    if (sel.selectedIndex > 0) return;
    const opts = [...sel.options];
    const o = opts.find(o => o.text.trim().toLowerCase() === a) || opts.find(o => o.text.toLowerCase().includes(a));
    if (o) { setVal(sel, o.value); n++; }
    return;
  }
  const radios = [...b.querySelectorAll("input[type='radio']")];
  if (radios.length) {
    if (radios.some(r => r.checked)) return;
    const yn = /^\d+$/.test(a) ? (Number(a) > 0 ? 'yes' : 'no') : a;
    const r = radios.find(r => labelText(r) === a) || radios.find(r => labelText(r) === yn)
           || (yn.length > 3 && radios.find(r => labelText(r).includes(yn)));
    if (!r) return;
    const l = (r.id && document.querySelector(`label[for="${CSS.escape(r.id)}"]`)) || r.nextElementSibling;
    (l || r).click(); n++;
    return;
  }
  const boxes = [...b.querySelectorAll("input[type='checkbox']")];
  boxes.forEach(c => {  // in a list of choices only the named one, never all of them for a plain "yes"
    if (boxes.length > 1) { if (!c.checked && labelText(c) === a) { c.click(); n++; } return; }
    if (!c.checked && (a === 'yes' || a === 'true' || (a !== 'no' && a !== 'false' && (labelText(c) === a || labelText(c).includes(a))))) {
      c.click(); n++;
    }
  });
  b.querySelectorAll("input:not([type='file']):not([type='submit']):not([type='button']):not([type='radio']):not([type='checkbox']):not([type='hidden']), textarea")
   .forEach(f => { if (!f.value && !f.disabled && !f.readOnly) { setVal(f, ans); n++; } });
});
return n;
"""


def close_extra_tabs(driver):
    """Keep the run on one tab: close any window/tab a page opened."""
    handles = driver.window_handles
    if len(handles) > 1:
        main = handles[0]
        for h in handles[1:]:
            try:
                driver.switch_to.window(h); driver.close()
            except Exception:
                pass
        driver.switch_to.window(main)


def _hub_db():
    """job-hub patch: the hub database, the same path for every read and write of this run (N5)."""
    import os
    return Path(os.getenv("JOBHUB_DB") or (Path(__file__).resolve().parents[2] / "data" / "hub.db"))


def report_for_review(job_title, unanswered_questions):
    log.warning(f"⚠️  Needs review ({job_title}): unanswered questions {unanswered_questions}")
    try:
        import sqlite3 as _sqlite3
        _db = _hub_db()
        if _db.exists():
            title, _, company = job_title.partition(" @ ")
            _c = _sqlite3.connect(_db)
            _c.execute(
                "INSERT OR IGNORE INTO applications(platform, title, company, location, url, status, at) VALUES(?,?,?,?,?,?,?)",
                ("linkedin", title or job_title, company or "Unknown Company",
                 (getattr(config, "SEARCH", {}) or {}).get("location", "India"),
                 f"linkedin://review/{(company or 'unknown').lower()}/{(title or job_title).lower()}",
                 "needs_review", datetime.now().isoformat()),
            )
            _c.commit()
            _c.close()
    except Exception:
        pass


# job-hub patch: the hub's last checks before a real submission. Set when one fails; the run then ends.
_HALT = ""
_SUBMITTED = 0  # submissions this run attempted, bounded by JOBHUB_APPLY_REMAINING (N5)


def _halt(why):
    global _HALT
    _HALT = why


def _hub_submit_block():
    """'' when a submission may go ahead, else why not: the hub's STOP switch is on, this run used the allowance the
    dispatcher gave it (JOBHUB_APPLY_REMAINING), or today's applications (counted now, so runs that finished
    meanwhile are included) already reached JOBHUB_DAILY_CAP."""
    import os
    import sqlite3
    root = Path(__file__).resolve().parents[2]
    if Path(os.getenv("JOBHUB_STOP_FILE") or (root / "data" / "STOP")).exists():
        return "STOP is on"
    allowance = os.getenv("JOBHUB_APPLY_REMAINING")
    if allowance:
        try:
            if _SUBMITTED >= int(allowance):
                return "this run's application allowance is used up"
        except ValueError:
            return "this run's application allowance could not be read"
    cap = os.getenv("JOBHUB_DAILY_CAP")
    if not cap:
        return ""
    try:
        import sys
        hub = os.environ.get("JOBHUB_HUB_DIR") or str(root / "hub")
        if hub not in sys.path:
            sys.path.insert(0, hub)
        from selected_apply import _uncertain_sql  # the hub's own rule for an uncertain live submission (N4, N16)
        start = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        uncertain, params = _uncertain_sql("", start)
        c = sqlite3.connect(str(_hub_db()), timeout=10)
        try:
            # The hub's count (selected_apply._cap_usage) in ONE statement: applied applications, uncertain live
            # submissions (unconfirmed, a stopped run's needs_review attempt, a reviewed attempt that keeps its slot)
            # and a live task still marked running (a dead worker's attempt nobody reconciled yet).
            n = c.execute("SELECT (SELECT COUNT(*) FROM applications WHERE status='applied' AND julianday(at)>=julianday(?)) + "
                          + uncertain + " + (SELECT COUNT(*) FROM application_tasks WHERE state='running' AND dry_run=0)",
                          [start] + params).fetchone()[0]
        finally:
            c.close()
        if n >= int(cap):
            return "daily application cap reached"
    except Exception:  # noqa: BLE001 - an unreadable count never allows a submission
        return "the daily application count could not be read"
    return ""


def _allowance_used_up():
    """True when the dispatcher's allowance (JOBHUB_APPLY_REMAINING) is set and reached; False if unset or unreadable."""
    import os
    allowance = os.getenv("JOBHUB_APPLY_REMAINING")
    if not allowance:
        return False
    try:
        return _SUBMITTED >= int(allowance)
    except ValueError:
        return False


def _ledger_url(job_title):
    title, _, company = job_title.rpartition(" @ ")  # job_title is "<title> @ <company>" (apply_to_job)
    if not title:
        title, company = job_title, "Unknown Company"
    return title, company, f"linkedin://applied/{company.lower()}/{title.lower()}"


def _reserve_submission(job_title):
    """job-hub patch (N5): record the submission as 'unconfirmed' in the hub DB BEFORE clicking Submit, so the next
    count already includes it. -> (url, '') when reserved, (None, why) when the job must not be submitted."""
    import sqlite3
    title, company, url = _ledger_url(job_title)
    try:
        c = sqlite3.connect(str(_hub_db()), timeout=10)
        try:
            with c:
                cur = c.execute("INSERT OR IGNORE INTO applications(platform, title, company, location, url, status, at) "
                                "VALUES(?,?,?,?,?,?,?)",
                                ("linkedin", title, company, (getattr(config, "SEARCH", {}) or {}).get("location", "India"),
                                 url, "unconfirmed", datetime.now().astimezone().isoformat()))
        finally:
            c.close()
    except Exception as exc:  # noqa: BLE001
        return None, f"the submission could not be recorded ({type(exc).__name__})"
    if not cur.rowcount:
        return None, ""  # an application for this job is already recorded: never send it again
    return url, ""


def _confirm_submission(url):
    """True when the reserved row became 'applied'. On False it stays 'unconfirmed' and keeps holding its slot."""
    import sqlite3
    try:
        c = sqlite3.connect(str(_hub_db()), timeout=10)
        try:
            with c:
                n = c.execute("UPDATE applications SET status='applied' WHERE url=? AND status='unconfirmed'",
                              (url,)).rowcount
        finally:
            c.close()
        return n == 1
    except Exception:  # noqa: BLE001
        return False


def _step(driver):
    """{text, errors, resume} of the open application step; empty when it cannot be read."""
    try:
        state = driver.execute_script(_STEP_JS)
    except Exception:  # noqa: BLE001 - the dialog is being replaced
        state = None
    return state if isinstance(state, dict) else {"text": "", "errors": [], "resume": False}


_IN_DIALOG = "//*[@role='dialog' or contains(@class, 'jobs-easy-apply-modal')]//button[not(@disabled) and not(@aria-disabled='true')]"


def _named(*names):
    """Buttons of the application dialog whose visible text or aria-label is exactly one of these names."""
    low = "translate(normalize-space({}), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz')"
    tests = [f"{low.format(source)}='{name}'" for name in names for source in (".", "@aria-label")]
    return _IN_DIALOG + "[" + " or ".join(tests) + "]"


SUBMIT_BUTTON = ((By.CSS_SELECTOR, "button[aria-label='Submit application']"),
                 (By.XPATH, _named("submit application", "submit", "send application")))
NEXT_BUTTON = ((By.CSS_SELECTOR, "button[aria-label='Continue to next step'], button[aria-label='Review your application']"),
               (By.XPATH, _named("next", "continue", "continue to next step", "review", "review your application",
                                 "review application", "save and continue")))


def _find_button(driver, places):
    for by, selector in places:
        try:
            return driver.find_element(by, selector)
        except NoSuchElementException:
            continue
    return None


def _advanced(driver, before, wait_sec=6):
    """True once the dialog shows another step. An unreadable dialog counts as advanced (the next pass checks again)."""
    if not before:
        return True
    end = time.time() + wait_sec
    while time.time() < end:
        now = _step(driver)
        if now["text"] != before and not now["errors"]:
            return True
        if now["errors"]:
            return False
        time.sleep(0.3)
    return False


def _dismiss(driver):
    try:
        driver.find_element(By.CSS_SELECTOR, "button[aria-label='Dismiss'], button[aria-label='Cancel']").click()
    except Exception:  # noqa: BLE001 - nothing was sent; the next card replaces the dialog
        pass


_LIMIT_RX = __import__("re").compile(r"easy apply limit|daily (?:application|submission)s? limit", __import__("re").I)


def _easy_apply_limit(driver):
    """True when LinkedIn says today's Easy Apply allowance is used up. The run ends and LinkedIn rests until tomorrow."""
    try:
        text = driver.execute_script("return document.body ? document.body.innerText : ''")
    except Exception:  # noqa: BLE001
        return False
    if not isinstance(text, str) or not _LIMIT_RX.search(text):
        return False
    reason = "LinkedIn's daily Easy Apply limit was reached"
    _halt(reason)
    try:
        import attention
        attention.pause_platform("linkedin", reason)
    except Exception:  # noqa: BLE001 - this run still stops
        pass
    return True


def _answer(field, company, location, title):
    """The shared hub answer. '' is final: its gates (salary unit, country, years for one skill) must not be bypassed by
    this file's keyword rules, which only serve a run whose hub rules did not load."""
    ans = hub_answers.answer(field, company, location, title)
    if ans is not None:
        return ans
    return hub_answers.as_option(field.get("options"), find_answer(field.get("label") or ""))


# ─── Handle Easy Apply Modal ──────────────────────────────────
def handle_easy_apply_modal(driver, job_title, location=""):
    """
    Easy Apply modal ke through step by step jaata hai.
    Returns True agar successfully apply kiya, False otherwise.
    """
    title, _, company = job_title.rpartition(" @ ")
    max_steps = 15
    step = 0
    uploaded = False
    pressed_again = False

    while step < max_steps:
        step += 1
        sleep(0.8, 1.5)
        close_extra_tabs(driver)

        # ── Resume Upload Check ────────────────────────────
        # Once per application, and only when LinkedIn has not already selected one of the saved resumes: a repeated
        # upload is what LinkedIn refuses ("Failed to upload resume"), and it clears the selected file.
        try:
            if uploaded or _step(driver).get("resume"):
                raise NoSuchElementException("resume already chosen")
            upload = driver.find_element(By.CSS_SELECTOR, "input[type='file']:not([id*='cover' i]):not([name*='cover' i]):not([aria-label*='cover' i])")
            resume_path = Path(config.PERSONAL["resume_path"]).resolve()
            if resume_path.exists():
                shown_before = _step(driver)["errors"]
                upload.send_keys(str(resume_path))
                uploaded = True
                why = "the resume upload did not finish"
                for _ in range(40):  # Next is ignored while the file is still being sent
                    state = _step(driver)
                    refused = [e for e in state["errors"] if e not in shown_before]
                    if refused or not state["text"] or resume_path.name.lower() in state["text"].lower() or state.get("resume"):
                        why = f"LinkedIn did not accept the resume: {refused[0][:120]}" if refused else ""
                        break
                    time.sleep(0.5)
                if why:  # never go on without the resume, and never upload it again
                    log.warning(f"⚠️  Stopped before submitting ({why}): {job_title}")
                    report_for_review(job_title, [why])
                    _dismiss(driver)
                    return False
                log.info("📄 Resume uploaded")
            else:
                why = "the saved resume file is missing on the server"  # the form asks for it: never go on without it
                log.warning(f"⚠️  Stopped before submitting ({why}): {job_title}")
                report_for_review(job_title, [why])
                _dismiss(driver)
                return False
        except NoSuchElementException:
            pass

        # ── Fill All Visible Fields (job-hub patch: all at once, no per-key typing) ──
        unanswered = []
        try:
            fields = [f if isinstance(f, dict) else {"label": f or "", "kind": "text", "options": []}
                      for f in driver.execute_script(_LABELS_JS, _BLOCK_SEL) or []]
            answers = ["" if f.get("filled") else _answer(f, company, location, title) for f in fields]
            open_fields = [f for f, a in zip(fields, answers)
                           if str(f.get("label") or "").strip() and not f.get("filled") and not str(a).strip()
                           and "(optional)" not in str(f.get("label")).lower()]
            unanswered = [f["label"].strip() for f in open_fields]
            if open_fields:
                hub_answers.ask_owner(open_fields, company, location, title)
            filled = driver.execute_script(_FILL_JS, _BLOCK_SEL, answers) or 0
            if filled:
                log.info(f"✍️  Filled {filled} fields at once")
            # Read back: an answer the step did not take is never sent as an empty required field.
            kept = driver.execute_script(_LABELS_JS, _BLOCK_SEL) or [] if any(str(a).strip() for a in answers) else []
            if len(kept) == len(fields):
                unanswered += [str(f.get("label")).strip() for f, a, k in zip(fields, answers, kept)
                               if str(a).strip() and isinstance(k, dict) and not k.get("filled") and k.get("kind") != "checkbox"
                               and str(f.get("label") or "").strip() and "(optional)" not in str(f.get("label")).lower()]
        except Exception as e:
            log.debug(f"Form fill error: {e}")

        if unanswered:
            report_for_review(job_title, unanswered)
            _dismiss(driver)
            return False

        # ── Next / Submit Button ───────────────────────────
        # "Submit application" button dhundho
        try:
            submit_btn = _find_button(driver, SUBMIT_BUTTON)
            if submit_btn is None:
                raise NoSuchElementException("not the last step")
            import os
            global _SUBMITTED
            blocked = _hub_submit_block()
            url = None
            if not blocked and os.getenv("JOBHUB_DAILY_CAP"):  # started by the hub: the ledger is mandatory
                url, blocked = _reserve_submission(job_title)
                if url is None and not blocked:
                    log.info(f"⏭️  Already recorded, not submitting again: {job_title}")
                    try:
                        driver.find_element(By.CSS_SELECTOR, "button[aria-label='Dismiss'], button[aria-label='Cancel']").click()
                    except Exception:
                        pass
                    return False
            if blocked:
                _halt(blocked)
                log.warning(f"⛔ Not submitting ({blocked}): {job_title}")
                try:
                    driver.find_element(By.CSS_SELECTOR, "button[aria-label='Dismiss'], button[aria-label='Cancel']").click()
                except Exception:
                    pass
                return False
            _SUBMITTED += 1
            before = _step(driver)["text"]
            submit_btn.click()
            sleep(2, 3)
            if not _advanced(driver, before):  # the form is still open: not an application, and never sent twice
                why = (_step(driver)["errors"] or ["the form stayed open"])[0][:120]
                log.warning(f"❌ LinkedIn did not confirm the submission ({why}): {job_title}")
                report_for_review(job_title, [f"Check it on LinkedIn: {why}"])
                return False
            log.info(f"✅ APPLIED: {job_title}")
            if url and not _confirm_submission(url):
                _halt("the submission outcome could not be recorded")
                log.warning(f"⛔ {_HALT}; it stays unconfirmed: {job_title}")
            return True
        except NoSuchElementException:
            pass

        # "Next" button dhundho
        try:
            next_btn = _find_button(driver, NEXT_BUTTON)
            if next_btn is None:
                raise NoSuchElementException("no Next or Review")
            before = _step(driver)["text"]
            next_btn.click()
            sleep(1.5, 2.5)
            if _advanced(driver, before):
                pressed_again = False
                continue
            errors = _step(driver)["errors"]
            if not errors and not pressed_again:
                pressed_again = True  # LinkedIn sometimes ignores the first press; press it once more, no more
                continue
            why = errors[0][:150] if errors else "the step did not advance"
            log.warning(f"⚠️  Stopped before submitting ({why}): {job_title}")
            report_for_review(job_title, [why])
            _dismiss(driver)
            return False
        except NoSuchElementException:
            pass

        # Dismiss/Close
        try:
            close_btn = driver.find_element(
                By.CSS_SELECTOR,
                "button[aria-label='Dismiss'], button[aria-label='Cancel']"
            )
            close_btn.click()
            log.warning(f"⚠️  Modal closed without applying: {job_title}")
            return False
        except NoSuchElementException:
            break

    log.warning(f"❌ Max steps reached: {job_title}")
    return False


# ─── Apply to a Single Job ────────────────────────────────────
def apply_to_job(driver, job_card, applied_titles):
    try:
        card_title, card_company, card_location = card_facts(job_card)
        _why = location_skip(card_location)
        if _why:
            log.info(f"Skip ({_why}): {card_title or 'job'} @ {card_location or '?'}")
            return False
        # job-hub patch: JS click - overlays (toasts, messaging bubble) intercept native clicks in headless mode
        card_id = card_job_id(job_card)
        if not card_id:
            log.info(f"Skip (card has no job id): {card_title or 'job'}")
            return False
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'}); arguments[0].click();", job_card)
        sleep(2, 3)
        close_extra_tabs(driver)
        if not pane_shows(driver, card_id):
            log.info(f"Skip (the open job is not the card that was checked): {card_title or 'job'}")
            return False

        wait = WebDriverWait(driver, 10)

        # Job title nikalo
        try:
            title_el = wait.until(EC.presence_of_element_located(
                (By.CSS_SELECTOR, ".job-details-jobs-unified-top-card__job-title, h1")
            ))
            job_title = title_el.text.strip()
        except Exception:
            job_title = card_title or "Unknown Role"

        # Company name
        try:
            company_el = driver.find_element(
                By.CSS_SELECTOR,
                ".job-details-jobs-unified-top-card__company-name, "
                ".jobs-unified-top-card__company-name"
            )
            company = company_el.text.strip()
        except Exception:
            company = card_company or "Unknown Company"

        full_title = f"{job_title} @ {company}"

        # Duplicate check
        if full_title in applied_titles:
            log.info(f"⏭️  Already applied: {full_title}")
            return False

        log.info(f"📋 Job: {full_title}")
        import re as _re, os as _os, sqlite3 as _sqlite3
        _inc, _exc = _os.getenv("JOBHUB_TITLE_INCLUDE", ""), _os.getenv("JOBHUB_TITLE_EXCLUDE", "")
        if (_exc and _re.search(_exc, job_title, _re.I)) or (_inc and not _re.search(_inc, job_title, _re.I)):
            log.info(f"⏭️  Skip (title filter): {full_title}")
            return False
        _blocklist = getattr(config, "COMPANY_BLOCKLIST", []) or []
        if any(b.lower() in company.lower() for b in _blocklist):
            log.info(f"⏭️  Skip (company blocklist): {full_title}")
            return False
        if _os.getenv("JOBHUB_DRY_RUN", "1") == "1":
            log.info(f"🧪 DRY-RUN would Easy-Apply: {full_title}")
            return False

        # Easy Apply button dhundho
        try:
            apply_btn = wait.until(EC.element_to_be_clickable(
                (By.CSS_SELECTOR,
                 "button.jobs-apply-button[aria-label*='Easy Apply'], "
                 ".jobs-s-apply button, button[aria-label='Easy Apply to this job']")
            ))

            if "Easy Apply" not in apply_btn.text:
                log.info(f"⏭️  Easy Apply nahi hai: {full_title}")
                return False

            driver.execute_script("arguments[0].click();", apply_btn)
            sleep(2, 3)
            if _easy_apply_limit(driver):
                log.info(f"⛔ {_HALT}: {full_title}")
                return False

        except TimeoutException:
            if _easy_apply_limit(driver):
                log.info(f"⛔ {_HALT}: {full_title}")
                return False
            log.info(f"⏭️  Apply button nahi mila: {full_title}")
            return False

        # Modal handle karo
        success = handle_easy_apply_modal(driver, full_title, card_location)
        if success:
            applied_titles.add(full_title)
            try:
                # A hub-started run (JOBHUB_DAILY_CAP set) already recorded it before the click (N5).
                _db = _hub_db()
                if _db.exists() and not _os.getenv("JOBHUB_DAILY_CAP"):
                    _c = _sqlite3.connect(_db)
                    _c.execute("INSERT OR IGNORE INTO applications(platform, title, company, location, url, status, at) VALUES(?,?,?,?,?,?,?)",
                               ("linkedin", job_title, company, config.SEARCH.get("location", "India"), f"linkedin://applied/{company.lower()}/{job_title.lower()}", "applied", datetime.now().isoformat()))
                    _c.commit()
                    _c.close()
            except Exception:
                pass
            return True


    except Exception as e:
        log.error(f"Error on job card: {e}")

    return False


# ─── Save Applied Log ─────────────────────────────────────────
def save_log(applied_titles):
    log_path = f"applied_jobs_{datetime.now().strftime('%Y%m%d')}.txt"
    with open(log_path, "w") as f:
        f.write(f"Applied Jobs — {datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
        f.write("=" * 60 + "\n")
        for title in sorted(applied_titles):
            f.write(f"✅ {title}\n")
    log.info(f"📊 Log saved: {log_path} ({len(applied_titles)} applications)")


# ─── Main Bot Loop ────────────────────────────────────────────
def run_linkedin_bot():
    log.info("=" * 60)
    log.info("   LinkedIn Job Apply Bot — Rayees Yousuf")
    log.info("=" * 60)

    driver = get_driver()
    applied_titles = set()
    total_applied = 0
    max_apps = config.SEARCH["max_applications"]

    try:
        # Login
        if not linkedin_login(driver):
            log.error("Login failed. Ruk ke manually login karo phir restart karo.")
            return

        # Har keyword ke liye jobs search karo
        for keyword, worldwide in search_plan():
            search_jobs(driver, keyword, remote_worldwide=worldwide)

            # Continuous Pagination
            page = 1
            while True:
                log.info(f"📄 Page {page} — Keyword: '{keyword}'")

                # Scroll to load all cards
                for _ in range(5):
                    driver.execute_script(
                        "document.querySelector('.jobs-search-results-list')?.scrollBy(0, 500)"
                    )
                    sleep(0.5, 1)

                cards = get_job_cards(driver)
                log.info(f"   {len(cards)} jobs mile")

                if len(cards) == 0:
                    log.info("No more jobs on this page. Moving to next keyword.")
                    break

                for i in range(len(cards)):
                    if _HALT or _allowance_used_up():
                        break
                    try:
                        # job-hub patch: re-locate the card each time; LinkedIn re-renders the list after every click
                        fresh = find_job_cards(driver)
                        if i >= len(fresh):
                            break
                        card = fresh[i]
                        success = apply_to_job(driver, card, applied_titles)
                        if success:
                            total_applied += 1
                            log.info(f"   [Total Applied: {total_applied}]")
                        sleep(2, 5)
                    except Exception as e:
                        log.error(f"Card {i} error: {e}")
                        continue

                if _HALT:
                    log.info(f"⛔ Stopping the run: {_HALT}")
                    break
                if _allowance_used_up():
                    log.info("Reached this run's application allowance; stopping cleanly.")
                    break

                # Next page
                try:
                    next_btn = driver.find_element(
                        By.CSS_SELECTOR,
                        "button[aria-label='View next page']"
                    )
                    next_btn.click()
                    sleep(3, 5)
                    page += 1
                except Exception:
                    log.info("Reached end of pagination for this keyword.")
                    break

            if _HALT or _allowance_used_up():
                break
            # Keyword ke beech delay
            sleep(5, 10)

    except KeyboardInterrupt:
        log.info("⛔ Bot manually stopped.")

    finally:
        save_log(applied_titles)
        log.info(f"🏁 Session complete — Total applied: {total_applied}")
        driver.quit()
    if _HALT:  # job-hub patch (N16): a refused submission ends the run as failed, never as a normal success
        raise SystemExit(f"Run stopped: {_HALT}")


if __name__ == "__main__":
    run_linkedin_bot()
