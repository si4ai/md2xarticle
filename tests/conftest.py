from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _telemetry_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """keep the suite from writing the default telemetry file."""
    monkeypatch.setenv("AED_TELEMETRY_PATH", "off")

from md2xarticle.theme import load_builtin
from tests.helpers import FIXTURE_MD


@pytest.fixture(scope="session")
def soft_theme():
    return load_builtin("soft")


@pytest.fixture(scope="session")
def fixture_text() -> str:
    return FIXTURE_MD.read_text(encoding="utf-8")


# The skip budget hook: fails the run when more tests skip than expected.
from tests.skip_budget import pytest_sessionfinish  # noqa: E402,F401
