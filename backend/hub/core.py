"""job-hub core: profile, tracker DB, background runner, Gmail mailer. Stdlib + PyYAML only."""
import json, math, os, random, re, smtplib, sqlite3, ssl, subprocess, sys, threading, time, uuid
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Every path can be overridden from the environment so the same code runs locally (MCP) and in the cloud container.
PROFILE_PATH = Path(os.environ.get("JOBHUB_PROFILE") or (ROOT / "profile.yaml"))
if not PROFILE_PATH.exists() and not os.environ.get("JOBHUB_PROFILE"):
    PROFILE_PATH = ROOT / "profile.example.yaml"
SECRETS = Path(os.environ.get("JOBHUB_SECRETS_DIR") or (ROOT / ".secrets"))
RUNS = Path(os.environ.get("JOBHUB_RUNS_DIR") or (ROOT / "runs"))
DB_PATH = Path(os.environ.get("JOBHUB_DB") or (ROOT / "data" / "hub.db"))
_VENV_PY = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
PY = os.environ.get("JOBHUB_PYTHON") or (str(_VENV_PY) if _VENV_PY.exists() else sys.executable)
TOOLS = ROOT / "tools"
RUNS.mkdir(parents=True, exist_ok=True)
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
SECRETS.mkdir(mode=0o700, parents=True, exist_ok=True)
if str(ROOT / "hub") not in sys.path:
    sys.path.insert(0, str(ROOT / "hub"))


# ---------------------------------------------------------------- profile
_PROFILE_LOCKS_GUARD = threading.Lock()
_PROFILE_LOCKS: dict[Path, threading.RLock] = {}
_PROFILE_LOCK_STATE = threading.local()


def _profile_thread_lock(lock_path: Path) -> threading.RLock:
    with _PROFILE_LOCKS_GUARD:
        lock = _PROFILE_LOCKS.get(lock_path)
        if lock is None:
            lock = threading.RLock()
            _PROFILE_LOCKS[lock_path] = lock
        return lock


def _os_lock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _os_unlock_fd(fd: int) -> None:
    if os.name == "nt":
        import msvcrt
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def profile_lock(path: Path | str | None = None, timeout: float = 10.0):
    """Re-entrant thread and OS lock for a profile file or resolved browser directory."""
    target = Path(path) if path is not None else Path(os.environ.get("JOBHUB_PROFILE") or PROFILE_PATH)
    lock_path = target.with_name(target.name + ".lock").resolve()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    tlock = _profile_thread_lock(lock_path)
    depths: dict[Path, int] = getattr(_PROFILE_LOCK_STATE, "depths", None)
    if depths is None:
        depths = {}
        _PROFILE_LOCK_STATE.depths = depths

    # A cleanup sweep must be able to skip a busy profile even within this process.
    if not tlock.acquire(blocking=timeout != 0):
        raise TimeoutError(f"Profile lock is busy: {lock_path}")
    try:
        depth = depths.get(lock_path, 0)
        if depth > 0:
            depths[lock_path] = depth + 1
            try:
                yield lock_path
            finally:
                depths[lock_path] -= 1
            return

        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            deadline = time.monotonic() + max(0.0, float(timeout))
            while True:
                try:
                    _os_lock_fd(fd)
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(
                            f"Timed out after {timeout}s waiting for profile lock: {lock_path}"
                        ) from exc
                    time.sleep(0.02)
            depths[lock_path] = 1
            try:
                yield lock_path
            finally:
                depths.pop(lock_path, None)
                try:
                    _os_unlock_fd(fd)
                except OSError:
                    pass
        finally:
            os.close(fd)
    finally:
        tlock.release()


def stored_profile() -> dict:
    """The profile exactly as saved: for showing and changing it."""
    import yaml
    return yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))


def load_profile() -> dict:
    """The profile as the program uses it: an empty or wrong setting counts as its safe default, and the filter on job
    titles follows the chosen titles (profile_settings). Never write this one back; stored_profile is for that."""
    import profile_settings
    return profile_settings.effective(stored_profile())


def _says_current_pay(applicant: dict) -> bool:
    """His Master Prompt gives the current pay (any currency and period, never converted), or says that he has no job."""
    from master_profile_facts import parse_master_facts  # lazy: it is not needed to start
    said = parse_master_facts(str(applicant.get("master_prompt") or ""))[0]
    by_country = (said.get("pay_in") or {}).values()
    return (said.get("current_ctc") is not None or said.get("currently_employed") is False
            or any((x or {}).get("current") for x in (said.get("pay") or {}, *by_country)))


def missing_profile_fields(p: dict) -> list:
    out = []
    compensation = p.get("compensation") or {}
    applicant = p.get("applicant") or {}
    if compensation.get("current_ctc_inr") in (None, "") and not _says_current_pay(applicant):
        out.append("compensation.current_ctc_inr")
    if compensation.get("notice_period_days") in (None, ""):
        out.append("compensation.notice_period_days")
    if not Path(applicant.get("resume_path") or "__missing_resume__").is_file():
        out.append("applicant.resume_path (file not found)")
    else:
        import resume  # lazy: resume imports core
        if why := resume.problem(applicant["resume_path"]):
            out.append(f"applicant.resume_path (the saved resume {why}: upload it again)")
    return out


def _positive_whole(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return int(number) if type(value) is not bool and number.is_integer() and number > 0 else None


# "No limit" is one explicit value everywhere: null in profile.yaml. Internally it is this very large whole number, so
# every `used < cap`, min() and int() keeps working. 0 still means none, and a missing daily cap still blocks live runs.
UNLIMITED = 10 ** 9


def run_limit(value, default: int = UNLIMITED) -> int:
    """One per-run limit from the profile: null = UNLIMITED, a whole number >= 0 as saved, anything else `default`."""
    if value is None:
        return UNLIMITED
    if type(value) is not bool:
        try:
            number = float(value)
            if number.is_integer() and number >= 0:
                return int(number)
        except (TypeError, ValueError, OverflowError):
            pass
    return default


def _daily_cap(section, key: str):
    """A daily cap: explicit null = UNLIMITED, a positive whole number as saved, None when missing or invalid."""
    section = section if isinstance(section, dict) else {}
    if key in section and section[key] is None:
        return UNLIMITED
    return _positive_whole(section.get(key))


def apply_limits(p: dict):
    """(applications per day, career forms per day) set by the owner in the profile, or None when either is missing or
    not valid. An explicit null means no limit and is returned as UNLIMITED, so both parts are always whole numbers.
    Daily caps come only from the profile, never from a code default."""
    total = _daily_cap(p.get("limits"), "max_applies_per_day_total")
    career = _daily_cap(p.get("autopilot"), "career_apply_max_per_day")
    return (total, career) if total and career else None


def daily_cap_message(cap: int) -> str:
    """Owner-facing notice when the profile's daily total application cap is reached."""
    noun = "application" if cap == 1 else "applications"
    return f"Daily cap reached: {cap} {noun} today. Sending resumes tomorrow. Change the limit in Profile > Daily limit."


def _claim_daily_kv(c: sqlite3.Connection, key: str, today: str) -> bool:
    """Atomically claim a once-per-day kv marker inside an open write transaction."""
    row = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    if (json.loads(row[0]) if row else "") == today:
        return False
    c.execute(
        "INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(today)),
    )
    return True


def notify_daily_cap(profile: dict | None = None) -> str:
    """Send the daily cap phone alert at most once per local day and return the notice text."""
    p = profile if profile is not None else load_profile()
    caps = apply_limits(p)
    if not caps or caps[0] >= UNLIMITED:
        return ""
    msg = daily_cap_message(caps[0])
    today = start_of_today_iso()[:10]
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        claimed = _claim_daily_kv(c, "daily_cap_notified_date", today)
    if claimed:
        sent = False
        try:
            import notify
            sent = bool(notify.push(p, "Daily application cap reached", msg))
        except Exception:  # noqa: BLE001 - a failed alert must never break a run
            sent = False
        if not sent:
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                c.execute(
                    "DELETE FROM kv WHERE key='daily_cap_notified_date' AND value=?",
                    (json.dumps(today),),
                )
    return msg


def notify_daily_cap_if_reached(profile: dict | None = None) -> str:
    """Notify once today and return the notice text only when today's used slots reached the profile's daily cap."""
    p = profile if profile is not None else load_profile()
    caps = apply_limits(p)
    if not caps or caps[0] >= UNLIMITED:
        return ""
    import selected_apply
    with db() as c:
        if selected_apply._used_today(c) < caps[0]:
            return ""
    return notify_daily_cap(p)


def real_actions_allowed(p: dict) -> tuple:
    """Real applications/emails need: user confirmation flag + no missing mandatory profile fields."""
    if (p.get("safety") or {}).get("confirmed_by_user") is not True:
        return False, "profile.yaml safety.confirmed_by_user is false - review the profile and set it to true yourself"
    miss = missing_profile_fields(p)
    if miss:
        return False, "profile.yaml is missing: " + ", ".join(miss)
    return True, ""


def live_apply_allowed(p: dict) -> tuple:
    """Real applications also need both daily application caps set by the owner: a positive whole number, or null for
    no limit (emails have their own caps)."""
    ok, why = real_actions_allowed(p)
    if not ok:
        return ok, why
    bad = [f"{section}.{key}" for section, key in (("limits", "max_applies_per_day_total"),
                                                   ("autopilot", "career_apply_max_per_day"))
           if not _daily_cap(p.get(section), key)]
    if bad:
        return False, "profile.yaml needs a positive whole number (or null for no limit) for: " + ", ".join(bad)
    return True, ""


def read_secret(name: str):
    f = SECRETS / name
    if f.exists():
        mode = f.stat().st_mode & 0o777
        if os.name != "nt" and (mode & 0o077):
            raise PermissionError(f"{f} must be chmod 600 (is {oct(mode)})")
        return f.read_text().strip()
    # Container fallback: JOBHUB_SECRET_<NAME> (e.g. JOBHUB_SECRET_GMAIL_APP_PASSWORD) from the .env file.
    return os.environ.get("JOBHUB_SECRET_" + re.sub(r"\W", "_", name).upper()) or None


def read_env_file(name: str) -> dict:
    txt = read_secret(name)
    env = {}
    for line in (txt or "").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    return env


# ---------------------------------------------------------------- DB
_INITIALIZED_DBS = set()


class _ClosingConnection(sqlite3.Connection):
    """`with db() as c:` commits or rolls back, then closes (sqlite3's own one leaves the file open)."""

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.close()


BUSY_TIMEOUT_MS = 10000  # durable.patient() raises it for application workers


def db() -> sqlite3.Connection:
    c = sqlite3.connect(DB_PATH, timeout=15.0, factory=_ClosingConnection)
    c.row_factory = sqlite3.Row
    c.execute(f"PRAGMA busy_timeout = {int(BUSY_TIMEOUT_MS)};")
    db_key = str(DB_PATH)
    if db_key not in _INITIALIZED_DBS:
        try:
            c.execute("PRAGMA journal_mode = WAL;")
        except (sqlite3.DatabaseError, sqlite3.OperationalError):
            pass  # Non-fatal if WAL mode is unsupported (e.g. read-only or in-memory db)
        c.executescript("""
    CREATE TABLE IF NOT EXISTS hr_contacts(
      id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT, role TEXT, company TEXT, domain TEXT,
      city TEXT, confidence TEXT, note TEXT, kind TEXT, found_at TEXT, status TEXT DEFAULT 'new');
    CREATE TABLE IF NOT EXISTS emails_sent(
      id INTEGER PRIMARY KEY, to_email TEXT, domain TEXT, subject TEXT, sent_at TEXT, result TEXT);
    CREATE TABLE IF NOT EXISTS applications(
      id INTEGER PRIMARY KEY, platform TEXT, title TEXT, company TEXT, location TEXT, url TEXT UNIQUE,
      status TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS runs(
      id TEXT PRIMARY KEY, kind TEXT, args TEXT, started TEXT, log TEXT, pid INTEGER, dry_run INTEGER);
    CREATE TABLE IF NOT EXISTS jobs(
      id INTEGER PRIMARY KEY, source TEXT, ext_id TEXT, url TEXT UNIQUE, title TEXT, company TEXT, location TEXT,
      posted TEXT, description TEXT, company_site TEXT, recruiter TEXT, apply_type TEXT, jd_emails TEXT,
      score REAL, matched TEXT, status TEXT DEFAULT 'new', reason TEXT, contact TEXT, found_at TEXT, updated_at TEXT);
    CREATE TABLE IF NOT EXISTS suppression(
      key TEXT PRIMARY KEY, reason TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS email_checks(
      email TEXT PRIMARY KEY, result TEXT, checked_at TEXT);
    CREATE TABLE IF NOT EXISTS domains(
      company TEXT PRIMARY KEY, domain TEXT, source TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS platform_state(
      platform TEXT PRIMARY KEY, blocked_until TEXT, reason TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS kv(
      key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS posts_seen(
      fp TEXT PRIMARY KEY, at TEXT, verdict TEXT);
    CREATE TABLE IF NOT EXISTS wa_contacts(
      number TEXT PRIMARY KEY, name TEXT, company TEXT, source TEXT, status TEXT DEFAULT 'new', note TEXT,
      added_at TEXT, sent_at TEXT, last_in_at TEXT);
    CREATE TABLE IF NOT EXISTS wa_log(
      id INTEGER PRIMARY KEY, number TEXT, at TEXT, result TEXT);
    CREATE TABLE IF NOT EXISTS run_queue(
      n INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, kind TEXT, argv TEXT, cwd TEXT, env TEXT,
      dry_run INTEGER, args TEXT, parent TEXT, queued_at TEXT);
    CREATE TABLE IF NOT EXISTS form_attempts(
      id INTEGER PRIMARY KEY, job_id INTEGER, at TEXT, status TEXT, reason TEXT, screenshot TEXT, dry INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS phone_handoffs(
        job_id INTEGER NOT NULL, event TEXT NOT NULL CHECK(event IN ('opened','confirmed')),
        recorded_at TEXT NOT NULL, PRIMARY KEY(job_id,event));
    CREATE TABLE IF NOT EXISTS application_tasks(
      id INTEGER PRIMARY KEY, batch_id TEXT NOT NULL, job_id INTEGER NOT NULL, run_id TEXT NOT NULL DEFAULT '',
      method TEXT NOT NULL, target_url TEXT NOT NULL, dry_run INTEGER NOT NULL, state TEXT NOT NULL,
      previous_status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, result TEXT NOT NULL DEFAULT '{}',
      UNIQUE(batch_id,job_id));
    CREATE UNIQUE INDEX IF NOT EXISTS one_active_application_per_job ON application_tasks(job_id)
      WHERE state IN ('queued','running');
    CREATE UNIQUE INDEX IF NOT EXISTS one_active_application_per_target ON application_tasks(target_url)
      WHERE state IN ('queued','running');
    CREATE INDEX IF NOT EXISTS application_task_history ON application_tasks(job_id,id);
    CREATE INDEX IF NOT EXISTS application_task_target ON application_tasks(target_url,id);
    CREATE INDEX IF NOT EXISTS form_attempts_job_id ON form_attempts(job_id,id);
    CREATE INDEX IF NOT EXISTS runs_started ON runs(started);
    CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
    CREATE INDEX IF NOT EXISTS jobs_source ON jobs(source);
    """)
        _migrate(c)
        _INITIALIZED_DBS.add(db_key)
    return c


# columns added after the first release: (table, column, type)
LATER_COLUMNS = [("jobs", "apply_url", "TEXT"), ("jobs", "resolve_note", "TEXT"), ("application_tasks", "stage", "TEXT"),
                 ("application_tasks", "by_owner", "INTEGER")]


def _migrate(c: sqlite3.Connection) -> None:
    for table, col, typ in LATER_COLUMNS:
        if col not in {r[1] for r in c.execute(f"PRAGMA table_info({table})")}:
            try:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            except sqlite3.OperationalError:  # another process added it first
                pass


def kv_get(key: str, default=None):
    with db() as c:
        r = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def kv_set(key: str, value) -> None:
    with db() as c:
        c.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, json.dumps(value)))


