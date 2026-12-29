"""Build the signed update metadata from the verified, final release artifact."""

import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parent
PACKAGE = "com.yashjadhav.agentic_job_seeker"
PIN = "dde1a681a67757e8afbf9655e00167901b0df3bad65807cc72c69068cd1b5c13"
DOWNLOAD = "https://github.com/YashJadhav1023/Agentic_job_seeker/releases/download/latest/agentic-job-seeker.apk"
# apksigner prints "Signer #1 ..." (older) or "V2 Signer: ..." (build-tools 37+).
SIGNER_DIGEST = re.compile(
    r"^(?:Signer #\d+|V\d+(?:\.\d+)? Signer(?: #\d+)?:)[ \t]+certificate SHA-256 digest:[ \t]*([0-9a-fA-F]+)[ \t]*\r?$",
    re.MULTILINE,
)
SIGNER_LINE = re.compile(r"^(?:Signer #|V\d+(?:\.\d+)? Signer)")


def certificate_diagnostic(signers, verification):
    """Describe a pin mismatch using only public certificate data."""
    lines = verification.splitlines()
    notes = [
        line.strip()[:200]
        for line in lines
        if re.match(r"\s*(WARNING|DOES NOT VERIFY|ERROR)", line)
    ][:5]
    return (
        "APK must use the original NextRole signing certificate: "
        f"expected={PIN} found={[s.lower() for s in signers]} "
        f"signer_lines={sum(bool(SIGNER_LINE.match(line)) for line in lines)} "
        f"output_lines={len(lines)} notes={notes} "
        f"lines={[line[:200] for line in lines[:8]]}"
    )


def metadata(apk, badging, verification, build, changelog):
    signers = SIGNER_DIGEST.findall(verification)
    if [s.lower() for s in signers] != [PIN]:
        raise ValueError(certificate_diagnostic(signers, verification))
    line = next(
        (line for line in badging.splitlines() if line.startswith("package: ")), ""
    )
    attrs = dict(re.findall(r"(\w+)='([^']*)'", line))
    if (
        attrs.get("name") != PACKAGE
        or not attrs.get("versionName")
        or build <= 0
        or attrs.get("versionCode") != str(build)
    ):
        raise ValueError("APK package or version does not match this build")
    if (
        not 0 < apk.stat().st_size <= 200 * 1024 * 1024
        or not 0 < len(changelog.strip()) <= 1000
    ):
        raise ValueError("Invalid APK size or release notes")
    digest = hashlib.sha256()
    with apk.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return {
        "versionCode": build,
        "versionName": attrs["versionName"],
        "packageName": PACKAGE,
        "sha256": digest.hexdigest(),
        "signerSha256": PIN,
        "size": apk.stat().st_size,
        "changelog": changelog.strip(),
        "downloadUrl": DOWNLOAD,
    }


def sign(data, directory):
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    signature = subprocess.run(
        ["java", str(TOOL / "SignUpdate.java"), data["signerSha256"]],
        input=payload,
        capture_output=True,
        check=True,
        cwd=directory,
    ).stdout
    return {
        "payload": base64.b64encode(payload).decode("ascii"),
        "signature": base64.b64encode(signature).decode("ascii"),
    }


def main():
    build_dir = TOOL.parent / "build"
    apk = build_dir / "agentic-job-seeker.apk"
    tools = Path(os.environ["ANDROID_HOME"]) / "build-tools"
    installed = [p for p in tools.iterdir() if re.fullmatch(r"\d+\.\d+\.\d+", p.name)]
    latest = max(installed, key=lambda path: tuple(map(int, path.name.split("."))))
    print(f"build-tools={latest.name}")
    verify = subprocess.check_output(
        [str(latest / "apksigner"), "verify", "--print-certs", str(apk)], text=True
    )
    info = subprocess.check_output(
        [str(latest / "aapt"), "dump", "badging", str(apk)], text=True
    )
    data = metadata(
        apk,
        info,
        verify,
        int(os.environ["NEXTROLE_VERSION_CODE"]),
        (TOOL.parent / "release-notes.txt").read_text(encoding="utf-8"),
    )
    with tempfile.TemporaryDirectory() as tmp:
        envelope = sign(data, tmp)
    (build_dir / "nextrole-update.json").write_text(
        json.dumps(envelope), encoding="utf-8"
    )
    print(
        f"Verified release build {data['versionCode']} ({data['size']} bytes), SHA-256 {data['sha256']}"
    )


if __name__ == "__main__":
    main()
