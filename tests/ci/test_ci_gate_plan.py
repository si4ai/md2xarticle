"""The ci.yml plan and gate: which jobs each event plans, and what ci_gate judges."""

from pathlib import Path
import importlib.util
import os
import re
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

from test_readme_sync import split_jobs  # noqa: E402

import pytest  # noqa: E402

# The planner and judge are si4ai/.github tools/gate_plan.py at the pin in
# ci.yml. Clone si4ai/.github into .si4ai-github at that pin (or point
# SI4AI_GITHUB at a clone outside the tree, as CI does) to run these;
# without it they skip.
SHARED = Path(os.environ.get("SI4AI_GITHUB") or ROOT / ".si4ai-github") / "tools" / "gate_plan.py"
if not SHARED.is_file():
    pytest.skip("si4ai/.github tools not checked out at .si4ai-github", allow_module_level=True)
sys.path.insert(0, str(SHARED.parent))
spec = importlib.util.spec_from_file_location("gate_plan", SHARED)
gate_plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate_plan)

CFG = tomllib.loads((ROOT / "ci" / "gate.toml").read_text(encoding="utf-8"))
CI = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
JOBS = split_jobs(CI)
ALWAYS = {"hygiene", "role_trailer_report", "pytest", "package", "actionlint", "offline", "hidden_code", "codeql", "pack"}


def plan(event, base="", head="", mq_base=""):
    env = {"EVENT_NAME": event, "PR_BASE_REF": base, "PR_HEAD_REF": head, "MQ_BASE_REF": mq_base}
    return set(gate_plan.plan({}, env, CFG))


def test_pull_request_into_a_release_branch_skips_windows_and_full():
    assert plan("pull_request", "release/0.3", "card/x") == ALWAYS | {"pr_text", "rco"}


def test_pull_request_into_main_adds_the_validator_pass_but_no_os_jobs():
    assert plan("pull_request", "main", "card/x") == ALWAYS | {"pr_text", "rco", "validator_pass"}


def test_release_fold_into_main_adds_windows_and_package_macos():
    assert plan("pull_request", "main", "release/0.1.4") == ALWAYS | {"pr_text", "rco", "pytest_windows", "package_windows", "package_macos", "pytest_full", "validator_pass"}


def test_release_pull_request_into_main_adds_the_full_suite():
    assert "pytest_full" in plan("pull_request", "main", "release/0.3")
    assert "pytest_full" not in plan("pull_request", "main", "card/x")


def test_queue_run_follows_its_base_branch():
    assert plan("merge_group", mq_base="refs/heads/release/0.3") == ALWAYS
    assert plan("merge_group", mq_base="refs/heads/main") == ALWAYS | {"validator_pass"}


def test_push_to_main_and_dispatch():
    assert plan("push") == ALWAYS | {"pytest_full", "rco"}
    assert plan("workflow_dispatch") == ALWAYS | {"pytest_full"}


def test_ci_gate_needs_every_other_job_and_no_job_is_unplanned():
    gate = "\n".join(JOBS["ci_gate"])
    needs = set(re.findall(r"^\s+- ([a-z_]+)$", gate.split("if:")[0], re.M))
    assert needs == set(JOBS) - {"ci_gate"}
    known = ALWAYS | {"pr_text", "rco", "pytest_windows", "package_windows", "pytest_macos", "package_macos", "pytest_full", "validator_pass"}
    assert set(JOBS) - {"select", "ci_gate"} == known
    assert "if: always()" in gate


def test_every_planned_job_is_in_the_config():
    named = set(CFG["always"]) | set(CFG["into_main"]) | set(CFG["fold"].get("jobs", ())) | ({CFG["fold"]["job"]} if "job" in CFG["fold"] else set())
    for jobs in CFG["event_jobs"].values():
        named |= set(jobs)
    named |= set(CFG.get("tag", []))
    # pytest_macos stays in ci.yml, unplanned, until hosted macos runners are reliable.
    assert named == set(JOBS) - {"select", "ci_gate", "pytest_macos"}


def test_pytest_macos_is_not_planned_anywhere():
    lists = [CFG.get(k, []) for k in ("always", "flagged", "into_main", "tag")]
    lists += list(CFG.get("event_jobs", {}).values())
    lists.append(CFG["fold"].get("jobs", [CFG["fold"].get("job")]))
    for jobs in lists:
        assert "pytest_macos" not in jobs
    for ev in (("pull_request", "main", "card/x"), ("pull_request", "main", "release/0.1.4"),
               ("merge_group",), ("push",), ("workflow_dispatch",)):
        assert "pytest_macos" not in plan(*ev), ev


def test_plan_gated_jobs_read_the_plan():
    for name in ("pytest_windows", "package_windows", "package_macos", "pytest_full", "rco", "pr_text"):
        job = "\n".join(JOBS[name])
        assert f"'{name}'" in job and "needs.select.outputs.plan" in job, name


def test_required_non_matrix_jobs_still_run_when_select_fails():
    """A skipped required check counts as passing."""
    for name in ("package_windows", "package_macos", "rco", "pr_text"):
        assert "needs.select.result != 'success'" in "\n".join(JOBS[name]), name


def test_judge_cases():
    ok = {"select": {"result": "success"}, "a": {"result": "success"}, "b": {"result": "skipped"}}
    assert gate_plan.judge(ok, ["a"]) == []
    assert gate_plan.judge({**ok, "a": {"result": "failure"}}, ["a"])
    assert gate_plan.judge({**ok, "a": {"result": "cancelled"}}, ["a"])
    assert gate_plan.judge({**ok, "b": {"result": "success"}}, ["a"])
    assert gate_plan.judge({**ok, "select": {"result": "failure"}}, None)


def test_windows_check_names_are_unchanged():
    assert "name: pytest (windows-latest, 3.12)" in CI
    assert "name: pytest (macos-latest, 3.12)" in CI
    assert "name: package (windows-latest, 3.11)" in CI
