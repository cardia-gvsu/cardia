"""Train and freeze Method B "DBSCAN + RF", model 2.0.0: an ensemble of 10 forests (training/method_b.py).

For each seed in ENSEMBLE_SEEDS (42, 1, ..., 9):
1. DBSCAN's settings are tuned on all 8 hearts with the notebook's two-stage search (tune_dbscan), on the
   engine's own tissue masks: DBSCAN pools colours from the same pixels the forest is then trained on, and Ref-1
   scores a setting only where it has a label (inside its own mask);
2. a forest (150 trees) is trained on DBSCAN's labels from all 8 hearts and frozen in
   models/dbscan_rf/dbscan_rf_seed<seed>.joblib.
The app averages the 10 forests' dead probabilities (ttc_pipeline/method_b.py).

For the scorecard's held-out check, the settings are also tuned without each heart, for every seed
(10 seeds x 8 hearts), and stored in dbscan_rf.json as leave_one_heart_out[heart][seed].

Why 2.0.0 (2026-11-27, paper_experiments/): model 1.0.0 was one forest whose settings were tuned on the
notebook's tissue masks but trained on the engine's. With other seeds that mismatch left DBSCAN without usable
groups in 12 of 80 held-out folds, and a single forest's heart result moved by 2-10 points from seed to seed.
Tuning and training on the same masks removed the failures; averaging 10 seeds steadied the result and brought
it closer to Ref-1.

    cd engine && uv run python -m training.export_method_b --workers 3          # about 1-1.5 hours on 24 threads
    cd engine && uv run python -m training.export_method_b --smoke              # 3-5 min check, writes nothing here
    # --check-against <paper_experiments/outputs_same_mask/summary/dbscan_settings_per_seed.csv>
    #   compares the held-out settings with that run's, which used the same procedure
"""

import argparse
import datetime
import os
import tempfile
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from ttc_pipeline import PIPELINE_VERSION, HoleModel, normalise_lighting, parse_name, read_rgb, run_front_end
from ttc_pipeline.method_a import FEATURE_NAMES, pixel_features
from ttc_pipeline.method_b import DBSCAN_RF_JSON, DBSCAN_RF_MEMBER
from ttc_pipeline.models import MANIFEST, MODELS_DIR, read_manifest, sha256_file

from . import method_b as mb
from .export_method_a import canonical_forest
from .manifest import DESCRIPTION, update_manifest, write_json
from .method_b import DEAD, ENSEMBLE_SEEDS, LIVE, fit_dbscan_rf, seeded, tune_dbscan
from .scorecard import ref1
from .study import study_scans

MODEL_VERSION = "2.0.0"
OLD_SINGLE_FOREST = "dbscan_rf/dbscan_rf.joblib"  # model 1.0.0's file, removed by this export
NOTEBOOK_BEST = {  # the notebook's own winning settings (model 1.0.0; kept for the tests and the record)
    "space": "s1",
    "q": 2,
    "ms": 40,
    "mode": "extremes",
    "base": "centre",
    "rule": "margin",
    "val": 0.6,
    "cut": 0.5,
}
SETTING_KEYS = ["space", "q", "ms", "mode", "base", "rule", "val", "cut"]


def notebook_study():
    """Per slice, in study order: the 22 features on the notebook's tissue, Ref-1 dead on those pixels, heart.
    (How model 1.0.0 was tuned; kept for comparison.)"""
    features, y_ref, hearts = [], [], []
    for name, path in study_scans().items():
        rgb = read_rgb(path)
        norm, _ = normalise_lighting(rgb)
        tissue, dead = ref1(rgb, name)
        features.append(pixel_features(norm, tissue))
        y_ref.append(dead[tissue])
        hearts.append(parse_name(name)[0])
    return features, y_ref, hearts


def engine_study(hole_model=None):
    """Per slice, in study order: the 22 features on the ENGINE's tissue (what the app sees), Ref-1 dead on those
    pixels, where Ref-1 has a label (inside its own mask), and the heart."""
    hole_model = hole_model or HoleModel.load()
    features, y_ref, y_ok, hearts = [], [], [], []
    for name, path in study_scans().items():
        rgb = read_rgb(path)
        fe = run_front_end(rgb, hole_model)
        ref_tissue, ref_dead = ref1(rgb, name)
        features.append(pixel_features(fe.norm, fe.tissue))
        y_ref.append(ref_dead[fe.tissue])
        y_ok.append(ref_tissue[fe.tissue])
        hearts.append(parse_name(name)[0])
    return features, y_ref, y_ok, hearts


