"""From class probabilities to the numbers we report."""

import cv2
import numpy as np

from .colour import clean_components
from .data import ALIVE, BORDER, DEAD, NOT_TISSUE, K


def to_map(prob):
    """The most likely class per pixel, with stray specks away from the slice removed."""
    m = prob.argmax(-1).astype(np.uint8)
    m[~clean_components(m != NOT_TISSUE)] = NOT_TISSUE
    return m


def percentages(m):
    """(dead %, dead + border %) of the muscle in a class map."""
    n = np.bincount(m.ravel(), minlength=K)
    muscle = n[ALIVE] + n[DEAD] + n[BORDER]
    if not muscle:
        return 0.0, 0.0
    return 100.0 * n[DEAD] / muscle, 100.0 * (n[DEAD] + n[BORDER]) / muscle


def dice(a, b):
    total = a.sum() + b.sum()
    return float(2 * (a & b).sum() / total) if total else float("nan")


def near_tissue(truth, px=25):
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * px + 1, 2 * px + 1))
    return cv2.dilate((truth != NOT_TISSUE).astype(np.uint8), k).astype(bool)


def brier(prob, votes, region):
    """Squared distance between predicted probabilities and the tracings' vote shares. 0 is perfect. Picks the settings."""
    return float(((prob - votes) ** 2).sum(-1)[region].mean())


def slice_scores(s, m, prob=None):
    """Every score of one predicted class map against the tracings of slice `s`."""
    t = s.truth
    dead, wide = percentages(m)
    t_dead, t_wide = percentages(t)
    both = np.isin(t, (ALIVE, DEAD, BORDER)) & np.isin(m, (ALIVE, DEAD, BORDER))
    row = dict(
        slice=s.name, heart=s.heart, weight_mg=s.weight_mg, dead=dead, dead_border=wide, truth_dead=t_dead,
        truth_dead_border=t_wide, dice_dead=dice(m == DEAD, t == DEAD),
        dice_dead_border=dice(np.isin(m, (DEAD, BORDER)), np.isin(t, (DEAD, BORDER))),
        dice_tissue=dice(m != NOT_TISSUE, t != NOT_TISSUE),
        same_class=float((m == t)[both].mean()) if both.any() else 0.0,
    )  # fmt: skip
    if prob is not None:
        row["brier"] = brier(prob, s.votes, near_tissue(t))
        split = s.votes.max(-1) < 0.99
        unsure, muscle = 1 - prob.max(-1), t != NOT_TISSUE
        row["unsure_auc"] = _auc(unsure[muscle], split[muscle])
    return row


def _auc(score, label):
    """Chance that a pixel the tracings disagreed on gets a higher 'unsure' score than one they agreed on."""
    n1, n0 = int(label.sum()), int((~label).sum())
    if not n1 or not n0:
        return float("nan")
    from scipy.stats import rankdata

    return float((rankdata(score)[label].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def by_heart(rows, keys=("dead", "dead_border", "truth_dead", "truth_dead_border")):
    """Slices averaged by slice weight, as in the 2009 source study."""
    out = {}
    for h in sorted({r["heart"] for r in rows}):
        rs = [r for r in rows if r["heart"] == h]
        w = np.array([r["weight_mg"] for r in rs])
        out[h] = {k: float((w * [r[k] for r in rs]).sum() / w.sum()) for k in keys}
        out[h]["gap_dead"] = abs(out[h]["dead"] - out[h]["truth_dead"])
        out[h]["gap_dead_border"] = abs(out[h]["dead_border"] - out[h]["truth_dead_border"])
    return out