def rotate(name: str, items: list, n: int) -> list:
    """Next `n` items of `items`, continuing where the previous call stopped, so over several runs every
    combination is visited while each run stays small."""
    if not items:
        return []
    n = max(1, min(n, len(items)))
    start = int(kv_get("rotate:" + name, 0) or 0) % len(items)
    kv_set("rotate:" + name, (start + n) % len(items))
    return [items[(start + i) % len(items)] for i in range(n)]


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


_COUNTRY_TZ = {
    "india": "Asia/Kolkata", "new zealand": "Pacific/Auckland", "united kingdom": "Europe/London",
    "uk": "Europe/London", "great britain": "Europe/London", "england": "Europe/London",
    "ireland": "Europe/Dublin", "germany": "Europe/Berlin", "deutschland": "Europe/Berlin",
    "france": "Europe/Paris", "spain": "Europe/Madrid", "italy": "Europe/Rome",
    "netherlands": "Europe/Amsterdam", "belgium": "Europe/Brussels", "switzerland": "Europe/Zurich",
    "austria": "Europe/Vienna", "sweden": "Europe/Stockholm", "norway": "Europe/Oslo",
    "denmark": "Europe/Copenhagen", "finland": "Europe/Helsinki", "poland": "Europe/Warsaw",
    "czechia": "Europe/Prague", "czech republic": "Europe/Prague", "hungary": "Europe/Budapest",
    "romania": "Europe/Bucharest", "portugal": "Europe/Lisbon", "greece": "Europe/Athens",
    "turkey": "Europe/Istanbul", "ukraine": "Europe/Kyiv", "israel": "Asia/Jerusalem",
    "united arab emirates": "Asia/Dubai", "uae": "Asia/Dubai", "saudi arabia": "Asia/Riyadh",
    "singapore": "Asia/Singapore", "malaysia": "Asia/Kuala_Lumpur", "thailand": "Asia/Bangkok",
    "vietnam": "Asia/Ho_Chi_Minh", "philippines": "Asia/Manila", "japan": "Asia/Tokyo",
    "south korea": "Asia/Seoul", "korea": "Asia/Seoul", "china": "Asia/Shanghai",
    "hong kong": "Asia/Hong_Kong", "taiwan": "Asia/Taipei", "pakistan": "Asia/Karachi",
    "bangladesh": "Asia/Dhaka", "sri lanka": "Asia/Colombo", "nepal": "Asia/Kathmandu",
    "south africa": "Africa/Johannesburg", "egypt": "Africa/Cairo", "nigeria": "Africa/Lagos",
    "kenya": "Africa/Nairobi", "brazil": "America/Sao_Paulo", "argentina": "America/Argentina/Buenos_Aires",
    "colombia": "America/Bogota", "chile": "America/Santiago", "mexico": "America/Mexico_City",
    "canada": "America/Toronto", "australia": "Australia/Sydney", "united states": "America/New_York",
    "usa": "America/New_York", "us": "America/New_York",
}
_REGION_TZ = (
    ({"san jose", "san francisco", "los angeles", "san diego", "sacramento", "oakland", "fremont", "sunnyvale",
      "mountain view", "palo alto", "cupertino", "santa clara", "seattle", "bellevue", "portland", "las vegas",
      "california", "ca", "oregon", "or", "washington", "wa", "nevada", "nv", "vancouver", "british columbia", "bc"},
     "America/Los_Angeles"),
    ({"denver", "boulder", "salt lake city", "colorado", "co", "utah", "ut", "albuquerque", "new mexico", "nm",
      "calgary", "edmonton", "alberta", "ab"}, "America/Denver"),
    ({"phoenix", "tucson", "arizona", "az"}, "America/Phoenix"),
    ({"chicago", "dallas", "houston", "austin", "san antonio", "minneapolis", "st. louis", "new orleans", "nashville",
      "illinois", "il", "texas", "tx", "minnesota", "mn", "missouri", "mo", "louisiana", "la", "wisconsin", "wi",
      "winnipeg", "manitoba", "mb"}, "America/Chicago"),
    ({"new york", "ny", "boston", "massachusetts", "ma", "maine", "me", "vermont", "vt", "new hampshire", "nh",
      "atlanta", "georgia", "ga", "miami", "florida", "fl", "charlotte", "north carolina", "nc", "virginia", "va",
      "philadelphia", "pennsylvania", "pa", "new jersey", "nj", "maryland", "md", "ohio", "oh", "michigan", "mi",
      "toronto", "ottawa", "ontario", "on", "montreal", "quebec", "qc"}, "America/New_York"),
    ({"perth", "western australia"}, "Australia/Perth"),
    ({"adelaide", "south australia"}, "Australia/Adelaide"),
    ({"brisbane", "queensland"}, "Australia/Brisbane"),
    ({"melbourne", "victoria", "sydney", "new south wales", "canberra"}, "Australia/Sydney"),
    ({"auckland", "wellington", "christchurch"}, "Pacific/Auckland"),
    ({"pune", "mumbai", "bengaluru", "bangalore", "hyderabad", "chennai", "delhi", "new delhi", "noida", "gurugram",
      "gurgaon", "kolkata", "ahmedabad", "jaipur", "kochi", "indore", "nagpur"}, "Asia/Kolkata"),
)


def owner_timezone(profile: dict | None = None):
    """IANA timezone from the owner's profile (explicit timezone first, then location), else server local."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    if profile is None:
        try:
            profile = load_profile()
        except Exception:  # noqa: BLE001 - fall back to local time if profile cannot be read
            profile = {}
    profile = profile if isinstance(profile, dict) else {}
    applicant = profile.get("applicant") if isinstance(profile.get("applicant"), dict) else {}
    explicit = str(applicant.get("timezone") or profile.get("timezone") or "").strip()
    if explicit:
        try:
            return ZoneInfo(explicit)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    loc = applicant.get("location") if isinstance(applicant.get("location"), dict) else {}
    state = str(loc.get("state") or "").strip().casefold()
    city = str(loc.get("city") or "").strip().casefold()
    country = str(loc.get("country") or "").strip().casefold()
    iana = ""
    if country in ("united states", "usa", "us", "canada", "australia", "new zealand", "india", ""):
        for place in (state, city):
            if not place:
                continue
            for names, zone in _REGION_TZ:
                if place in names:
                    iana = zone
                    break
            if iana:
                break
    if not iana:
        iana = _COUNTRY_TZ.get(country, "")
    if iana:
        try:
            return ZoneInfo(iana)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return datetime.now(timezone.utc).astimezone().tzinfo


def start_of_today_iso(profile: dict | None = None) -> str:
    return datetime.now(owner_timezone(profile)).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()


def sent_today() -> int:
    """Mails that used one of today's slots: the sent ones and those that may have been sent (durable.MAYBE_SENT)."""
    import durable
    with db() as c:
        return c.execute(f"SELECT COUNT(*) FROM emails_sent WHERE result IN {durable.MAYBE_SENT} AND julianday(sent_at)>=julianday(?)",
                         (start_of_today_iso(),)).fetchone()[0]


