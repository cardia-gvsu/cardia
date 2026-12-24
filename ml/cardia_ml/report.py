"""Turns the saved predictions into ml/results: a short report, tables and pictures."""

import json

import cv2
import numpy as np
import pandas as pd

from .data import ALIVE, BORDER, DEAD, NON_MUSCLE, NOT_TISSUE, ROOT, K
from .metrics import by_heart, dice, percentages, slice_scores, to_map
from .nested import CANDIDATES, score_all

ML = (*CANDIDATES, "average")
LABEL = {
    "trees": "Trees on stain, colour and texture",
    "dino": "Frozen DINOv3 + small trained layer",
    "average": "Average of the two",
    "chosen inside": "Whole procedure (candidate chosen inside training)",
    "rule": "Colour rule, refitted (no ML)",
    "unet": "U-Net, fine-tuned",
    "old A": "Cardia v1 Method A",
    "old B": "Cardia v1 Method B",
    "old C": "Cardia v1 Method C (no ML)",
    "tracing": "One tracing against the others",
}


def old_rows(study):
    """v1 methods. Heart % come from v1's own held-out results; overlap uses the shipped masks, which saw every heart."""
    t = pd.read_csv(ROOT / "reference/v1/phase0/scorecard_per_slice.csv").set_index("file")
    rows = []
    for s in study.slices:
        td, tw = percentages(s.truth)
        for m in "abc":
            mask = cv2.imread(str(ROOT / f"reference/v1/golden/masks/{s.name}_{m}_dead.png"), 0) > 0
            tissue = cv2.imread(str(ROOT / f"reference/v1/golden/masks/{s.name}_tissue.png"), 0) > 0
            rows.append(dict(
                method=f"old {m.upper()}", seed=0, slice=s.name, heart=s.heart, weight_mg=s.weight_mg,
                dead=float(t.loc[f"{s.name}.tif", m]), dead_border=np.nan, truth_dead=td, truth_dead_border=tw,
                dice_dead=dice(mask, s.truth == DEAD), dice_tissue=dice(tissue, s.truth != NOT_TISSUE),
            ))  # fmt: skip
    return rows


def tracing_rows(study):
    """How far one tracing is from the combination of the others: no model can be expected to do better than this."""
    rows = []
    for s in study.slices:
        for r in range(3):
            others = np.delete(s.runs, r, 0)
            votes = np.stack([(others == c).sum(0) for c in range(K)])
            truth = votes.argmax(0).astype(np.uint8)
            truth[(votes == votes.max(0)).sum(0) > 1] = BORDER
            fake = type("S", (), dict(truth=truth, name=s.name, heart=s.heart, weight_mg=s.weight_mg))
            rows.append(dict(method="tracing", seed=r, **slice_scores(fake, s.runs[r])))
    return rows


def _heart_table(rows):
    out = []
    df = pd.DataFrame(rows)
    for (m, sd), g in df.groupby(["method", "seed"], sort=False):
        for h, v in by_heart(g.to_dict("records")).items():
            d = g[g.heart == h]
            extra = {k: d[k].mean() for k in ("dice_dead", "dice_dead_border", "dice_tissue", "same_class", "brier", "unsure_auc") if k in d}
            out.append(dict(method=m, seed=sd, heart=h, **v, **extra))
    return pd.DataFrame(out)


def _summary(hearts):
    out = {}
    for m, g in hearts.groupby("method", sort=False):
        per_heart = g.groupby("heart")[["gap_dead", "gap_dead_border"]].mean()
        per_seed = g.groupby("seed")["gap_dead"].mean()
        inf = g[g.heart.str.startswith("2")]
        rng = np.random.default_rng(0)
        boot = [per_heart.gap_dead.sample(len(per_heart), replace=True, random_state=rng).mean() for _ in range(2000)]
        out[m] = dict(
            gap_dead=per_heart.gap_dead.mean(), gap_low=np.percentile(boot, 2.5), gap_high=np.percentile(boot, 97.5),
            gap_worst=per_heart.gap_dead.max(), gap_dead_border=per_heart.gap_dead_border.mean(),
            seed_sd=per_seed.std() if len(per_seed) > 1 else np.nan, dice_dead_infarct=inf.dice_dead.mean(),
            dice_dead_border_infarct=inf.get("dice_dead_border", pd.Series(dtype=float)).mean(),
            dice_tissue=g.dice_tissue.mean(), same_class=g.get("same_class", pd.Series(dtype=float)).mean(),
            brier=g.get("brier", pd.Series(dtype=float)).mean(), unsure_auc=g.get("unsure_auc", pd.Series(dtype=float)).mean(),
        )  # fmt: skip
    return out


def winner(summary, candidates=ML):
    """The rule from the test plan: smallest gap; within 1 point better overlap; within 0.01 overlap the simpler one."""
    best = min(summary[m]["gap_dead"] for m in candidates)
    close = [m for m in candidates if summary[m]["gap_dead"] <= best + 1.0]
    top = max(summary[m]["dice_dead_infarct"] for m in close)
    close = [m for m in close if summary[m]["dice_dead_infarct"] >= top - 0.01]
    return next(m for m in ("trees", "dino", "average", "unet") if m in close)


COLOURS = {ALIVE: None, DEAD: (30, 70, 255), BORDER: (255, 215, 0), NON_MUSCLE: (255, 140, 0)}