_STUDY = None  # set before the worker processes fork, so they share it


def _tune_seed(args):
    """All tunings for one seed: on all 8 hearts, and (unless skipped) without each heart in turn."""
    seed, held_out = args
    features, y_ref, y_ok, hearts = _STUDY
    every = list(range(len(features)))
    t0 = time.time()
    with seeded(seed):
        best = tune_dbscan(features, y_ref, hearts, every, log=lambda _: None, y_ok=y_ok)["best"]
        loho = {}
        if held_out:
            for h in sorted(set(hearts)):
                train = [i for i in every if hearts[i] != h]
                loho[h] = tune_dbscan(features, y_ref, hearts, train, log=lambda _: None, y_ok=y_ok)["best"]
    print(f"  seed {seed}: tuned in {(time.time() - t0) / 60:.1f} min", flush=True)
    return seed, best, loho


def _remove_from_manifest(rel, models_dir):
    m = read_manifest(models_dir)
    if m["files"].pop(rel, None) is not None:
        write_json(models_dir / MANIFEST, {"description": DESCRIPTION, "files": dict(sorted(m["files"].items()))})
    (models_dir / rel).unlink(missing_ok=True)


def check_held_out(loho, path):
    """Compare the held-out settings with an earlier run of the same procedure (paper_experiments)."""
    old = pd.read_csv(path, dtype={"heart": str})
    same, diff = 0, []
    for _, r in old.iterrows():
        seed, h = int(r["seed"]), str(r["heart"])
        if seed not in loho or h not in loho[seed]:
            continue
        want = {
            k: (int(r[k]) if k in ("q", "ms") else float(r[k]) if k in ("val", "cut") else r[k]) for k in SETTING_KEYS
        }
        if loho[seed][h] == want:
            same += 1
        else:
            diff.append((seed, h))
    print(
        f"Held-out settings vs {Path(path).name}: {same} identical, {len(diff)} different"
        + (f": {diff}" if diff else "")
    )
    return not diff


