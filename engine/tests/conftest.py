"""Shared test fixtures. The study scans, tracings and golden set are in git; the U-Net is downloaded once (98 MB)."""

from pathlib import Path

import pytest
from make_golden import study_scans

from ttc_pipeline import ModelFileError, Models


@pytest.fixture(scope="session")
def scans() -> dict[str, Path]:
    found = study_scans()
    assert len(found) == 30, "run scripts/check_data.py"
    return found


@pytest.fixture(scope="session")
def models() -> Models:
    try:
        return Models.load()
    except ModelFileError as e:
        if "Could not download" in str(e):
            pytest.fail(f"the U-Net's file is needed: {e}")
        raise