def sync_applications() -> int:
    """Sync applications from bot logs into SQLite applications table."""
    added = 0
    bot_db = TOOLS / "job-automation" / "applied_jobs.db"
    if bot_db.exists():
        try:
            b = sqlite3.connect(bot_db)
            b.row_factory = sqlite3.Row
            rows = b.execute("SELECT url, title, company, location, platform, applied_at FROM applied").fetchall()
            b.close()
            with db() as c:
                for r in rows:
                    cur = c.execute(
                        "INSERT OR IGNORE INTO applications(platform, title, company, location, url, status, at) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (r["platform"].lower(), r["title"], r["company"] or "", r["location"] or "", r["url"], "applied",
                         str(r["applied_at"]).replace(" ", "T"))  # "YYYY-MM-DD HH:MM:SS" sorts below "YYYY-MM-DDT..", so it was never counted as today
                    )
                    if cur.rowcount:
                        added += 1
        except Exception:
            pass
    with db() as c:  # rows stored before the fix above
        c.execute("UPDATE applications SET at = REPLACE(at, ' ', 'T') WHERE at LIKE '% %'")
    for txt in (TOOLS / "multi-platform-job-apply-bot").glob("applied_jobs_*.txt"):
        lines = txt.read_text(errors="replace").splitlines()[2:]
        with db() as c:
            for ln in lines:
                ln = ln.strip().lstrip("✅ ")
                if not ln:
                    continue
                parts = ln.split(" @ ")
                title = parts[0].strip()
                company = parts[1].strip() if len(parts) > 1 else ""
                url = f"linkedin://applied/{company.lower().replace(' ', '-')}/{title.lower().replace(' ', '-')}"
                cur = c.execute(
                    "INSERT OR IGNORE INTO applications(platform, title, company, location, url, status, at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    ("linkedin", title, company, "India", url, "applied", now_iso())
                )
                if cur.rowcount:
                    added += 1
    return added


def applied_today() -> int:
    """Count today's applications across the hub tracker and the vendored bot DB."""
    sync_applications()
    with db() as c:
        return c.execute("SELECT COUNT(*) FROM applications WHERE status='applied' AND julianday(at)>=julianday(?)",
                         (start_of_today_iso(),)).fetchone()[0]


def today_activity(limit: int = 100) -> dict:
    """What the hub did today: the applications and emails behind applied_today() / sent_today()."""
    sync_applications()
    cap = max(1, min(int(limit), 500))
    start = start_of_today_iso()
    with db() as c:
        apps_n = c.execute("SELECT COUNT(*) FROM applications WHERE status='applied' AND julianday(at)>=julianday(?)",
                           (start,)).fetchone()[0]
        apps = c.execute("SELECT id, platform, title, company, location, url, status, at FROM applications "
                         "WHERE status='applied' AND julianday(at)>=julianday(?) ORDER BY julianday(at) DESC, id DESC LIMIT ?",
                         (start, cap)).fetchall()
        bounced = [r[0] for r in c.execute("SELECT key FROM suppression WHERE reason='bounced' AND julianday(at)>=julianday(?) "
                                           "ORDER BY key", (start,))]
        mails_n = c.execute("SELECT COUNT(*) FROM emails_sent WHERE result='sent' AND julianday(sent_at)>=julianday(?)",
                            (start,)).fetchone()[0]
        mails = c.execute("SELECT id, to_email, domain, subject, sent_at, result FROM emails_sent "
                          "WHERE result='sent' AND julianday(sent_at)>=julianday(?) ORDER BY julianday(sent_at) DESC, id DESC LIMIT ?",
                          (start, cap)).fetchall()
    return {
        "date": start[:10],
        "applications_count": apps_n,
        "applications": [{"id": r["id"], "platform": r["platform"], "title": r["title"], "company": r["company"],
                          "location": r["location"], "url": redact_url(r["url"] or ""), "status": r["status"], "at": r["at"]}
                         for r in apps],
        "emails_count": mails_n,
        "bounced": bounced,
        "notes": [f"{len(bounced)} address{'es' if len(bounced) != 1 else ''} did not accept mail and will not be written to again: "
                  + ", ".join(bounced[:5]) + ("." if len(bounced) <= 5 else ", ...")] if bounced else [],
        "emails_sent": [{"id": r["id"], "to_email": r["to_email"], "domain": r["domain"], "subject": redact(r["subject"] or ""),
                         "sent_at": r["sent_at"], "result": r["result"]} for r in mails],
    }


def uncertain_today() -> int:
    """Today's live submissions with an unknown outcome. They hold a daily-cap slot until resolved, for the legacy bots
    exactly as for the apply lanes (the same count as selected_apply's cap check)."""
    import selected_apply
    with db() as c:
        return selected_apply._uncertain_today(c)



# ---------------------------------------------------------------- background runner
# Apply lanes (constants; no config/UI):
#   career-1 -> {"career-apply"}                (1 company browser on .profiles/career)
#   career-2 -> {"career-apply-2"}              (1 company browser on .profiles/career-2)
#   career-3 -> {"career-apply-3"}              (1 company browser on .profiles/career-3)
#   board    -> {"linkedin", "naukri", "board"} (1 board browser at a time)
#   email    -> {"hr-email"}                    (1 HR email run at a time)
#   others   -> set() or own site profile       (up to MAX_PARALLEL = 8)
#   at most APPLY_SLOTS (3) apply runs at once; email is separate
_SELECTED_LANES = {
    "career-1": {"career-apply"},
    "career-2": {"career-apply-2"},
    "career-3": {"career-apply-3"},
    "board": {"linkedin", "naukri", "board"},
}


def _parse_run_args(args) -> dict:
    if isinstance(args, dict):
        return args
    if isinstance(args, str) and args.strip():
        try:
            parsed = json.loads(args)
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, TypeError):
            return {}
    return {}


def _profile_groups(kind: str, args=None) -> set:
    """Browser profiles (or exclusive kinds) a run uses. Runs whose sets intersect must not overlap.
    Non-browser runs return empty set so they run concurrently without blocking browser profiles."""
    k = (kind or "").lower()
    if k == "autopilot":
        return {"autopilot", "naukri", "linkedin", "career-apply", "career-apply-2", "career-apply-3", "board", "hr-email"}
    if k == "autopilot-email":
        return {"hr-email"}
    if k.startswith(("applications-selected", "autopilot-selected")):
        lane = str(_parse_run_args(args).get("lane") or "").strip().lower()
        if lane in _SELECTED_LANES:
            return set(_SELECTED_LANES[lane])
        groups = {"career-apply", "linkedin", "naukri"}
        if k.startswith("autopilot-selected"):
            groups.update({"career-apply-2", "career-apply-3", "board"})
        return groups
    if k.startswith("career-apply"):
        return {"career-apply"}
    if k.startswith("task-send_hr_emails"):
        return {"hr-email"}  # two email runs would pick the same contacts and each count the daily cap from scratch
    out = {site for site in ("linkedin", "naukri", "indeed") if site in k}
    if k.startswith(("posts", "prepare-linkedin")):
        out.add("linkedin")
    if k.startswith("apply-") and ({"linkedin", "naukri"} & out):
        out.add("board")
    if k.startswith("apply-") and _parse_run_args(args).get("dry_run") is False:
        # A live legacy bot holds no shared capacity reservation, so it never overlaps any selected lane.
        out.update({"career-apply", "career-apply-2", "career-apply-3", "board"})
    return out


def _profile_group(kind: str, args=None) -> str:  # kept for callers/tests that expect one name
    g = _profile_groups(kind, args)
    return sorted(g)[0] if len(g) == 1 else "+".join(sorted(g))


def email_run_timeout(profile: dict, n: int) -> str:
    """JOBHUB_RUN_TIMEOUT for a background run that sends n emails: launcher.py kills runs after 2700 s by default, and
    each mail can wait up to send_delay_sec[1] seconds."""
    import profile_settings
    return str(max(2700, int(n) * int(profile_settings.section(profile, "hr_outreach")["send_delay_sec"][1]) + 900))


def _has_exit_file(log_path) -> bool:
    return bool(log_path) and Path(str(log_path) + ".exit").exists()


def _skip_exited_row(r) -> bool:
    """A run whose '<log>.exit' file exists has finished (the launcher writes it when the child ends, and run_status
    writes it for a vanished process), so it never needs a full run_status read to learn that it is not running."""
    return _has_exit_file(r["log"])


def running_conflict(kind: str, exclude: str = "", args=None) -> str:
    """Run id of an active run that would collide with `kind`, else ''. `exclude` is a parent run that is waiting
    for this one (the autopilot waits for its own platform bots), so it must not count as a conflict."""
    groups = _profile_groups(kind, args)
    if not groups:
        return ""
    with db() as c:
        rows = c.execute("SELECT id, kind, args, log, pid FROM runs ORDER BY started DESC").fetchall()
    for r in rows:
        if r["id"] == exclude or not (_profile_groups(r["kind"], r["args"]) & groups) or _skip_exited_row(r):
            continue
        if run_status(r["id"], 1).get("running"):
            return r["id"]
    return ""


# At most this many runs execute at once; further runs wait in a FIFO queue and start by themselves.
MAX_PARALLEL = int(os.environ.get("JOBHUB_MAX_PARALLEL", "8"))
APPLY_SLOTS = min(3, max(1, int(os.environ.get("JOBHUB_APPLY_SLOTS", "3"))))  # the owner's ceiling: 3 apply browsers


def _is_apply_kind(kind: str) -> bool:
    """True for apply workers subject to APPLY_SLOTS (excludes waiting coordinators like autopilot)."""
    return (kind or "").strip().lower().startswith(("applications-selected", "career-apply", "apply-"))
_SPAWN_LOCK = threading.RLock()
_EMAIL_LOCK = threading.RLock()
DISPATCH_LOCK_TIMEOUT = 10.0


@contextmanager
def _dispatcher_guard(timeout: float | None = None, *, email: bool = False):
    """Serialize queue decisions or email dispatch across processes sharing this DB.

    The OS releases the advisory lock even when its owner crashes. Keep the lock
    file in place: unlinking it could give another process a different lock inode.
    """
    import errno
    duration = DISPATCH_LOCK_TIMEOUT if timeout is None else max(0.0, timeout)
    deadline = time.monotonic() + duration
    message = "Email dispatch is busy; retry shortly." if email else "The run dispatcher is busy; retry shortly."
    mutex = _EMAIL_LOCK if email else _SPAWN_LOCK
    if not mutex.acquire(timeout=duration):
        raise TimeoutError(message)
    handle = None
    locked = False
    try:
        lock_path = DB_PATH.with_name(DB_PATH.name + (".email.lock" if email else ".dispatch.lock"))
        handle = lock_path.open("a+b", buffering=0)  # unbuffered: a refused first byte is not written again at close
        if handle.tell() == 0:
            try:
                handle.write(b"\0")
            except PermissionError:
                pass  # Windows: a concurrent dispatcher wrote the first byte and holds its lock; wait for it below
        while True:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(message) from exc
                time.sleep(min(0.025, remaining))
        yield
    finally:
        try:
            if handle is not None:
                try:
                    if locked:
                        handle.seek(0)
                        if os.name == "nt":
                            import msvcrt
                            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                finally:
                    handle.close()
        finally:
            mutex.release()


def running_runs() -> list:
    with db() as c:
        rows = c.execute("SELECT id, log, pid FROM runs ORDER BY started DESC").fetchall()
    return [r["id"] for r in rows if not _skip_exited_row(r)
            and run_status(r["id"], 1).get("running")]


