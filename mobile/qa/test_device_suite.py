"""Unit tests for safe device QA evidence processing; no phone or network."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import device_suite as qa


class DeviceSuiteTests(unittest.TestCase):
    def test_source_inventory_and_safe_generated_commands(self):
        with tempfile.TemporaryDirectory() as root:
            cases = qa.generate(Path(root), read_only_ats=True)
            self.assertEqual(len(cases), len(qa.inventory()) + 6)
            self.assertEqual(len({c["name"] for c in cases}), len(cases))
            for case in cases:
                flow = (Path(root) / case["file"]).read_text(encoding="utf-8")
                self.assertIn("clearState: false", flow)
                self.assertNotIn("clearState: true", flow)
                self.assertNotIn("Run live", flow)
                self.assertNotIn("uninstallApp", flow)

    def test_junit_reports_not_assumed_success(self):
        with tempfile.TemporaryDirectory() as root:
            f = Path(root) / "junit.xml"
            self.assertEqual(qa.junit_status(f, 0), "NOT TESTED")
            f.write_text("<testsuite><testcase name='ok'/></testsuite>")
            self.assertEqual(qa.junit_status(f, 0), "PASS")
            self.assertEqual(qa.junit_status(f, 1), "NOT TESTED")
            f.write_text("<testsuite><testcase><failure/></testcase></testsuite>")
            self.assertEqual(qa.junit_status(f, 0), "FAIL")
            f.write_text("<testsuite><testcase><skipped/></testcase></testsuite>")
            self.assertEqual(qa.junit_status(f, 0), "BLOCKED")

    def test_disconnection_is_a_blocker_and_persisted(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            cases = qa.generate(p / "flows")
            with patch.object(qa.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "List of devices attached\n", "")) as adb, patch.object(qa.subprocess, "Popen") as run:
                qa.execute(cases, p / "flows", p, "adb", "maestro", "fixture")
                run.assert_not_called()
                self.assertEqual(adb.call_args.args[0], ["adb", "devices", "-l"])
            saved = json.loads((p / "results.json").read_text())
            self.assertTrue(all(c["status"] == "BLOCKED" and c["reason"] == "device missing" for c in saved))
            self.assertEqual(saved[0]["incident"], "environment_or_prerequisite")
            self.assertIsNone(saved[0]["exit_code"])

    def test_local_logs_are_incremental_and_sanitized(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "server.log"
            p.write_text("old HTTP 500\n")
            sampler = qa.LogSampler(p)
            with p.open("a") as f:
                f.write("HTTP 502 with fixture secret\nERR_HTTP2_")
            sampler.sample()
            with p.open("a") as f:
                f.write("PROTOCOL_ERROR\n")
            sampler.sample()
            sampler.sample()
            self.assertEqual(sampler.summary()["matched_lines"], {"http_5xx": 1, "http2": 1})
            self.assertNotIn("fixture secret", json.dumps(sampler.summary()))

    def test_android_counts_exclude_unrelated_phone_logs(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / "device-logcat.txt"
            p.write_text(f"other.package FATAL EXCEPTION\n{qa.APP_ID} HTTP 500 synthetic secret\n")
            result = qa.app_log_counts(p.parent)
            self.assertEqual(result["package_lines"], 1)
            self.assertEqual(result["matched_lines"], {"http_5xx": 1})
            self.assertNotIn("synthetic secret", json.dumps(result))

    def test_incident_classification_does_not_assume_product_defect(self):
        self.assertEqual(qa.incident_class("FAIL"), "assertion_failed_needs_triage")
        self.assertEqual(qa.incident_class("BLOCKED"), "environment_or_prerequisite")
        self.assertEqual(qa.incident_class("NOT TESTED"), "incomplete_evidence")

    def test_unauthorized_blocks_all_and_returns_nonzero(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            args = ["device_suite.py", "--out", root, "--execute", "--adb", "adb",
                    "--maestro", "maestro", "--serial", "fixture", "--read-only-ats"]
            result = subprocess.CompletedProcess([], 0, "List of devices attached\nfixture unauthorized usb:1\n", "")
            with patch("sys.argv", args), patch.object(qa.subprocess, "run", return_value=result), patch.object(qa.subprocess, "Popen") as run:
                self.assertEqual(qa.main(), 1)
                run.assert_not_called()
            summary = json.loads(next(p.glob("qa-*/summary.json")).read_text())
            self.assertEqual(summary["counts"]["BLOCKED"], 35)
            self.assertTrue(all(c["reason"] == "unauthorized" and c["scope"] == "blocked" for c in summary["cases"]))
            self.assertTrue(next(p.glob("qa-*/summary.csv")).is_file())

    def test_sensitive_text_is_never_exported(self):
        secrets = ["person@example.com", "+91 98765 43210", "Bearer abc.def.ghi",
                   "API_KEY=sk-fixture-secret", "Jane Example Resume.pdf", "Jane Example",
                   "arbitrary unknown name"]
        raw = "HTTP 500 " + "\n".join(secrets)
        stats = qa.sanitized_log(raw)
        exported = json.dumps(stats)
        self.assertEqual(stats["matched_lines"], {"http_5xx": 1})
        for secret in secrets:
            self.assertNotIn(secret, exported)

    def test_navigation_pass_not_functional_pass(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            cases = qa.generate(p / "flows", read_only_ats=True)
            for case in cases:
                qa.finish_case(case, "PASS", "fixture assertions passed")
            summary = qa.write_summary(cases, p)
            self.assertEqual(summary["functional_passes"], 5)
            self.assertEqual(summary["navigation_passes"], 30)
            self.assertEqual(summary["counts"]["PASS"], 35)

    def test_live_gate_requires_exact_destination(self):
        case = {"live_action": True, "destination": "qa@example.invalid"}
        self.assertEqual(qa.live_skip_reason(case, False, ()), "live actions disabled")
        self.assertIsNotNone(qa.live_skip_reason(case, True, ("other@example.invalid",)))
        self.assertIsNone(qa.live_skip_reason(case, True, ("qa@example.invalid",)))
        self.assertIsNotNone(qa.live_skip_reason({}, True, ()))

    def test_disk_scratch_requires_opt_in_and_preserves_ram_default(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            cases = qa.generate(p / "flows")[:1]
            with patch.object(qa, "device_reason", return_value=None), \
                    patch.object(qa, "is_memory_backed", return_value=False), \
                    patch.object(qa, "run_maestro") as run:
                qa.execute(cases, p / "flows", p / "evidence", "adb", "maestro", "fixture",
                           scratch=p)
                self.assertEqual(cases[0]["status"], "BLOCKED")
                self.assertIn("--disk-scratch-ok", cases[0]["reason"])
                run.assert_not_called()

    def test_disk_scratch_deleted_after_success_failure_and_runner_exception(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            scratch = p / "scratch"
            scratch.mkdir()
            cases = qa.generate(p / "flows")[:3]
            observed = []

            def simulated_maestro(command, raw, sampler=None):
                observed.append(raw)
                (raw / "stdout.log").write_text("HTTP 500 private synthetic example")
                (raw / "raw-private.txt").write_text("synthetic private data")
                (raw / "junit.xml").write_text(
                    "<testsuite><testcase name='fixture'>" +
                    ("<failure/>" if len(observed) == 2 else "") +
                    "</testcase></testsuite>")
                if len(observed) == 3:
                    raise OSError("synthetic CLI error")
                return 0, False

            with patch.object(qa, "device_reason", return_value=None), \
                    patch.object(qa, "is_memory_backed", return_value=False), \
                    patch.object(qa, "run_maestro", side_effect=simulated_maestro):
                qa.execute(cases, p / "flows", p / "evidence", "adb", "maestro", "fixture",
                           scratch=scratch, disk_scratch_ok=True, progress=p / "progress.md")
            self.assertEqual([c["status"] for c in cases], ["PASS", "FAIL", "BLOCKED"])
            self.assertEqual(len(observed), 3)
            self.assertTrue(all(not path.exists() for path in observed))
            self.assertEqual(list(scratch.iterdir()), [])
            self.assertNotIn("synthetic private data", (p / "evidence" / "summary.json").read_text())
            progress = (p / "progress.md").read_text()
            self.assertEqual(len([line for line in progress.splitlines()
                                  if line.startswith("| ") and not line.startswith(("| feature", "| ---"))]), 3)
            self.assertIn("triage candidate", progress)
            self.assertNotIn("synthetic private data", progress)


    def test_batch_junit_exact_mapping_and_duplicate_rejection(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            cases = qa.generate(p / "flows")[:4]
            report = p / "junit.xml"
            import xml.etree.ElementTree as ET
            tree = ET.Element("testsuites")
            group = ET.SubElement(tree, "testsuite")
            ET.SubElement(group, "testcase", name=cases[2]["name"], time="7.25")
            ET.SubElement(group, "testcase", name=cases[0]["file"])
            ET.SubElement(group, "testcase", name=cases[1]["name"] + " unknown suffix")
            ET.SubElement(group, "testcase", name=cases[3]["name"])
            ET.SubElement(group, "testcase", name=cases[3]["id"])
            ET.ElementTree(tree).write(report)
            mapped = qa.map_batch_junit(report, cases)
            self.assertEqual(set(mapped), {cases[0]["id"], cases[2]["id"]})
            self.assertEqual(qa.batch_seconds(mapped[cases[2]["id"]]), 7.25)

    def test_single_run_preserves_completed_junit_and_blocks_on_device_drop(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            scratch = p / "scratch"
            scratch.mkdir()
            cases = qa.generate(p / "flows")[:3]
            evidence = p / "evidence"
            evidence.mkdir()
            observed = []

            def simulated_maestro(command, raw, sampler=None, *, timeout, device_check):
                observed.append(raw)
                self.assertEqual(len(list((raw / "flows").glob("*.yaml"))), 3)
                self.assertEqual(Path(command[-1]), raw / "flows")
                self.assertIn("- takeScreenshot: " + cases[0]["id"],
                              (raw / "flows" / cases[0]["file"]).read_text())
                (raw / "junit.xml").write_text(
                    "<testsuite><testcase name='" + cases[0]["name"] +
                    "' time='10.5'/></testsuite>", encoding="utf-8")
                (raw / "stdout.log").write_text("private synthetic data")
                self.assertEqual(device_check(), "device missing")
                return 1, True

            with patch.object(qa, "device_reason", side_effect=[None, None, "device missing"]), \
                    patch.object(qa, "run_maestro", side_effect=simulated_maestro) as run:
                qa.execute_single_run(cases, p / "flows", evidence, "adb", "maestro", "fixture",
                                      scratch=scratch, disk_scratch_ok=True, progress=p / "progress.md",
                                      retest=True)
            run.assert_called_once()
            self.assertEqual([c["status"] for c in cases], ["PASS", "BLOCKED", "BLOCKED"])
            self.assertEqual(cases[0]["duration_seconds"], 10.5)
            self.assertEqual(cases[1]["reason"], "device missing")
            self.assertFalse(observed[0].exists())
            self.assertEqual(list(scratch.iterdir()), [])
            self.assertEqual((p / "progress.md").read_text().count("retest;"), 3)
            self.assertNotIn("private synthetic data", (evidence / "batch-runner.json").read_text())


if __name__ == "__main__":
    unittest.main()

