"""A fake analysis for building and testing the UI without the U-Net's model file (`--mock`).

Every number it gives is made up: tissue = colourful pixels, "dead" = pale ones. Results say `mock: true` and pipeline
version "mock". It uses the real summaries, QC flags and layers, so the shape of every answer is exactly the real one.
"""

import time

import cv2
import numpy as np
from scipy import ndimage as ndi

from ttc_pipeline import ColourRule, MethodMap, SliceAnalysis
from ttc_pipeline.analysis import assemble
from ttc_pipeline.classes import ALIVE, BORDER, DEAD, NOT_TISSUE, K
from ttc_pipeline.colour import clean_components, reflectance

MOCK_PIPELINE_VERSION = "mock"


def _made_up(tissue, p) -> MethodMap:
    prob = np.zeros((*tissue.shape, K), np.float32)
    prob[..., NOT_TISSUE] = ~tissue
    prob[..., DEAD] = tissue * p
    prob[..., BORDER] = tissue * np.minimum(p, 1 - p)
    prob[..., ALIVE] = tissue * (1 - p) * (1 - np.minimum(p, 1 - p))
    return MethodMap.from_probabilities(prob)


def mock_analyse(rgb, file_name, rule: ColourRule, delay_s=0.0, progress=None) -> SliceAnalysis:
    tell = progress or (lambda stage: None)
    tell("front_end")
    time.sleep(delay_s)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    a_star, b_star = lab[..., 1] - 128, lab[..., 2] - 128
    tissue = clean_components(ndi.binary_opening(np.hypot(a_star, b_star) > 12, iterations=2))
    p = np.clip((30.0 - a_star) / 25.0, 0.0, 1.0)
    tell("method_a")
    time.sleep(delay_s)
    a = _made_up(tissue, p)
    tell("method_b")
    time.sleep(delay_s)
    b = _made_up(tissue, np.clip(p * 0.9 + 0.02, 0, 1))
    tell("method_c")
    time.sleep(delay_s)
    classes, stain = rule.classes(reflectance(rgb))
    return assemble(file_name, rgb, a, b, MethodMap(classes, rule.paleness(stain), None))
