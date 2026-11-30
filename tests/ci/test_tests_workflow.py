"""Contracts for tests.yml and rco.yml CI wiring."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

from test_readme_sync import split_jobs  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"
RCO_PIN = "3015473a29fe9582c6420e048ce75e5e7229743d"
REQUIRED = ("pytest", "package", "actionlint", "offline")


def _jobs(name: str) -> dict[str, list[str]]:
    return split_jobs((WORKFLOWS / name).read_text(encoding="utf-8"))


def _text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def _job_text(jobs: dict[str, list[str]], name: str) -> str:
    return "\n".join(jobs[name])


def test_rco_pin_is_installed_outside_the_repo():
    """A checkout at .rco-src makes test_hygiene::test_repo_is_clean fail."""
    for name in ("tests.yml", "rco.yml"):
        text = _text(name)
        assert "path: .rco-src" not in text
        assert "PYTHONPATH: .rco-src" not in text
        assert RCO_PIN in text
        outside = (
            "runner.temp" in text
            or "RUNNER_TEMP" in text
            or f"git+https://github.com/si4ai/repo-context-optimizer@{RCO_PIN}" in text
        )
        assert outside, f"{name} must install or check out rco outside the repo"


def test_anything_rco_maps_to_tests_turns_pytest_on():
    """README, other workflow files, and tools/** can map to tests in rco.

    The path map must not skip the pytest job for those paths: the job
    always runs run_selected_tests.py and lets rco tests choose.
    """
    job = _job_text(_jobs("tests.yml"), "pytest")
    assert "run_selected_tests.py" in job
    assert "needs.select.outputs.pytest" not in job


def test_pytest_full_runs_on_push_to_main():
    job = _job_text(_jobs("tests.yml"), "pytest_full")
    assert "github.event_name == 'push'" in job
    assert "refs/heads/main" in job


def test_required_jobs_fail_when_select_fails():
    """A skipped required check counts as passing, so these jobs must run
    and fail when select itself failed."""
    jobs = _jobs("tests.yml")
    for name in REQUIRED:
        job = _job_text(jobs, name)
        # The job starts even if select failed.
        assert "needs.select.result == 'success'" not in job
        assert "always()" in job and "!cancelled()" in job
        assert "needs.select.result != 'success'" in job
        assert "exit 1" in job


def test_merge_group_uses_base_sha():
    text = _text("tests.yml")
    assert "github.event.merge_group.base.sha" not in text
    assert "github.event.merge_group.base_sha" in text


def _repo_checkouts(job: str) -> list[str]:
    """Raw blocks for actions/checkout of this repo (no repository: key)."""
    blocks: list[str] = []
    current: list[str] | None = None
    for ln in job.splitlines():
        stripped = ln.strip()
        if "uses: actions/checkout@" in stripped:
            if current is not None:
                blocks.append("\n".join(current))
            current = [ln]
            continue
        if current is not None:
            # next step or job key at the same indent as the uses list item
            if stripped.startswith("- ") and "uses: actions/checkout@" not in stripped:
                blocks.append("\n".join(current))
                current = None
            else:
                current.append(ln)
    if current is not None:
        blocks.append("\n".join(current))
    return [b for b in blocks if "repository:" not in b]


def test_checkouts_that_feed_rco_tests_fetch_full_history():
    """A shallow clone has no base SHA, so rco tests errors and every PR
    falls back to the full suite."""
    jobs = {
        "tests.yml pytest": _job_text(_jobs("tests.yml"), "pytest"),
        "rco.yml rco": _job_text(_jobs("rco.yml"), "rco"),
    }
    found = 0
    for name, job in jobs.items():
        assert "run_selected_tests.py" in job or "rco tests" in job, name
        checkouts = _repo_checkouts(job)
        assert checkouts, f"{name} has no checkout of this repo"
        for block in checkouts:
            assert "fetch-depth: 0" in block, f"{name} checkout is shallow:\n{block}"
            found += 1
    assert found >= 2
