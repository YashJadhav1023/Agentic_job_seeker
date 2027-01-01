"""Runs NoticeRulesTest.java: the decisions behind the notification of the running task."""

import subprocess
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent
PACKAGE = "com.yashjadhav.agentic_job_seeker"


class NoticeRules(unittest.TestCase):
    def test_rules(self):
        source = TOOL.parent / "android/app/src/main/java" / PACKAGE.replace(".", "/") / "NoticeRules.java"
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run(["javac", "-d", folder, str(source), str(TOOL / "NoticeRulesTest.java")], check=True)
            subprocess.run(["java", "-cp", folder, f"{PACKAGE}.NoticeRulesTest"], check=True)


if __name__ == "__main__":
    unittest.main()
