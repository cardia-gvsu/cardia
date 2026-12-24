"""Generate the golden set (tests/golden/README.md): the 30 study slices through the engine exactly as the app runs them.

Writes reference/golden/ and the SHA-256 of its files in tests/golden/golden.sha256.

    cd engine && uv run python tests/make_golden.py
"""

import csv
import json
import platform
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "engine"))

from ttc_pipeline import PIPELINE_VERSION, Models, analyse_slice, parse_name, read_rgb
from ttc_pipeline.models import sha256_file

GOLDEN = REPO / "reference" / "golden"
HASHES = REPO / "engine" / "tests" / "golden" / "golden.sha256"
MASKS = ("tissue", "holes_removed", "a_dead", "a_border", "b_dead", "b_border", "c_dead")


def study_scans() -> dict[str, Path]:
    return {p.name: p for p in sorted((REPO / "data").rglob("*IS*mg.tif"))}


def analyse(path, models: Models):
    """One slice as the app analyses it: (row of numbers, {mask name: bool array})."""
    sa = analyse_slice(read_rgb(path), Path(path).name, models)
    masks = sa.masks()
    return sa.numbers(), {k: masks[k] for k in MASKS}


def main():
    scans = study_scans()
    if len(scans) != 30:
        sys.exit(f"expected the 30 study scans in data/, found {len(scans)}")
    models = Models.load()
    (GOLDEN / "masks").mkdir(parents=True, exist_ok=True)
    rows = []
    for name, path in scans.items():
        numbers, masks = analyse(path, models)
        heart, weight = parse_name(name)
        rows.append({"file": name, "heart": heart, "weight_mg": weight, "image_sha256": sha256_file(path), **numbers})
        for k, m in masks.items():
            Image.fromarray((m * 255).astype(np.uint8)).save(GOLDEN / "masks" / f"{name[:-4]}_{k}.png")
    with open(GOLDEN / "per_slice.csv", "w", newline="") as f:
        w = csv.DictWriter(f, rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows([{k: f"{v:.10g}" if isinstance(v, float) else v for k, v in r.items()} for r in rows])
    meta = {
        "pipeline_version": PIPELINE_VERSION,
        "models_manifest_sha256": models.manifest_sha256,
        "platform": f"{platform.system()}-{platform.machine()}",
        "python": platform.python_version(),
        "numpy": np.__version__,
    }
    (GOLDEN / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    files = sorted(p for p in GOLDEN.rglob("*") if p.is_file())
    HASHES.write_text("".join(f"{sha256_file(p)}  {p.relative_to(GOLDEN)}\n" for p in files))
    print(f"Wrote {len(rows)} slices, {len(files)} files to {GOLDEN}")


if __name__ == "__main__":
    main()
