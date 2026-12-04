"""Shared test helpers (synthetic tiles, fake servers) live in tests/unit; make them importable everywhere."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent / "unit"))


@pytest.fixture(scope="session", autouse=True)
def _leavitt_lock_in_tmp(tmp_path_factory):
    """No test reads the repository's frozen test-split lock.

    `leavitt.LOCK_PATH` is relative to the working directory, so a test that builds a synthetic set would
    otherwise be checked against the real frozen split and fail. Session scope, so module-scoped fixtures that
    build a set are covered too. Tests that freeze a split point the path elsewhere themselves, which overrides this.
    """
    from computers.bench import leavitt

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(leavitt, "LOCK_PATH", tmp_path_factory.mktemp("no-repo-lock") / "leavitt-test-split.lock.json")
        yield