# Env vars that only our own code may see. Runs of kinds in THIRD_PARTY_KINDS execute vendored upstream code.
THIRD_PARTY_KINDS = ("apply-",)
SECRET_ENV = {"KIRO_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "JOBHUB_LLM_API_KEY", "LLM_API_KEY",
              "TELEGRAM_BOT_TOKEN", "JOBHUB_API_TOKEN", "JOBHUB_FIRECRAWL_API_KEY",
              "JOBHUB_VNC_PASSWORD", "JOBHUB_BROWSER_PASSWORD", "JOBHUB_BROWSER_HASH", "FIRECRAWL_API_KEY",
              "JOBHUB_JINA_API_KEY", "JINA_API_KEY"}


_PROC_ROOT = Path("/proc")


def _active_browser_profile_dirs() -> set[str]:
    proc = _PROC_ROOT
    if not proc.is_dir():
        return set()
    in_use: set[str] = set()
    for f in proc.glob("[0-9]*/cmdline"):
        try:
            args = os.fsdecode(f.read_bytes()).split("\0")
        except OSError:
            continue
        for i, arg in enumerate(args):
            if arg.startswith("--user-data-dir="):
                value = arg.split("=", 1)[1]
            elif arg == "--user-data-dir" and i + 1 < len(args):
                value = args[i + 1]
            else:
                continue
            if not value:
                continue
            path = Path(value)
            if not path.is_absolute():
                path = (f.parent / "cwd").resolve(strict=True) / path
            # If a live argument cannot be resolved, the caller skips cleanup.
            in_use.add(str(path.resolve()))
    return in_use


def clear_stale_browser_locks(profile_dir: Path | str | None = None) -> list:
    """Remove Chromium Singleton* locks from saved browser profiles that no running browser uses.

    A killed browser, or a redeploy (the container hostname changes while the profile volume persists), leaves a lock
    that makes Chrome refuse to open the profile ("Failed to create a ProcessSingleton"). That silently broke
    login_platform and every browser run until the lock was deleted by hand."""
    # Without a process table we cannot distinguish stale and live locks.
    if not _PROC_ROOT.is_dir():
        return []
    if profile_dir is not None:
        pdir = Path(profile_dir)
        targets = [pdir] if pdir.is_dir() else []
    else:
        base = ROOT / ".profiles"
        if not base.is_dir():
            return []
        targets = [d for d in sorted(base.iterdir()) if d.is_dir()]
    cleared = []
    for d in targets:
        try:
            resolved = d.resolve(strict=True)
            with profile_lock(resolved, timeout=0):
                for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
                    f = resolved / name
                    if not os.path.lexists(f):
                        continue
                    if not _PROC_ROOT.is_dir() or resolved in {Path(p).resolve() for p in _active_browser_profile_dirs()}:
                        break
                    try:
                        f.unlink()
                        cleared.append(str(f))
                    except OSError:
                        pass
        except (OSError, RuntimeError):
            continue  # Busy profile or unverifiable ownership: leave its files alone.
    return cleared


def _launch(rid: str, kind: str, argv: list, cwd, env_extra: dict, dry_run: bool, args: dict) -> dict:
    """Start the process for a run right now (capacity and conflicts were checked by the caller)."""
    clear_stale_browser_locks()
    for site in _profile_groups(kind, args) & {"linkedin", "naukri", "indeed"}:  # no other run uses these profiles now
        import login_helper
        login_helper.keep_session(site, ROOT / ".profiles" / site)
    log = RUNS / f"{rid}.log"
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "DISPLAY", "WAYLAND_DISPLAY",
                                                         "XAUTHORITY", "XDG_RUNTIME_DIR", "LANG", "TZ", "SYSTEMROOT", "WINDIR",
                                                         "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PATHEXT", "COMSPEC",
                                                         "KIRO_API_KEY", "GROQ_API_KEY", "NVIDIA_API_KEY", "LLM_API_KEY", "TELEGRAM_BOT_TOKEN")
           or k.startswith(("JOBHUB_", "PLAYWRIGHT_"))}
    if kind.startswith(THIRD_PARTY_KINDS):  # vendored upstream bots never get keys, the Gmail password or the API token
        env = {k: v for k, v in env.items() if k not in SECRET_ENV and not k.startswith("JOBHUB_SECRET_")}
    env.update({k: str(v) for k, v in env_extra.items()})
    env["JOBHUB_RUN_ID"] = rid  # children started by this run (autopilot -> bots) do not conflict with it
    # Worker output passes through _FILTER_OUTPUT so signed URLs are masked before they are written to the log.
    wrapped = ([PY, str(ROOT / "hub" / "launcher.py"), str(log) + ".exit", PY, "-S", "-c", _FILTER_OUTPUT,
                _SIGNED_PARAM.pattern] + list(argv))
    with open(log, "wb") as lf:
        proc = subprocess.Popen(wrapped, cwd=str(cwd), env=env, stdout=lf, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, start_new_session=True,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    if os.name == "nt":
        _, created = _windows_process(proc.pid)
        if created is not None:
            try:
                Path(str(log) + ".pid.json").write_text(json.dumps({"pid": proc.pid, "created": created}), encoding="utf-8")
            except OSError:
                pass  # Status remains queryable; cancellation will refuse an unverifiable PID.
    try:
        with db() as c:
            c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                      (rid, kind, json.dumps(args), now_iso(), str(log), proc.pid, int(dry_run)))
    except BaseException:
        # An unregistered process must never keep doing work after its caller
        # reports a launch failure. The launcher owns and cleans its descendants.
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        raise
    return {"run_id": rid, "pid": proc.pid, "log": str(log), "dry_run": dry_run}


def _check_alive(pid: int, log_path: str = "") -> bool:
    """Safely call _alive, falling back to 1-arg if monkeypatched by tests."""
    try:
        return _alive(pid, log_path)
    except TypeError:
        return _alive(pid)


def _expire_run_requests(rid: str) -> None:
    """Best-effort expiry of waiting app requests when a run is finalized."""
    try:  # a dead run waits for nothing: its app requests expire and no answer is kept
        import attention
        attention.expire_run_requests(rid)
    except Exception as e:  # noqa: BLE001 - the run is finalized either way
        print(f"app request cleanup failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)


def reconcile_stale_runs() -> list:
    """Finalize any runs in the database whose process died without writing .exit.
    Returns the list of run_ids reconciled."""
    reconciled = []
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT id, log, pid FROM runs ORDER BY started DESC LIMIT 100")]
    for r in rows:
        exitf = Path(str(r["log"]) + ".exit")
        if not exitf.exists() and not _check_alive(r["pid"], r["log"]):
            try:
                exitf.write_text("137\n")
                reconciled.append(r["id"])
            except OSError:
                pass
    for rid in reconciled:
        _expire_run_requests(rid)
    return reconciled


def _defer_dispatch() -> bool:
    """A short-lived coordinator (global search, post scan) only queues its runs: anything it launched itself would be
    its descendant, and its launcher ends all descendants when it exits. The long-lived server dispatcher starts them."""
    return os.environ.get("JOBHUB_DEFER_DISPATCH") == "1"


def _record_unstarted(r: dict, message: str, *, cancelled: bool = False) -> None:
    """Finish queued run `r` as a run that never started: failed, or stopped when `cancelled` (status readers see
    `message`)."""
    RUNS.mkdir(parents=True, exist_ok=True)
    log = RUNS / f"{r['id']}.log"
    log.write_text(message + "\n")
    if cancelled:
        Path(str(log) + ".cancel").write_text(now_iso())
    Path(str(log) + ".exit").write_text("130\n" if cancelled else "1\n")
    with db() as c:
        c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                  (r["id"], r["kind"], r["args"], now_iso(), str(log), 0, r["dry_run"]))
        c.execute("DELETE FROM run_queue WHERE id=?", (r["id"],))


def _legacy_live_allowance(env_extra: dict) -> tuple:
    """-> (cap, remaining, why_not) for a queued live legacy bot that is about to start. The owner's current profile
    decides (N8): live permission must still be on, and the stricter of the queued and the current daily cap applies.
    A dead application run's live task that is still 'running' is reconciled first, and any such task left holds its
    slot (N7). Malformed values raise; the dispatcher then fails that row alone (N6)."""
    cap = int(env_extra["JOBHUB_DAILY_CAP"])
    p = load_profile()
    ok, why = live_apply_allowed(p)
    if not ok:
        return cap, 0, "Real applications are no longer allowed (" + why + ")"
    cap = min(cap, apply_limits(p)[0])
    import selected_apply
    try:
        selected_apply.reconcile()
    except Exception:  # noqa: BLE001 - an unreconciled running task is still counted below
        pass
    with db() as c:  # applied, uncertain and still-running live slots in ONE read (N16)
        remaining = cap - selected_apply._used_today(c, running=True)
    return cap, remaining, "" if remaining > 0 else "The daily application cap was reached"


_LAUNCH_FAILURES: dict = {}  # run id -> OSError of a process the OS could not start (read by spawn() under the lock)
_NOT_STARTED: dict = {}  # run id -> (state, reason) of a run the dispatcher cancelled or refused (read by spawn())
dedupe_active_spawn = ContextVar("dedupe_active_spawn", default=False)
# Kinds an alarm may skip when one is already waiting. Never "applications-selected": its caller reserves
# application_tasks for the new run before it spawns, so returning another run's id would strand those jobs.
_DEDUPE_FAMILIES = {"apply-linkedin", "apply-naukri", "posts", "autopilot", "autopilot-email", "search-global",
                    "indeed-search", "task-send_hr_emails", "task-whatsapp_send", "hr"}
_PAUSED_RUN_PLATFORM = {
    "apply-naukri": ("naukri", "Naukri"),
    "naukri-resume": ("naukri", "Naukri"),
    "apply-linkedin": ("linkedin", "LinkedIn"),
}


def _kind_family(kind: str) -> str:
    k = (kind or "").strip().lower()
    return "hr" if k.startswith("hr-") else k


def _local_dt(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)).astimezone()
    except (TypeError, ValueError):
        return None


def _paused_run_reason(kind: str, queued_at: str) -> str:
    """Return refusal message when a queued platform run is covered by a pause set at or after queuing."""
    entry = _PAUSED_RUN_PLATFORM.get((kind or "").strip().lower())
    if not entry:
        return ""
    platform, label = entry
    with db() as c:
        row = c.execute("SELECT blocked_until, at FROM platform_state WHERE platform=?", (platform,)).fetchone()
    if not row:
        return ""
    until = _local_dt(row["blocked_until"])
    paused_at = _local_dt(row["at"])
    queued = _local_dt(queued_at)
    if not until or not paused_at or not queued:
        return ""
    if until <= datetime.now().astimezone() or paused_at < queued:
        return ""
    return f"{label} is paused until {until.strftime('%H:%M')}; this run did not start"


def _active_duplicate(kind: str, dry_run: bool) -> dict | None:
    """Return existing running/queued run info for the same kind family and dry_run flag."""
    fam = _kind_family(kind)
    if fam not in _DEDUPE_FAMILIES:
        return None
    want_dry = bool(dry_run)
    with db() as c:
        run_rows = c.execute("SELECT id, kind, dry_run, log, pid FROM runs ORDER BY started DESC").fetchall()
        queued_rows = c.execute("SELECT id, kind, dry_run, queued_at FROM run_queue ORDER BY n").fetchall()
    for r in run_rows:
        if _kind_family(r["kind"]) == fam and bool(r["dry_run"]) == want_dry and not _skip_exited_row(r):
            if run_status(r["id"], 1).get("running"):
                return {"run_id": r["id"], "queued": False, "duplicate": True, "dry_run": want_dry}
    for q in queued_rows:
        if _kind_family(q["kind"]) == fam and bool(q["dry_run"]) == want_dry:
            if _paused_run_reason(q["kind"], q["queued_at"]):
                continue
            return {"run_id": q["id"], "queued": True, "duplicate": True, "dry_run": want_dry}
    return None


