"""The engine reproduces the golden set (tests/golden/README.md): every slice within 0.1 pp and IoU >= 0.99 on every mask.

Not bit-exact, because onnxruntime and OpenCV pick instructions by CPU, which moves the last digits.
"""

import csv
import json

import numpy as np
import pytest
from make_golden import GOLDEN, HASHES, MASKS, analyse
from PIL import Image

from ttc_pipeline import PIPELINE_VERSION
from ttc_pipeline.models import MANIFEST, MODELS_DIR, sha256_file


@pytest.fixture(scope="module")
def golden():
    with open(GOLDEN / "per_slice.csv", newline="") as f:
        return {r["file"]: r for r in csv.DictReader(f)}


def test_the_golden_files_are_the_listed_ones():
    listed = dict(reversed(line.split(None, 1)) for line in HASHES.read_text().splitlines())
    assert set(listed) == {str(p.relative_to(GOLDEN)) for p in GOLDEN.rglob("*") if p.is_file()}
    for rel, sha in listed.items():
        assert sha256_file(GOLDEN / rel) == sha, f"reference/golden/{rel} differs from tests/golden/golden.sha256"


def test_the_golden_set_matches_this_engine_version():
    meta = json.loads((GOLDEN / "meta.json").read_text())
    assert meta["pipeline_version"] == PIPELINE_VERSION, "pipeline version changed: regenerate the golden set"
    assert meta["models_manifest_sha256"] == sha256_file(MODELS_DIR / MANIFEST), "model files changed: regenerate it"


def test_the_engine_reproduces_the_golden_set(golden, scans, models):
    for name, path in scans.items():
        row, masks = analyse(path, models)
        want = golden[name]
        assert row["qc_flags"] == want["qc_flags"], name
        for col in (c for c in want if c.endswith("_pct")):
            assert abs(row[col] - float(want[col])) <= 0.1, (name, col)
        for k in MASKS:
            ref = np.asarray(Image.open(GOLDEN / "masks" / f"{name[:-4]}_{k}.png")) > 0
            different, either = (masks[k] ^ ref).sum(), (masks[k] | ref).sum()
            assert different <= max(0.01 * either, 20), (name, k)
