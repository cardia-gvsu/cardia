"""The 30 study slices and their labels.

Labels are the locked AI-assisted tracings (3 to 5 per slice), not expert tracings. Each tracing gives every pixel one
of five classes. `votes` keeps the share of tracings behind each class, so a model can learn where they disagree.
"""

import hashlib
import re
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
LABELS = ROOT / "ml" / "labels"
CLASSES = ("not_tissue", "alive", "dead", "border", "non_muscle")
NOT_TISSUE, ALIVE, DEAD, BORDER, NON_MUSCLE = range(5)
K = len(CLASSES)


@dataclass(frozen=True)
class Slice:
    name: str
    heart: str
    weight_mg: float
    path: Path

    @cached_property
    def rgb(self):
        return np.asarray(Image.open(self.path).convert("RGB"))

    @cached_property
    def _labels(self):
        with np.load(LABELS / f"{self.name}.npz") as z:
            return z["runs"], z["truth"]

    @property
    def runs(self):
        """One class map per tracing, runs x H x W."""
        return self._labels[0]

    @property
    def truth(self):
        """The combined tracing: the class most runs chose, pink border where there is no majority."""
        return self._labels[1]

    @cached_property
    def votes(self):
        """H x W x 5, the share of tracings that chose each class."""
        return np.stack([(self.runs == c).mean(0) for c in range(K)], -1).astype(np.float32)


def load_study():
    """All 30 slices, sorted by name. Fails if a label file was changed."""
    for line in (LABELS / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((LABELS / name).read_bytes()).hexdigest() != digest:
            raise SystemExit(f"Label file {name} does not match its checksum. Restore it before training.")
    out = []
    for p in sorted((ROOT / "data").glob("*/*/*.tif")):
        m = re.fullmatch(r"(\d+)IS(\d+)mg", p.stem)
        out.append(Slice(p.stem, m[1], float(m[2]), p))
    if len(out) != 30 or len({s.heart for s in out}) != 8:
        raise SystemExit(f"Expected 30 photos from 8 hearts in {ROOT / 'data'}, found {len(out)}.")
    for s in out:
        if s.truth.shape != s.rgb.shape[:2]:
            raise SystemExit(f"{s.name}: photo and labels differ in size.")
    return out
