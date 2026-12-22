"""Release tests. All signing material is generated in a temporary directory."""

import base64
import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import publish_update as release

TOOL = Path(__file__).resolve().parent
EXPECTED = "dde1a681a67757e8afbf9655e00167901b0df3bad65807cc72c69068cd1b5c13"
BADGING = "package: name='com.yashjadhav.agentic_job_seeker' versionCode='21' versionName='1.0.0' platformBuildVersionName='16'"


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.apk = self.folder / "agentic-job-seeker.apk"
        self.apk.write_bytes(b"fixture APK")
        self.signer = f"Signer #1 certificate SHA-256 digest: {EXPECTED}\n"

    def metadata(self, badging=BADGING, signer=None, build=21):
        return release.metadata(
            self.apk,
            badging,
            self.signer if signer is None else signer,
            build,
            "  More reliable updates.   ",
        )

    def test_uses_the_actual_release_apk(self):
        result = self.metadata()
        self.assertEqual(result["versionCode"], 21)
        self.assertEqual(result["versionName"], "1.0.0")
        self.assertEqual(
            result["sha256"], hashlib.sha256(self.apk.read_bytes()).hexdigest()
        )
        self.assertEqual(result["size"], self.apk.stat().st_size)
        self.assertEqual(result["changelog"], "More reliable updates.")
        self.assertEqual(
            result["downloadUrl"],
            "https://github.com/YashJadhav1023/Agentic_job_seeker/releases/download/latest/agentic-job-seeker.apk",
        )
        self.assertEqual(result["signerSha256"], EXPECTED)

    def test_never_publish_a_debug_or_mismatched_apk(self):
        for kwargs in (
            {"signer": ""},
            {"signer": self.signer.replace(EXPECTED, "0" * 64)},
            {"signer": self.signer + self.signer.replace("#1", "#2")},
            {"build": 22},
            {"badging": BADGING.replace("agentic_job_seeker", "other")},
            {"badging": ""},
            {"badging": BADGING.replace("1.0.0", "")},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.metadata(**kwargs)

    def test_accepts_build_tools_37_signer_format(self):
        for version in ("V2", "V3"):
            signer = f"{version} Signer: certificate SHA-256 digest: {EXPECTED}\n"
            with self.subTest(version=version):
                self.assertEqual(
                    self.metadata(signer=signer)["signerSha256"], EXPECTED
                )

    def test_rejects_wrong_multiple_or_malformed_build_tools_37_signers(self):
        v2 = f"V2 Signer: certificate SHA-256 digest: {EXPECTED}\n"
        v3 = f"V3 Signer: certificate SHA-256 digest: {EXPECTED}\n"
        for signer in (
            v2.replace(EXPECTED, "0" * 64),
            v2 + v3,
            v2.replace(EXPECTED, EXPECTED + "zz"),
        ):
            with self.subTest(signer=signer), self.assertRaises(ValueError):
                self.metadata(signer=signer)

    def test_certificate_mismatch_reports_public_digests_only(self):
        other = "0" * 64
        cases = (
            ("\n", "found=[]"),
            (f"Signer #1 certificate SHA-256 digest: {other}\n", f"found=['{other}']"),
            ("WARNING: something odd\n", "WARNING: something odd"),
        )
        for output, fragment in cases:
            with self.subTest(output=output), self.assertRaises(ValueError) as ctx:
                self.metadata(signer=output)
            message = str(ctx.exception)
            self.assertIn(f"expected={EXPECTED}", message)
            self.assertIn(fragment, message)
            self.assertIn("lines=", message)
            if output.strip():
                self.assertIn(output.strip()[:200], message)
            self.assertNotIn("KEYSTORE", message)

    def test_signed_envelope_and_android_trust_checks(self):
        # Exercise the same JDK signer and pure Java verifier used on Android.
        secret = secrets.token_hex(20)
        store = self.folder / "temporary.jks"
        env = {
            "KEYSTORE_PATH": str(store),
            "KEY_ALIAS": "fixture",
            "KEYSTORE_PASSWORD": secret,
            "KEY_PASSWORD": secret,
        }
        with patch.dict(os.environ, env):
            subprocess.run(
                [
                    "keytool",
                    "-genkeypair",
                    "-keyalg",
                    "RSA",
                    "-keysize",
                    "2048",
                    "-dname",
                    "CN=Fixture",
                    "-alias",
                    "fixture",
                    "-keystore",
                    str(store),
                    "-storepass:env",
                    "KEYSTORE_PASSWORD",
                    "-keypass:env",
                    "KEY_PASSWORD",
                    "-validity",
                    "1",
                ],
                capture_output=True,
                check=True,
            )
            cert = subprocess.check_output(
                [
                    "keytool",
                    "-exportcert",
                    "-alias",
                    "fixture",
                    "-keystore",
                    str(store),
                    "-storepass:env",
                    "KEYSTORE_PASSWORD",
                ]
            )
            pin = hashlib.sha256(cert).hexdigest()
            with self.assertRaises(subprocess.CalledProcessError):
                release.sign(self.metadata(), self.folder)
            data = dict(self.metadata(), signerSha256=pin)
            envelope = release.sign(data, self.folder)
            payload = base64.b64decode(envelope["payload"], validate=True)
            self.assertEqual(json.loads(payload), data)
            for name, value in (
                ("cert", cert),
                ("payload", payload),
                ("sig", base64.b64decode(envelope["signature"], validate=True)),
            ):
                (self.folder / name).write_bytes(value)
            source = (
                TOOL.parent
                / "android/app/src/main/java/com/yashjadhav/agentic_job_seeker/UpdateTrust.java"
            )
            subprocess.run(
                [
                    "javac",
                    "-d",
                    str(self.folder),
                    str(source),
                    str(TOOL / "UpdateTrustTest.java"),
                ],
                check=True,
            )
            subprocess.run(
                [
                    "java",
                    "-cp",
                    str(self.folder),
                    "com.yashjadhav.agentic_job_seeker.UpdateTrustTest",
                    str(self.folder),
                ],
                check=True,
            )


if __name__ == "__main__":
    unittest.main()
