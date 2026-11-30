"""Method B "DBSCAN + RF" (GVSU_Infarct_Pipeline_dbscan_search.ipynb, "Tuned DBSCAN + RF"; 2026-11-25).

Reads a slice exactly as Method A does: the same 22 numbers per tissue pixel go into frozen random forests,
which give a probability of dead, p. Dead = p >= 0.5; unsure = 0.35 < p < 0.65.

Only the forests' teacher differs. Method A's forest learned from K-Means groups of pixel colours; Method B's
learned from DBSCAN groups (dense crowds of similar colours), with DBSCAN's settings picked on the study hearts
(`training/method_b.py`, `training/export_method_b.py`). DBSCAN is used only in training, never here.

Model 2.0.0 (2026-11-27) is an ensemble of 10 forests, one per training seed, each with its own tuned DBSCAN
settings. p is the mean of the members' probabilities, each mapped by its own cut-off so that its cut sits at
0.5. A single forest's result for a heart moved by 2-6 points from seed to seed; the average of 10 is steadier
and agreed better with Ref-1 (paper_experiments, 2026-11-27). Members are summed in a fixed order with one
thread each, so p is bit-identical between runs.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import joblib
import numpy as np
import sklearn

from .method_a import FEATURE_NAMES, ForestResult, apply_cut, pixel_features, summarise_a
from .models import MODELS_DIR, ModelFileError, verified_path

DBSCAN_RF_JSON = "dbscan_rf/dbscan_rf.json"
DBSCAN_RF_MEMBER = "dbscan_rf/dbscan_rf_seed{seed}.joblib"  # one file per ensemble member

MethodB = ForestResult


@dataclass(frozen=True)
class ForestEnsemble:
    """Method B's frozen forests; reads like Method A's ForestModel (`dead_probability`, `version`, `info`)."""

    members: tuple  # ((seed, fitted RandomForestClassifier, cut), ...), in the order of dbscan_rf.json
    info: dict  # the contents of dbscan_rf.json

    @property
    def version(self) -> str:
        return self.info["model_version"]

    def dead_probability(self, features):
        total = np.zeros(len(features), np.float64)
        for _, rf, cut in self.members:
            col = list(rf.classes_).index(1)  # class 1 = dead
            total += apply_cut(rf.predict_proba(features)[:, col], cut)
        return (total / len(self.members)).astype(np.float32)

    @classmethod
    def load(cls, models_dir=MODELS_DIR) -> ForestEnsemble:
        info = json.loads(verified_path(DBSCAN_RF_JSON, models_dir).read_text())
        if info["sklearn_version"] != sklearn.__version__:
            raise ModelFileError(
                f"The Method B forests were saved with scikit-learn {info['sklearn_version']}, "
                f"but the engine runs {sklearn.__version__}. Use the pinned environment (uv sync --locked)."
            )
        if info["features"] != FEATURE_NAMES:
            raise ModelFileError("The Method B forests expect different pixel features than the engine computes.")
        if "members" not in info:
            raise ModelFileError(
                "models/dbscan_rf/dbscan_rf.json is a single-forest Method B (model 1.x). This engine expects the "
                "2.0 ensemble: run `uv run python -m training.export_method_b` or check out the matching models."
            )
        members = []
        for m in info["members"]:
            rf = joblib.load(verified_path(m["file"], models_dir))
            rf.n_jobs = 1  # add the trees' votes in a fixed order, so p is bit-identical on every run
            members.append((int(m["seed"]), rf, float(m["cut"])))
        return cls(tuple(members), info)


def load_dbscan_forest(models_dir=MODELS_DIR) -> ForestEnsemble:
    return ForestEnsemble.load(models_dir)


def method_b(norm_img, tissue, uncertain_holes, model: ForestEnsemble, features=None) -> ForestResult:
    """Method B on one lighting-corrected photo; `features` (from Method A) saves computing them twice."""
    if features is None:
        features = pixel_features(norm_img, tissue)
    return summarise_a(model.dead_probability(features), tissue, uncertain_holes)
