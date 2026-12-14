"""Generate and run a conservative device QA suite from the Flutter feature menu.

The generated flows do not send email, submit applications or change accounts.
Only sanitized evidence is exported. Maestro's raw artifacts default to a
memory-backed scratch directory. Disk scratch requires explicit opt-in.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
import zlib

APP_ID = "com.yashjadhav.agentic_job_seeker"
SOURCE = Path(__file__).resolve().parents[1] / "lib/ui/screens/feature_menu_screen.dart"
ENTRY = re.compile(
    r"FeatureEntry\(\s*'([^']+)'\s*,\s*'([^']+)'\s*,\s*"
    r"Icons\.\w+\s*,\s*'([^']+)'"
)
TITLES = {
    "/": "Quick actions",
    "/search": "Search Jobs",
    "/jobs": "Jobs & Applications",
    "/review": "Needs your review",
    "/contacts": "Recruiter Directory",
    "/inbox": "Recruiter inbox",
    "/settings/resume": "Resume & ATS",
    "/settings/profile": "Candidate Profile",
    "/schedule": "New alarm",
    "/runs": "Run History",
    "/report": "Progress report",
    "/status": "System status",
    "/settings": "Settings",
    "/whatsapp": "WhatsApp",
    "/tools": "All Tools",
}
PREVIEW = {"apply_jobs", "career_apply", "autopilot_run", "scan_hiring_posts",
           "send_hr_emails", "send_email", "sync_resume"}
ERRORS = {
    "http2": re.compile(r"ERR_HTTP2_PROTOCOL_ERROR", re.I),
    "network_timeout": re.compile(r"timed? ?out|ETIMEDOUT|ERR_CONNECTION", re.I),
    "rate_limit": re.compile(r"\b(?:429|rate limit|throttl)", re.I),
    "human_verification": re.compile(r"captcha|human verification", re.I),
    "auth_required": re.compile(r"login_required|authentication failed|unauthorized", re.I),
    "mailbox_unverified": re.compile(r"no eligible contacts|verification_unknown|catch_all", re.I),
    "database_error": re.compile(r"database is locked|sqlite.*(?:error|exception)", re.I),
    "runtime_error": re.compile(r"traceback|unhandled exception|fatal exception", re.I),
    "http_5xx": re.compile(r"\bHTTP(?:/\d(?:\.\d)?)?\s+5\d\d\b|\bstatus(?:_code)?[=: ]+5\d\d\b", re.I),
}
STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT TESTED")
FUNCTIONAL_KINDS = {"local_function", "read_only_backend_function"}
REPORT_FIELDS = (
    "id", "feature", "name", "file", "kind", "planned_scope", "scope", "status",
    "reason", "exit_code", "duration_seconds", "screenshot_path", "screenshot_note",
    "log_path", "started_utc", "finished_utc", "incident", "server_log_delta",
    "android_log_summary",
)


def inventory(source: Path = SOURCE) -> list[dict]:
    entries = ENTRY.findall(source.read_text(encoding="utf-8"))
    if not entries or len({e[0] for e in entries}) != len(entries):
        raise ValueError("Feature inventory missing or ambiguous")
    result = []
    for title, subtitle, route in entries:
        tool = route.removeprefix("/tools/") if route.startswith("/tools/") else None
        screen = tool.replace("_", " ") if tool else TITLES[route]
        result.append({"title": title, "subtitle": subtitle, "route": route,
                       "screen": screen, "preview": tool in PREVIEW})
    return result


def q(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def wait(text: str, timeout: int = 20000) -> list[str]:
    return ["- extendedWaitUntil:", f"    visible: {q(text)}", f"    timeout: {timeout}"]


def scroll(text: str) -> list[str]:
    return ["- scrollUntilVisible:", "    element:", f"      text: {q(text)}",
            "    direction: DOWN", "    timeout: 20000"]


def navigate(entry: dict) -> list[str]:
    # Match both title and description; neither the input nor a section heading
    # can match this combined accessibility label.
    selector = r"(?s)^" + re.escape(entry["title"]) + r"\s+" + re.escape(entry["subtitle"]) + "$"
    return [
        "- launchApp:", "    clearState: false", "    stopApp: true",
        '- tapOn: "Menu.*Tab 5 of 5.*"',
        '- assertVisible: "Feature menu"',
        '- tapOn: "Find a feature.*"', "- eraseText",
        f"- inputText: {q(entry['title'])}", "- hideKeyboard",
        f"- tapOn: {q(selector)}",
        *wait(entry["screen"]),
        '- assertNotVisible: "Unknown tool.*"',
    ]


def generate(output: Path, read_only_ats: bool = False) -> list[dict]:
    output.mkdir(parents=True, exist_ok=True)
    entries = inventory()
    cases = []

    def save(name, kind, commands, feature=None):
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        path = output / (f"{len(cases)+1:02d}-{slug}.yaml")
        # Fixed screenshot name contains no device or profile data. Raw images
        # remain in the isolated execution scratch directory, never the report.
        content = "\n".join([f"appId: {APP_ID}", f"name: {q(name)}", "---",
                             *commands, "- takeScreenshot: qa-screen", ""])
        path.write_bytes(content.encode("utf-8"))
        scope = "functional" if kind in FUNCTIONAL_KINDS else "navigation"
        case = {"id": slug, "feature": feature or name, "name": name, "kind": kind,
                "file": path.name, "planned_scope": scope, "live_action": False,
                "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()}
        reset_case(case)
        cases.append(case)

    for entry in entries:
        steps = navigate(entry)
        kind = "navigation"
        if entry["preview"]:
            steps += scroll("Dry Run.*")
            steps += ['- assertVisible: "(?s).*Preview only.*no emails or applications submitted.*"']
            kind = "configuration"
        elif entry["route"] == "/contacts":
            steps += ['- assertVisible: "Discover HR Contacts"', '- assertVisible: "All Contacts"']
            kind = "configuration"
        elif entry["route"] == "/settings/profile":
            steps += scroll("Save Profile")
            steps += ['- assertVisible: "Save Profile"']
            kind = "configuration"
        elif entry["route"] == "/jobs":
            steps += [*scroll("Filters"), '- tapOn: "Filters"',
                      *scroll("Application status"), '- assertVisible: "Application status"',
                      *scroll("Match score at least 45.*"), '- assertVisible: "Match score at least 45.*"']
            kind = "configuration"
        save(entry["title"], kind, steps)

    by_title = {entry["title"]: entry for entry in entries}
    steps = navigate(by_title["Search Jobs"])
    steps += scroll("Search these boards")
    for board in ("LinkedIn", "Indeed", "Naukri", "Google Jobs"):
        steps += [f"- tapOn: {q(board)}"]
    steps += scroll("Find matching jobs")
    steps += ['- tapOn: "Find matching jobs"',
              *wait(r"(?s).*Choose at least one job board\..*")]
    save("Search rejects no selected boards", "local_function", steps, "Search Jobs")

    steps = navigate(by_title["Find HR Emails"])
    steps += scroll("Run")
    steps += ['- tapOn: "Run"',
              *wait(r"(?s).*Enter at least one location: country, state or city\..*")]
    save("HR discovery missing location rejected", "read_only_backend_function",
         steps, "Find HR Emails")

    steps = navigate(by_title["Verify Email"])
    steps += scroll(r"(?s).*email.*")
    steps += [f"- tapOn: {q(r'(?s)^email(?: \*)?(?:\s.*)?$')}",
              "- eraseText", '- inputText: "qa-invalid"', "- hideKeyboard",
              *scroll("Run"), '- tapOn: "Run"', *wait("Technical response"),
              '- tapOn: "Technical response"',
              *scroll(r"(?s).*bad_syntax.*"),
              f"- assertVisible: {q(r'(?s).*bad_syntax.*')}"]
    save("Email invalid syntax rejected", "read_only_backend_function", steps, "Verify Email")

    steps = navigate(by_title["Settings & Linked Accounts"])
    steps += scroll(r"(?s).*Telegram Alerts & Human Verification.*")
    steps += ['- assertVisible: "(?s).*Telegram Alerts & Human Verification.*"']
    save("Telegram readiness controls", "configuration", steps, "Settings & Linked Accounts")

    ats = next(e for e in entries if e["route"] == "/settings/resume")
    steps = navigate(ats)
    steps += scroll("Check resume")
    steps += ['- tapOn: "Check resume"', *wait(r"(?s).*Enter at least one job\s+keyword\..*")]
    save("ATS empty keyword validation", "local_function", steps, "Resume & ATS")

    if read_only_ats:
        steps = navigate(ats)
        steps += scroll("Use saved resume.*")
        steps += ['- tapOn: "Use saved resume.*"', *scroll("Job keywords.*"),
                  '- tapOn: "Job keywords.*"', '- inputText: "QA fixture, Python"',
                  "- hideKeyboard", *scroll("Check resume"), '- tapOn: "Check resume"',
                  *wait(r"(?s).*Resume report.*", 60000),
                  *scroll(r"(?s).*\d+% keyword match.*"),
                  f"- assertVisible: {q(r'(?s).*\d+% keyword match.*')}"]
        save("ATS saved PDF keyword scoring", "read_only_backend_function", steps, "Resume & ATS")

    (output / "manifest.json").write_text(json.dumps(cases, indent=2), encoding="utf-8")
    (output / "feature_inventory.json").write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return cases


class LogSampler:
    """Incremental local-only reader; never outputs original log content."""
    def __init__(self, path: Path):
        self.path = path
        self.offset = path.stat().st_size
        self.counts = Counter()
        self.pending = b""
        self.identity = self._identity()
        self.gaps = 0

    def _identity(self):
        s = self.path.stat()
        return s.st_dev, s.st_ino

    def sample(self):
        try:
            size = self.path.stat().st_size
            identity = self._identity()
            if size < self.offset or identity != self.identity:
                self.offset, self.pending, self.identity = 0, b"", identity
                self.gaps += 1
            with self.path.open("rb") as stream:
                stream.seek(self.offset)
                data = stream.read(1024 * 1024)
                self.offset = stream.tell()
            lines = (self.pending + data).split(b"\n")
            self.pending = lines.pop()
            # Bound memory even for an invalid log with no line breaks.
            if len(self.pending) > 64 * 1024:
                self.pending = b""
                self.gaps += 1
            for line in lines:
                decoded = line.decode("utf-8", errors="replace")
                for name, pattern in ERRORS.items():
                    if pattern.search(decoded):
                        self.counts[name] += 1
        except OSError:
            self.gaps += 1

    def summary(self):
        return {"matched_lines": dict(self.counts), "read_gaps": self.gaps}


def reset_case(case: dict):
    case.update(scope=case["planned_scope"], status="NOT TESTED",
                reason="execution not requested", exit_code=None,
                duration_seconds=0.0, screenshot_path=None,
                screenshot_note="no screenshot captured", log_path=None,
                started_utc=None, finished_utc=None, incident="incomplete_evidence",
                server_log_delta={}, android_log_summary={})


def device_reason(adb: str, serial: str) -> str | None:
    """Use the requested device only; never print its serial or ADB output."""
    try:
        result = subprocess.run([adb, "devices", "-l"], capture_output=True,
                                text=True, encoding="utf-8", errors="replace",
                                timeout=8, check=False)
    except subprocess.TimeoutExpired:
        return "adb devices -l timed out"
    except OSError:
        return "adb executable unavailable"
    if result.returncode != 0:
        return "adb devices -l failed"
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) < 2 or fields[0] != serial:
            continue
        state = fields[1]
        if state == "device":
            return None
        if state in {"unauthorized", "offline", "recovery", "sideload", "bootloader"}:
            return state
        if state == "no" and fields[2:3] == ["permissions"]:
            return "no permissions"
        return "device not ready"
    return "device missing"


def junit_result(path: Path, code: int) -> tuple[str, str]:
    try:
        root = ET.parse(path).getroot()
        tests = root.findall(".//testcase")
        if not tests:
            return "NOT TESTED", "JUnit contains no test cases"
        if any(t.find("failure") is not None or t.find("error") is not None for t in tests):
            return "FAIL", "JUnit recorded a failure or error; triage required"
        if any(t.find("skipped") is not None for t in tests):
            return "BLOCKED", "JUnit recorded a skipped test"
        if code != 0:
            return "NOT TESTED", "nonzero Maestro exit without a recorded failure"
        return "PASS", "JUnit assertions completed successfully"
    except (OSError, ET.ParseError):
        return "NOT TESTED", "missing or invalid JUnit evidence"


def junit_status(path: Path, code: int) -> str:
    return junit_result(path, code)[0]


def saved_jobs_failure_step(report: Path) -> str | None:
    """Retain only fixed test labels, never a raw JUnit failure message."""
    try:
        failures = list(ET.parse(report).getroot().iter("failure"))
        failures += list(ET.parse(report).getroot().iter("error"))
        for failure in failures:
            detail = failure.get("message", "") + "\n" + (failure.text or "")
            for label in ("Match score at least 45", "Application status",
                          "Unknown tool", "Jobs & Applications", "Filters",
                          "Feature menu", "Find a feature"):
                if label in detail:
                    return label
    except (OSError, ET.ParseError):
        pass
    return None


def incident_class(status: str) -> str:
    if status == "PASS":
        return "none"
    if status == "BLOCKED":
        return "environment_or_prerequisite"
    if status == "NOT TESTED":
        return "incomplete_evidence"
    return "assertion_failed_needs_triage"


def finish_case(case: dict, status: str, reason: str, started: float | None = None):
    case.update(status=status, reason=reason,
                scope="blocked" if status == "BLOCKED" else case["planned_scope"],
                incident=incident_class(status),
                finished_utc=datetime.now(timezone.utc).isoformat())
    if started is not None:
        case["duration_seconds"] = round(time.monotonic() - started, 3)


def sanitized_log(raw: bytes | str) -> dict:
    """Allowlist derived counts, not raw text.

    Pattern replacement cannot reliably recognize arbitrary personal names,
    filenames, or unknown credential formats. Discard every original line,
    including lines that do not match a known sensitive-data pattern.
    """
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    counts = Counter()
    lines = raw.splitlines()
    for line in lines:
        for name, pattern in ERRORS.items():
            if pattern.search(line):
                counts[name] += 1
    return {"line_count": len(lines), "matched_lines": dict(counts),
            "raw_text_retained": False}


def live_skip_reason(case: dict, allow_live: bool, destinations: tuple[str, ...]) -> str | None:
    if case.get("live_action") is False:
        return None
    if case.get("live_action") is not True:
        return "flow is not explicitly classified for live actions"
    if not allow_live:
        return "live actions disabled"
    destination = case.get("destination")
    if not isinstance(destination, str) or not destination or destination not in destinations:
        return "live destination is not explicitly allow-listed"
    return None


def flow_matches(case: dict, flows: Path) -> bool:
    # CLI cases are generated from reviewed commands, never loaded from an
    # arbitrary external manifest. Reject edits after generation.
    try:
        path = flows / case["file"]
        return (path.resolve().parent == flows.resolve() and not path.is_symlink()
                and hashlib.sha256(path.read_bytes()).hexdigest() == case.get("sha256"))
    except (OSError, KeyError):
        return False


def is_memory_backed(path: Path) -> bool:
    """Refuse ordinary temp directories; raw Maestro artifacts must stay in RAM."""
    try:
        resolved = path.resolve(strict=True)
        if not resolved.is_dir():
            return False
        if os.name == "nt":
            import ctypes
            # DRIVE_RAMDISK. Resolve junctions before checking the volume.
            return ctypes.windll.kernel32.GetDriveTypeW(resolved.anchor) == 6
        # Linux: find the most specific mount containing this directory.
        mounts = []
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            left, right = line.split(" - ", 1)
            mount = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), left.split()[4])
            point = Path(mount)
            if resolved == point or point in resolved.parents:
                mounts.append((len(point.parts), right.split()[0]))
        return bool(mounts) and max(mounts)[1] in {"tmpfs", "ramfs"}
    except (OSError, ValueError, AttributeError):
        return False


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff))


def masked_screenshot(raw: Path, output: Path) -> bool:
    """Export only dimensions and newly generated opaque pixels, no metadata."""
    candidates = sorted(raw.rglob("*.png"), key=lambda p: ("qa-screen" not in p.name, p.name))
    for source in candidates:
        try:
            if source.is_symlink() or raw.resolve() not in source.resolve().parents:
                continue
            with source.open("rb") as stream:
                header = stream.read(24)
            if len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
                continue
            width, height = struct.unpack(">II", header[16:24])
            if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= 16000000):
                continue
            ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
            # Completely opaque black grayscale pixels. Never copy source pixels.
            pixels = zlib.compress((b"\x00" * (width + 1)) * height)
            output.write_bytes(b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", ihdr)
                               + png_chunk(b"IDAT", pixels) + png_chunk(b"IEND", b""))
            return True
        except (OSError, struct.error):
            continue
    return False


def app_log_counts(folder: Path) -> dict:
    """Count only package-associated log lines; never export raw log content.

    Maestro logs may contain unrelated device activity. Do not interpret a
    missing match as proof of no errors, and do not upload these artifacts.
    """
    counts = Counter()
    files = matched = 0
    for path in folder.rglob("device-logcat.txt"):
        files += 1
        try:
            with path.open(encoding="utf-8", errors="replace") as stream:
                for line in stream:
                    if APP_ID not in line:
                        continue
                    matched += 1
                    for name, pattern in ERRORS.items():
                        if pattern.search(line):
                            counts[name] += 1
        except OSError:
            counts["read_error"] += 1
    return {"files": files, "package_lines": matched, "matched_lines": dict(counts),
            "scope": "package-associated lines only; not full crash detection"}


def write_summary(cases, evidence: Path, sampler=None):
    # Export only known fields, never arbitrary manifest data or destinations.
    rows = [{key: case.get(key) for key in REPORT_FIELDS} for case in cases]
    counts = {status: sum(c["status"] == status for c in rows) for status in STATUSES}
    summary = {"cases": rows, "counts": counts,
               "functional_passes": sum(c["status"] == "PASS" and c["scope"] == "functional" for c in rows),
               "navigation_passes": sum(c["status"] == "PASS" and c["scope"] == "navigation" for c in rows),
               "log_monitor": sampler.summary() if sampler else "NOT_CONNECTED"}
    evidence.mkdir(parents=True, exist_ok=True)
    for filename, payload in (("summary.json", summary), ("results.json", rows)):
        (evidence / filename).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    with (evidence / "summary.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=REPORT_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: json.dumps(v) if isinstance(v, dict) else v for k, v in row.items()})
    return summary


def append_progress(case: dict, progress: Path, evidence: Path | None = None,
                    retest: bool = False):
    """Write one allowlisted, privacy-safe row after each completed flow."""
    def cell(value):
        return str(value).replace("|", "/").replace("\r", " ").replace("\n", " ")

    scope = "functional" if case["planned_scope"] == "functional" else "navigation"
    checked = "read-only validation" if scope == "functional" else "screen open / UI checks only"
    if retest:
        checked = "retest; " + checked
    if case["status"] in ("BLOCKED", "NOT TESTED", "FAIL"):
        checked += "; " + case["reason"]
    if case["status"] == "FAIL":
        candidates = {
            "Saved Jobs & Applications": "mobile/lib/ui/screens/jobs_screen.dart",
            "Find HR Emails": "mobile/lib/ui/screens/tool_run_screen.dart",
            "Verify Email": "mobile/lib/ui/screens/tool_run_screen.dart",
            "Search Jobs": "mobile/lib/ui/screens/global_search_screen.dart",
            "Resume & ATS": "mobile/lib/ui/screens/resume_ats_screen.dart",
        }
        candidate = candidates.get(case["feature"],
                                   "mobile/lib/ui/screens/feature_menu_screen.dart")
        checked += f"; triage candidate {candidate} (unverified)"
        if not case.get("screenshot_path"):
            checked += "; sanitized screenshot unavailable"
        # Only allowlisted error category counts are exported; raw phone log
        # lines can contain arbitrary personal data and cannot be safely copied.
        checked += "; raw app log lines excluded for privacy"
    evidence_file = case.get("screenshot_path") or case.get("log_path") or "summary.csv"
    if evidence is not None:
        evidence_file = (evidence / evidence_file).relative_to(progress.parent).as_posix()
    if not progress.exists():
        progress.write_text("| feature | flow name | status | scope | what was checked | evidence file |\n"
                            "| --- | --- | --- | --- | --- | --- |\n", encoding="utf-8")
    with progress.open("a", encoding="utf-8") as stream:
        stream.write("| " + " | ".join(cell(v) for v in
                     (case["feature"], case["name"], case["status"], scope,
                      checked, evidence_file)) + " |\n")


def run_maestro(command, raw: Path, sampler=None, *, timeout=240, device_check=None):
    """Run with all known Maestro output locations redirected to scratch."""
    env = os.environ.copy()
    env.update(MAESTRO_CLI_NO_ANALYTICS="1", MAESTRO_CLI_DISABLE_UPDATE_CHECK="true",
               TEMP=str(raw), TMP=str(raw), TMPDIR=str(raw))
    # Preserve the real home for ADB authentication; do not generate new keys
    # or change phone authorization. Redirect the Java home used by Maestro.
    env["JAVA_TOOL_OPTIONS"] = f'-Duser.home="{raw}" -Djava.io.tmpdir="{raw}"'
    flags = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    with (raw / "stdout.log").open("wb") as log:
        process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                   cwd=raw, env=env, **flags)
        deadline = time.monotonic() + timeout
        next_device_check = time.monotonic() + 5
        while process.poll() is None and time.monotonic() < deadline:
            if sampler:
                sampler.sample()
            if device_check is not None and time.monotonic() >= next_device_check:
                if device_check():
                    break
                next_device_check = time.monotonic() + 5
            time.sleep(1)
        timed_out = process.poll() is None
        if timed_out:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, timeout=15, check=False)
                if process.poll() is None:
                    process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=15)
        return process.returncode, timed_out


def map_batch_junit(report: Path, cases: list[dict]) -> dict:
    """Map only unique, exact known testcase names or staged filenames."""
    aliases = {}
    for case in cases:
        for name in {case["name"], case["id"], case["file"], Path(case["file"]).stem}:
            aliases.setdefault(name, set()).add(case["id"])
    matches = {}
    duplicates = set()
    try:
        for node in ET.parse(report).getroot().iter("testcase"):
            owners = aliases.get(node.get("name", ""), set())
            if len(owners) != 1:
                continue
            case_id = next(iter(owners))
            if case_id in matches:
                duplicates.add(case_id)
            matches[case_id] = node
    except (OSError, ET.ParseError):
        return {}
    return {key: node for key, node in matches.items() if key not in duplicates}


def batch_case_outcome(node, disconnected, timed_out):
    if node is None:
        if disconnected:
            return "BLOCKED", disconnected
        if timed_out:
            return "NOT TESTED", "batch timed out without a mapped JUnit result"
        return "NOT TESTED", "missing or ambiguous batch JUnit testcase"
    if node.find("failure") is not None or node.find("error") is not None:
        if disconnected:
            return "BLOCKED", disconnected + "; batch failure cannot be attributed safely"
        return "FAIL", "JUnit recorded a failure or error; triage required"
    if node.find("skipped") is not None:
        return "BLOCKED", disconnected or "JUnit recorded a skipped test"
    # A different testcase can make the batch process nonzero. An individually
    # mapped, completed testcase without failure still establishes its result.
    return "PASS", "JUnit assertions completed successfully"


def batch_seconds(node):
    if node is None:
        return 0.0
    try:
        value = float(node.get("time", "0"))
        return round(value, 3) if 0 <= value < 86400 else 0.0
    except (ValueError, TypeError):
        return 0.0


def batch_screenshot(raw: Path, case: dict, output: Path) -> bool:
    """Use only the unique screenshot emitted by this flow; never another case."""
    candidates = [p for p in raw.rglob(case["id"] + ".png")
                  if p.is_file() and not p.is_symlink() and raw.resolve() in p.resolve().parents]
    if len(candidates) != 1:
        return False
    # masked_screenshot exports dimensions only; isolate this one PNG so a
    # different flow's image can never be accidentally selected.
    with tempfile.TemporaryDirectory(prefix="mask-", dir=raw) as tmp:
        target = Path(tmp)
        shutil.copyfile(candidates[0], target / "qa-screen.png")
        return masked_screenshot(target, output)


def execute_single_run(cases, flows: Path, evidence: Path, adb: str, maestro: str,
                       serial: str, sampler=None, *, scratch=None,
                       disk_scratch_ok=False, allow_live=False, destinations=(),
                       progress=None, retest=False):
    """Run the selected safe YAML files in one Maestro process, sequentially."""
    for case in cases:
        reset_case(case)
    reason = device_reason(adb, serial)
    if reason is None and (scratch is None or not scratch.is_dir()
                           or not (disk_scratch_ok or is_memory_backed(scratch))):
        reason = "memory-backed scratch directory required unless --disk-scratch-ok is set"
    selected = []
    for case in cases:
        if reason:
            finish_case(case, "BLOCKED", reason)
        elif live_skip_reason(case, allow_live, destinations):
            finish_case(case, "NOT TESTED", live_skip_reason(case, allow_live, destinations))
        elif not flow_matches(case, flows):
            finish_case(case, "BLOCKED", "flow changed after generation")
        else:
            selected.append(case)
    if selected:
        started = time.monotonic()
        started_utc = datetime.now(timezone.utc).isoformat()
        disconnected = None
        def check_device():
            nonlocal disconnected
            disconnected = disconnected or device_reason(adb, serial)
            return disconnected
        try:
            with tempfile.TemporaryDirectory(prefix="maestro-batch-", dir=scratch) as tmp:
                raw = Path(tmp)
                staged = raw / "flows"
                staged.mkdir()
                report = raw / "junit.xml"
                for case in selected:
                    content = (flows / case["file"]).read_bytes()
                    if hashlib.sha256(content).hexdigest() != case["sha256"]:
                        raise OSError("flow changed during staging")
                    # The only staging change is the screenshot filename.
                    # Each case has a unique generated id; no private text.
                    content = content.replace(b"- takeScreenshot: qa-screen\n",
                                              ("- takeScreenshot: " + case["id"] + "\n").encode("utf-8"))
                    (staged / case["file"]).write_bytes(content)
                executable = shutil.which(maestro) or str(Path(maestro).resolve())
                command = [executable, "test", "--device", serial, "--no-ansi",
                           "--format", "JUNIT", "--output", str(report),
                           "--test-output-dir", str(raw), "--debug-output", str(raw),
                           str(staged)]
                if check_device():
                    code, timed_out = None, False
                else:
                    code, timed_out = run_maestro(command, raw, sampler,
                                                  timeout=240 * len(selected),
                                                  device_check=check_device)
                    check_device()
                mapped = map_batch_junit(report, selected)
                raw_log = raw / "stdout.log"
                shared = sanitized_log(raw_log.read_bytes()) if raw_log.exists() else sanitized_log("")
                shared["scope"] = "whole batch; not attributable to an individual flow"
                shared_android = app_log_counts(raw)
                shared_android["scope"] = "whole batch; not attributable to an individual flow"
                batch_log = evidence / "batch-runner.json"
                batch_log.write_text(json.dumps({"command_exit": code,
                    "duration_seconds": round(time.monotonic() - started, 3),
                    "selected": len(selected), "mapped": len(mapped),
                    "device_blocker": disconnected, "timed_out": timed_out,
                    "log": shared, "android_log_summary": shared_android}, indent=2),
                    encoding="utf-8")
                for index, case in enumerate(selected):
                    node = mapped.get(case["id"])
                    status, why = batch_case_outcome(node, disconnected, timed_out)
                    if status == "FAIL" and case["id"] == "saved-jobs-applications":
                        label = saved_jobs_failure_step(report)
                        if label:
                            why += "; fixed selector in failure: " + label
                    folder = evidence / f"flow-{index + 1:03d}"
                    folder.mkdir(parents=True, exist_ok=True)
                    case["started_utc"] = started_utc if node is not None else None
                    # Per-case JUnit outcome, not the aggregate process exit.
                    case["exit_code"] = 0 if status == "PASS" else 1 if status == "FAIL" else None
                    finish_case(case, status, why)
                    case["duration_seconds"] = batch_seconds(node)
                    log = folder / "runner.json"
                    log.write_text(json.dumps({"status": status, "reason": why,
                        "junit_case_mapped": node is not None,
                        "duration_seconds": case["duration_seconds"],
                        "batch_log": "../batch-runner.json",
                        "raw_text_retained": False}, indent=2), encoding="utf-8")
                    case["log_path"] = log.relative_to(evidence).as_posix()
                    case["android_log_summary"] = {"scope": shared_android["scope"],
                                                    "evidence": "batch-runner.json"}
                    shot = folder / "screenshot-redacted.png"
                    if batch_screenshot(raw, case, shot):
                        case["screenshot_path"] = shot.relative_to(evidence).as_posix()
                        case["screenshot_note"] = "all pixels masked; dimensions only"
                    else:
                        case["screenshot_note"] = "no uniquely attributable screenshot captured"
                write_summary(cases, evidence, sampler)
        except (OSError, subprocess.SubprocessError):
            for case in selected:
                finish_case(case, "BLOCKED", "batch runner or artifact handling failed")
    for case in cases:
        print(case["id"], case["status"], case["reason"], flush=True)
        if progress is not None:
            append_progress(case, progress, evidence, retest)
    write_summary(cases, evidence, sampler)
    return cases


def execute(cases, flows: Path, evidence: Path, adb: str, maestro: str, serial: str,
            sampler: LogSampler | None = None, *, scratch: Path | None = None,
            disk_scratch_ok: bool = False, allow_live: bool = False,
            destinations: tuple[str, ...] = (), progress: Path | None = None,
            retest: bool = False):
    for case in cases:
        reset_case(case)
    # Preflight the entire suite first: an unauthorized or missing phone must
    # block every selected flow, even if another prerequisite is also missing.
    reason = device_reason(adb, serial)
    if reason is None and (scratch is None or not scratch.is_dir()
                           or not (disk_scratch_ok or is_memory_backed(scratch))):
        reason = "memory-backed scratch directory required unless --disk-scratch-ok is set"
    if reason is not None:
        for case in cases:
            finish_case(case, "BLOCKED", reason)
            if progress is not None:
                append_progress(case, progress, evidence, retest)
        write_summary(cases, evidence, sampler)
        return cases

    for index, case in enumerate(cases):
        started = time.monotonic()
        case["started_utc"] = datetime.now(timezone.utc).isoformat()
        reason = device_reason(adb, serial)
        if reason:
            for remaining in cases[index:]:
                finish_case(remaining, "BLOCKED", reason)
                if progress is not None:
                    append_progress(remaining, progress, evidence, retest)
            write_summary(cases, evidence, sampler)
            break
        reason = live_skip_reason(case, allow_live, destinations)
        if reason:
            finish_case(case, "NOT TESTED", reason, started)
        elif not flow_matches(case, flows):
            finish_case(case, "BLOCKED", "flow changed after generation", started)
        else:
            # Use numeric artifact names; never include device identity,
            # destination, raw report strings or private source filenames.
            folder = evidence / f"flow-{index + 1:03d}"
            folder.mkdir(parents=True, exist_ok=True)
            if sampler:
                sampler.sample()
            before = sampler.counts.copy() if sampler else Counter()
            try:
                # Each run owns one disposable raw-data folder. The context cleans
                # it immediately, including failed assertions and CLI errors.
                with tempfile.TemporaryDirectory(prefix="maestro-", dir=scratch) as tmp:
                    raw = Path(tmp)
                    report = raw / "junit.xml"
                    # Keep the flow itself in RAM too: some Maestro artifacts
                    # are resolved relative to the flow rather than the cwd.
                    flow = raw / "flow.yaml"
                    content = (flows / case["file"]).read_bytes()
                    if hashlib.sha256(content).hexdigest() != case["sha256"]:
                        raise OSError("flow changed during staging")
                    flow.write_bytes(content)
                    executable = shutil.which(maestro) or str(Path(maestro).resolve())
                    command = [executable, "test", "--device", serial, "--no-ansi",
                               "--format", "JUNIT", "--output", str(report),
                               "--test-output-dir", str(raw), "--debug-output", str(raw),
                               str(flow)]
                    code, timed_out = run_maestro(command, raw, sampler)
                    case["exit_code"] = code
                    if timed_out:
                        status, reason = "NOT TESTED", "Maestro execution timed out"
                    else:
                        status, reason = junit_result(report, code)
                        if status == "FAIL" and case["id"] == "saved-jobs-applications":
                            label = saved_jobs_failure_step(report)
                            if label:
                                reason += "; fixed selector in failure: " + label
                    disconnected = device_reason(adb, serial)
                    if disconnected:
                        status, reason = "BLOCKED", disconnected
                    raw_log = raw / "stdout.log"
                    log = folder / "runner.json"
                    # Only derived counts are written to the evidence folder.
                    stats = sanitized_log(raw_log.read_bytes()) if raw_log.exists() else sanitized_log("")
                    log.write_text(json.dumps(stats, indent=2), encoding="utf-8")
                    case["log_path"] = log.relative_to(evidence).as_posix()
                    case["android_log_summary"] = app_log_counts(raw)
                    shot = folder / "screenshot-redacted.png"
                    if masked_screenshot(raw, shot):
                        case["screenshot_path"] = shot.relative_to(evidence).as_posix()
                        case["screenshot_note"] = "all pixels masked; dimensions only"
                    finish_case(case, status, reason, started)
            except (OSError, subprocess.SubprocessError):
                finish_case(case, "BLOCKED", "runner or artifact handling failed", started)
            if sampler:
                sampler.sample()
                case["server_log_delta"] = dict(sampler.counts - before)
        print(case["id"], case["status"], case["reason"], flush=True)
        write_summary(cases, evidence, sampler)
        if progress is not None:
            append_progress(case, progress, evidence, retest)
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", "--output", dest="output", type=Path, required=True,
                        help="Sanitized evidence directory outside repo")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--adb")
    parser.add_argument("--maestro")
    parser.add_argument("--serial")
    parser.add_argument("--read-only-ats", action="store_true")
    parser.add_argument("--only", action="append", default=[], help="Exact case name; repeat to select cases")
    parser.add_argument("--retest-from", type=Path, help="Retest nonpassing safe cases from a previous summary")
    parser.add_argument("--local-log", type=Path, help="Existing authorized local server log, optional")
    parser.add_argument("--scratch", type=Path, help="Existing RAM disk or tmpfs for raw Maestro artifacts")
    parser.add_argument("--disk-scratch-ok", action="store_true",
                        help="Explicitly allow disposable raw Maestro artifacts on disk")
    parser.add_argument("--single-run", action="store_true",
                        help="Run the selected flows sequentially in one Maestro process")
    parser.add_argument("--allow-live", action="store_true", help="Permit explicitly classified live flows")
    parser.add_argument("--allow-destination", action="append", default=[],
                        help="Exact approved destination; repeat for each permitted destination")
    args = parser.parse_args()
    if args.execute and not all([args.adb, args.maestro, args.serial]):
        parser.error("--execute requires --adb, --maestro and --serial")
    if args.allow_live and not args.allow_destination:
        parser.error("--allow-live requires at least one --allow-destination")
    if args.allow_destination and not args.allow_live:
        parser.error("--allow-destination requires --allow-live")
    output = args.output.resolve()
    repo = Path(__file__).resolve().parents[2]
    if output == repo or repo in output.parents:
        parser.error("Use an evidence directory outside the repository")
    evidence = output / datetime.now(timezone.utc).strftime("qa-%Y%m%dT%H%M%S%fZ")
    evidence.mkdir(parents=True, exist_ok=False)
    flows = evidence / "flows"
    cases = generate(flows, args.read_only_ats)
    if args.retest_from:
        previous = json.loads(args.retest_from.read_text(encoding="utf-8"))
        selected = {case["name"] for case in previous["cases"] if case["status"] not in {"PASS", "PASSED"}}
        cases = [case for case in cases if case["name"] in selected]
    if args.only:
        names = set(args.only)
        if names - {case["name"] for case in cases}:
            parser.error("Unknown test case")
        cases = [case for case in cases if case["name"] in names]
    sampler = LogSampler(args.local_log) if args.local_log else None
    if args.execute:
        runner = execute_single_run if args.single_run else execute
        runner(cases, flows, evidence, args.adb, args.maestro, args.serial, sampler,
                scratch=args.scratch, disk_scratch_ok=args.disk_scratch_ok,
                allow_live=args.allow_live,
                destinations=tuple(args.allow_destination), progress=output / "progress.md",
                retest=bool(args.retest_from))
    summary = write_summary(cases, evidence, sampler)
    print(json.dumps(summary["counts"]), evidence.name)
    return int(args.execute and (not cases or any(c["status"] != "PASS" for c in cases)))


if __name__ == "__main__":
    raise SystemExit(main())