def _overlay(rgb, m):
    v = rgb.copy()
    for c, col in COLOURS.items():
        if col:
            a = m == c
            v[a] = (v[a] * 0.6 + np.array(col) * 0.4).astype(np.uint8)
    cs, _ = cv2.findContours((m != NOT_TISSUE).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(v, cs, -1, (0, 0, 0), 2)
    return v


def _pictures(study, maps, out):
    out.mkdir(exist_ok=True)
    for h in study.hearts:
        rows = []
        for s in (s for s in study.slices if s.heart == h):
            tiles = []
            for name, m in (("photo", None), ("tracing", s.truth), *((LABEL[k][:34], maps[k][s.name]) for k in maps)):
                t = s.rgb if m is None else _overlay(s.rgb, m)
                f = 340 / max(t.shape[:2])
                t = cv2.resize(t, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
                c = np.full((380, 350, 3), 255, np.uint8)
                c[35 : 35 + t.shape[0], 5 : 5 + t.shape[1]] = t
                txt = s.name if m is None else f"{name}: {percentages(m)[0]:.1f}%"
                cv2.putText(c, txt, (5, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 0), 1, cv2.LINE_AA)
                tiles.append(c)
            rows.append(np.hstack(tiles))
        cv2.imwrite(str(out / f"heart-{h}.jpg"), np.vstack(rows)[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 85])


def _f(x, d=1):
    return "" if x is None or np.isnan(x) else f"{x:.{d}f}"


def write(study, chosen, results, unet_seeds=(0,)):
    """With more than one U-Net seed (the follow-up), the U-Net is judged by the same rule as the candidates."""
    results.mkdir(parents=True, exist_ok=True)
    seeds = study.cfg.seeds
    rule = study.rule()
    extra = len(unet_seeds) > 1
    has_unet = all(study.unet_file(h, sd).exists() for h in study.hearts for sd in unet_seeds)
    methods = {m: seeds for m in ML} | {"chosen inside": seeds, "rule": (0,)} | ({"unet": unet_seeds} if has_unet else {})

    def get(name, h, sd):
        if name == "rule":
            return rule
        if name == "unet":
            return study.unet_probs(h, sd)
        return study.outer_probs(chosen[h]["pick"] if name == "chosen inside" else name, h, sd)

    rows = score_all(study, methods, get) + old_rows(study) + tracing_rows(study)
    hearts = _heart_table(rows)
    summary = _summary(hearts)
    win = winner(summary, (*ML, "unet") if extra else ML)
    pd.DataFrame(rows).round(4).to_csv(results / "per_slice.csv", index=False)
    hearts.round(4).to_csv(results / "per_heart.csv", index=False)
    settings = {
        h: {k: getattr(study.cfg, f"{k}_settings")[chosen[h][k]["setting"]] for k in CANDIDATES} | {"pick": chosen[h]["pick"]}
        for h in study.hearts
    }
    robust = pd.DataFrame(study.robustness(chosen) + (study.unet_robustness() if extra else []))
    robust["size"] = robust["shift"].abs()
    rt = robust.groupby(["method", "change"])[["size", "flipped"]].mean().round(2)
    (results / "summary.json").write_text(json.dumps(
        dict(winner=win, summary=summary, settings=settings, inner=chosen,
             rule_cuts=json.loads((study.out / "rule_cuts.json").read_text()),
             robustness=[dict(method=m, change=c, **r) for (m, c), r in rt.to_dict("index").items()]),
        indent=1, default=float,
    ))  # fmt: skip

    mean = hearts.groupby(["method", "heart"], sort=False).mean(numeric_only=True)
    L = [
        "# Cardia v2 model comparison", "",
        ("Every score is on hearts the model never saw. \"Gap\" is the average distance per heart, in points, between the "
        "method's dead % and the AI-assisted tracings'. It measures agreement with those tracings, not accuracy against an expert."),
        "", f"**Product by the plan's rule: {LABEL[win]}.**", "",
        "| Method | Gap, dead | 95% range over hearts | Worst heart | Gap, dead + border | Dead overlap, infarct hearts (Dice) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]  # fmt: skip
    for m, v in sorted(summary.items(), key=lambda kv: kv[1]["gap_dead"]):
        L.append(f"| {LABEL[m]} | {_f(v['gap_dead'])} | {_f(v['gap_low'])} to {_f(v['gap_high'])} | {_f(v['gap_worst'])} | "
                 f"{_f(v['gap_dead_border'])} | {_f(v['dice_dead_infarct'], 3)} |")  # fmt: skip
    if extra:
        L += ["", (f"Extra attempt, added after the first results were seen: the U-Net was planned as a comparison with one seed. "
              f"Here it has {len(unet_seeds)} seeds and is judged by the same rule as the planned candidates.")]  # fmt: skip
    L += ["", "v1 methods report no border class. Their overlap uses the shipped masks, which had seen every heart, so it flatters them.",
          "", "## Dead % per heart", "", "| Heart | Tracings | " + " | ".join(LABEL[m] for m in summary if m != "tracing") + " |",
          "| --- |" + " --- |" * (len(summary))]  # fmt: skip
    for h in study.hearts:
        cells = [_f(mean.loc[(m, h), "dead"]) for m in summary if m != "tracing"]
        L.append(f"| {h} | {_f(mean.loc[('trees', h), 'truth_dead'])} | " + " | ".join(cells) + " |")
    L += ["", "## When the photo changes", "", "| Method | Change | Average move in dead % (points) | Tissue that changed class |",
          "| --- | --- | --- | --- |"]  # fmt: skip
    L += [f"| {LABEL[m]} | {c} | {r['size']:.2f} | {r['flipped']:.1f}% |" for (m, c), r in rt.iterrows()]
    (results / "report.md").write_text("\n".join(L) + "\n")

    show = [win] + [m for m in ((*ML, "unet") if extra else ML) if m != win]
    maps = {m: {} for m in show} | {"rule": rule}
    for m in show:
        for h in study.hearts:
            maps[m] |= {k: to_map(p) for k, p in get(m, h, seeds[0]).items()}
    _pictures(study, maps, results / "pictures")
    return summary, win