def _dispatch_queue_locked() -> list:
    """Dispatch with _dispatcher_guard held through process registration."""
    reconcile_stale_runs()
    started = []
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM run_queue ORDER BY n")]
    if not rows:
        return started
    import autopilot
    stopped = autopilot.stopped()
    active = set(running_runs())
    active_apply = 0
    if active:
        placeholders = ",".join("?" for _ in active)
        with db() as c:
            active_apply = sum(
                1 for (k,) in c.execute(f"SELECT kind FROM runs WHERE id IN ({placeholders})", tuple(active))
                if _is_apply_kind(k)
            )
    started_apply = 0
    waiting = []
    for r in rows:
        # A process may have registered successfully before its dispatcher died
        # while removing the queue entry. Never launch that run a second time.
        with db() as c:
            registered = c.execute("SELECT 1 FROM runs WHERE id=?", (r["id"],)).fetchone()
            if registered:
                c.execute("DELETE FROM run_queue WHERE id=?", (r["id"],))
        if registered:
            continue
        # STOP may be written while this pass runs: read it again for every live run, right before it can start.
        if not bool(r["dry_run"]) and (stopped or autopilot.stopped()):
            RUNS.mkdir(parents=True, exist_ok=True)
            log = RUNS / f"{r['id']}.log"
            log.write_text("Applications are paused\n")
            Path(str(log) + ".cancel").write_text(now_iso())
            Path(str(log) + ".exit").write_text("130\n")
            with db() as c:
                c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                          (r["id"], r["kind"], r["args"], now_iso(), str(log), 0, r["dry_run"]))
                c.execute("DELETE FROM run_queue WHERE id=?", (r["id"],))
            _NOT_STARTED[r["id"]] = ("cancelled", "Applications were paused before this run started; nothing was sent.")
            continue
        paused_reason = _paused_run_reason(r["kind"], r["queued_at"])
        if paused_reason:
            _record_unstarted(r, paused_reason, cancelled=True)
            _NOT_STARTED[r["id"]] = ("cancelled", paused_reason)
            continue
        parent = r["parent"] or ""
        # A waiting coordinator is not another working slot while its child
        # runs. Let that child borrow its parent's slot, including at limit=1.
        # Keep scanning: a capacity-blocked outsider may precede such a child.
        if len(active) + len(started) - int(parent in active) >= MAX_PARALLEL:
            continue
        is_apply = _is_apply_kind(r["kind"])
        if is_apply and active_apply + started_apply >= APPLY_SLOTS:
            continue
        groups = _profile_groups(r["kind"], r["args"])
        conflict = running_conflict(r["kind"], parent, r["args"])
        blockers = {conflict} if conflict else set()
        for prior_groups, prior_blockers in waiting:
            if groups & prior_groups and (not parent or parent not in prior_blockers):
                blockers.update(prior_blockers)
        if blockers:
            # A child may pass an older waiter held by its own running parent.
            # It still waits for running siblings and unrelated FIFO blockers.
            waiting.append((groups, blockers))
            continue
        try:
            env_extra = json.loads(r["env"])
            argv = json.loads(r["argv"])
            args = json.loads(r["args"])
            if not isinstance(env_extra, dict) or not isinstance(argv, list) or not argv:
                raise ValueError("env must be a JSON object and argv a non-empty list")
            if not bool(r["dry_run"]) and r["kind"].startswith("apply-") and "JOBHUB_DAILY_CAP" in env_extra:
                # A queued legacy bot's allowance was computed when it was requested; decide again now that it starts.
                cap, remaining, why = _legacy_live_allowance(env_extra)
                if why:
                    if why == "The daily application cap was reached":
                        notify_daily_cap_if_reached(load_profile())
                    _record_unstarted(r, why + "; this run did not start")
                    _NOT_STARTED[r["id"]] = ("refused", why + " before this run started; nothing was sent.")
                    continue
                env_extra["JOBHUB_DAILY_CAP"] = str(cap)
                env_extra["JOBHUB_APPLY_REMAINING"] = str(remaining)
        except Exception as exc:  # noqa: BLE001 - N6: one malformed queued row fails alone, the queue moves on
            why = f"could not start: invalid queued settings ({type(exc).__name__}: {exc})"
            _record_unstarted(r, why)
            _NOT_STARTED[r["id"]] = ("refused", why + "; nothing was sent.")
            continue
        try:
            _launch(r["id"], r["kind"], argv, r["cwd"], env_extra,
                    bool(r["dry_run"]), args)
            started.append(r["id"])
            if is_apply:
                started_apply += 1
        except OSError as e:  # could not exec: record a finished, failed run so status readers see why
            log = RUNS / f"{r['id']}.log"
            log.write_text(f"could not start: {e}\n")
            Path(str(log) + ".exit").write_text("127")
            with db() as c:
                c.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                          (r["id"], r["kind"], r["args"], now_iso(), str(log), 0, r["dry_run"]))
            _LAUNCH_FAILURES[r["id"]] = e
        # Keep the queue row visible until its run is registered: readers must
        # always see either queued work or a running/completed process.
        with db() as c:
            c.execute("DELETE FROM run_queue WHERE id=?", (r["id"],))
    return started


def dispatch_queue() -> list:
    """Start eligible queued runs once, within shared capacity/profile limits."""
    if _defer_dispatch():
        return []
    try:
        with _dispatcher_guard():
            return _dispatch_queue_locked()
    except TimeoutError:
        # Another process owns dispatch. Its queue entries remain durable and
        # the next scheduler tick will retry; never launch without the lock.
        return []


_queue_dispatcher: threading.Thread | None = None


