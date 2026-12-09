"""The CI workflow publishes and deploys only from main (task 9.2; specs/deployment)."""

from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
MAIN_ONLY = "github.ref == 'refs/heads/main' && github.event_name == 'push'"


def _workflow():
    return yaml.safe_load(WORKFLOW.read_text())


def _jobs():
    return _workflow()["jobs"]


def test_runs_on_pull_requests_and_pushes_to_main_only():
    triggers = _workflow()[True]  # YAML 1.1 reads the key `on` as True
    assert triggers == {"push": {"branches": ["main"]}, "pull_request": None}


def test_publish_and_deploy_only_on_main_after_the_checks():
    jobs = _jobs()
    assert jobs["publish"]["if"] == MAIN_ONLY
    assert jobs["deploy"]["if"] == MAIN_ONLY
    assert set(jobs["publish"]["needs"]) == {"image", "caddy"}
    assert jobs["image"]["needs"] == "test"
    assert jobs["deploy"]["needs"] == "publish"


def test_only_publish_can_write_packages():
    assert _workflow()["permissions"] == {"contents": "read"}
    for name, job in _jobs().items():
        if name != "publish":
            assert "packages" not in job.get("permissions", {}), name
    assert _jobs()["publish"]["permissions"]["packages"] == "write"


def test_publishes_both_architectures_and_both_tags():
    step = next(s for s in _jobs()["publish"]["steps"] if "build-push" in s.get("uses", ""))
    assert step["with"]["platforms"] == "linux/amd64,linux/arm64"
    tags = step["with"]["tags"].splitlines()
    assert tags == [
        "ghcr.io/tdshaw2000/commute-helper:main",
        "ghcr.io/tdshaw2000/commute-helper:sha-${{ github.sha }}",
    ]


def test_deploy_is_serialised_on_a_hosted_runner_and_never_checks_out():
    deploy = _jobs()["deploy"]
    assert deploy["concurrency"] == {"group": "deploy-commute-helper", "cancel-in-progress": False}
    assert deploy["runs-on"] == "ubuntu-latest"
    assert not any("checkout" in s.get("uses", "") for s in deploy["steps"])
    assert all("self-hosted" not in str(job.get("runs-on")) for job in _jobs().values())


def test_no_secret_reaches_a_pull_request_job():
    for name in ("test", "image", "caddy"):
        assert "secrets." not in yaml.safe_dump(_jobs()[name]), name
