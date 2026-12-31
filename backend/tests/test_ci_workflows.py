"""Tests for GitHub Actions CI and Deploy workflow triggers and protections."""
import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"


def _load_workflow(filename: str) -> tuple[str, dict]:
    text = (WORKFLOWS_DIR / filename).read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    assert isinstance(data, dict), f"{filename} did not parse to a mapping"
    return text, data


def _triggers(workflow: dict) -> dict:
    # PyYAML (YAML 1.1) parses unquoted `on:` as boolean True.
    if "on" in workflow:
        triggers = workflow["on"]
    elif True in workflow:
        triggers = workflow[True]
    else:
        raise AssertionError("Workflow is missing an 'on:' trigger block")
    assert isinstance(triggers, dict)
    return triggers


def test_ci_triggers_only_on_pr_tags_and_dispatch():
    _, ci = _load_workflow("ci.yml")
    triggers = _triggers(ci)

    assert set(triggers) == {"pull_request", "push", "workflow_dispatch"}
    assert triggers["push"] == {"tags": ["v*"]}
    assert "branches" not in triggers["push"]
    assert "branches-ignore" not in triggers["push"]


def test_deploy_triggers_directly_on_main_push_and_dispatch():
    text, deploy = _load_workflow("deploy.yml")
    triggers = _triggers(deploy)

    assert "workflow_run" not in triggers
    assert set(triggers) == {"push", "workflow_dispatch"}
    assert triggers["push"] == {"branches": ["main"]}

    assert deploy["concurrency"] == {
        "group": "deploy-production",
        "cancel-in-progress": False,
    }

    job = deploy["jobs"]["deploy"]
    assert job["environment"] == "production"
    assert job["env"]["SHA"] == "${{ github.sha }}"
    assert job["env"]["HOST_KEY"].startswith("ssh-ed25519 ")
    assert "workflow_run" not in text

    if_expr = job.get("if", "")
    assert "workflow_dispatch" in if_expr
    assert "github.event_name == 'push'" in if_expr
    assert "refs/heads/main" in if_expr

    steps = {step["name"]: step for step in job["steps"] if "name" in step}
    assert "Open SSH for this runner only" in steps
    assert "Close SSH again" in steps
    assert "always()" in steps["Close SSH again"]["if"]
    assert '[[ "$SHA" =~ ^[0-9a-f]{40}$ ]]' in steps["Set up SSH"]["run"]

    rebuild_run = steps["Pull + rebuild on the VM"]["run"]
    assert "agentic-job-seeker:previous" in rebuild_run
    assert "Deployment preflight:" in rebuild_run
    assert "active or queued" in rebuild_run
    assert "docker compose up -d --force-recreate --no-deps caddy" in rebuild_run


def test_no_other_workflow_runs_post_merge_on_main():
    workflow_files = sorted(
        list(WORKFLOWS_DIR.glob("*.yml")) + list(WORKFLOWS_DIR.glob("*.yaml"))
    )
    assert workflow_files, "No workflow files found under .github/workflows"

    # android-release.yml may follow main, but only for mobile/** changes (rolling APK pre-release).
    mobile_only_main = {"android-release.yml"}

    for wf_path in workflow_files:
        if wf_path.name == "deploy.yml":
            continue
        _, wf = _load_workflow(wf_path.name)
        triggers = _triggers(wf)

        assert "workflow_run" not in triggers, f"{wf_path.name} still uses workflow_run"
        if "push" in triggers:
            push_cfg = triggers["push"]
            assert isinstance(push_cfg, dict), (
                f"{wf_path.name} has unconstrained push trigger"
            )
            branches = push_cfg.get("branches")
            if wf_path.name in mobile_only_main:
                assert branches == ["main"], (
                    f"{wf_path.name} must push only on main, got {branches}"
                )
                assert push_cfg.get("paths") == ["mobile/**"], (
                    f"{wf_path.name} must be constrained to mobile/**, got {push_cfg.get('paths')}"
                )
                continue
            if branches is None:
                assert push_cfg.get("tags"), (
                    f"{wf_path.name} push trigger has neither branches nor tags"
                )
            else:
                assert not any(
                    b in {"main", "*", "**"} for b in branches
                ), f"{wf_path.name} still triggers on push to main: {branches}"


