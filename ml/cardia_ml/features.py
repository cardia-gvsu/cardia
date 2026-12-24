"""Hand-made numbers for each pixel: stain, brightness, texture and position, at several neighbourhood sizes."""

import cv2
import numpy as np

from .colour import colourfulness, optical_density, reflectance, rough_tissue


def _blur(x, s):
    return cv2.GaussianBlur(x, (0, 0), s)


def _blur_inside(x, m, s):
    """Average over tissue only, so the paper does not leak in at the slice edge."""
    return _blur(x * m, s) / np.maximum(_blur(m, s), 1e-3)


def _slope(x, s):
    b = _blur(x, s)
    return np.hypot(cv2.Sobel(b, cv2.CV_32F, 1, 0), cv2.Sobel(b, cv2.CV_32F, 0, 1))


def _spread(x, s):
    return np.sqrt(np.clip(_blur(x * x, s) - _blur(x, s) ** 2, 0, None))


def pixel_features(rgb8):
    """(H x W x F float32, names). Uses the photo alone, never a label."""
    od = optical_density(reflectance(rgb8)).astype(np.float32)
    rough = rough_tissue(od)
    m = rough.astype(np.float32)
    stain, cream, dark = od[..., 1] - od[..., 0], od[..., 2] - od[..., 0], od.mean(-1)
    out = {}
    for base, x in (("stain", stain), ("cream", cream), ("dark", dark)):
        out[f"{base}_1"] = _blur(x, 0.8)
        out[f"{base}_2"] = _blur(x, 2)
        for s in (5, 12, 30):
            out[f"{base}_in{s}"] = _blur_inside(x, m, s)
        out[f"{base}_spread3"] = _spread(x, 3)
        out[f"{base}_slope1.5"] = _slope(x, 1.5)
    out["tint"] = np.degrees(np.arctan2(out["stain_2"], out["cream_2"] + 1e-4))
    # Hearts take up different amounts of stain, so the pixel is also placed on its own slice's scale.
    inside = out["stain_2"][rough] if rough.any() else out["stain_2"].ravel()
    lo, hi = np.percentile(inside, [5, 90])
    out["stain_of_slice"] = out["stain_2"] / max(hi, 0.05)
    out["stain_rank"] = (out["stain_2"] - lo) / max(hi - lo, 0.05)
    out["colourful"] = colourfulness(od)
    out["dark_spread8"] = _spread(dark, 8)
    out["dark_slope4"] = _slope(dark, 4)
    out["glare"] = out["dark_1"] - _blur(dark, 5)
    d_in = cv2.distanceTransform(rough.astype(np.uint8), cv2.DIST_L2, 5)
    d_out = cv2.distanceTransform((~rough).astype(np.uint8), cv2.DIST_L2, 5)
    out["edge_px"] = np.clip(d_in - d_out, -40, 40)
    out["edge_rel"] = (d_in - d_out) / np.sqrt(max(rough.sum(), 1))
    return np.stack(list(out.values()), -1).astype(np.float32), list(out)
