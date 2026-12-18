"""Tests for GitHub Actions CI and Deploy workflow triggers and protections."""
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
            if branches is None:
                assert push_cfg.get("tags"), (
                    f"{wf_path.name} push trigger has neither branches nor tags"
                )
            else:
                assert not any(
                    b in {"main", "*", "**"} for b in branches
                ), f"{wf_path.name} still triggers on push to main: {branches}"
