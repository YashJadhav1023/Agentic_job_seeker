"""Build the release APK, retrying only transient dependency download failures."""

import re
import subprocess
import sys
import time


DOWNLOAD_ERROR = re.compile(
    r"Received status code (?:429|500|502|503|504) from server\b"
    r"|Gradle threw an error while downloading artifacts from the network",
    re.IGNORECASE,
)


def run_attempt():
    retryable = False
    with subprocess.Popen(
        ["flutter", "build", "apk", "--release", "--no-pub"],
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
