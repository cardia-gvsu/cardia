"""Method B "DBSCAN + RF" (ttc_pipeline/method_b.py, training/method_b.py, training/export_method_b.py)."""

import numpy as np
import pytest

import training.method_a as ma
import training.method_b as mb
from training.export_method_b import NOTEBOOK_BEST
from training.method_b import DEAD, ENSEMBLE_SEEDS, IGN, LIVE, DBSCANTuned, seeded, tune_dbscan
from ttc_pipeline import ModelFileError, load_dbscan_forest
from ttc_pipeline.method_a import FEATURE_NAMES, UNSURE, apply_cut, summarise_a
from ttc_pipeline.method_b import method_b
from ttc_pipeline.models import read_manifest


@pytest.fixture(scope="module")
def model():
    try:
        return load_dbscan_forest()
    except ModelFileError as e:
        pytest.skip(f"no frozen Method B model: {e}")


def test_the_frozen_model_is_the_ten_seed_ensemble(model):
    """Model 2.0.0: one forest per seed in ENSEMBLE_SEEDS, each with its own DBSCAN settings, tuned and trained on
    the engine's tissue masks (training/export_method_b.py)."""
    info = model.info
    assert info["model_version"] == "2.0.0"
    assert info["features"] == FEATURE_NAMES and info["dead_class"] == 1
    assert [m["seed"] for m in info["members"]] == list(ENSEMBLE_SEEDS) == info["ensemble"]["seeds"]
    assert [seed for seed, _, _ in model.members] == list(ENSEMBLE_SEEDS)
    manifest = read_manifest()["files"]
    assert "dbscan_rf/dbscan_rf.joblib" not in manifest  # model 1.0.0's single forest is gone
    for m in info["members"]:
        assert manifest[m["file"]]["sha256"] == m["sha256"]
        roles = [g["role"] for g in m["dbscan"]["groups_found"]]
        assert set(roles) <= {"dead", "alive", "unlabelled"} and "dead" in roles and "alive" in roles
        if m["settings"]["mode"] == "extremes":  # only the palest and the reddest group are labelled
            assert roles.count("dead") == 1 and roles.count("alive") == 1
        elif m["settings"]["mode"] == "split":  # every group is labelled, by its side of the paleness midpoint
            assert "unlabelled" not in roles
        assert 0 < m["cut"] < 1 and m["cut"] == m["settings"]["cut"]
    assert info["forest"]["n_estimators"] == 150 and info["forest"]["min_samples_leaf"] == 10
    held_out = info["leave_one_heart_out"]
    assert set(held_out) == {"108", "109", "119", "129", "206", "207", "208", "210"}
    assert all(list(v) == [str(s) for s in ENSEMBLE_SEEDS] for v in held_out.values())


def test_the_ensemble_is_the_mean_of_its_members(model):
    """p = mean over members of each forest's probability mapped by its own cut; bit-identical on a second call."""
    rng = np.random.default_rng(2)
    X = rng.normal(size=(500, len(FEATURE_NAMES))).astype(np.float32)
    want = np.mean([apply_cut(rf.predict_proba(X)[:, list(rf.classes_).index(1)], cut) for _, rf, cut in model.members],
                   axis=0)  # fmt: skip
    p = model.dead_probability(X)
    assert np.allclose(p, want, atol=1e-6) and np.array_equal(p, model.dead_probability(X))


def test_method_b_reads_slices_as_method_a_does(model):
    """Same summary as Method A: dead at p >= 0.5, unsure 0.35 < p < 0.65, on the same tissue."""
    rng = np.random.default_rng(0)
    tissue = np.zeros((40, 40), bool)
    tissue[5:35, 5:35] = True
    features = rng.normal(size=(int(tissue.sum()), len(FEATURE_NAMES))).astype(np.float32)
    b = method_b(None, tissue, np.zeros_like(tissue), model, features)
    want = summarise_a(model.dead_probability(features), tissue, np.zeros_like(tissue))
    assert b.dead_pct == want.dead_pct and np.array_equal(b.dead, want.dead)
    assert np.isnan(b.p[~tissue]).all() and ((b.p[tissue] >= 0) & (b.p[tissue] <= 1)).all()
    assert b.unsure_pct == pytest.approx(100 * float(((b.p > UNSURE[0]) & (b.p < UNSURE[1]))[tissue].mean()))


def test_the_palest_dense_group_teaches_dead_and_the_reddest_alive():
    """Two dense colour crowds (L*, a*, b*): cream and red. DBSCAN finds them; the labeller names them."""
    rng = np.random.default_rng(1)
    cream = rng.normal([85, 6, 19], 0.6, size=(3000, 3))
    red = rng.normal([50, 32, 20], 0.6, size=(3000, 3))
    X = np.vstack([cream, red]).astype(np.float32)
    L = DBSCANTuned(**{**NOTEBOOK_BEST, "q": 10}).fit(X)
    assert L.ok and L.n_groups == 2
    y = L.label(np.array([[85, 6, 19], [50, 32, 20], [67.5, 19, 19.5]], np.float32))
    assert y[0] == DEAD and y[1] == LIVE and y[2] == IGN  # halfway between: no example (margin 0.6)


def test_seeded_switches_every_seed_and_restores_them():
    before = (
        mb.SEED,
        ma.SEED,
        mb.pooled_colours.__defaults__,
        ma.pooled_colours.__defaults__,
        mb.RF_SETTINGS["random_state"],
    )
    with seeded(7):
        assert (mb.SEED, ma.SEED, mb.RF_SETTINGS["random_state"]) == (7, 7, 7)
        assert mb.pooled_colours.__defaults__ == ma.pooled_colours.__defaults__ == (7,)
    after = (
        mb.SEED,
        ma.SEED,
        mb.pooled_colours.__defaults__,
        ma.pooled_colours.__defaults__,
        mb.RF_SETTINGS["random_state"],
    )
    assert after == before == (42, 42, (42,), (42,), 42)


def _synthetic_slices(n_slices=4, n=1500):
    """Two dense colour crowds (pale = dead, red = alive) at every colour scale, plus scattered pixels."""
    rng = np.random.default_rng(0)
    feats, ys, hearts = [], [], []
    for i in range(n_slices):
        dead = rng.random(n) < 0.4
        noise = rng.random(n) < 0.15
        X = rng.normal(0, 1, (n, len(FEATURE_NAMES))).astype(np.float32)
        for k, name in enumerate(FEATURE_NAMES):
            c = name.split("_")[0]
            if c in ("L", "a", "b") and (name in ("L", "a", "b") or "_s" in name):
                mu = {"L": (85, 45), "a": (5, 35), "b": (20, 15)}[c]
                X[:, k] = np.where(dead, mu[0], mu[1]) + rng.normal(0, 1.5, n)
                X[noise, k] = rng.uniform(0, 100, noise.sum())
        feats.append(X)
        ys.append(dead)
        hearts.append(str(i // 2))
    return feats, ys, hearts


def test_scoring_only_where_ref1_exists_changes_nothing_when_it_exists_everywhere():
    feats, ys, hearts = _synthetic_slices()
    train = [0, 1, 2]
    plain = tune_dbscan(feats, ys, hearts, train, log=lambda _: None)["best"]
    every = tune_dbscan(feats, ys, hearts, train, log=lambda _: None, y_ok=[np.ones(len(y), bool) for y in ys])["best"]
    assert plain is not None and plain == every
