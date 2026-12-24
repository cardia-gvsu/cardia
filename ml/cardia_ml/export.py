"""Writes the app's frozen model files from ml/final: `python -m cardia_ml export`.

* unet/unet.onnx: the final U-Net, converted so that the app needs no PyTorch. 98 MB, so it is not in git.
* trees/trees.joblib and rule/rule.json: trained here on all 8 hearts, which takes seconds.
* manifest.json: every file with its SHA-256. The engine refuses a file that does not match.
"""

import hashlib
import json

import joblib
import sklearn
import torch

from .data import CLASSES, ROOT
from .features import pixel_features
from .models import ColourRule, Trees, sample_pixels
from .nested import log
from .unet import UNet

VERSION = "2.0.0"
UNET_URL = f"https://github.com/cardia-gvsu/cardia/releases/download/models-v{VERSION}/unet.onnx"
MODELS = ROOT / "engine" / "models"


def _trees(slices, cfg, setting):
    import numpy as np

    X, Y = [], []
    for s in slices:
        ys, xs = sample_pixels(s, cfg.samples_per_slice, 0)
        X.append(pixel_features(s.rgb)[0][ys, xs])
        Y.append(s.votes[ys, xs])
    return Trees(setting, cfg, 0).fit(np.concatenate(X), np.concatenate(Y)).m


def export(slices, cfg, final):
    info = json.loads((final / "unet-v2.json").read_text())
    weights = final / "unet-v2.pt"
    if hashlib.sha256(weights.read_bytes()).hexdigest() != info["sha256"]:
        raise SystemExit(f"{weights} is not the file described in unet-v2.json")
    results = json.loads((ROOT / "ml" / "results-unet-check" / "summary.json").read_text())["summary"]
    for d in ("unet", "trees", "rule"):
        (MODELS / d).mkdir(parents=True, exist_ok=True)

    net = UNet(pretrained=False)
    net.load_state_dict(torch.load(weights, weights_only=True))
    size = {"photo": {0: "n", 2: "h", 3: "w"}, "scores": {0: "n", 2: "h", 3: "w"}}
    torch.onnx.export(
        net.eval(), torch.zeros(1, 3, 256, 256), str(MODELS / "unet/unet.onnx"), input_names=["photo"],
        output_names=["scores"], dynamic_axes=size, opset_version=18, dynamo=False,
    )  # fmt: skip
    log("U-Net converted")

    setting = {"kind": "boosting", "leaves": 8}  # what every one of the eight inner searches chose
    model = _trees(slices, cfg, setting)
    joblib.dump({"model": model, "sklearn_version": sklearn.__version__}, MODELS / "trees/trees.joblib", compress=9)
    log("Trees trained")

    r = ColourRule().fit(slices, [ColourRule.inputs(s.rgb) for s in slices])
    if r.cuts[1] != 0:
        raise SystemExit("The refitted rule marks border tissue; the engine's Method C does not expect that yet")
    rule = dict(tissue=r.tissue, dead=r.cuts[0], tint=r.cuts[2])
    (MODELS / "rule/rule.json").write_text(json.dumps({k: round(v, 6) for k, v in rule.items()}, indent=2) + "\n")
    log(f"Colour rule fitted: {rule}")

    files = {}
    for rel, key in (("unet/unet.onnx", "unet"), ("trees/trees.joblib", "trees"), ("rule/rule.json", "rule")):
        files[rel] = dict(
            model_version=VERSION, sha256=hashlib.sha256((MODELS / rel).read_bytes()).hexdigest(),
            held_out_gap_points=round(results[key]["gap_dead"], 2),
            held_out_dead_dice=round(results[key]["dice_dead_infarct"], 3),
        )  # fmt: skip
    files["unet/unet.onnx"]["url"] = UNET_URL
    files["trees/trees.joblib"]["sklearn_version"] = sklearn.__version__
    note = (
        "Trained on AI-assisted tracings of 30 slices from 8 hearts. The held-out scores measure agreement with those "
        "tracings on hearts each model did not see, averaged over seeds; the files here saw all 8 hearts."
    )
    (MODELS / "manifest.json").write_text(json.dumps(dict(note=note, classes=CLASSES, files=files), indent=2) + "\n")
    log(f"Wrote {MODELS}")
