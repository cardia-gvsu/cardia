import numpy as np
import pytest
import torch

from cardia_ml import dino
from cardia_ml.colour import reflectance
from cardia_ml.config import SMOKE
from cardia_ml.data import ALIVE, BORDER, DEAD, NON_MUSCLE, NOT_TISSUE, load_study
from cardia_ml.features import pixel_features
from cardia_ml.metrics import by_heart, dice, percentages
from cardia_ml.models import Trees, sample_pixels
from cardia_ml.nested import CHANGES, Study
from cardia_ml.report import winner


@pytest.fixture(scope="module")
def study():
    return load_study()


def test_labels_reproduce_the_delivered_tracing_results(study):
    """Dead % per heart, as delivered with the tracings."""
    rows = [dict(heart=s.heart, weight_mg=s.weight_mg, t=percentages(s.truth)) for s in study]
    want = {"108": (4.9, 11.1), "109": (0.7, 3.3), "119": (6.2, 15.7), "129": (7.7, 13.7),
            "206": (54.7, 61.7), "207": (51.5, 61.1), "208": (40.9, 49.9), "210": (25.9, 33.3)}  # fmt: skip
    for h, w in want.items():
        r = [x for x in rows if x["heart"] == h]
        got = np.average([x["t"] for x in r], axis=0, weights=[x["weight_mg"] for x in r])
        assert got == pytest.approx(w, abs=0.06)


def test_percentages_and_dice():
    m = np.array([[DEAD, ALIVE, BORDER, ALIVE], [NOT_TISSUE, NON_MUSCLE, NOT_TISSUE, NOT_TISSUE]])
    assert percentages(m) == pytest.approx((25, 50))
    assert dice(m == DEAD, m == DEAD) == 1


def test_by_heart_weights_slices():
    base = dict(heart="1", dead_border=0, truth_dead=0, truth_dead_border=0)
    r = by_heart([base | dict(dead=10, weight_mg=1), base | dict(dead=20, weight_mg=3)])
    assert r["1"]["gap_dead"] == pytest.approx(17.5)


def test_paper_is_white_after_correction(study):
    s = study[0]
    paper = np.median(reflectance(s.rgb)[s.truth == NOT_TISSUE], 0)
    assert np.all(np.abs(paper - 1) < 0.15)


def test_features_are_finite(study):
    s = study[0]
    a, names = pixel_features(s.rgb)
    assert a.shape == (*s.truth.shape, len(names))
    assert np.isfinite(a).all()


def test_samples_are_repeatable(study):
    a, b, c = (sample_pixels(study[0], 500, k) for k in (0, 0, 1))
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


def test_gather_reads_patch_centres():
    grids = {str(s): np.random.default_rng(s).random((8 * s, 8 * s, 3)).astype(np.float16) for s in dino.VIEWS}
    f = dino.gather({k: np.ones_like(v) * 2 for k, v in grids.items()}, np.arange(9), np.arange(9))
    assert torch.allclose(f, torch.tensor(2.0, device=f.device))


def test_test_heart_never_reaches_training(study, tmp_path, monkeypatch):
    """The central rule: no pixel of a held-out heart is used to train the model that predicts it."""
    slices = [next(s for s in study if s.heart == h) for h in SMOKE.hearts]
    st = Study(slices, SMOKE, tmp_path)
    seen = []

    class Stub:
        def predict(self, x):
            return np.full((len(x), 5), 0.2)

    monkeypatch.setattr(Study, "pixels", lambda self, s: np.zeros((*s.truth.shape, 2), np.float32))
    monkeypatch.setattr(Study, "fit", lambda self, kind, setting, sl, seed: seen.append({s.heart for s in sl}) or Stub())
    st.inner("trees")
    pairs = [set(SMOKE.hearts) - s for s in seen]
    assert all(len(p) == 2 for p in pairs)
    for f in (tmp_path / "inner" / "trees").glob("*.npz"):
        held = set(f.name.split(".")[0].split("-"))
        assert {s.heart for s in slices if s.name in np.load(f).files} == held


def test_forest_probabilities_sum_to_one():
    rng = np.random.default_rng(0)
    y = np.eye(5, dtype=np.float32)[rng.integers(0, 4, 500)]
    for setting in SMOKE.trees_settings:
        p = Trees(setting, SMOKE, 0).fit(rng.random((500, 4)), y).predict(rng.random((20, 4)))
        assert p.shape == (20, 5)
        assert np.allclose(p.sum(1), 1)


def test_changed_photos_can_be_undone():
    x = np.random.default_rng(0).integers(0, 255, (6, 8, 3), np.uint8)
    for name in ("mirrored", "upside down"):
        change, undo = CHANGES[name]
        assert np.array_equal(undo(change(x)), x)


def test_winner_follows_the_plan():
    def s(gap, d):
        return dict(gap_dead=gap, dice_dead_infarct=d)

    assert winner(dict(trees=s(5, 0.9), dino=s(3, 0.7), average=s(4.5, 0.8))) == "dino"
    assert winner(dict(trees=s(3.8, 0.7), dino=s(3, 0.8), average=s(3.5, 0.9))) == "average"
    assert winner(dict(trees=s(3.8, 0.895), dino=s(3, 0.8), average=s(3.5, 0.9))) == "trees"
