"""Behavior of ci/test_select.py against the real path map."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ci.test_select import KNOWN_JOBS, load_map, select_jobs  # noqa: E402

MAP = ROOT / "ci" / "test-select.toml"


def test_known_jobs_match_the_map():
    _rules, jobs = load_map(MAP)
    assert set(jobs) == set(KNOWN_JOBS)


def test_readme_and_docs_select_nothing():
    rules, _jobs = load_map(MAP)
    assert select_jobs(["README.md", "docs/RELEASE.md"], rules) == set()


def test_src_change_selects_pytest_package_offline():
    rules, _jobs = load_map(MAP)
    chosen = select_jobs(["src/md2xarticle/__init__.py"], rules)
    assert chosen == {"pytest_py311", "pack", "dist_check", "offline"}


def test_workflow_change_selects_actionlint():
    rules, _jobs = load_map(MAP)
    chosen = select_jobs([".github/workflows/pr_text.yml"], rules)
    assert "actionlint" in chosen
    assert "pytest_py311" in chosen
