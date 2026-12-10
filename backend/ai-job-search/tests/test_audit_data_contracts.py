"""Regression coverage for posting identity, data boundaries, and bounded work."""
import csv
import io
import json
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import salary_lookup
from tools import job_key, rank_state, verify_layout, verify_pdf
from tools.convert_salary_excel import parse_count_cell, parse_numeric_cell

ROOT = Path(__file__).resolve().parent.parent
RANK = ROOT / "tools" / "rank_state.py"
KEY = ROOT / "tools" / "job_key.py"
SCORES = {"technical": 80, "experience": 60, "behavioral": 70, "career": 75}


def posting(url="https://example.com/jobs/1", **overrides):
    return {"company": "Acme", "title": "Engineer", "url": url, "status": "new", **overrides}


class PostingIdentityTests(unittest.TestCase):
    def test_distinct_vacancies_keep_the_legacy_archive_key_but_get_distinct_ids(self):
        one = job_key.make_identity("Acme", "Engineer", "https://example.com/jobs/1")
        two = job_key.make_identity("Acme", "Engineer", "https://example.com/jobs/2")
        self.assertEqual(one["archive_key"], job_key.make_key("Acme", "Engineer"))
        self.assertEqual(one["archive_key"], two["archive_key"])
        self.assertNotEqual(one["posting_id"], two["posting_id"])
        self.assertNotEqual(one["state_key"], two["state_key"])
        self.assertTrue(job_key.is_canonical(one["state_key"]))

    def test_tracking_variants_normalize_but_identifying_query_values_survive(self):
        first = "https://EXAMPLE.com:443/jobs/?utm_source=mail&id=1&source=site&ref=alpha#apply"
        second = "https://example.com/jobs?ref=alpha&source=site&id=1&fbclid=click"
        self.assertEqual(job_key.make_identity("A", "B", first)["posting_id"],
                         job_key.make_identity("Renamed", "New title", second)["posting_id"])
        self.assertNotEqual(job_key.make_identity("A", "B", second)["posting_id"],
                            job_key.make_identity("A", "B", second.replace("id=1", "id=2"))["posting_id"])
        self.assertIn("ref=alpha", job_key.canonical_posting_url(first))
        self.assertIn("source=site", job_key.canonical_posting_url(first))

    def test_source_id_is_namespaced_and_independent_of_display_name_or_url(self):
        first = job_key.make_identity("A", "B", "https://example.com/old", "jobnet-search", "42")
        second = job_key.make_identity("New A", "New B", "https://example.com/new", "JOBNET", "42")
        other = job_key.make_identity("A", "B", portal="jobindex", source_id="42")
        self.assertEqual(first["posting_id"], second["posting_id"])
        self.assertNotEqual(first["posting_id"], other["posting_id"])

    def test_linkedin_url_and_explicit_id_share_identity(self):
        url = "https://in.linkedin.com/jobs/view/engineer-at-acme-123456789/?trk=mail"
        derived = job_key.make_identity("A", "B", url)
        explicit = job_key.make_identity("A", "B", portal="linkedin-search", source_id="123456789")
        self.assertEqual(derived["posting_id"], explicit["posting_id"])
        self.assertEqual(derived["canonical_url"], "https://www.linkedin.com/jobs/view/123456789")
        with self.assertRaisesRegex(ValueError, "disagrees"):
            job_key.make_identity("A", "B", url, "linkedin", "999")

    def test_missing_identity_and_non_http_inputs_do_not_invent_identifiers(self):
        for url in ("", "not a URL", "file:///resume.pdf", "https://user:secret@example.com/job",
                    "https://example.com:bad/job"):
            with self.subTest(url=url):
                identity = job_key.make_identity("Acme", "Engineer", url)
                self.assertIsNone(identity["posting_id"])
                self.assertEqual(identity["state_key"], identity["archive_key"])

    def test_hash_router_jobs_and_repeated_query_values_are_preserved(self):
        self.assertNotEqual(job_key.canonical_posting_url("https://example.com/#/jobs/1"),
                            job_key.canonical_posting_url("https://example.com/#/jobs/2"))
        self.assertEqual(job_key.canonical_posting_url("https://example.com/jobs?x=b&x=a&id=2"),
                         "https://example.com/jobs?id=2&x=b&x=a")

    def test_identity_cli_is_additive(self):
        args = [sys.executable, str(KEY), "--company", "Acme", "--title", "Engineer",
                "--url", "https://example.com/jobs/1"]
        legacy = subprocess.run(args, capture_output=True, text=True, check=True)
        identity = subprocess.run(args + ["--identity"], capture_output=True, text=True, check=True)
        self.assertEqual(legacy.stdout.strip(), "acme_engineer")
        self.assertEqual(json.loads(identity.stdout)["archive_key"], legacy.stdout.strip())

    def test_audit_reports_malformed_shapes_without_tracebacks_or_writes(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "seen.json"
            for document in ([], None, {"seen": {"x": None}}, {"seen": {"x": {"url": 42}}}):
                with self.subTest(document=document):
                    original = json.dumps(document)
                    state.write_text(original, encoding="utf-8")
                    result = subprocess.run([sys.executable, str(KEY), "--audit", str(state)],
                                            capture_output=True, text=True, encoding="utf-8")
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("error", json.loads(result.stdout))
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(state.read_text(encoding="utf-8"), original)


class RankDataContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.state = self.folder / "seen_jobs.json"
        self.results = self.folder / "results.json"
        self.state.write_text(json.dumps({"seen": {"a": posting()}}), encoding="utf-8")

    def run_rank(self, *arguments):
        return subprocess.run([sys.executable, str(RANK), *arguments, "--state", str(self.state),
                               "--today", "2026-12-10"], capture_output=True, text=True,
                              encoding="utf-8", timeout=20)

    def test_direct_importlib_load_does_not_depend_on_other_tests_path_changes(self):
        code = ("import importlib.util,sys; "
                "spec=importlib.util.spec_from_file_location('isolated_rank_state',sys.argv[1]); "
                "module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); "
                "assert callable(module.tracker_index)")
        imported = subprocess.run([sys.executable, "-c", code, str(RANK)], cwd=ROOT,
                                  capture_output=True, text=True, encoding="utf-8", timeout=10)
        self.assertEqual(0, imported.returncode, imported.stderr)

    def test_invalid_state_shapes_fail_without_changing_the_document(self):
        for document in ([], {"seen": []}, {"seen": {"a": None}},
                         {"seen": {"a": posting(company=[])}}):
            with self.subTest(document=document):
                original = json.dumps(document)
                self.state.write_text(original, encoding="utf-8")
                result = self.run_rank("sweep", "--write")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(json.loads(result.stdout)["error"]["code"], "invalid_state")
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.state.read_text(encoding="utf-8"), original)

    def test_malformed_results_envelopes_fail_before_writing(self):
        original = self.state.read_bytes()
        for document in ({"result": []}, {"results": None}, {"results": {}}, "not a batch"):
            with self.subTest(document=document):
                self.results.write_text(json.dumps(document), encoding="utf-8")
                result = self.run_rank("apply", "--results", str(self.results))
                self.assertEqual(result.returncode, 1)
                self.assertEqual(json.loads(result.stdout)["error"]["code"], "invalid_results")
                self.assertEqual(self.state.read_bytes(), original)

    def test_empty_batch_does_not_claim_a_write(self):
        self.results.write_text("[]", encoding="utf-8")
        original = self.state.read_bytes()
        result = self.run_rank("apply", "--results", str(self.results))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(json.loads(result.stdout)["written"])
        self.assertEqual(self.state.read_bytes(), original)

    def test_rank_dimension_evidence_is_persisted_and_returned(self):
        self.results.write_text(json.dumps([{"key": "a", "scores": SCORES}]), encoding="utf-8")
        result = self.run_rank("apply", "--results", str(self.results))
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = json.loads(self.state.read_text(encoding="utf-8"))["seen"]["a"]
        self.assertEqual(saved["rank_scores"], SCORES)
        self.assertEqual(saved["rank_weights"], rank_state.WEIGHTS)
        self.assertEqual(saved["rank_policy_version"], rank_state.RANK_POLICY_VERSION)
        self.assertEqual(json.loads(result.stdout)["ranked"][0]["scores"], SCORES)

    def test_dry_run_neither_writes_nor_creates_a_lock_file(self):
        self.results.write_text(json.dumps([{"key": "a", "scores": SCORES}]), encoding="utf-8")
        original = self.state.read_bytes()
        result = self.run_rank("apply", "--dry-run", "--results", str(self.results))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.state.read_bytes(), original)
        self.assertFalse(self.state.with_name(f".{self.state.name}.lock").exists())

    def test_tracker_uses_identity_when_both_postings_have_identifiers(self):
        self.state.write_text(json.dumps({"seen": {
            "same": posting("https://example.com/jobs/1?utm_source=mail"),
            "different": posting("https://example.com/jobs/2"),
            "renamed": posting("https://example.com/jobs/1", company="Renamed Acme", title="New title"),
        }}), encoding="utf-8")
        tracker = self.folder / "tracker.csv"
        with tracker.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["company", "role", "source"])
            writer.writeheader()
            writer.writerow({"company": "Acme", "role": "Engineer", "source": "https://example.com/jobs/1"})
        result = self.run_rank("candidates", "--tracker", str(tracker))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([row["key"] for row in json.loads(result.stdout)["selected"]], ["different"])

    def test_tracker_explicit_posting_id_and_legacy_fallback(self):
        identity = job_key.make_identity("Acme", "Engineer", portal="jobnet", source_id="42")
        other = job_key.make_identity("Acme", "Engineer", portal="jobbank", source_id="42")
        common = "https://example.com/careers"
        self.assertFalse(job_key.same_posting_identity({"posting_id": identity["posting_id"], "url": common},
                                                     {"posting_id": other["posting_id"], "source": common}))
        self.assertTrue(job_key.same_posting_identity({"posting_id": identity["posting_id"], "url": common},
                                                    {"source": common}))
        identity = job_key.make_identity("Acme", "Engineer", portal="jobnet", source_id="42")
        self.state.write_text(json.dumps({"seen": {
            "known": posting("", posting_id=identity["posting_id"]),
            "legacy": posting("", company="Old Corp"),
        }}), encoding="utf-8")
        tracker = self.folder / "tracker.csv"
        with tracker.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["company", "role", "posting_id"])
            writer.writeheader()
            writer.writerow({"company": "Renamed", "role": "Changed", "posting_id": identity["posting_id"]})
            writer.writerow({"company": "Old Corp", "role": "Engineer"})
        result = self.run_rank("candidates", "--tracker", str(tracker))
        self.assertEqual(json.loads(result.stdout)["selected"], [])

    def test_conflicting_posting_ids_at_one_url_are_not_excluded_via_alias(self):
        first = job_key.make_identity("Acme", "Engineer", portal="board", source_id="1")
        second = job_key.make_identity("Acme", "Engineer", portal="board", source_id="2")
        self.state.write_text(json.dumps({"seen": {"next": posting("https://example.com/careers", posting_id=second["posting_id"])}}), encoding="utf-8")
        tracker = self.folder / "tracker.csv"
        with tracker.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["company", "role", "source", "posting_id"])
            writer.writeheader()
            writer.writerow({"company": "Acme", "role": "Engineer", "source": "https://example.com/careers", "posting_id": first["posting_id"]})
        result = self.run_rank("candidates", "--tracker", str(tracker))
        self.assertEqual([row["key"] for row in json.loads(result.stdout)["selected"]], ["next"])

    def test_concurrent_writer_gets_clean_conflict_then_retry_preserves_both_updates(self):
        self.state.write_text(json.dumps({"seen": {"a": posting(), "b": posting("https://example.com/jobs/2")}}),
                              encoding="utf-8")
        first_results = self.folder / "first.json"
        first_results.write_text(json.dumps([{"key": "a", "scores": SCORES}]), encoding="utf-8")
        self.results.write_text(json.dumps([{"key": "b", "scores": SCORES}]), encoding="utf-8")
        ready, release = self.folder / "ready", self.folder / "release"
        runner = self.folder / "paused_writer.py"
        runner.write_text(
            "import sys, time\n"
            "from pathlib import Path\n"
            f"sys.path.insert(0, {str(RANK.parent)!r})\n"
            "import rank_state\n"
            "original_save = rank_state.save_state\n"
            "def paused_save(path, document):\n"
            f"    Path({str(ready)!r}).write_text('ready')\n"
            "    deadline = time.monotonic() + 15\n"
            f"    while not Path({str(release)!r}).exists():\n"
            "        if time.monotonic() >= deadline: raise RuntimeError('test release timed out')\n"
            "        time.sleep(0.01)\n"
            "    original_save(path, document)\n"
            "rank_state.save_state = paused_save\n"
            "sys.exit(rank_state.main())\n", encoding="utf-8")
        first = subprocess.Popen([sys.executable, str(runner), "apply", "--state", str(self.state),
                                  "--results", str(first_results), "--today", "2026-12-10"],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        try:
            deadline = time.monotonic() + 10
            while not ready.exists() and first.poll() is None and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(ready.exists(), "first writer never reached its save barrier")
            blocked = self.run_rank("apply", "--results", str(self.results), "--lock-timeout", "0.1")
            self.assertEqual(blocked.returncode, 1, blocked.stderr)
            self.assertEqual(json.loads(blocked.stdout)["error"]["code"], "state_locked")
            sweep = self.run_rank("sweep", "--write", "--lock-timeout", "0.1")
            self.assertEqual(json.loads(sweep.stdout)["error"]["code"], "state_locked")
            release.write_text("continue", encoding="utf-8")
            stdout, stderr = first.communicate(timeout=10)
            self.assertEqual(first.returncode, 0, stdout + stderr)
            retried = self.run_rank("apply", "--results", str(self.results))
            self.assertEqual(retried.returncode, 0, retried.stderr)
            saved = json.loads(self.state.read_text(encoding="utf-8"))["seen"]
            self.assertEqual(saved["a"]["rank_scores"], SCORES)
            self.assertEqual(saved["b"]["rank_scores"], SCORES)
        finally:
            release.touch()
            if first.poll() is None:
                first.kill()
            first.communicate(timeout=10)


class SalaryDataContractTests(unittest.TestCase):
    def dataset(self, **metadata):
        return {"metadata": metadata, "companies": [
            {"company": "Acme", "categories": {"all": {"count": 2, "index": 110}}}]}

    def run_json(self, document, *args):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "salary.json"
            if document is not None:
                path.write_text(json.dumps(document), encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            code = 0
            with patch.object(salary_lookup, "DATA_FILE", path), \
                    patch.object(sys, "argv", ["salary_lookup.py", *args, "--json"]), \
                    redirect_stdout(out), redirect_stderr(err):
                try:
                    salary_lookup.main()
                except SystemExit as exc:
                    code = exc.code
            return code, json.loads(out.getvalue()), err.getvalue()

    def test_bad_baselines_and_metadata_types_are_rejected_before_formatting(self):
        for value in ("100", None, True, float("nan"), float("inf"), 10**400):
            with self.subTest(value=value):
                errors, _ = salary_lookup.collect_validation_issues(self.dataset(index_baseline=value))
                self.assertTrue(any("index_baseline" in message for message in errors))
        errors, _ = salary_lookup.collect_validation_issues(self.dataset(index_label=17))
        self.assertTrue(any("index_label" in message for message in errors))

    def test_counts_and_indexes_reject_boolean_and_nonfinite_numbers(self):
        for field in ("count", "index"):
            for value in (True, False, float("nan"), float("inf"), -float("inf"), 10**400):
                with self.subTest(field=field, value=value):
                    data = self.dataset()
                    data["companies"][0]["categories"]["all"][field] = value
                    self.assertTrue(salary_lookup.collect_validation_issues(data)[0])
        legacy = {"companies": [{"company": "Acme", "categories": None, "all": {"count": True}}]}
        self.assertTrue(salary_lookup.collect_validation_issues(legacy)[0])

    def test_json_empty_success_and_errors_never_emit_terminal_prose(self):
        code, result, stderr = self.run_json(self.dataset(), "Missing")
        self.assertEqual((code, result, stderr), (0, [], ""))
        code, result, _ = self.run_json(None, "Acme")
        self.assertEqual(code, 1)
        self.assertEqual(result["error"]["code"], "missing_data")
        code, result, _ = self.run_json(self.dataset(index_baseline="100"), "Acme")
        self.assertEqual(code, 1)
        self.assertIn("index_baseline", result["error"]["message"])

    def test_json_validate_and_list_all_keep_machine_readable_contracts(self):
        code, result, _ = self.run_json(self.dataset(), "--validate")
        self.assertEqual(code, 0)
        self.assertTrue(result["valid"])
        code, result, _ = self.run_json(self.dataset(index_baseline="bad"), "--validate")
        self.assertEqual(code, 1)
        self.assertFalse(result["valid"])
        code, result, _ = self.run_json(self.dataset(), "--list-all")
        self.assertEqual(code, 0)
        self.assertEqual(result[0]["company"], "Acme")

    def test_excel_numeric_parser_rejects_nonfinite_and_boolean_cells(self):
        for value in (True, False, float("nan"), float("inf"), "NaN", "Infinity", "-Infinity", 10**400):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_numeric_cell(value)
        for value in ("3.5", -1, "inf"):
            with self.subTest(count=value), self.assertRaises(ValueError):
                parse_count_cell(value)
        self.assertEqual(parse_count_cell("12"), 12)


class PdfTimeoutTests(unittest.TestCase):
    def test_text_extraction_timeout_is_a_verification_error(self):
        with patch.object(verify_pdf.subprocess, "run", side_effect=subprocess.TimeoutExpired("pdftotext", 30)) as run:
            with self.assertRaisesRegex(verify_pdf.VerificationError, "timed out"):
                verify_pdf.run_tool(["pdftotext", "example.pdf", "-"])
        self.assertEqual(run.call_args.kwargs["timeout"], verify_pdf.PDF_TOOL_TIMEOUT_SECONDS)

    def test_layout_timeout_is_reported_without_hanging(self):
        with patch.object(verify_layout.shutil, "which", return_value="pdftotext"), \
                patch.object(verify_layout.subprocess, "run",
                             side_effect=subprocess.TimeoutExpired("pdftotext", 30)) as run:
            with self.assertRaisesRegex(RuntimeError, "timed out"):
                verify_layout.parse_pdf(Path("example.pdf"))
        self.assertEqual(run.call_args.kwargs["timeout"], verify_layout.PDF_TOOL_TIMEOUT_SECONDS)


if __name__ == "__main__":
    unittest.main()
