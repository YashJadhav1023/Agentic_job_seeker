"""Run selected local backend QA tests without personal profile or credentials.

The Python audit hook rejects non-loopback DNS/IP connections. It is a test
guard, not an OS sandbox; subprocesses and browser network use require their
own isolation. This runner is for the repository's trusted test fixtures.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import ipaddress
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "backend" / "tests"


def local(host):
    if host is None or str(host).lower() in ("localhost", "localhost.", ""):
        return True
    try:
        return ipaddress.ip_address(str(host).split("%")[0]).is_loopback
    except ValueError:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("tests", nargs="+", help="Test paths or node IDs inside backend/tests")
    args = parser.parse_args()
    for name in args.tests:
        source = (ROOT / name.split("::", 1)[0]).resolve()
        if source != TESTS and TESTS not in source.parents:
            parser.error("Tests must be inside backend/tests")
        if not source.exists():
            parser.error("Test path does not exist")
    junit = args.junit.resolve()
    if junit == ROOT or ROOT in junit.parents or junit.exists():
        parser.error("Use a new evidence file outside the repository")
    junit.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ajs-offline-qa-") as td:
        sandbox = Path(td)
        profile = sandbox / "profile.yaml"
        shutil.copyfile(ROOT / "backend/profile.example.yaml", profile)
        for name in list(os.environ):
            if (name.startswith("JOBHUB_") or
                name in ("KIRO_API_KEY", "LLM_API_KEY", "FIRECRAWL_API_KEY",
                         "TELEGRAM_BOT_TOKEN", "REACHER_URL", "OPENAI_API_KEY",
                         "OBSCURA_URL", "GMAIL_APP_PASSWORD", "ANTHROPIC_API_KEY")):
                os.environ.pop(name, None)
        os.environ.update(
            JOBHUB_SCHEDULER="0", JOBHUB_CAREEROPS="0",
            JOBHUB_PROFILE=str(profile), JOBHUB_DB=str(sandbox / "hub.db"),
            JOBHUB_RUNS_DIR=str(sandbox / "runs"),
            JOBHUB_SECRETS_DIR=str(sandbox / "secrets"),
            JOBHUB_API_TOKEN="q" * 40,
            PYTHONDONTWRITEBYTECODE="1",
            HTTP_PROXY="http://127.0.0.1:9", HTTPS_PROXY="http://127.0.0.1:9",
            ALL_PROXY="http://127.0.0.1:9", NO_PROXY="localhost,127.0.0.1,::1",
        )
        sys.dont_write_bytecode = True
        blocked = Counter()

        def guard(event, params):
            if event in ("socket.getaddrinfo", "socket.gethostbyname",
                         "socket.gethostbyname_ex", "socket.gethostbyaddr"):
                host = params[0]
            elif event in ("socket.connect", "socket.sendto"):
                address = params[1]
                if not isinstance(address, tuple):
                    return
                host = address[0]
            else:
                return
            if not local(host):
                blocked[event] += 1
                raise OSError("Offline QA: external network is disabled")

        sys.addaudithook(guard)
        os.chdir(ROOT)
        import pytest
        from playwright.sync_api import BrowserType

        original = BrowserType.launch

        def launch(self, *a, **kw):
            if self.name == "chromium":
                kw["args"] = [*(kw.get("args") or []),
                              "--disable-background-networking",
                              "--disable-component-update",
                              "--proxy-server=http://127.0.0.1:9",
                              "--proxy-bypass-list=localhost;127.0.0.1;[::1]"]
            return original(self, *a, **kw)

        BrowserType.launch = launch
        print("Offline QA: synthetic environment, external Python socket guard, Chromium loopback proxy.", flush=True)
        rc = pytest.main(args.tests + ["-q", "-ra", "--disable-warnings", "--tb=short",
                                      "-p", "no:cacheprovider", "--basetemp",
                                      str(sandbox / "pytest"), "--junitxml", str(junit)])
        checks = Counter()
        for db in sandbox.rglob("hub.db"):
            try:
                # Connection.__exit__ ends the transaction but leaves the file
                # open. Windows cannot remove the temporary DB until close().
                with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
                    conn.execute("PRAGMA query_only=ON")
                    ok = conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                    fk = len(conn.execute("PRAGMA foreign_key_check").fetchall())
                    checks["databases_checked"] += 1
                    checks["integrity_ok"] += int(ok)
                    checks["foreign_key_violations"] += fk
                    if not ok or fk:
                        rc = rc or 1
            except sqlite3.Error:
                checks["check_error"] += 1
                rc = rc or 1
        print("OFFLINE_GUARD blocked:", dict(blocked), "SQLITE:", dict(checks), flush=True)
        return int(rc)


if __name__ == "__main__":
    raise SystemExit(main())

