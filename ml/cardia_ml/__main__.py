"""python -m cardia_ml check | all | unet | final | export [--smoke] [--skip-unet]"""

import argparse
import hashlib
import json
import shutil
import time
from pathlib import Path

import torch

from . import dino, report, unet
from .config import SMOKE, Config
from .data import CLASSES, load_study
from .metrics import percentages, to_map
from .nested import Study, log

HERE = Path(__file__).resolve().parents[1]


def check(cfg):
    dev = dino.device()
    if dev.type == "cuda":
        g = torch.cuda.get_device_properties(0)
        print(f"GPU: {g.name}, {g.total_memory / 2**30:.0f} GB")
    elif shutil.which("nvidia-smi"):
        print("GPU: this computer has an NVIDIA card, but PyTorch cannot use it (usually an old driver).")
    else:
        print("GPU: none found. Everything still works but takes longer, and the U-Net comparison is skipped.")
    free = shutil.disk_usage(HERE).free / 2**30
    print(f"Free disk: {free:.0f} GB (about 8 GB needed)")
    print(f"Photos and labels: {len(load_study())} slices, checksums match")
    for b in sorted({s["backbone"] for s in cfg.dino_settings}):
        try:
            model = dino.load_backbone(b)
        except OSError as e:
            raise SystemExit(f"DINOv3 {b}: could not be downloaded.\n{e}\n\nRun `uv run hf auth login` and try again.") from None
        print(f"DINOv3 {b}: ready, {sum(p.numel() for p in model.parameters()) / 1e6:.0f} million numbers")
        del model
    print("All good.", flush=True)


def run(cfg, skip_unet, name, unet_seeds=(0,)):
    t0 = time.time()
    slices = load_study()
    if cfg.hearts:
        slices = [s for h in cfg.hearts for s in [x for x in slices if x.heart == h][: cfg.slices_per_heart]]
    study = Study(slices, cfg, HERE / "outputs" / name)
    log(f"{len(slices)} slices from {len(study.hearts)} hearts, on {dino.device()}")
    study.prepare()
    for kind in ("dino", "trees"):  # quickest first, so a problem shows early
        study.inner(kind)
    chosen = study.choose()
    study.outer(chosen)
    study.robustness(chosen)
    if skip_unet or (dino.device().type == "cpu" and not cfg.fake_backbone):
        log("U-Net comparison skipped")
    else:
        try:
            study.unet(unet_seeds)
        except (torch.cuda.OutOfMemoryError, OSError) as e:  # a comparison only: the report is written without it
            log(f"U-Net comparison skipped: {e}")
    folder = "results" if len(unet_seeds) == 1 else "results-unet-check"
    results = HERE / (folder if name == "full" else f"outputs/{name}/{folder}")
    summary, win = report.write(study, chosen, results, unet_seeds)
    for m, v in sorted(summary.items(), key=lambda kv: kv[1]["gap_dead"]):
        print(f"{report.LABEL[m]:<52} gap {v['gap_dead']:5.1f} points   overlap {v['dice_dead_infarct']:.3f}")
    print(f"\nProduct by the plan's rule: {report.LABEL[win]}")
    log(f"DONE in {(time.time() - t0) / 60:.0f} min. Results are in {results}")


def final(cfg, out):
    """The product: the winning U-Net, trained exactly as in the comparison but on all 8 hearts."""
    t0, slices = time.time(), load_study()
    log(f"Training the final U-Net on {len(slices)} slices, on {dino.device()}")
    net = unet.fit(slices, cfg, 0, not cfg.fake_backbone)
    out.mkdir(parents=True, exist_ok=True)
    f = out / "unet-v2.pt"
    torch.save({k: v.cpu() for k, v in net.state_dict().items()}, f)
    # Kept so that the app's copy can be checked against this one. Not a score: the model has seen these slices.
    seen = {s.name: percentages(to_map(unet.predict(net, s.rgb))) for s in slices}
    (out / "unet-v2.json").write_text(json.dumps(
        dict(classes=CLASSES, seed=0, steps=cfg.unet_steps, slices=len(slices), torch=torch.__version__,
             device=str(dino.device()), sha256=hashlib.sha256(f.read_bytes()).hexdigest(), dead_and_dead_border=seen),
        indent=1, default=float,
    ))  # fmt: skip
    log(f"DONE in {(time.time() - t0) / 60:.0f} min. The model is in {out}")


def main():
    p = argparse.ArgumentParser(prog="cardia_ml", description=__doc__)
    p.add_argument("command", choices=["check", "all", "unet", "final", "export"])
    p.add_argument("--smoke", action="store_true", help="tiny run with a fake backbone, to test the code")
    p.add_argument("--skip-unet", action="store_true")
    a = p.parse_args()
    if a.command == "check":
        check(Config())
    elif a.command == "final":
        final(SMOKE if a.smoke else Config(), HERE / ("outputs/smoke/final" if a.smoke else "final"))
    elif a.command == "export":
        from .export import export

        export(load_study(), Config(), HERE / "final")
    else:
        if not a.smoke:
            check(Config())
        run(SMOKE if a.smoke else Config(), a.skip_unet, "smoke" if a.smoke else "full",
            (0, 1, 2, 3, 4) if a.command == "unet" else (0,))  # fmt: skip


if __name__ == "__main__":
    main()
