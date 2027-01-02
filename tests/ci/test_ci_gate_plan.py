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
ALWAYS = {"reuse", "hygiene", "hidden_code"}
FULL = {
    "pytest_py311", "pytest_py313", "pytest_windows", "pack",
    "codeql_python", "codeql_actions", "actionlint", "offline", "dist_check",
}
CUSTOM = {"offline", "rco", "dist_check", "dist_check_windows"}


def plan(event, base="", head="", mq_base="", files=(), ref=""):
    env = {
        "EVENT_NAME": event, "PR_BASE_REF": base, "PR_HEAD_REF": head,
        "MQ_BASE_REF": mq_base, "GITHUB_REF": ref,
    }
    flags = gate_plan.select_for_changes(list(files), ROOT)["flags"] if files else {}
    return set(gate_plan.plan(flags, env, CFG, core_matrix=True))


def test_pull_request_into_a_release_branch_skips_windows_and_full():
    assert plan("pull_request", "release/0.3", "card/x") == ALWAYS | {"rco"}
    got = plan("pull_request", "release/0.3", "card/x", files=["src/md2xarticle/__init__.py"])
    assert "pytest_py311" in got
    assert not got & {"pytest", "pytest_py313", "pytest_windows"}


def test_dependency_change_adds_python_313():
    got = plan("pull_request", "release/0.3", "card/x", files=["pyproject.toml"])
    assert {"pytest_py311", "pytest_py313"} <= got
    assert "pytest" not in got


def test_changes_into_main_run_full_suite_and_validator():
    assert plan("pull_request", "main", "card/x") == ALWAYS | FULL | {"rco", "validator"}


def test_release_fold_into_main_adds_windows_distribution_check():
    assert plan("pull_request", "main", "release/0.1.4") == ALWAYS | FULL | {
        "rco", "dist_check_windows", "validator"
    }


def test_queue_run_follows_its_base_branch():
    assert plan("merge_group", mq_base="refs/heads/release/0.3") == ALWAYS
    assert plan("merge_group", mq_base="refs/heads/main") == ALWAYS | FULL | {"validator"}


def test_push_to_main_dispatch_and_tag():
    assert plan("push", ref="refs/heads/main") == ALWAYS | FULL | {"rco", "validator"}
    assert plan("workflow_dispatch") == ALWAYS | FULL
    assert plan("push", ref="refs/tags/v0.3.0") == ALWAYS | FULL | {"rco", "dist_check_windows"}


def test_no_unsupported_python_or_blocking_macos():
    events = [
        ("pull_request", "release/0.3", "card/x"),
        ("pull_request", "main", "card/x"),
        ("pull_request", "main", "release/0.3"),
        ("merge_group",),
        ("push",),
        ("workflow_dispatch",),
    ]
    for ev in events:
        for files in ([], ["pyproject.toml"], ["src/md2xarticle/__init__.py"]):
            got = plan(*ev, files=files)
            assert not got & {"pytest", "pytest_macos", "pytest_linux_arm64", "pr_text"}, (ev, got)


def test_ci_gate_needs_every_other_job_and_no_job_is_unplanned():
    gate = "\n".join(JOBS["ci_gate"])
    needs = set(re.findall(r"^\s+- ([a-z_]+)$", gate.split("if:")[0], re.M))
    assert needs == set(JOBS) - {"ci_gate"}
    assert set(JOBS) == {"core", "ci_gate"} | CUSTOM
    assert "if: always()" in gate


def test_every_planned_job_is_in_the_config():
    named = set(CFG["always"]) | set(CFG["flagged"]) | set(CFG["into_main"])
    named |= set(CFG["fold"]["jobs"]) | set(CFG["tag"])
    for jobs in CFG["event_jobs"].values():
        named |= set(jobs)
    assert named == ALWAYS | FULL | CUSTOM | {"validator"}


def test_judge_cases():
    ok = {"select": {"result": "success"}, "a": {"result": "success"}, "b": {"result": "skipped"}}
    assert gate_plan.judge(ok, ["a"]) == []
    assert gate_plan.judge({**ok, "a": {"result": "failure"}}, ["a"])
    assert gate_plan.judge({**ok, "a": {"result": "cancelled"}}, ["a"])
    assert gate_plan.judge({**ok, "b": {"result": "success"}}, ["a"])
    assert gate_plan.judge({**ok, "select": {"result": "failure"}}, None)


def test_caller_gate_fails_closed_when_core_fails():
    needs = {"core": {"result": "failure"}, "offline": {"result": "skipped"}}
    assert gate_plan.judge_caller(needs, ["offline"], "false")
    needs = {"core": {"result": "success"}, "offline": {"result": "success"}}
    assert gate_plan.judge_caller(needs, ["offline"], "true") == []
