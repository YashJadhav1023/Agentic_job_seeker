"""Offline tests for the CI APK retry policy."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import build_apk as builder
from build_apk import DOWNLOAD_ERROR, build_apk, build_command, run_attempt


class BuildApkTests(unittest.TestCase):
    def test_ci_and_public_releases_use_one_version_sequence(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "env"
            for number, stamp in (("278", 1_800_000_000), ("65", 1_800_000_001)):
                with patch.dict(os.environ, {
                    "GITHUB_ACTIONS": "true", "GITHUB_ENV": str(path),
                    "GITHUB_RUN_NUMBER": number,
                }, clear=True), patch("build_apk.time.time", return_value=stamp):
                    builder.prepare_version_code()
                    code = str(stamp - builder._BUILD_EPOCH)
                    command = build_command()
                    self.assertEqual(command[command.index("--build-number") + 1], code)
                    self.assertIn(f"--dart-define=APP_BUILD_NUMBER={code}", command)
                    self.assertEqual(command, build_command())
                    self.assertEqual(path.read_text().splitlines()[-1], f"NEXTROLE_VERSION_CODE={code}")
            versions = [int(line.split("=")[1]) for line in path.read_text().splitlines()]
            self.assertGreater(versions[0], 278)
            self.assertGreater(versions[1], versions[0])

    def test_invalid_build_clock_stops_release(self):
        with patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}, clear=True), patch("build_apk.time.time", return_value=0):
            with self.assertRaises(ValueError):
                builder.prepare_version_code()

    def test_rate_limit_and_transient_errors(self):
        for code in (429, 500, 502, 503, 504):
            self.assertTrue(DOWNLOAD_ERROR.search(
                f"Could not GET artifact. Received status code {code} from server"
            ))
        self.assertTrue(DOWNLOAD_ERROR.search(
            "Gradle threw an error while downloading artifacts from the network."
        ))
        for message in ("Dart compilation failed", "Signing key not found",
                        "Received status code 401 from server",
                        "Received status code 404 from server"):
            self.assertIsNone(DOWNLOAD_ERROR.search(message))

    def test_rate_limit_recovers(self):
        run = Mock(side_effect=[(1, True), (0, False)])
        sleep = Mock()
        self.assertEqual(build_apk(run, sleep), 0)
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once_with(30)

    def test_retries_are_bounded_and_keep_failure_exit_code(self):
        run = Mock(side_effect=[(1, True), (1, True), (7, True)])
        sleep = Mock()
        self.assertEqual(build_apk(run, sleep), 7)
        self.assertEqual(run.call_count, 3)
        self.assertEqual(sleep.call_args_list, [call(30), call(90)])

    def test_compilation_failure_stops_immediately(self):
        run, sleep = Mock(return_value=(1, False)), Mock()
        self.assertEqual(build_apk(run, sleep), 1)
        run.assert_called_once()
        sleep.assert_not_called()

    def test_success_stops_immediately(self):
        run, sleep = Mock(return_value=(0, False)), Mock()
        self.assertEqual(build_apk(run, sleep), 0)
        run.assert_called_once()
        sleep.assert_not_called()

    @patch.dict(os.environ, {}, clear=True)
    @patch("build_apk.subprocess.Popen")
    def test_attempt_preserves_build_command_and_reads_network_error(self, popen):
        process = popen.return_value.__enter__.return_value
        process.stdout = [
            "Could not resolve org.jetbrains.kotlin:kotlin-stdlib:2.2.21\n",
            "Received status code 429 from server: Too Many Requests\n",
        ]
        process.wait.return_value = 1
        self.assertEqual(run_attempt(), (1, True))
        self.assertEqual(popen.call_args.args[0],
                         ["flutter", "build", "apk", "--release", "--no-pub"])

    def test_build_command_adds_ci_provenance_when_valid(self):
        env = {
            "GITHUB_RUN_NUMBER": "42",
            "GITHUB_SHA": "0123456789abcdef0123456789abcdef01234567",
        }
        with patch.dict(os.environ, env, clear=True):
            cmd = build_command()
        self.assertEqual(
            cmd,
            [
                "flutter",
                "build",
                "apk",
                "--release",
                "--no-pub",
                "--build-number",
                "42",
                "--dart-define=APP_BUILD_NUMBER=42",
                "--dart-define=APP_BUILD_SHA=0123456789ab",
            ],
        )

    def test_build_command_ignores_invalid_run_number_and_empty_sha(self):
        for bad in ("", "   ", "0", "-5", "abc", "12.3"):
            with patch.dict(
                os.environ,
                {"GITHUB_RUN_NUMBER": bad, "GITHUB_SHA": "   "},
                clear=True,
            ):
                self.assertEqual(
                    build_command(),
                    ["flutter", "build", "apk", "--release", "--no-pub"],
                )

    @patch.dict(
        os.environ,
        {"GITHUB_RUN_NUMBER": "108", "GITHUB_SHA": "fedcba9876543210"},
        clear=True,
    )
    @patch("build_apk.subprocess.Popen")
    def test_run_attempt_passes_provenance_flags_to_flutter(self, popen):
        process = popen.return_value.__enter__.return_value
        process.stdout = ["Built build/app/outputs/flutter-apk/app-release.apk\n"]
        process.wait.return_value = 0
        self.assertEqual(run_attempt(), (0, False))
        self.assertEqual(
            popen.call_args.args[0],
            [
                "flutter",
                "build",
                "apk",
                "--release",
                "--no-pub",
                "--build-number",
                "108",
                "--dart-define=APP_BUILD_NUMBER=108",
                "--dart-define=APP_BUILD_SHA=fedcba987654",
            ],
        )


if __name__ == "__main__":
    unittest.main()