def start_queue_dispatcher(interval: float = 5.0) -> bool:
    """N11: start this server process's queue loop (once): runs queued by a finished coordinator
    (JOBHUB_DEFER_DISPATCH=1) or behind a busy slot start without another tool call, whether or not alarms run.
    The loop serves the database it was started for and ends if core.DB_PATH changes. -> True when it started."""
    global _queue_dispatcher
    if _queue_dispatcher is not None and _queue_dispatcher.is_alive():
        return False
    path = DB_PATH

    def loop():
        while DB_PATH == path:
            try:
                dispatch_queue()
            except Exception as e:  # noqa: BLE001 - keep dispatching; queued runs stay durable
                print(f"queue dispatch failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            time.sleep(interval)

    _queue_dispatcher = threading.Thread(target=loop, name="jobhub-queue-dispatcher", daemon=True)
    _queue_dispatcher.start()
    return True


def queue_position(rid: str) -> int:
    """1-based place in the waiting queue, 0 when the run is not queued."""
    with db() as c:
        rows = [r[0] for r in c.execute("SELECT id FROM run_queue ORDER BY n")]
    return rows.index(rid) + 1 if rid in rows else 0


def queue_state() -> dict:
    dispatch_queue()
    with db() as c:
        # A dispatcher can move a row between the two reads. Use one snapshot.
        c.execute("BEGIN")
        waiting = [dict(r) for r in c.execute("SELECT id, kind, queued_at, dry_run FROM run_queue ORDER BY n")]
        rows = c.execute("SELECT id, kind, log, pid FROM runs ORDER BY started DESC").fetchall()
    running = [{"run_id": r["id"], "kind": r["kind"]} for r in rows if not _skip_exited_row(r) and run_status(r["id"], 1).get("running")]
    running_ids = {r["run_id"] for r in running}
    waiting = [w for w in waiting if w["id"] not in running_ids]
    return {"max_parallel": MAX_PARALLEL, "running": running,
            "queued": [{"run_id": w["id"], "kind": w["kind"], "position": n + 1, "queued_at": w["queued_at"],
                        "dry_run": bool(w["dry_run"])} for n, w in enumerate(waiting)]}


def spawn(kind: str, argv: list, cwd: Path, env_extra: dict, dry_run: bool, args: dict) -> dict:
    """Start a background run through hub/launcher.py, which records the child's exit code in <log>.exit.
    At most MAX_PARALLEL (default 8) runs execute at once and runs that share a browser profile never overlap; any
    run that cannot start yet is put in a FIFO queue (state "queued") and starts by itself as soon as it can."""
    rid = f"{kind}-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}"
    with _dispatcher_guard():
        if dedupe_active_spawn.get():
            dup = _active_duplicate(kind, dry_run)
            if dup is not None:
                return dup
        with db() as c:
            c.execute("INSERT INTO run_queue(id,kind,argv,cwd,env,dry_run,args,parent,queued_at) VALUES(?,?,?,?,?,?,?,?,?)",
                      (rid, kind, json.dumps([str(x) for x in argv]), str(cwd),
                       json.dumps({k: str(v) for k, v in env_extra.items()}), int(dry_run), json.dumps(args),
                       os.environ.get("JOBHUB_RUN_ID", ""), now_iso()))
        _LAUNCH_FAILURES.clear()  # only this pass's failures matter here; the lock is held
        _NOT_STARTED.clear()
        if not _defer_dispatch():
            _dispatch_queue_locked()
        error = _LAUNCH_FAILURES.pop(rid, None)
        if error is not None:  # the OS could not start the process: never report it as a started run
            raise OSError(f"could not start {kind}: {error}") from error
        not_started = _NOT_STARTED.pop(rid, None)
        pos = queue_position(rid)
        if not pos:
            with db() as c:
                r = c.execute("SELECT pid, log, dry_run FROM runs WHERE id=?", (rid,)).fetchone()
            resp = {"run_id": rid, "pid": r["pid"], "log": r["log"], "dry_run": bool(r["dry_run"])}
            if not_started:  # N19: cancelled by STOP or refused at dispatch; no worker was started
                resp.update(not_started=True, state=not_started[0], reason=not_started[1])
            return resp
    return {"run_id": rid, "queued": True, "position": pos, "dry_run": bool(dry_run),
            "note": f"Queued (position {pos}): at most {MAX_PARALLEL} runs execute at once"
                    " and this one starts automatically when a slot and its browser profile are free."}


def _windows_process(pid: int) -> tuple:
    """Read running state and exact creation time without signaling the process."""
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    kernel.GetProcessTimes.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x00101000, False, pid)  # SYNCHRONIZE + QUERY_LIMITED_INFORMATION
    if not handle:
        return False, None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        valid = kernel.GetProcessTimes(handle, *(ctypes.byref(value) for value in times))
        created = ((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime) if valid else None
        return kernel.WaitForSingleObject(handle, 0) == 0x00000102, created
    finally:
        kernel.CloseHandle(handle)


def _worker_identity(log_path: str) -> dict:
    try:
        return json.loads(Path(str(log_path) + ".pid.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _alive(pid: int, log_path: str = "") -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        # os.kill(pid, 0) sends a Windows console event; it is not a read-only probe.
        alive, created = _windows_process(pid)
        expected = _worker_identity(log_path) if log_path else {}
        return alive and (not expected or expected == {"pid": pid, "created": created})
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    stat_file = Path(f"/proc/{pid}/stat")
    if stat_file.exists():
        try:
            parts = stat_file.read_text().split(")")[-1].split()
            if parts and parts[0] == "Z":
                return False
        except OSError:
            return False
    status_file = Path(f"/proc/{pid}/status")
    if status_file.exists():
        try:
            for line in status_file.read_text().splitlines():
                if line.startswith("Tgid:"):
                    tgid = int(line.split()[1])
                    if tgid != pid:
                        return False
                    break
        except (OSError, ValueError):
            return False
    cmd_file = Path(f"/proc/{pid}/cmdline")
    if cmd_file.exists():
        try:
            cmd = cmd_file.read_bytes()
            if b"launcher.py" not in cmd:
                return False
            if log_path:
                log_name = Path(log_path).name.encode()
                if log_name and log_name not in cmd:
                    return False
        except OSError:
            return False
    return True


# B45: the bot stopped BEFORE pressing Submit (the required resume did not attach); there is no question to
# answer, and the owner may retry at once. No Q&A hold, no "Answer needed" push.
NOT_SENT_CODES = ("resume_upload_failed", "site_refused")  # site_refused: the site said no in its own words, proven unsent

# B46: the one state, label and next action every screen (Jobs, Review, Runs) shows for an application.
_COMPANY_SITE_CODES = ("manual_review", "account_required", "ambiguous_posting", "company_site_manual", "route_unverified", "external_route",
                       "external_route_unresolved", "unverified_redirect", "apply_yourself", "unsupported_control",
                       # The bot stopped before sending and no answer in the app helps: the owner finishes on the page.
                       "consent_required", "second_confirmation", "several_forms", "value_replaced", "job_site")
_ANSWER_CODES = ("ats_unanswered", "input_required", "naukri_question", "answer_pending")
DISPLAY = {
    "running": ("Applying…", "view_progress"),
    "applied": ("Applied", "view"),
    "already_applied": ("Applied earlier", "view"),
    "check_sent": ("Check if sent", "confirm_sent"),
    "requires_input": ("Needs your answers", "answer"),
    "human_check": ("Human check on site", "solve_on_site"),
    "sign_in": ("Sign in needed", "sign_in"),
    "company_site": ("Apply on company site", "open_site"),
    "retryable": ("Will retry later", "retry"),
    "failed": ("Failed", "view_reason"),
    "closed": ("Job closed", "archive"),
    "previewed": ("Preview only", "apply"),
    "emailed": ("Emailed HR", "view"),
    "skipped": ("Skipped", "view"),
    "ready": ("Ready to apply", "apply"),
}


def _display_state(state: str, result: dict, has_questions) -> str:
    status = str(result.get("status") or "")
    code = str(result.get("reason_code") or "")
    if state in ("queued", "running"):
        return "running"
    if state in ("applied", "already_applied", "closed", "previewed", "retryable", "emailed"):
        return state
    if state in ("skip", "cancelled"):
        return "skipped"
    if state in ("form_unconfirmed", "form_submitted") or status == "unconfirmed":
        return "check_sent"
    if state == "human_check" or status == "captcha" or code == "human_verification":
        return "human_check"
    if state == "login_required":
        return "company_site" if code == "account_required" else "sign_in"
    if code in ("step_stuck", "resume_not_selected", "posting_redirected") + NOT_SENT_CODES:
        return "failed"
    if code in _COMPANY_SITE_CODES or status == "no_form":
        return "company_site"
    if state == "requires_input" or status == "unresolved" or code in _ANSWER_CODES:
        return "company_site" if has_questions is False else "requires_input"
    if state == "needs_review":
        return "company_site" if result.get("submission_attempted") is False else "check_sent"
    if state in ("failed", "error", "blocked"):
        return "failed"
    if state == "skip":
        return "skipped"
    return "ready"


def application_display(state: str, result: dict | None = None, *, has_questions=None, url: str = "") -> dict:
    """-> {state, label, action, url}. has_questions=False: nothing to edit in the app, so the owner finishes on site."""
    key = _display_state(str(state or ""), result if isinstance(result, dict) else {}, has_questions)
    label, action = DISPLAY[key]
    if key == "failed" and isinstance(result, dict) and result.get("reason_code") == "posting_redirected":
        label = "Job link changed"
    return {"state": key, "label": label, "action": action, "url": url if action == "open_site" else ""}


def _application_outcomes_db(c: sqlite3.Connection, rid: str) -> list:
    rows = c.execute(
        "SELECT t.*,j.title,j.company FROM application_tasks t LEFT JOIN jobs j ON j.id=t.job_id WHERE t.run_id=? ORDER BY t.id",
        (rid,),
    ).fetchall()
    out = []
    for r in rows:
        data = json.loads(r["result"] or "{}")
        code = str(data.get("reason_code") or "")
        needs_answer = bool(
            code in ("ats_unanswered", "input_required", "naukri_question", "answer_pending")
            or data.get("missing_questions")
            or (r["state"] == "requires_input" and data.get("status") == "unresolved"
                and code not in ("step_stuck", "resume_not_selected", "mail_challenge_busy") + NOT_SENT_CODES)
        )
        page = ""
        if code in _COMPANY_SITE_CODES and data.get("external_evidence"):
            import selected_apply  # the employer page the board posting names, not the board itself
            page = selected_apply.advertised_employer_page(r["method"], data, r["target_url"] or "")
        out.append({
            **data,
            "task_id": r["id"],
            "job_id": r["job_id"],
            "title": r["title"] or "",
            "company": r["company"] or "",
            "state": r["state"],
            "display": application_display(r["state"], data, url=page or r["target_url"] or ""),
            "needs_answer": needs_answer,
            "application_method": r["method"],
            "dry_run": bool(r["dry_run"]),
        })
    return out


def application_outcomes(rid: str) -> list:
    with db() as c:
        return _application_outcomes_db(c, rid)


def run_origin(row) -> str:
    """Historical runs without a recorded origin must remain unknown."""
    try:
        origin = json.loads(row["args"] or "{}").get("origin")
    except (ValueError, TypeError, AttributeError):
        origin = None
    return origin if origin in ("manual", "interval", "alarm") else "unknown"


_DETAILS_MAX_BYTES = 32768
_DETAIL_TEXT_MAX = 220


def _dtext(v):
    if v is None:
        return ""
    if not isinstance(v, str):
        return None
    return redact(v)[:_DETAIL_TEXT_MAX]


def _dint(v, nullable=False):
    if v is None and nullable:
        return None
    return v if type(v) is int else (None if nullable else 0)


def _dcount(v):
    return v if type(v) is int and v >= 0 else 0


def _dnum(v):
    if type(v) is int:
        return v
    return v if type(v) is float and math.isfinite(v) else None


def _dlist(v, cap):
    return [x for x in v if isinstance(x, dict)][:cap] if isinstance(v, list) else []


def _sanitize_run_details(raw) -> dict | None:
    """Allowlisted, capped, redacted copy of an autopilot run's details; None if `raw` is unusable."""
    if not isinstance(raw, dict):
        return None
    str_keys = lambda d, keys: {k: (_dtext(d.get(k)) or "") for k in keys}  # noqa: E731
    counts = raw.get("discovered_counts")
    out = {"discovered_counts": {_dtext(k): v for k, v in list(counts.items())[:20]
                                 if isinstance(k, str) and type(v) is int and v >= 0}
                              if isinstance(counts, dict) else {}}
    out["discovered_jobs"] = [
        {"job_id": _dint(j.get("job_id"), True), "score": _dnum(j.get("score")),
         **str_keys(j, ("title", "company", "location", "source", "status", "reason"))}
        for j in _dlist(raw.get("discovered_jobs"), 50)]
    sc = raw.get("scoring")
    if isinstance(sc, dict):
        out["scoring"] = {"scored": _dcount(sc.get("scored")), "skipped": _dcount(sc.get("skipped"))}
    out["sent_emails"] = [
        {"job_id": _dint(e.get("job_id"), True), **str_keys(e, ("company", "title", "to_email", "subject"))}
        for e in _dlist(raw.get("sent_emails"), 50)]
    el = raw.get("email_lookup")
    if isinstance(el, dict):
        rs = el.get("reasons")
        out["email_lookup"] = {
            **{k: _dcount(el.get(k)) for k in ("lookups", "no_contact", "deferred", "skipped_dupe")},
            "reasons": {_dtext(k): v for k, v in list(rs.items())[:8]
                        if isinstance(k, str) and type(v) is int and v >= 0}
            if isinstance(rs, dict) else {}}
    out["applications_items"] = [
        {"job_id": _dint(x.get("job_id"), True),
         **str_keys(x, ("title", "company", "platform", "state", "status", "reason", "evidence"))}
        for x in _dlist(raw.get("applications_items"), 50)]
    out["held_count"] = _dcount(raw.get("held_count"))
    out["held_jobs"] = [
        {"job_id": _dint(h.get("job_id"), True), **str_keys(h, ("title", "company", "platform", "reason"))}
        for h in _dlist(raw.get("held_jobs"), 30)]
    notes = raw.get("phase_notes")
    out["phase_notes"] = [_dtext(n) for n in [n for n in notes if isinstance(n, str)][:10]] if isinstance(notes, list) else []
    if "post_findings" in raw:
        out["post_findings"] = [
            {**str_keys(f, ("role", "company", "author", "location", "apply_channel", "apply_status",
                            "application_run_id", "apply_reason", "email_status")),
             "job_id": _dint(f.get("job_id"), True),
             "emails": [_dtext(e) for e in f.get("emails", []) if isinstance(e, str)][:5] if isinstance(f.get("emails"), list) else [],
             "links": [redact_url(_dtext(u)) for u in f.get("links", []) if isinstance(u, str)][:3] if isinstance(f.get("links"), list) else []}
            for f in _dlist(raw.get("post_findings"), 30)]
    for key in ("held_jobs", "discovered_jobs", "applications_items", "sent_emails", "post_findings"):
        while len(json.dumps(out).encode("utf-8")) > _DETAILS_MAX_BYTES and out.get(key):
            del out[key][len(out[key]) // 2:]
    if len(json.dumps(out).encode("utf-8")) > _DETAILS_MAX_BYTES:  # keep only the small summary fields
        out = {k: out[k] for k in ("phase_notes", "held_count", "scoring", "email_lookup", "discovered_counts")
               if k in out}
    return out if len(json.dumps(out).encode("utf-8")) <= _DETAILS_MAX_BYTES else None


_SUMMARY_LOG_BYTES = 262144


def _details_from_autopilot_log(log_path: str) -> dict | None:
    """Details of a finished autopilot run, rebuilt read-only from the SUMMARY block its worker printed."""
    try:
        with open(log_path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - _SUMMARY_LOG_BYTES))
            text = f.read().decode("utf-8", errors="replace")
        i = text.rfind("\nSUMMARY {")
        if i >= 0:
            i += 1
        elif text.startswith("SUMMARY {"):
            i = 0
        else:
            return None
        obj, _ = json.JSONDecoder().raw_decode(text[i + len("SUMMARY "):])
        import autopilot  # lazy: autopilot imports this module
        return _sanitize_run_details(autopilot.outcome_summary(obj).get("details"))
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        return None


def outreach_notes(result: dict) -> list[str]:
    """Explain a zero-send run without exposing candidate names or addresses."""
    diag = result.get("eligibility") or {}
    if not diag:
        return []
    notes = [f"Checked {diag.get('examined', 0)} contacts · {diag.get('eligible', 0)} eligible · "
             f"{result.get('emails_sent', 0)} sent"]
    counts = diag.get("excluded") or {}
    labels = {"below_confidence": "below confidence threshold", "recently_emailed": "recently emailed",
              "non_recruiting": "non-recruiting", "duplicate_domain": "duplicate company",
              "verification_unknown": "mailbox unverified", "verification_no_mx": "no mail server"}
    if counts:
        notes.append("Excluded " + ", ".join(f"{n} {labels.get(k, k.replace('_', ' '))}" for k, n in counts.items()))
    if diag.get("smtp_port_25") == "blocked":
        notes.append("Port 25 is blocked. Some mailbox checks are unavailable. Other eligibility rules still apply.")
    return notes


def _legacy_post_lanes(findings, log_path):
    """Old scans saved only the first lane in their UI. Recover exact, unique matches from their own log."""
    try:
        with open(log_path, "rb") as stream:
            stream.seek(max(0, stream.seek(0, os.SEEK_END) - _POSTS_LOG_BYTES))
            lines = stream.read().decode("utf-8", errors="replace").splitlines()
        raw = next((s[11:] for s in reversed(lines) if s.startswith("AUTO-APPLY {")), "")
        lanes = json.loads(raw)["jobs"]["job_run_ids"]
        if not isinstance(lanes, dict) or not 1 <= len(lanes) <= 10:
            return
    except (OSError, ValueError, TypeError, KeyError):
        return
    with db() as c:
        for jid, rid in lanes.items():
            if not isinstance(rid, str) or not rid.startswith("applications-selected-") or not jid.isdecimal():
                continue
            job = c.execute("SELECT j.title,j.company,j.url FROM jobs j JOIN application_tasks t ON t.job_id=j.id "
                            "WHERE j.id=? AND t.run_id=? AND j.source='post'", (jid, rid)).fetchone()
            if not job or not job["title"]:
                continue
            matches = [f for f in findings if f.get("apply_status") == "queued"
                       and f.get("role") == job["title"] and (f.get("company") or "") == (job["company"] or "")]
            if len(matches) == 1:
                matches[0].setdefault("_matches", []).append((jid, rid, job["url"]))
    for f in findings:
        matches = f.pop("_matches", [])
        if len(matches) == 1:
            jid, rid, url = matches[0]
            f.update(job_id=int(jid), application_run_id=rid, links=[redact_url(url)] if url else [])


def _refresh_post_findings(details: dict, log_path=None) -> None:
    """Join each scan result to its exact child task, even with parallel career lanes."""
    findings = details.get("post_findings") or []
    if log_path and any(f.get("apply_status") == "queued" and not f.get("application_run_id") for f in findings):
        _legacy_post_lanes(findings, log_path)
    ids = {f["job_id"] for f in findings if f.get("application_run_id") and f.get("job_id")}
    if not ids:
        return
    with db() as c:
        rows = c.execute("SELECT job_id,run_id,state,dry_run,result FROM application_tasks WHERE job_id IN ("
                         + ",".join("?" for _ in ids) + ") ORDER BY id", tuple(ids))
        tasks = {(row["job_id"], row["run_id"]): row for row in rows}
    for finding in findings:
        key = finding.get("job_id"), finding.get("application_run_id")
        if not all(key):
            continue
        task = tasks.get(key)
        if not task:
            finding.update(apply_status="needs_review", apply_reason="Application status unavailable. Check the run.")
            continue
        state = task["state"]
        try:
            result = json.loads(task["result"] or "{}")
        except ValueError:
            result = {}
        if not isinstance(result, dict):
            result = {}
        if state in ("queued", "running"):
            status = state
        elif task["dry_run"]:
            status = "dry_run" if state == "previewed" else "needs_review"
        elif state == "applied" and result.get("submission_confirmed") is True and result.get("status") == "applied":
            status = "applied"
        elif state in ("already_applied", "closed", "failed", "cancelled", "form_unconfirmed"):
            status = state
        else:
            status = "needs_review"
        finding.update(apply_status=status, apply_reason=_dtext(result.get("reason")) or "")


def posts_phase_notes(queries: int, scanned: int, new: int, summary: dict, apply: dict | None) -> list[str]:
    """Plain-English account of a posts run; shared by the worker and the log fallback."""
    notes = [f"Scanned {scanned} posts ({new} new) across {queries} queries"]
    notes.append(f"Matched {summary.get('matched', 0)} posts · {summary.get('new_hr_emails', 0)} HR emails · "
                 f"{summary.get('leads', 0)} leads · {summary.get('alerts_sent', 0)} alerts")
    if apply is not None:
        mode = "Dry run" if apply.get("dry_run", True) else "Live"
        parts = []
        for key, label in (("jobs", "links"), ("emails", "emails")):
            res = apply.get(key)
            if isinstance(res, dict):
                if key == "jobs" and res.get("run_ids"):
                    parts.append(f"{len(res['run_ids'])} application runs")
                    continue
                parts.append(f"{label}: {redact(str(res.get('error') or res.get('run_id') or 'handled'))[:80]}")
        notes.append(f"Auto-apply mode: {mode} (" + ("; ".join(parts) if parts else "no matching links or emails to send") + ")")
        notes.extend(outreach_notes(apply.get("emails") or {}))
    return [_dtext(n) for n in notes]


_POSTS_LOG_BYTES = 2097152
_POSTS_QUERY_RX = re.compile(r"^\[(.+?)\] (\d+) posts, (\d+) not seen before\s*$")


def _details_from_posts_log(log_path: str) -> dict | None:
    """Plain-English details of a finished posts run, rebuilt read-only from its worker log."""
    try:
        with open(log_path, "rb") as f:
            text = f.read(_POSTS_LOG_BYTES).decode("utf-8", errors="replace")
        queries = scanned = new = 0
        summary = apply = None
        for line in text.splitlines():
            m = _POSTS_QUERY_RX.match(line)
            if m:
                queries += 1
                scanned += int(m.group(2))
                new += int(m.group(3))
            elif line.startswith("DONE: {"):
                summary = json.loads(line[6:])
            elif line.startswith("AUTO-APPLY {"):
                apply = json.loads(line[11:])
        if not queries and summary is None:
            return None
        summary = summary if isinstance(summary, dict) else {}
        return _sanitize_run_details({"phase_notes": posts_phase_notes(queries, scanned, new, summary, apply
                                                                       if isinstance(apply, dict) else None)})
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        return None


def save_run_summary(summary: dict, *, kind: str | None = None) -> None:
    """Persist numeric outcome counts and an optional short owner notice for the current worker."""
    rid = os.environ.get("JOBHUB_RUN_ID")
    if rid:
        safe = {k: v for k, v in summary.items()
                if k in ("contacts_found", "emails_sent", "drafts", "email_failures",
                         "applications_submitted", "applications_needing_review", "previewed",
                         "applications_retryable", "applications_closed", "applications_cancelled")
                and type(v) is int and v >= 0}
        clean_details = _sanitize_run_details(summary.get("details"))
        notice = summary.get("notice")
        notice_text = redact(notice.strip())[:300] if isinstance(notice, str) and notice.strip() else ""
        try:
            with db() as c:
                c.execute("BEGIN IMMEDIATE")
                if kind:
                    row = c.execute("SELECT kind FROM runs WHERE id=?", (rid,)).fetchone()
                    if not row or row["kind"] != kind:
                        return  # a subprocess can inherit its parent's run ID
                if notice_text and _claim_daily_kv(c, "daily_cap_notice_date", start_of_today_iso()[:10]):
                    safe["notice"] = notice_text
                if clean_details is not None:
                    safe["details"] = clean_details
                c.execute(
                    "INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    ("run_summary:" + rid, json.dumps(safe)),
                )
        except sqlite3.Error:
            print("Run outcome counts could not be stored; review the worker log.", flush=True)


_LOG_TAIL_BYTES = 65536


def _read_log_tail(log_path: str, tail: int) -> list[str]:
    if tail <= 0:
        return []
    p = Path(log_path)
    if not p.exists():
        return []
    if tail <= 40:
        with p.open("rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            if size > _LOG_TAIL_BYTES:
                f.seek(size - _LOG_TAIL_BYTES)
                lines = f.read().decode("utf-8", errors="replace").splitlines()
                if len(lines) > tail:
                    return lines[-tail:]
    return p.read_text(errors="replace").splitlines()[-tail:]


def run_status(rid: str, tail: int = 40, *, include_details: bool | None = None) -> dict:
    with db() as c:
        r = c.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
        if not r:
            q = c.execute("SELECT * FROM run_queue WHERE id=?", (rid,)).fetchone()
            if not q:
                return {"error": f"unknown run_id {rid}"}
            pos_row = c.execute("SELECT COUNT(*) FROM run_queue WHERE n <= ?", (q["n"],)).fetchone()
            pos = pos_row[0] if pos_row else 0
            return {"run_id": rid, "kind": q["kind"], "running": False, "queued": True, "position": pos, "state": "queued",
                    "exit_code": None, "dry_run": bool(q["dry_run"]), "started": q["queued_at"],
                    "log_tail": [f"queued (position {pos}); starts when one of the {MAX_PARALLEL} slots and its browser profile are free"],
                    "application_outcomes": _application_outcomes_db(c, rid), "origin": run_origin(q)}
        outcomes = _application_outcomes_db(c, rid)
        kv_row = c.execute("SELECT value FROM kv WHERE key=?", ("run_summary:" + rid,)).fetchone()
        summary = json.loads(kv_row[0]) if kv_row else None
    exitf = Path(str(r["log"]) + ".exit")
    code = None
    if exitf.exists():
        try:
            code = int(exitf.read_text().strip())
        except ValueError:
            code = None
    alive = _check_alive(r["pid"], r["log"]) and code is None
    if not alive and code is None:
        code = 137
        try:
            exitf.write_text("137\n")
        except OSError:
            pass
        _expire_run_requests(rid)
    state = "running" if alive else ("cancelled" if Path(str(r["log"]) + ".cancel").exists()
                                      else "ok" if code == 0 else "failed" if code is not None else "unknown")
    lines = _read_log_tail(r["log"], tail)
    result = {"run_id": rid, "kind": r["kind"], "running": alive, "state": state, "exit_code": code,
              "dry_run": bool(r["dry_run"]), "started": r["started"], "log_tail": [redact(l) for l in lines],
              "origin": run_origin(r)}
    if r["kind"] == "applications-selected" and not alive and any(o["state"] in ("queued", "running") for o in outcomes):
        import selected_apply
        selected_apply.reconcile(rid, statuses={rid: result})
        outcomes = application_outcomes(rid)
    result["application_outcomes"] = outcomes
    load_details = (tail > 3) if include_details is None else include_details
    if isinstance(summary, dict):
        if load_details and not alive and r["kind"] == "autopilot" and "details" not in summary:
            logged = _details_from_autopilot_log(r["log"])
            if logged is not None:
                summary = {**summary, "details": logged}
        elif load_details and not alive and r["kind"] == "posts" and "details" not in summary:
            logged = _details_from_posts_log(r["log"])
            if logged is not None:
                summary = {**summary, "details": logged}
        if r["kind"] == "posts" and load_details and isinstance(summary.get("details"), dict):
            _refresh_post_findings(summary["details"], r["log"])
        result["outcome_summary"] = summary
    elif load_details and not alive and r["kind"] == "posts" and (logged := _details_from_posts_log(r["log"])) is not None:
        result["outcome_summary"] = {"details": logged}
    elif r["kind"] == "applications-selected":
        result["outcome_summary"] = {
            "applications_submitted": sum(x.get("submission_confirmed") is True and
                                          x.get("status") == "applied" and not x["dry_run"] for x in outcomes),
            "applications_needing_review": sum(x.get("state") in
                ("requires_input", "human_check", "login_required", "needs_review", "form_unconfirmed", "failed", "blocked")
                for x in outcomes),
            "applications_retryable": sum(x.get("state") == "retryable" for x in outcomes),
            "applications_closed": sum(x.get("state") == "closed" for x in outcomes),
            "applications_cancelled": sum(x.get("state") == "cancelled" for x in outcomes),
            "previewed": sum(x.get("status") in ("dry_filled", "preview_ready") for x in outcomes),
        }
    return result


def cancel_run(rid: str) -> dict:
    try:
        with _dispatcher_guard():
            with db() as c:
                r = c.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
                removed = None if r else c.execute("SELECT * FROM run_queue WHERE id=?", (rid,)).fetchone()
            if removed and removed["kind"] == "applications-selected":  # its jobs need a record: an unknown run looks like a crash, and they would start again
                _record_unstarted(dict(removed), "Stopped by you before it started.", cancelled=True)
            elif removed:
                with db() as c:
                    c.execute("DELETE FROM run_queue WHERE id=?", (rid,))
    except TimeoutError as exc:
        return {"error": str(exc)}
    if removed:
        # Commit cancellation before another DB connection dispatches work.
        dispatch_queue()
        return {"cancelled": True, "queued": True, "run_id": rid}
    if not r:
        return {"error": f"unknown run_id {rid}"}
    Path(str(r["log"]) + ".cancel").write_text(now_iso())
    exitf = Path(str(r["log"]) + ".exit")
    if not _check_alive(r["pid"], r["log"]):
        if not exitf.exists():
            try:
                exitf.write_text("137\n")
            except OSError:
                pass
        _expire_run_requests(rid)
        dispatch_queue()
        return {"cancelled": True, "note": "run was not running and has been finalized"}
    import signal
    try:
        if os.name == "nt":
            expected = _worker_identity(r["log"])
            if not expected or expected != {"pid": r["pid"], "created": _windows_process(r["pid"])[1]}:
                return {"error": "This worker's process identity cannot be verified; cancellation was not sent."}
            taskkill = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "taskkill.exe"
            stopped = subprocess.run([str(taskkill), "/PID", str(r["pid"]), "/T", "/F"],
                                     capture_output=True, text=True, timeout=10,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if stopped.returncode and _check_alive(r["pid"], r["log"]):
                return {"error": "Windows could not stop this worker; it is still running."}
            if not exitf.exists():
                exitf.write_text("130\n")
            _expire_run_requests(rid)
        else:
            os.killpg(r["pid"], signal.SIGTERM)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"error": f"could not signal run: {e}"}
    return {"cancelled": True, "run_id": rid}


def redact(s: str) -> str:
    return redact_url(re.sub(r"(password|passwd|token|secret)\s*[=:]\s*\S+", r"\1=<redacted>", s, flags=re.I))


# A URL query or fragment parameter that may carry a signed link or a login code (?token=, &X-Amz-Signature=,
# #access_token=, also %-encoded inside another URL). The value stops at a quote or backslash, so JSON stays valid.
_SIGNED_PARAM = re.compile(
    r"((?:[?&#;]|%3F|%26|%23)(?:[\w.\-]*[_.\-])?(?:token|signature|sig|key|code|secret|auth|password|session|"
    r"credential|jwt|otp|hmac)(?:=|%3D))(?:(?!%26|%23)[^&#\s\"'<>\\])+", re.I)


def redact_url(s) -> str:
    """Text with the values of signed/secret URL parameters masked; the rest of each URL is kept."""
    return _SIGNED_PARAM.sub(r"\1<redacted>", str(s))


# Sits between the launcher and the worker (`python -S -c`, argv: pattern, worker argv...) and copies the worker's output
# to the run log line by line with redact_url's masking, so the log on disk never holds a signed URL; masking on display
# alone would leave it in the file. Stdlib only and no core import, to start as fast as a bare interpreter.
_FILTER_OUTPUT = r'''
import os, re, subprocess, sys, threading
rx = re.compile(sys.argv[1], re.I)
proc = subprocess.Popen(sys.argv[2:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                        env={**os.environ, "PYTHONUNBUFFERED": "1"})  # the worker writes to a pipe; keep the log live
out = sys.stdout.buffer
def copy():
    for line in iter(proc.stdout.readline, b""):  # surrogateescape keeps bytes that are not UTF-8 unchanged
        out.write(rx.sub(r"\1<redacted>", line.decode("utf-8", "surrogateescape")).encode("utf-8", "surrogateescape"))
        out.flush()
reader = threading.Thread(target=copy, daemon=True)
reader.start()
code = proc.wait()
reader.join(timeout=5)  # a descendant still holding the pipe must not keep the run open; the launcher stops it
sys.exit(code if code >= 0 else 128 - code)  # killed by a signal: an exit status cannot be negative
'''


# ---------------------------------------------------------------- mailer
CONF_RANK = {"low": 0, "medium": 1, "high": 2}


def eligible_contacts(p: dict, limit: int, diagnostics: dict | None = None, *, only_emails=None) -> list:
    import autopilot
    import contacts
    import durable
    import profile_settings
    if diagnostics is not None:
        diagnostics.update(examined=0, eligible=0, excluded={})

    def exclude(reason):
        if diagnostics is not None:
            counts = diagnostics["excluded"]
            counts[reason] = counts.get(reason, 0) + 1

    if limit <= 0:
        return []
    hr = profile_settings.section(p, "hr_outreach")
    minrank = CONF_RANK[hr["min_confidence"]]
    cutoff = (datetime.now() - timedelta(days=hr["one_email_per_company_days"])).isoformat()
    out = []
    with db() as c:
        rows = c.execute("SELECT * FROM hr_contacts WHERE status IN ('new','queued') ORDER BY "
                         "CASE confidence WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, id").fetchall()
        if only_emails is not None:
            # A hiring post is never permission to drain the global outreach queue.
            rows = [r for r in rows if r["email"].lower() in only_emails]
        if diagnostics is not None:
            diagnostics["candidates"] = len(rows)
        for r in rows:
            if diagnostics is not None:
                diagnostics["examined"] += 1
            if CONF_RANK.get(r["confidence"], 0) < minrank:
                exclude("below_confidence")
                continue
            # Suppression check
            if c.execute("SELECT 1 FROM suppression WHERE key IN (?,?)", (r["email"].lower(), r["domain"].lower())).fetchone():
                exclude("suppressed")
                continue
            if contacts.is_junk_email(r["email"]) or contacts.is_non_employer_domain(r["domain"]) or contacts.is_directory_company(r["company"]):
                exclude("non_recruiting")
                continue
            # 60-day company/domain deduplication
            if c.execute(f"SELECT 1 FROM emails_sent WHERE domain=? AND result IN {durable.MAYBE_SENT} AND sent_at>=?",
                         (r["domain"], cutoff)).fetchone():
                exclude("recently_emailed")
                continue
            if r["domain"] in {x["domain"] for x in out}:
                exclude("duplicate_domain")
                continue
            # Always go through the verifier's freshness and evidence checks.
            # Catch-all is not proof that this mailbox exists.
            verification = contacts.verify_email(r["email"], hr.get("gmail_user", ""))
            # An undecided check is enough only for an address the company published (autopilot.fresh_valid_contact).
            if verification != "valid" and not (verification in contacts.UNDECIDED_CHECKS
                                                 and autopilot.fresh_valid_contact(r["email"])):
                exclude("verification_" + (verification if verification in
                        ("unknown", "catch_all", "invalid", "no_mx", "bad_syntax") else "unknown"))
                continue
            out.append(dict(r))
            if diagnostics is not None:
                diagnostics["eligible"] += 1
            if len(out) >= limit:
                break
    return out



class EmailPaused(RuntimeError):
    """No message was dispatched because the global STOP switch is active."""


class EmailRejected(RuntimeError):
    """Preflight refused an outreach message before SMTP."""


class EmailBusy(EmailRejected):
    """Another process holds the email lock; nothing was sent, so callers defer instead of failing."""


@contextmanager
def email_dispatch_guard():
    """One cross-process dispatch lock per hub DB, independent of the run queue."""
    with ExitStack() as stack:
        try:
            stack.enter_context(_dispatcher_guard(timeout=90.0, email=True))
        except TimeoutError as exc:
            raise EmailBusy(str(exc)) from None
        yield


def dispatch_outreach(p: dict, to: str, subject: str, body: str, attach_resume: bool = True) -> None:
    """Serialize preflight, SMTP and recording across all outreach entry points. The message is recorded here, also
    when it fails: SendUncertain = it may have left, any other SMTP error = it did not (durable.send_fault says why)."""
    import autopilot
    import contacts
    import durable
    import profile_settings
    if not isinstance(to, str) or not contacts.EMAIL_RE.fullmatch(to):
        raise EmailRejected("Exactly one valid recipient email address is required.")
    to = to.lower()
    if contacts.is_junk_email(to):
        raise EmailRejected("recipient is not a recruiting contact (opt-out / privacy / automated inbox)")
    domain = contacts.domain_of(to)
    h = profile_settings.section(p, "hr_outreach")
    with email_dispatch_guard():
        check_email_not_paused()
        allowed, why = real_actions_allowed(p)
        if not allowed:
            raise EmailRejected("sending blocked: " + why)
        mailbox_allowed = autopilot.fresh_valid_contact(to)
        if not autopilot.in_send_window(autopilot.cfg(p)):
            raise EmailRejected("send window closed: " + autopilot.send_window_text(autopilot.cfg(p)))
        if sent_today() >= h["max_emails_per_day"]:
            raise EmailRejected("daily email cap reached")
        if contacts.is_suppressed(to):
            raise EmailRejected("recipient is suppressed (opt-out / bounce)")
        if autopilot.domain_recently_emailed(domain, h["one_email_per_company_days"]):
            raise EmailRejected("domain already emailed within the configured duplicate window")
        with db() as c:  # whatever the window is: only the owner can say that it did not arrive (unsure.py)
            if c.execute("SELECT 1 FROM emails_sent WHERE LOWER(to_email)=? AND result IN (?,?)", (to, durable.SENDING, durable.UNCERTAIN)).fetchone():
                raise EmailRejected("domain already emailed: an earlier message to this address may have been sent and waits for your decision")
        if not mailbox_allowed:
            raise EmailRejected("Mailbox verification is no longer valid or recipient is suppressed.")
        check_email_not_paused()
        durable.recorded_send("emails_sent", {"to_email": to, "domain": domain, "subject": subject, "sent_at": now_iso()},
                              lambda: send_via_gmail(p, to, subject, body, attach_resume=attach_resume))


def check_email_not_paused() -> None:
    if (ROOT / "data" / "STOP").exists():
        raise EmailPaused("Actions are paused. Resume them before sending email.")


def send_via_gmail(p: dict, to: str, subject: str, body: str, attach_resume: bool = True) -> None:
    check_email_not_paused()
    pw = read_secret("gmail_app_password")
    if not pw:
        missing = RuntimeError(f"Gmail app password missing: put it in {SECRETS/'gmail_app_password'} (chmod 600)")
        missing.delivery = "service"
        raise missing
    user = p["hr_outreach"]["gmail_user"]
    msg = EmailMessage()
    msg["From"] = f"{p['applicant']['name']} <{user}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg["Reply-To"] = user
    msg.set_content(body)
    if attach_resume:
        rp = Path(p["applicant"]["resume_path"])
        import resume  # lazy: resume imports core
        try:
            pdf = rp.read_bytes()
        except OSError as exc:  # nothing was sent, and no other mail can go out either
            exc.delivery = "service"
            raise
        if why := resume.pdf_problem(pdf):
            damaged = RuntimeError(f"The saved resume {why}. Upload it again.")
            damaged.delivery = "service"
            raise damaged
        msg.add_attachment(pdf, maintype="application", subtype="pdf", filename=resume.attachment_name(p))
    ctx = ssl.create_default_context()
    step = "service"  # what an error means: Gmail not reachable or no login; then "unknown"; then accepted
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=30) as s:
            s.login(user, pw.replace(" ", ""))
            check_email_not_paused()
            step = ""
            s.send_message(msg)
            step = "accepted"
    except EmailPaused:
        raise
    except Exception as exc:
        if step == "accepted":  # Gmail took the message; only the goodbye failed
            return
        if step and isinstance(exc, OSError):
            exc.delivery = step
        raise
