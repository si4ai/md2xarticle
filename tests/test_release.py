"""The release workflow calls the shared release build and waits for the pass gate."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_YML = ROOT / ".github" / "workflows" / "release.yml"
RELEASE_BUILD = "si4ai/.github/.github/workflows/release_build.yml@556b96ddce5af859aaa845233f15ca4c65db5f35"


def test_tag_matches_the_built_version_in_the_shared_release_build():
    """the tag-vs-version check moved to the shared release_build.yml, which
    compares the wheel METADATA version with the tag (version_check metadata,
    the default). no ci.yml call reruns tests at the tag."""
    text = RELEASE_YML.read_text(encoding="utf-8")
    jobs = text.split("\njobs:\n", 1)[1]
    build = jobs.split("\n  build:\n", 1)[1].split("\n  pass_gate:\n", 1)[0]
    assert "uses: " + RELEASE_BUILD in build
    assert "dist_name: md2xarticle" in build
    assert "version_check:" not in build
    assert "ci_check: rerun" not in build
    assert "\n  ci:\n" not in jobs
    assert "uses: ./.github/workflows/ci.yml" not in text


def test_publish_waits_for_the_release_pass_gate():
    """no pypi publish without a validator pass at the tagged code (shared gate)."""
    text = RELEASE_YML.read_text(encoding="utf-8")
    gate = text.split("\n  pass_gate:\n", 1)[1].split("\n  publish_pypi:\n", 1)[0]
    publish = text.split("\n  publish_pypi:\n", 1)[1]
    assert "uses: si4ai/.github/.github/workflows/release_pass_gate.yml@" in gate
    assert "contents: read\n      statuses: read" in gate
    assert "github.event_name == 'push' && startsWith(github.ref, 'refs/tags/v')" in gate
    assert "needs: [build, pass_gate]" in publish
