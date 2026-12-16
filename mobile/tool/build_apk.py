"""Build the release APK, retrying only transient dependency download failures."""

import os
import re
import subprocess
import sys
import time


DOWNLOAD_ERROR = re.compile(
    r"Received status code (?:429|500|502|503|504) from server\b"
    r"|Gradle threw an error while downloading artifacts from the network",
    re.IGNORECASE,
)


def build_command():
    """Return the flutter build command with optional CI provenance flags."""
    cmd = ["flutter", "build", "apk", "--release", "--no-pub"]
    run_number = os.environ.get("GITHUB_RUN_NUMBER", "").strip()
    if re.fullmatch(r"\d+", run_number) and int(run_number) > 0:
        cmd.extend([
            "--build-number",
            run_number,
            f"--dart-define=APP_BUILD_NUMBER={run_number}",
        ])
    sha = os.environ.get("GITHUB_SHA", "").strip()
    if sha:
        cmd.append(f"--dart-define=APP_BUILD_SHA={sha[:12]}")
    return cmd


def run_attempt():
    retryable = False
    with subprocess.Popen(
        build_command(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    ) as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            retryable |= bool(DOWNLOAD_ERROR.search(line))
        return process.wait(), retryable


def build_apk(run=run_attempt, sleep=time.sleep):
    # Flutter already has its own short retry. Allow the repository to
    # recover rather than immediately repeating requests against a rate limit.
    for attempt, delay in enumerate((30, 90, None), start=1):
        code, retryable = run()
        if code == 0 or not retryable or delay is None:
            return code
        print(
            f"Transient dependency download failure (attempt {attempt}/3); "
            f"retrying after {delay} seconds.",
            flush=True,
        )
        sleep(delay)


if __name__ == "__main__":
    sys.exit(build_apk())
