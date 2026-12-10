"""Application identity and history tests use synthetic temporary workspaces only."""
import csv
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.application_history import FIELDS, History, HistoryError

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "application_history.py"


class ApplicationHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.history = History(self.root)

    def allocate(self, source="https://jobs.example/vacancy?id=1", **kwargs):
        return self.history.allocate("Acme / Labs", "Data Engineer", source, **kwargs)

    def record(self, item, **overrides):
        return self.history.record(item["application_id"], {"date": "2026-12-10", "fit_rating": "82", **overrides})

    def legacy(self, rows):
        fields = FIELDS + ["future_column"]
        with (self.root / "job_search_tracker.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for row in rows:
                writer.writerow({**{field: "" for field in fields}, "company": "Acme", "role": "Engineer", "status": "applied", **row})

    def test_distinct_postings_do_not_share_attempts_or_document_paths(self):
        one = self.allocate()
        two = self.allocate("https://jobs.example/vacancy?id=2")
        again = self.allocate("https://JOBS.example/vacancy?utm_medium=email&id=1")
        self.assertEqual(one["application_id"], again["application_id"])
        self.assertNotEqual(one["application_id"], two["application_id"])
        self.assertNotEqual(one["archive_dir"], two["archive_dir"])
        self.assertNotEqual(one["cv_stem"], two["cv_stem"])
        self.assertNotEqual(one["cover_letter_stem"], two["cover_letter_stem"])
        self.assertFalse((self.root / "job_search_tracker.csv").exists())
        self.assertEqual(2, len(self.history.list()))

    def test_source_ids_distinguish_a_reused_url_and_survive_url_changes(self):
        one = self.allocate(portal="board", source_id="1")
        two = self.allocate(portal="board", source_id="2")
        renamed = self.allocate("https://jobs.example/new-url", portal="board", source_id="1")
        self.assertNotEqual(one["application_id"], two["application_id"])
        self.assertEqual(one["application_id"], renamed["application_id"])

    def test_closed_attempt_needs_explicit_new_attempt_but_another_posting_does_not(self):
        first = self.record(self.allocate())
        self.history.update(first["application_id"], first["row_token"], {"status": "rejected", "date": "2026-12-10"})
        with self.assertRaisesRegex(HistoryError, "--new-attempt"):
            self.allocate()
        second = self.allocate(new_attempt=True)
        other = self.allocate("https://jobs.example/vacancy?id=3")
        self.assertNotEqual(first["application_id"], second["application_id"])
        self.assertNotEqual(first["archive_dir"], second["archive_dir"])
        self.assertEqual(first["posting_id"], second["posting_id"])
        self.assertNotEqual(first["posting_id"], other["posting_id"])

    def test_text_only_attempts_resume_by_id_or_request_not_company_title(self):
        first = self.allocate("", request_id="run-1")
        second = self.allocate("", request_id="run-2")
        retry = self.allocate("", request_id="run-1")
        self.assertNotEqual(first["application_id"], second["application_id"])
        self.assertEqual(first["application_id"], retry["application_id"])
        self.assertIsNone(first["posting_id"])
        self.assertEqual(first["application_id"], self.history.allocate(application_id=first["application_id"])["application_id"])
        with self.assertRaises(HistoryError):
            self.allocate(request_id="run-1")

    def test_multiple_open_attempts_require_explicit_selection(self):
        first = self.allocate()
        self.allocate(new_attempt=True)
        with self.assertRaisesRegex(HistoryError, "several open"):
            self.allocate()
        self.assertEqual(first["application_id"], self.history.allocate(application_id=first["application_id"])["application_id"])

    def test_listing_legacy_is_read_only_and_adoption_is_one_explicit_row(self):
        self.legacy([{"future_column": 'first, "value"\nline'}, {"future_column": "second"}])
        tracker = self.root / "job_search_tracker.csv"
        original = tracker.read_bytes()
        listing = self.history.list()
        self.assertEqual(original, tracker.read_bytes())
        self.assertFalse((self.root / ".job_search_tracker.csv.lock").exists())
        self.assertIsNone(listing[0]["archive_dir"])
        legacy_dir = self.root / "documents/applications/acme_engineer"
        legacy_dir.mkdir(parents=True)
        (legacy_dir / "job_posting.md").write_text("old posting", encoding="utf-8")
        adopted = self.history.adopt(1, listing[0]["row_token"])
        self.assertNotEqual(adopted["archive_dir"], "documents/applications/acme_engineer")
        self.assertEqual("old posting", (legacy_dir / "job_posting.md").read_text(encoding="utf-8"))
        fields, rows = self.history.read_tracker()
        self.assertEqual(FIELDS + ["future_column", "application_id", "posting_id", "archive_dir"], fields)
        self.assertEqual('first, "value"\nline', rows[0]["future_column"])
        self.assertEqual("", rows[1]["application_id"])
        self.assertEqual("second", rows[1]["future_column"])
        retry = self.history.adopt(1, listing[0]["row_token"])
        self.assertEqual(adopted["application_id"], retry["application_id"])

    def test_legacy_matching_url_requires_adoption_and_shared_archive_cannot_be_claimed_twice(self):
        self.legacy([{"source": "https://jobs.example/1"}, {"source": "https://jobs.example/1"}])
        with self.assertRaisesRegex(HistoryError, "explicit adopt"):
            self.history.allocate("Acme", "Engineer", "https://jobs.example/1")
        archive = self.root / "documents/applications/acme_engineer"
        archive.mkdir(parents=True)
        listing = self.history.list()
        self.history.adopt(1, listing[0]["row_token"], "documents/applications/acme_engineer")
        with self.assertRaisesRegex(HistoryError, "already belongs"):
            self.history.adopt(2, self.history.list()[1]["row_token"], "documents/applications/acme_engineer")

    def test_adopt_recovers_if_process_failed_between_manifest_and_csv(self):
        self.legacy([{}])
        token = self.history.list()[0]["row_token"]
        with patch.object(self.history, "write_tracker", side_effect=OSError("simulated interruption")):
            with self.assertRaises(OSError):
                self.history.adopt(1, token)
        reservation = self.history.manifests()[0]
        result = self.history.adopt(1, token)
        self.assertEqual(reservation["application_id"], result["application_id"])
        self.assertEqual(1, len(self.history.manifests()))

    def test_identical_legacy_rows_still_become_distinct_attempts(self):
        self.legacy([{}, {}])
        first, second = self.history.list()
        self.assertEqual(first["row_token"], second["row_token"])
        one = self.history.adopt(1, first["row_token"])
        two = self.history.adopt(2, self.history.list()[1]["row_token"])
        self.assertNotEqual(one["application_id"], two["application_id"])
        self.assertNotEqual(one["archive_dir"], two["archive_dir"])

    def test_record_is_idempotent_and_csv_preserves_quoted_content(self):
        self.legacy([{"future_column": "keep me"}])
        first = self.record(self.allocate(), notes='draft, "ready"\nsecond line')
        original = (self.root / "job_search_tracker.csv").read_bytes()
        retry = self.record(first, notes='draft, "ready"\nsecond line')
        self.assertEqual(original, (self.root / "job_search_tracker.csv").read_bytes())
        updated = self.history.update(first["application_id"], retry["row_token"],
            {"status": "applied", "date": "2026-12-10", "note": '2026-12-10 reply: "hello, world"\nbody'})
        fields, rows = self.history.read_tracker()
        self.assertEqual(2, len(rows))
        self.assertEqual("keep me", rows[0]["future_column"])
        self.assertIn('"hello, world"\nbody', rows[1]["notes"])
        self.assertEqual(first["application_id"], updated["application_id"])
        with self.assertRaisesRegex(HistoryError, "row changed"):
            self.history.update(first["application_id"], retry["row_token"], {"note": "stale"})

    def test_leaving_drafted_requires_submission_date(self):
        first = self.record(self.allocate())
        with self.assertRaisesRegex(HistoryError, "actual submission date"):
            self.history.update(first["application_id"], first["row_token"], {"status": "applied"})
        self.assertEqual("drafted", self.history.read_tracker()[1][0]["status"])

    def test_snapshots_are_immutable_and_new_attempt_never_reuses_old_posting(self):
        first = self.allocate()
        second = self.allocate(new_attempt=True)
        source = self.root / "posting.txt"
        source.write_text("original", encoding="utf-8")
        self.history.archive(first["application_id"], "posting", "posting.txt")
        self.assertFalse(self.history.archive(first["application_id"], "posting", "posting.txt")["written"])
        source.write_text("new vacancy text", encoding="utf-8")
        with self.assertRaisesRegex(HistoryError, "snapshot was preserved"):
            self.history.archive(first["application_id"], "posting", "posting.txt")
        self.history.archive(second["application_id"], "posting", "posting.txt")
        self.assertEqual("original", (self.root / first["archive_dir"] / "job_posting.md").read_text())
        self.assertEqual("new vacancy text", (self.root / second["archive_dir"] / "job_posting.md").read_text())

    def test_workspace_escape_and_tampered_manifest_fail_closed(self):
        first = self.allocate()
        for value in ("../outside", self.root.parent / "outside"):
            with self.assertRaises(HistoryError):
                self.history.path(value)
        with self.assertRaises(HistoryError):
            self.history.archive_path("documents/applications/../other")
        manifest = self.root / first["archive_dir"] / "application.json"
        doc = json.loads(manifest.read_text())
        doc["archive_dir"] = "../../outside"
        manifest.write_text(json.dumps(doc))
        with self.assertRaises(HistoryError):
            self.history.list()

    def test_symlink_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as outside:
            try:
                (self.root / "documents").symlink_to(outside, target_is_directory=True)
            except OSError as exc:
                if os.name != "nt":
                    raise
                # Directory junctions need no developer-mode/symlink privilege.
                result = subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(self.root / "documents"), outside],
                                        capture_output=True, text=True, timeout=5)
                if result.returncode:
                    self.skipTest(f"cannot create symlink or junction on this host: {exc}")
            with self.assertRaises(HistoryError):
                History(self.root)

    def test_cli_writes_utf8_json_even_with_an_ascii_pipe_default(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "allocate",
                                 "--company", "測試公司", "--role", "Программист"],
                                capture_output=True, text=True, encoding="utf-8", timeout=15,
                                env={**os.environ, "PYTHONIOENCODING": "ascii"})
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("測試公司", json.loads(result.stdout)["company"])

    def test_malformed_csv_rejected_without_touching_original(self):
        tracker = self.root / "job_search_tracker.csv"
        original = b"company,role,status\nA,B,applied,EXTRA\n"
        tracker.write_bytes(original)
        with self.assertRaises(HistoryError):
            self.allocate()
        self.assertEqual(original, tracker.read_bytes())

    def test_competing_processes_share_reservation_and_protect_tracker_updates(self):
        args = [sys.executable, str(SCRIPT), "--root", str(self.root), "allocate", "--company", "Acme", "--role", "Engineer", "--source", "https://jobs.example/1"]
        first = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        second = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        out1, err1 = first.communicate(timeout=20)
        out2, err2 = second.communicate(timeout=20)
        self.assertEqual(0, first.returncode, err1)
        self.assertEqual(0, second.returncode, err2)
        one, same = json.loads(out1), json.loads(out2)
        self.assertEqual(one["application_id"], same["application_id"])
        two = self.allocate("https://jobs.example/2")
        entered, release = self.root / "entered", self.root / "release"
        program = """import sys,time
from pathlib import Path
from tools.application_history import History
h=History(Path(sys.argv[1])); original=h.write_tracker
def delayed(fields, rows):
    (h.root/'entered').write_text('ready')
    deadline=time.monotonic()+15
    while not (h.root/'release').exists():
        if time.monotonic()>deadline: raise RuntimeError('test release timeout')
        time.sleep(.02)
    original(fields, rows)
h.write_tracker=delayed
h.record(sys.argv[2], {'date':'2026-12-10'})
"""
        writer = subprocess.Popen([sys.executable, "-c", program, str(self.root), one["application_id"]], cwd=ROOT,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 15
            while not entered.exists() and time.monotonic() < deadline and writer.poll() is None:
                time.sleep(.02)
            self.assertTrue(entered.exists())
            data = self.root / "record.json"
            data.write_text('{"date":"2026-12-10"}', encoding="utf-8")
            blocked = subprocess.run([sys.executable, str(SCRIPT), "--root", str(self.root), "--lock-timeout", "0.1", "record", "--application-id", two["application_id"], "--data", "record.json"], capture_output=True, text=True, timeout=10)
            self.assertEqual(1, blocked.returncode, blocked.stderr)
            self.assertEqual("state_locked", json.loads(blocked.stdout)["error"]["code"])
        finally:
            release.touch()
            output, error = writer.communicate(timeout=20)
        self.assertEqual(0, writer.returncode, output + error)
        self.record(two)
        self.assertEqual({one["application_id"], two["application_id"]}, {row["application_id"] for row in self.history.read_tracker()[1]})


if __name__ == "__main__":
    unittest.main()
