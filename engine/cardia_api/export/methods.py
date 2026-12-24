"""The Methods paragraph for a heart's report and export (PLAN.md §1d): what was done, with the exact
pipeline version, model files and SHA-256 hashes, so a paper can describe the measurement precisely.

English only (PLAN.md §4: scientific text defaults to English). One paragraph per method; the report
shows the headline method's first. Numbers that can change (cut-offs, scores, model versions, hashes) come from
the stored results and the model files, never from this text.
"""

from ttc_pipeline import ColourRule
from ttc_pipeline.analysis import UNSURE_BELOW, UNSURE_FLAG_PCT
from ttc_pipeline.models import RULE, TREES, UNET, read_manifest

from ..catalog import METHOD_NAMES

MOCK_NOTE = (
    "These results come from the Cardia engine's demo mode (--mock): every number is made up, so there is no Methods "
    "paragraph for them. Analyse the scans with the real engine to get one."
)
V1_NOTE = (
    "These slices were measured by Cardia v1 (pipeline {version}), whose methods had the same letters but were different. "
    "Import the scans again to measure them with the current pipeline and get its Methods paragraph."
)


def _model_ref(results: list[dict], file: str) -> str:
    m = next((m for m in results[0].get("models", []) if m["file"] == file), None)
    return f" (model version {m['version']}, SHA-256 {m['sha256'][:12]}…)" if m else ""


def _score(file: str) -> str:
    """How far the method is from the tracings on hearts it did not see, from the model manifest."""
    m = read_manifest()["files"].get(file, {})
    if "held_out_gap_points" not in m:
        return ""
    return (
        f" On hearts left out of training, its infarct size differed from the tracings by {m['held_out_gap_points']:.1f} "
        f"percentage points per heart on average (8 hearts; Dice {m['held_out_dead_dice']:.2f} for infarct in the 4 "
        f"infarct hearts). This is agreement with AI-assisted tracings, not accuracy against an expert."
    )


def _intro(n: int, label: str, summary: dict) -> str:
    weighting = (
        "weighted by slice weight"
        if summary["weighting"] == "slice_weight"
        else "weighted by tissue area, because not every slice weight was known"
    )
    return (
        f"Heart {label} was cut into {n} short-axis slice{'s' if n != 1 else ''}, stained with "
        f"2,3,5-triphenyltetrazolium chloride (TTC) and scanned. Each scan was analysed automatically by "
        f"Cardia (pipeline {summary['pipeline_version']}), with no manual tracing or correction. Slice infarct size "
        f"is the infarcted share of the muscle area (living, infarcted and border tissue; fat, vessels, connective "
        f"tissue and holes are left out); the heart's infarct size is the mean of the slice values {weighting}, and "
        f"infarct mass is each slice's infarcted share times its weight, summed. Uneven illumination was corrected by "
        f"fitting a second-order polynomial surface to the logarithm of the paper background, per channel in linear "
        f"light, and dividing it out."
    )


TRACINGS = (
    "AI-assisted tracings of 30 slices from 8 guinea pig hearts (each slice traced three to five times by an AI model "
    "and combined; not validated by an expert)"
)
BORDER = (
    "Border tissue, whose stain lies between that of living and infarcted muscle, is reported separately; the reported "
    "range runs from infarct alone to infarct and border together."
)
UNSURE = f"Pixels whose most likely class had a probability under {UNSURE_BELOW:g} were reported as unsure"


def _paragraph_a(results: list[dict]) -> str:
    return (
        f"Every pixel was classified as background, living, infarcted, border or non-muscle tissue with Method A, a "
        f"U-Net with a ResNet-34 encoder{_model_ref(results, UNET)}. The encoder started from ImageNet weights and the "
        f"network was fine-tuned on {TRACINGS}. Predictions for the photo and its three mirror images were averaged and "
        f"each pixel took its most likely class. {BORDER} {UNSURE}, and slices with more than {UNSURE_FLAG_PCT:g}% "
        f"unsure muscle were flagged.{_score(UNET)}"
    )


def _paragraph_b(results: list[dict]) -> str:
    return (
        f"Every pixel was classified as background, living, infarcted, border or non-muscle tissue with Method B, "
        f"boosted decision trees{_model_ref(results, TREES)} on 30 numbers per pixel: optical-density measures of red "
        f"stain, cream colour and darkness at several neighbourhood sizes, their local variation, the stain relative "
        f"to the rest of the slice, and the distance from the slice edge. The trees were trained on {TRACINGS}. Each "
        f"pixel took its most likely class. {BORDER} {UNSURE}.{_score(TREES)}"
    )


def _paragraph_c(results: list[dict], rule: ColourRule) -> str:
    return (
        f"Infarct was identified with Method C, a colour rule without machine learning{_model_ref(results, RULE)}, "
        f"given for comparison. Colour was read as optical density relative to the paper (OD = −log10 of the light "
        f"returned). Stain was measured as OD(green) − OD(red) and tint as the angle atan2(OD(green) − OD(red), "
        f"OD(blue) − OD(red)); both are unchanged by shadows, which add the same optical density to every channel. "
        f"Tissue was separated from the paper where the channels differed by more than {rule.tissue:.2g}. Tissue "
        f"with a stain under {rule.dead:.2g} and a tint under {rule.tint:g}° was counted as infarct. The cut-offs were "
        f"fitted to {TRACINGS}. The rule marks no border and no non-muscle tissue.{_score(RULE)}"
    )


def methods_paragraphs(results: list[dict], summary: dict, label: str, rule: ColourRule, headline: str) -> list[dict]:
    """Every method's paragraph, the headline method first, then A, B, C. Demo (mock) and Cardia v1 results get a
    note instead. A method the slices were analysed without (an older pipeline) is left out."""
    if not results:
        return []
    mock = bool(results[0].get("mock"))
    if mock:
        texts = dict.fromkeys("abc", MOCK_NOTE)
    elif summary["pipeline_version"].startswith("0."):
        texts = dict.fromkeys("abc", V1_NOTE.format(version=summary["pipeline_version"]))
    else:
        intro = _intro(len(results), label, summary)
        texts = {
            "a": f"{intro} {_paragraph_a(results)}",
            "b": f"{intro} {_paragraph_b(results)}",
            "c": f"{intro} {_paragraph_c(results, rule)}",
        }
    order = [headline] + [m for m in "abc" if m != headline]
    return [
        {"method": m, "name": METHOD_NAMES[m], "text": texts[m], "mock": mock}
        for m in order
        if summary.get(f"method_{m}") is not None or m == "a"
    ]
