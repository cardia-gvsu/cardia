"""Lighting correction and stain measurements.

Colour is read as light absorbed. Optical density OD = -log10(light coming back / light coming back from bare paper), per
channel. Stain adds to OD in proportion to its amount, and a shadow adds the same OD to every channel. So differences
between channels do not change under a shadow:

* stain = OD green - OD red. The red formazan absorbs green and hardly any red.
* cream = OD blue - OD red. Unstained tissue absorbs blue.
"""

import cv2
import numpy as np

PAPER = 0.8  # linear brightness given to bare paper in the corrected photo


def to_linear(rgb8):
    c = rgb8.astype(np.float32) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


def to_srgb8(lin):
    lin = np.clip(lin, 0, 1)
    c = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
    return (c * 255 + 0.5).astype(np.uint8)


def _surface(h, w):
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    x, y = x / w - 0.5, y / h - 0.5
    return np.stack([np.ones_like(x), x, y, x * x, y * y, x * y], -1)


def reflectance(rgb8):
    """Light coming back as a share of what bare paper at that spot would return (H x W x 3, paper = 1).

    A smooth surface is fitted to the log brightness of the paper. Paper is found by starting from bright, colourless
    pixels and repeatedly dropping the ones that do not fit (shadows, printed lines, pale tissue).
    """
    log = np.log(np.clip(to_linear(rgb8), 1e-3, None))
    small = cv2.GaussianBlur(log, (0, 0), 1.5)[::3, ::3]
    basis = _surface(*log.shape[:2])
    b = basis[::3, ::3].reshape(-1, 6)
    v = small.reshape(-1, 3)
    bright = v.mean(1)
    light = bright > np.percentile(bright, 35)
    grey = np.ptp(v, axis=1)
    paper = np.median(v[light & (grey <= np.percentile(grey[light], 15))], 0)
    keep = (np.ptp(v - paper, axis=1) < 0.12) & (np.abs(bright - paper.mean()) < 0.35)
    if keep.sum() < 200:
        keep = bright >= np.percentile(bright, 85)
    for tol in (0.2, 0.12, 0.08, 0.06, 0.05, 0.05):
        # With little paper in view a curved surface runs wild, so its slope and curve are held back slightly.
        ridge = np.diag([0, 1, 1, 4, 4, 4]) * 1e-3 * keep.sum()
        coef = np.linalg.solve(b[keep].T @ b[keep] + ridge, b[keep].T @ v[keep])
        res = v - b @ coef
        new = (np.abs(res).max(1) < tol) & (np.ptp(res, axis=1) < 0.06)
        if new.sum() < 200:
            break
        keep = new
    return np.exp(log - basis @ coef).astype(np.float32)


def corrected_photo(refl):
    return to_srgb8(refl * PAPER)


def optical_density(refl):
    return -np.log10(np.clip(refl, 1e-3, None))


def colourfulness(od):
    """How far a pixel is from grey, in OD. Paper, shadow and black lines are near 0."""
    return np.ptp(cv2.GaussianBlur(od, (0, 0), 1.0), axis=-1)


def clean_components(mask, min_share=0.01):
    """Drop pieces smaller than `min_share` of the largest one."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    if n <= 1:
        return mask.astype(bool)
    area = stats[:, cv2.CC_STAT_AREA].copy()
    area[0] = 0
    return (area >= min_share * area.max())[lab] & mask.astype(bool)


def rough_tissue(od, cut=0.09):
    m = (colourfulness(od) > cut).astype(np.uint8)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    return clean_components(m, 0.05)
