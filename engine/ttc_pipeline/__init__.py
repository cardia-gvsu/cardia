"""Cardia's analysis pipeline, version 2 (PLAN.md §14).

One photo in; for each of three methods, every pixel's class out: not tissue, living, dead, border or non-muscle.

* Method A ("U-Net"): a neural network fine-tuned on AI-assisted tracings of the 30 study slices. The headline.
* Method B ("boosted trees"): boosted decision trees on stain, colour and texture, taught by the same tracings.
* Method C ("colour rule"): three cut-offs on the stain, no machine learning. Shown as the score to beat.

Dead % = dead / (living + dead + border). Border tissue is always reported beside it, never inside it.
The models are trained, compared and exported in `ml/`.
"""

from .analysis import MethodMap, ModelFiles, Models, SliceAnalysis, analyse_slice
from .heart import HeartNumbers, heart_numbers
from .methods import ColourRule
from .models import ModelFileError
from .read import parse_name, read_rgb

PIPELINE_VERSION = "2.0.0"  # 2.0.0: rebuilt on AI-assisted tracings; U-Net, boosted trees, refitted colour rule

__all__ = [
    "PIPELINE_VERSION",
    "ColourRule",
    "HeartNumbers",
    "MethodMap",
    "ModelFileError",
    "ModelFiles",
    "Models",
    "SliceAnalysis",
    "analyse_slice",
    "heart_numbers",
    "parse_name",
    "read_rgb",
]
