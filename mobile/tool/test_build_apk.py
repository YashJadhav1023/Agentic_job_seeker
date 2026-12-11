"""Offline tests for the CI APK retry policy."""

import unittest
from unittest.mock import Mock, call, patch

from build_apk import DOWNLOAD_ERROR, build_apk, run_attempt


class BuildApkTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
