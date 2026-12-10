"""The scrape helper filters before detail fetches and never rewrites old entries."""

import argparse
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import scrape_state  # noqa: E402


class ScrapeStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / "job_scraper" / "seen_jobs.json"
        self.tracker = self.root / "tracker.csv"
        self.results = self.root / "results.json"

    def run_tool(self, command, jobs):
        self.results.write_text(json.dumps(jobs), encoding="utf-8")
        args = argparse.Namespace(command=command, results=self.results, state=self.state, tracker=self.tracker)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(scrape_state.run(args), 0)
        return json.loads(output.getvalue())

    def test_candidates_excludes_history_tracker_and_repeated_hits_before_detail(self):
        old = {f"old_{i}": {"title": f"Old {i}", "company": "Archive", "url": f"https://jobs.test/{i}"} for i in range(1000)}
        old["legacy_key"] = {"title": "Engineer", "company": "Acme", "url": "https://jobs.test/old"}
        self.state.parent.mkdir()
        self.state.write_text(json.dumps({"seen": old}), encoding="utf-8")
        self.tracker.write_text("date,company,role\n2026-10-21,Tracked,Analyst\n", encoding="utf-8")
        jobs = [
            {"title": "Engineer", "company": "Acme", "url": "https://jobs.test/old"},
            {"title": "Analyst", "company": "Tracked", "url": "https://jobs.test/tracked"},
            {"title": "Builder", "company": "Fresh", "url": "https://jobs.test/fresh"},
            {"title": "Builder", "company": "Fresh", "url": "https://jobs.test/fresh"},
        ]
        out = self.run_tool("candidates", jobs)
        self.assertEqual(out["selected"], [jobs[2]])
        self.assertEqual((out["already_seen"], out["already_applied"], out["repeated_in_batch"]), (1, 1, 1))
        self.assertNotIn("Old 999", json.dumps(out))

    def test_one_malformed_portal_hit_does_not_stop_other_candidates(self):
        valid = {"title": "Builder", "company": "Fresh", "url": "https://jobs.test/fresh"}
        out = self.run_tool("candidates", [valid, {"title": "Unknown", "company": None, "url": "https://jobs.test/bad"}, None])
        self.assertEqual(out["selected"], [valid])
        self.assertEqual([item["index"] for item in out["invalid"]], [1, 2])

    def test_store_adds_only_new_jobs_and_preserves_ranked_history(self):
        old = {"legacy_key": {"title": "Engineer", "company": "Acme", "url": "https://jobs.test/old", "status": "ranked", "rank_score": 91}}
        self.state.parent.mkdir()
        self.state.write_text(json.dumps({"seen": old}), encoding="utf-8")
        fresh = {
            "title": "Builder", "company": "Fresh", "url": "https://jobs.test/fresh",
            "first_seen": "2026-10-21", "posted_date": None, "deadline": None,
            "fit": "high", "status": "new", "portal": "example-search", "source": "cli",
            "location": "Remote",
        }
        out = self.run_tool("store", [fresh, {**fresh, "url": "https://jobs.test/another"}])
        keys = [scrape_state.make_identity("Fresh", "Builder", url)["state_key"]
                for url in (fresh["url"], "https://jobs.test/another")]
        self.assertEqual(out["added"], keys)
        stored = json.loads(self.state.read_text(encoding="utf-8"))["seen"]
        self.assertEqual(stored["legacy_key"], old["legacy_key"])
        self.assertEqual({field: stored[keys[0]][field] for field in fresh}, fresh)
        self.assertNotEqual(stored[keys[0]]["posting_id"], stored[keys[1]]["posting_id"])

    def test_store_creates_missing_history_and_rejects_partial_entries_without_writing(self):
        good = {
            "title": "Builder", "company": "Fresh", "url": "https://jobs.test/fresh",
            "first_seen": "2026-10-21", "posted_date": None, "deadline": None,
            "fit": "high", "status": "new", "portal": "example-search", "source": "cli",
        }
        with self.assertRaisesRegex(ValueError, "invalid portal or source"):
            self.run_tool("store", [good, {**good, "title": "Analyst", "url": "https://jobs.test/other", "source": None}])
        self.assertFalse(self.state.exists())
        key = scrape_state.make_identity("Fresh", "Builder", good["url"])["state_key"]
        self.assertEqual(self.run_tool("store", [good])["added"], [key])
        self.assertIn(key, json.loads(self.state.read_text(encoding="utf-8"))["seen"])

    def test_source_ids_keep_distinct_requisitions_at_a_shared_url(self):
        one = {"company": "Acme", "title": "Engineer", "url": "https://jobs.test/careers", "portal": "board", "source_id": "1"}
        two = {**one, "source_id": "2"}
        output = self.run_tool("candidates", [one, two, {**one, "url": one["url"] + "?utm_medium=mail"}])
        self.assertEqual(output["selected"], [one, two])
        self.assertEqual(1, output["repeated_in_batch"])

    def test_tracking_variants_preserve_legacy_keys_without_rewriting_history(self):
        self.state.parent.mkdir()
        original = {"seen": {"old_custom_key": {"company": "Acme", "title": "Engineer", "url": "https://jobs.test/1?utm_source=old", "status": "ranked", "rank_score": 91}}}
        self.state.write_text(json.dumps(original), encoding="utf-8")
        before = self.state.read_bytes()
        result = self.run_tool("store", [{"company": "Renamed", "title": "New title", "url": "https://jobs.test/1?utm_medium=new"}])
        self.assertEqual([], result["added"])
        self.assertEqual(1, result["already_seen"])
        self.assertEqual(before, self.state.read_bytes())

    def test_tracker_identifier_excludes_only_matching_vacancy(self):
        self.tracker.write_text("company,role,source\nAcme,Engineer,https://jobs.test/1\n", encoding="utf-8")
        one = {"company": "Acme", "title": "Engineer", "url": "https://jobs.test/1?utm_source=email"}
        two = {**one, "url": "https://jobs.test/2"}
        result = self.run_tool("candidates", [one, two])
        self.assertEqual([two], result["selected"])
        self.assertEqual(1, result["already_applied"])

    def test_store_and_rank_share_the_same_bounded_transaction_lock(self):
        self.state.parent.mkdir()
        self.state.write_text('{"seen":{}}', encoding="utf-8")
        first = {"company": "Acme", "title": "Engineer", "url": "https://jobs.test/1",
                 "first_seen": "2026-12-10", "posted_date": None, "deadline": None, "fit": "high",
                 "status": "new", "portal": "board", "source": "cli"}
        self.results.write_text(json.dumps([first]), encoding="utf-8")
        ready, release = self.root / "ready", self.root / "release"
        program = """import argparse,sys,time
from pathlib import Path
import scrape_state
root=Path(sys.argv[1]); original=scrape_state.save_state
def delayed(path, doc):
    (root/'ready').write_text('ready')
    deadline=time.monotonic()+15
    while not (root/'release').exists():
        if time.monotonic()>deadline: raise RuntimeError('test release timeout')
        time.sleep(.02)
    original(path, doc)
scrape_state.save_state=delayed
scrape_state.run(argparse.Namespace(command='store',state=root/'job_scraper/seen_jobs.json',tracker=root/'tracker.csv',results=root/'results.json'))
"""
        writer = subprocess.Popen([sys.executable, "-c", program, str(self.root)], cwd=ROOT / "tools",
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        try:
            deadline = time.monotonic() + 15
            while not ready.exists() and writer.poll() is None and time.monotonic() < deadline:
                time.sleep(.02)
            self.assertTrue(ready.exists())
            blocked = subprocess.run([sys.executable, str(ROOT / "tools/rank_state.py"), "sweep", "--write",
                                      "--state", str(self.state), "--lock-timeout", "0.1"],
                                     capture_output=True, text=True, encoding="utf-8", timeout=10)
            self.assertEqual(1, blocked.returncode, blocked.stderr)
            self.assertEqual("state_locked", json.loads(blocked.stdout)["error"]["code"])
        finally:
            release.touch()
            output, errors = writer.communicate(timeout=20)
        self.assertEqual(0, writer.returncode, output + errors)
        result = self.run_tool("store", [{**first, "url": "https://jobs.test/2"}])
        self.assertEqual(1, len(result["added"]))
        stored = json.loads(self.state.read_text(encoding="utf-8"))["seen"]
        self.assertEqual({"https://jobs.test/1", "https://jobs.test/2"}, {row["url"] for row in stored.values()})

    def test_history_counts_portal_and_legacy_host_without_emitting_entries(self):
        self.state.parent.mkdir()
        self.state.write_text(json.dumps({"seen": {
            "one": {"portal": "example-search", "url": "https://jobs.test/1"},
            "two": {"url": "https://careers.jobs.test/2"},
            "three": {"url": "https://other.test/3"},
        }}), encoding="utf-8")
        args = argparse.Namespace(command="history", state=self.state, portal="example-search", domain="jobs.test")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(scrape_state.run(args), 0)
        self.assertEqual(json.loads(output.getvalue()), {"portal": "example-search", "prior_entries": 2})


if __name__ == "__main__":
    unittest.main()
