"""Contracts for the shared ci.yml, pr_text.yml and pytest-os.yml wiring."""

from pathlib import Path
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

from test_readme_sync import split_jobs  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"
SHARED = re.compile(
    r"si4ai/\.github/\.github/workflows/[\w.-]+@([0-9a-f]{40})"
    r"|repository: si4ai/\.github\n\s+ref: ([0-9a-f]{40})"
)


def _text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def _jobs(name: str) -> dict[str, list[str]]:
    return split_jobs(_text(name))


def _job_text(jobs: dict[str, list[str]], name: str) -> str:
    return "\n".join(jobs[name])


def _triggers(name: str) -> str:
    return _text(name).split("\non:\n", 1)[1].split("\npermissions:", 1)[0]


def test_ci_calls_shared_core_and_release_uses_shared_build():
    core = _job_text(_jobs("ci.yml"), "core")
    assert re.search(r"uses: si4ai/\.github/\.github/workflows/ci-core\.yml@[0-9a-f]{40}", core)
    assert "install_extra: test" in core
    assert 'python_version: "3.11"' in core
    assert "python_versions" in core and "3.11" in core and "3.13" in core
    assert "3.10" not in core
    # release.yml proves ci_gate already passed on the tag tree (release_build)
    # and reruns no tests, so ci.yml needs no workflow_call.
    release = _text("release.yml")
    assert "si4ai/.github/.github/workflows/release_build.yml@" in release
    assert "uses: ./.github/workflows/ci.yml" not in release


def test_all_workflows_use_one_shared_pin():
    pins = set()
    for path in sorted(WORKFLOWS.glob("*.yml")):
        for m in SHARED.finditer(path.read_text(encoding="utf-8")):
            pins.add(m.group(1) or m.group(2))
    assert len(pins) == 1, pins


def test_pr_text_is_separate_from_code_ci():
    ci = _triggers("ci.yml")
    pr = _triggers("pr_text.yml")
    assert "edited" not in ci
    assert "  pull_request:" in pr and "edited" in pr
    assert "  merge_group:" in pr
    assert "si4ai/.github/.github/workflows/pr_text.yml@" in _text("pr_text.yml")
    assert "pr_text.yml@" not in _text("ci.yml")


def test_daily_os_check_is_nonblocking_and_covers_supported_python():
    assert not (WORKFLOWS / "macos-check.yml").exists()
    triggers = _triggers("pytest-os.yml")
    assert "  schedule:" in triggers and "  workflow_dispatch:" in triggers
    assert not re.search(r"^  (push|pull_request|merge_group|workflow_call):", triggers, re.M)
    job = _job_text(_jobs("pytest-os.yml"), "pytest_os")
    assert "si4ai/.github/.github/workflows/pytest_os.yml@" in job
    assert "daily_os_check: true" in job
    for os_name in ("macos", "linux_arm64"):
        line = next(ln for ln in job.splitlines() if ln.strip().startswith("run_" + os_name + ":"))
        assert "github.event_name == 'schedule'" in line
    assert '["3.11", "3.12", "3.13"]' in job
    assert "pytest_os" not in _job_text(_jobs("ci.yml"), "ci_gate")


def test_blocking_ci_has_no_macos():
    for name, lines in _jobs("ci.yml").items():
        assert "macos" not in name.lower(), name
        assert not any("macos-" in line for line in lines if "runs-on:" in line), name


def test_custom_jobs_wait_for_pre_ci_and_follow_the_plan():
    jobs = _jobs("ci.yml")
    for name in set(jobs) - {"core", "ci_gate"}:
        job = _job_text(jobs, name)
        assert "needs: core" in job, name
        assert "needs.core.outputs.pre_ci_ok == 'true'" in job, name
        assert "needs.core.outputs.plan" in job and "'" + name + "'" in job, name
    gate = _job_text(jobs, "ci_gate")
    assert "needs.core.outputs.core_ok" in gate
    assert "gate_plan.py judge --caller" in gate


def test_windows_distribution_check_runs_only_on_folds_and_tags():
    gate = tomllib.loads((ROOT / "ci" / "gate.toml").read_text(encoding="utf-8"))
    assert "dist_check_windows" in gate["fold"]["jobs"]
    assert "dist_check_windows" in gate["tag"]
    for key in ("always", "flagged", "into_main"):
        assert "dist_check_windows" not in gate[key]


def test_rco_pin_is_preserved():
    job = _job_text(_jobs("ci.yml"), "rco")
    assert 'pip install "repo-context-optimizer==0.3.7"' in job
    assert "fetch-depth: 0" in job
    assert "path: .rco-src" not in job
