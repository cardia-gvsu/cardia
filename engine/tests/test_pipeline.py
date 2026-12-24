"""The analysis itself: model files, class maps, large photos, and agreement with the models as trained in ml/."""

import csv
import json
import shutil
from pathlib import Path

import cv2
import numpy as np
import pytest
from make_golden import GOLDEN, REPO

from ttc_pipeline import ColourRule, ModelFileError, ModelFiles, analyse_slice, parse_name, read_rgb
from ttc_pipeline.analysis import MAX_PIXELS, MethodMap
from ttc_pipeline.classes import ALIVE, BORDER, DEAD, NON_MUSCLE, NOT_TISSUE, K
from ttc_pipeline.colour import reflectance
from ttc_pipeline.models import MODELS_DIR, RULE, read_manifest, verified_path

ML = REPO / "ml"


@pytest.mark.parametrize("name", ["colour.py", "features.py"])
def test_the_engine_computes_inputs_exactly_as_in_training(name):
    """The models only work on the inputs they were trained on, so these two files are the same in both places."""
    assert (REPO / "engine/ttc_pipeline" / name).read_text() == (ML / "cardia_ml" / name).read_text()


def test_the_converted_network_gives_the_trained_networks_numbers():
    """ml/final/unet-v2.json was written by PyTorch on the GPU that trained the model."""
    trained = json.loads((ML / "final/unet-v2.json").read_text())["dead_and_dead_border"]
    with open(GOLDEN / "per_slice.csv", newline="") as f:
        rows = {r["file"].removesuffix(".tif"): r for r in csv.DictReader(f)}
    for name, (dead, dead_border) in trained.items():
        got = float(rows[name]["a_dead_pct"])
        assert got == pytest.approx(dead, abs=0.1)
        assert got + float(rows[name]["a_border_pct"]) == pytest.approx(dead_border, abs=0.1)


def _map(classes, p=0.9):
    prob = np.full((*classes.shape, K), (1 - p) / (K - 1), np.float32)
    np.put_along_axis(prob, classes[..., None], p, -1)
    return MethodMap.from_probabilities(prob)


def test_percentages_are_of_muscle_only():
    m = np.full((40, 40), NOT_TISSUE)
    m[5:15, 5:35], m[15:20, 5:35], m[20:25, 5:35], m[25:35, 5:35] = ALIVE, DEAD, BORDER, NON_MUSCLE
    got = _map(m)
    assert (got.dead_pct, got.border_pct, got.muscle_px) == (25.0, 25.0, 600)
    assert got.unsure_pct == 0 and not got.many_unsure
    assert _map(m, p=0.5).many_unsure


def test_a_photo_without_tissue_has_no_numbers():
    empty = _map(np.full((40, 40), NOT_TISSUE))
    assert np.isnan(empty.dead_pct) and np.isnan(empty.unsure_pct) and not empty.many_unsure


def test_a_shadow_hardly_moves_the_colour_rule(scans):
    rgb = read_rgb(scans["206IS112mg.tif"])
    light = np.linspace(1, 0.6, rgb.shape[1])[None, :, None]
    shaded = ((rgb / 255.0) ** 2.2 * light) ** (1 / 2.2) * 255
    rule = ColourRule.load()
    a, b = (_share(rule.classes(reflectance(x))[0]) for x in (rgb, shaded.astype(np.uint8)))
    assert a == pytest.approx(b, abs=3)


def _share(m):
    return 100 * (m == DEAD).sum() / np.isin(m, (ALIVE, DEAD)).sum()


def test_a_large_photo_is_measured_at_the_study_size(scans, models):
    rgb = read_rgb(scans["206IS112mg.tif"])
    big = cv2.resize(rgb, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    assert big.shape[0] * big.shape[1] > MAX_PIXELS
    small, large = (analyse_slice(x, "x.tif", models) for x in (rgb, big))
    assert large.a.classes.shape == big.shape[:2] == large.corrected.shape[:2]
    assert large.a.dead_pct == pytest.approx(small.a.dead_pct, abs=5)
    assert "unvalidated_input" in large.qc_flags and "unvalidated_input" not in small.qc_flags


def _copy(tmp_path) -> Path:
    for name in ("manifest.json", RULE):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        shutil.copy(MODELS_DIR / name, tmp_path / name)
    return tmp_path


def test_a_changed_or_unlisted_model_file_is_refused(tmp_path):
    folder = _copy(tmp_path)
    assert ColourRule.load(folder).dead > 0
    (folder / RULE).write_text((folder / RULE).read_text() + " ")
    with pytest.raises(ModelFileError, match="Refusing"):
        ColourRule.load(folder)
    with pytest.raises(ModelFileError, match="not listed"):
        verified_path("other.json", folder)


def test_a_missing_model_file_is_downloaded_and_checked(tmp_path):
    folder = _copy(tmp_path / "models") if (tmp_path / "models").mkdir() is None else None
    source = tmp_path / "served.json"
    shutil.move(folder / RULE, source)
    manifest = read_manifest(folder)
    manifest["files"] = {RULE: manifest["files"][RULE] | {"url": source.as_uri()}}
    (folder / "manifest.json").write_text(json.dumps(manifest))
    assert ModelFiles.check(folder).rule.tint == 35
    (folder / RULE).unlink()
    source.write_text("something else")
    with pytest.raises(ModelFileError, match="Refusing"):
        verified_path(RULE, folder)
    (folder / RULE).unlink()
    source.unlink()
    with pytest.raises(ModelFileError, match="Could not download"):
        verified_path(RULE, folder)


def test_names():
    assert parse_name("206IS89.5mg.tif") == ("206", 89.5)
    assert parse_name("photo.jpg") == ("photo", None)
