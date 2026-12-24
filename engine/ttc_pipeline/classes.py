"""The five classes and what is counted from a map of them."""

import numpy as np

from .colour import clean_components

NOT_TISSUE, ALIVE, DEAD, BORDER, NON_MUSCLE = range(5)
K = 5


def to_map(prob: np.ndarray) -> np.ndarray:
    """The most likely class per pixel, with stray specks away from the slice removed."""
    m = prob.argmax(-1).astype(np.uint8)
    m[~clean_components(m != NOT_TISSUE)] = NOT_TISSUE
    return m


def muscle(m: np.ndarray) -> np.ndarray:
    """What percentages are taken of: living, dead and border muscle."""
    return (m == ALIVE) | (m == DEAD) | (m == BORDER)