def main(argv=None):
    global _STUDY
    ap = argparse.ArgumentParser(description="Train and freeze Method B 2.0.0 (10-forest ensemble).")
    ap.add_argument("--workers", type=int, default=3, help="seeds tuned in parallel (each needs ~2-3 GB of RAM)")
    ap.add_argument("--smoke", action="store_true", help="seed 42 only, no held-out tuning, into a temporary folder")
    ap.add_argument("--no-held-out", action="store_true", help="skip the 80 held-out tunings (scorecard needs them)")
    ap.add_argument("--check-against", type=Path, help="dbscan_settings_per_seed.csv of an earlier run to compare")
    ap.add_argument("--models-dir", type=Path, default=MODELS_DIR)
    args = ap.parse_args(argv)
    models_dir = Path(tempfile.mkdtemp(prefix="method_b_smoke_")) if args.smoke else args.models_dir
    seeds = [42] if args.smoke else list(ENSEMBLE_SEEDS)
    held_out = not (args.smoke or args.no_held_out)

    t0 = time.time()
    print("Reading the 30 study slices with the engine's front end...", flush=True)
    _STUDY = engine_study()
    features, _, _, hearts = _STUDY
    every = list(range(len(features)))
    print(f"  {len(features)} slices from {len(set(hearts))} hearts in {time.time() - t0:.0f} s", flush=True)

    workers = 1 if args.smoke else max(1, min(args.workers, len(seeds)))
    mb.RF_SETTINGS["n_jobs"] = max(1, (os.cpu_count() or 2) // workers)  # speed only; results do not depend on it
    jobs = [(s, held_out) for s in seeds]
    print(
        f"Tuning {len(seeds)} seed(s), {workers} in parallel{' (with held-out tuning)' if held_out else ''}...",
        flush=True,
    )
    if workers == 1:
        tuned = [_tune_seed(j) for j in jobs]
    else:
        import multiprocessing as mp
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(max_workers=workers, mp_context=mp.get_context("fork")) as ex:
            tuned = list(ex.map(_tune_seed, jobs))
    tuned = {seed: (best, loho) for seed, best, loho in tuned}
    for seed, (best, _) in tuned.items():
        if best is None:
            raise RuntimeError(f"seed {seed}: no usable DBSCAN setting on all 8 hearts")

    print("Training the forests on all 8 hearts...", flush=True)
    (models_dir / "dbscan_rf").mkdir(parents=True, exist_ok=True)
    members = []
    for seed in seeds:  # in ENSEMBLE_SEEDS order: the app sums the members in this order
        best = tuned[seed][0]
        with seeded(seed):
            labeller, rf = fit_dbscan_rf(features, every, best)  # same pixels as the tuning: cannot fail
        canonical_forest(rf)
        rel = DBSCAN_RF_MEMBER.format(seed=seed)
        joblib.dump(rf, models_dir / rel)
        groups = [
            {"mean_L_a_b": np.round(m, 2).tolist(), "role": {DEAD: "dead", LIVE: "alive"}.get(labeller.groups[c], "unlabelled")}
            for c, m in labeller.means.items()
        ]  # fmt: skip
        members.append({"seed": seed, "file": rel, "sha256": sha256_file(models_dir / rel), "cut": float(labeller.cut),
                        "settings": best, "dbscan": {**labeller.describe(), "groups_found": groups}})  # fmt: skip
        print(f"  seed {seed}: {labeller.describe()}", flush=True)

    info = {
        "model": "dbscan_rf",
        "model_version": MODEL_VERSION,
        "trained": datetime.date.today().isoformat(),
        "pipeline_version": PIPELINE_VERSION,
        "method": "Method B: DBSCAN + RF, ensemble of 10 forests (one per seed), probabilities averaged",
        "source": (
            "GVSU_Infarct_Pipeline_dbscan_search.ipynb Steps 36-37 and fit_model (Step 48), ported in "
            "training/method_b.py; tuned and trained on the 30 study slices (8 hearts) with the engine's tissue "
            "masks; Ref-1 scores a setting only inside its own mask"
        ),
        "features": FEATURE_NAMES,
        "dead_class": 1,
        "ensemble": {
            "seeds": seeds,
            "combine": "mean of the members' dead probabilities, each mapped by its own cut-off so it sits at 0.5",
        },
        "members": members,
        "leave_one_heart_out": (
            {h: {str(s): tuned[s][1][h] for s in seeds} for h in sorted(set(hearts))} if held_out else {}
        ),
        "forest": {k: getattr(rf, k) for k in ("n_estimators", "min_samples_leaf", "max_features", "class_weight")},
        "training_pixels": {"examples_per_class_per_slice": 2000},
        "notes": (
            "Ref-1 only picks DBSCAN's settings; the forests learn from DBSCAN's labels. Each seed changes the pixel "
            "samples, the small tuning forests and the final forest, so each member has its own settings. The "
            "engine predicts with one thread per member and adds the members in this file's order, so p is "
            "bit-identical between runs."
        ),
        "sklearn_version": sklearn.__version__,
        "numpy_version": np.__version__,
    }
    write_json(models_dir / DBSCAN_RF_JSON, info)
    update_manifest(
        {m["file"]: {"model_version": MODEL_VERSION} for m in members}
        | {DBSCAN_RF_JSON: {"model_version": MODEL_VERSION}},
        models_dir,
    )
    _remove_from_manifest(OLD_SINGLE_FOREST, models_dir)
    size = sum((models_dir / m["file"]).stat().st_size for m in members) / 1e6
    print(f"Wrote {len(members)} forests ({size:.2f} MB) and {DBSCAN_RF_JSON} to {models_dir} "
          f"in {(time.time() - t0) / 60:.1f} min")  # fmt: skip
    if held_out and args.check_against:
        check_held_out({s: tuned[s][1] for s in seeds}, args.check_against)
    if args.smoke:
        print("SMOKE TEST DONE (nothing written to engine/models).")
    return models_dir


if __name__ == "__main__":
    main()