def test_ci_uses_pytest_xdist_loadfile():
    """The backend suite runs in parallel per test file (xdist, loadfile distribution)."""
    reqs = (REPO_ROOT / "backend" / "requirements-dev.txt").read_text(encoding="utf-8")
    xdist_pins = [
        line.strip() for line in reqs.splitlines()
        if line.strip().startswith("pytest-xdist==")
    ]
    assert len(xdist_pins) == 1, f"pytest-xdist must be pinned exactly once, got {xdist_pins}"
    assert re.fullmatch(r"pytest-xdist==3\.8\.\d+", xdist_pins[0]), xdist_pins[0]

    _, ci = _load_workflow("ci.yml")
    backend_steps = ci["jobs"]["backend"]["steps"]
    pytest_runs = [s["run"] for s in backend_steps if "pytest" in s.get("run", "")]
    assert len(pytest_runs) == 1, f"expected one pytest step, got {pytest_runs}"
    assert "-n auto" in pytest_runs[0], pytest_runs[0]
    # Only the files with hundreds of whole pages are spread over all cores; every other file stays on one worker.
    assert "--dist=$dist" in pytest_runs[0], pytest_runs[0]
    assert pytest_runs[0].count("dist=worksteal") == 1 and "[a-z]*) files=tests/test_${{ matrix.part }}.py; dist=worksteal" in pytest_runs[0]
    assert "dist=loadfile" in pytest_runs[0], pytest_runs[0]
    matrix = ci["jobs"]["backend"]["strategy"]["matrix"]["part"]
    alone = [p for p in matrix if not isinstance(p, int)]
    assert f"grep -vE 'test_({'|'.join(alone)})\\.py'" in pytest_runs[0], "a file with its own machine must be left out of the others, and only that"
    assert all((REPO_ROOT / "backend" / "tests" / f"test_{p}.py").is_file() for p in alone)
    parts = [p for p in matrix if isinstance(p, int)]
    assert parts == list(range(len(parts))) and f"NR % {len(parts)} == p" in pytest_runs[0], "a test file would run nowhere"
    assert "--timeout=240 --timeout-method=thread" in pytest_runs[0], pytest_runs[0]


def test_deploy_keeps_bounded_buildkit_cache_and_dockerfile_isolates_browsers():
    """The VM keeps a bounded BuildKit cache and the image keeps Chromium outside /app."""
    deploy_text, _ = _load_workflow("deploy.yml")
    assert "docker builder prune -f --keep-storage=4GB" in deploy_text
    assert "docker builder prune -af" not in deploy_text
    # Protections must survive the cache change.
    assert "agentic-job-seeker:previous" in deploy_text
    assert "docker compose up -d --force-recreate --no-deps caddy" in deploy_text
    assert "docker image prune -af" in deploy_text

    dockerfile = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers" in dockerfile
    assert "PLAYWRIGHT_BROWSERS_PATH=/app/.browsers" not in dockerfile
    install = "python -m playwright install --with-deps chromium"
    lines = dockerfile.splitlines()
    idx = next(i for i, line in enumerate(lines) if install in line)
    assert "chmod -R a+rX /opt/pw-browsers" in lines[idx + 1], lines[idx:idx + 2]


def test_android_release_workflow_publishes_rolling_latest_apk():
    """mobile/** pushes to main refresh a rolling `latest` pre-release with a raw APK."""
    assert (WORKFLOWS_DIR / "android-release.yml").is_file(), (
        "missing .github/workflows/android-release.yml"
    )
    text, wf = _load_workflow("android-release.yml")
    assert wf["name"] == "Android Release APK"

    triggers = _triggers(wf)
    assert set(triggers) == {"push", "workflow_dispatch"}
    assert triggers["push"] == {"branches": ["main"], "paths": ["mobile/**"]}

    assert wf["permissions"] == {"contents": "write"}
    assert wf["concurrency"] == {
        "group": "android-release-latest",
        "cancel-in-progress": False,
    }

    job = wf["jobs"]["release"]
    assert job["runs-on"] == "ubuntu-latest"
    assert job["defaults"] == {"run": {"working-directory": "mobile"}}

    steps = job["steps"]
    assert steps[0]["uses"] == "actions/checkout@v4"

    java = next(s for s in steps if s.get("uses", "").startswith("actions/setup-java@"))
    assert java["with"]["distribution"] == "temurin"
    assert java["with"]["java-version"] == "17"
    assert java["with"]["cache"] == "gradle"

    flutter = next(s for s in steps if s.get("uses", "").startswith("subosito/flutter-action@"))
    assert flutter["with"] == {"flutter-version": "3.47.8", "channel": "stable", "cache": True}

    named = {s["name"]: s for s in steps if "name" in s}
    assert "Decode release keystore" in named
    assert "ANDROID_KEYSTORE_BASE64" in named["Decode release keystore"]["env"]["KEYSTORE_BASE64"]
    assert "GOOGLE_SERVICES_JSON_B64" in text
    assert "android/app/google-services.json" in text
    assert "python3 tool/build_apk.py" in text
    assert "python3 tool/publish_update.py" in text
    assert "build/app/outputs/flutter-apk/app-release.apk" in text
    assert "build/agentic-job-seeker.apk" in text
    assert "Clean up release keystore" in named
    assert named["Clean up release keystore"]["if"] == "always()"

    artifact = next(s for s in steps if s.get("uses", "").startswith("actions/upload-artifact@"))
    assert artifact["with"]["name"] == "agentic-job-seeker-apk"
    assert artifact["with"]["path"].splitlines() == [
        "mobile/build/agentic-job-seeker.apk",
        "mobile/build/nextrole-update.json",
    ]
    assert artifact["with"]["if-no-files-found"] == "error"

    release = next(s for s in steps if s.get("uses", "").startswith("softprops/action-gh-release@"))
    assert release["with"]["tag_name"] == "latest"
    assert release["with"]["name"] == "Latest Android APK"
    assert release["with"]["prerelease"] is True
    assert release["with"]["make_latest"] == "false"
    assert release["with"]["fail_on_unmatched_files"] is True
    assert release["with"]["files"].splitlines() == [
        "mobile/build/agentic-job-seeker.apk",
        "mobile/build/nextrole-update.json",
    ]
    assert release["with"]["generate_release_notes"] is False
