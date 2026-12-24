"""One slice as the app analyses it. The golden set (`tests/make_golden.py`) and the API both call `analyse_slice`, so
the golden test checks exactly what the app runs."""

import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from scipy import ndimage as ndi

from .classes import BORDER, DEAD, NON_MUSCLE, NOT_TISSUE, muscle, to_map
from .colour import corrected_photo, reflectance
from .features import pixel_features
from .methods import ColourRule, Trees, UNet
from .models import MANIFEST, MODELS_DIR, read_manifest, sha256_file, verified_path

TIFF_SUFFIXES = (".tif", ".tiff")
QC_FLAGS = ("unvalidated_input", "many_unsure", "holes_removed")
STAGES = ("front_end", "method_a", "method_b", "method_c")  # what `progress` is told, in order
UNSURE_BELOW = 0.6  # a pixel is unsure when its most likely class has a lower probability than this
UNSURE_FLAG_PCT = 15.0  # more unsure muscle than this flags the slice
# The study scans hold 0.12 to 0.38 million pixels. Larger photos are analysed at this size and the result enlarged, which
# keeps the slice near the size the models learned from and the memory bounded.
MAX_PIXELS = 600_000


@dataclass(frozen=True)
class ModelFiles:
    """The model files, downloaded if needed and checked, without loading the big ones."""

    rule: ColourRule
    manifest_sha256: str
    files: dict  # the manifest's "files": {path: {sha256, model_version, ...}}

    @classmethod
    def check(cls, models_dir=MODELS_DIR) -> ModelFiles:
        files = read_manifest(models_dir)["files"]
        for rel in files:
            verified_path(rel, models_dir)
        return cls(ColourRule.load(models_dir), sha256_file(Path(models_dir) / MANIFEST), files)


@dataclass(frozen=True)
class Models:
    """Every frozen model file the analysis uses, each checked against the manifest when loaded."""

    unet: UNet
    trees: Trees
    rule: ColourRule
    manifest_sha256: str
    files: dict  # the manifest's "files": {path: {sha256, model_version, ...}}

    @classmethod
    def load(cls, models_dir=MODELS_DIR) -> Models:
        return cls(
            unet=UNet.load(models_dir),
            trees=Trees.load(models_dir),
            rule=ColourRule.load(models_dir),
            manifest_sha256=sha256_file(Path(models_dir) / MANIFEST),
            files=read_manifest(models_dir)["files"],
        )


@dataclass(frozen=True)
class MethodMap:
    """One method's answer for one slice."""

    classes: np.ndarray  # class per pixel (classes.py)
    heat: np.ndarray  # A and B: probability of dead. C: how pale the pixel is
    unsure: np.ndarray | None  # None for Method C, which gives no probabilities and marks no border

    @classmethod
    def from_probabilities(cls, prob: np.ndarray) -> MethodMap:
        classes = to_map(prob)
        return cls(classes, prob[..., DEAD], muscle(classes) & (prob.max(-1) < UNSURE_BELOW))

    @property
    def muscle_px(self) -> int:
        return int(muscle(self.classes).sum())

    def share(self, mask: np.ndarray) -> float:
        """A mask's share of the muscle in %, NaN without muscle."""
        n = self.muscle_px
        return 100.0 * int(mask.sum()) / n if n else math.nan

    @property
    def dead_pct(self) -> float:
        return self.share(self.classes == DEAD)

    @property
    def border_pct(self) -> float:
        return math.nan if self.unsure is None else self.share(self.classes == BORDER)

    @property
    def unsure_pct(self) -> float:
        return math.nan if self.unsure is None else self.share(self.unsure)

    @property
    def many_unsure(self) -> bool:
        return self.unsure_pct > UNSURE_FLAG_PCT  # False when NaN

    def enlarged(self, shape: tuple[int, int]) -> MethodMap:
        def grow(x, how):
            return cv2.resize(x, (shape[1], shape[0]), interpolation=how)

        unsure = None if self.unsure is None else grow(self.unsure.astype(np.uint8), cv2.INTER_NEAREST) > 0
        return MethodMap(grow(self.classes, cv2.INTER_NEAREST), grow(self.heat, cv2.INTER_LINEAR), unsure)


@dataclass(frozen=True)
class SliceAnalysis:
    corrected: np.ndarray  # the photo after the lighting correction (RGB uint8)
    a: MethodMap
    b: MethodMap
    c: MethodMap
    qc_flags: tuple[str, ...]

    @property
    def holes(self) -> np.ndarray:
        """Gaps enclosed by Method A's tissue: chambers and tears, not counted as tissue."""
        tissue = self.a.classes != NOT_TISSUE
        return ndi.binary_fill_holes(tissue) & ~tissue

    def numbers(self) -> dict:
        """The slice's numbers, one column each in the golden set's `per_slice.csv`."""
        out = {
            "tissue_px": self.a.muscle_px,
            "holes_removed_px": int(self.holes.sum()),
            "non_muscle_px": int((self.a.classes == NON_MUSCLE).sum()),
        }
        for k, m in (("a", self.a), ("b", self.b), ("c", self.c)):
            out |= {f"{k}_dead_pct": m.dead_pct, f"{k}_muscle_px": m.muscle_px}
            if m.unsure is not None:
                out |= {f"{k}_border_pct": m.border_pct, f"{k}_unsure_pct": m.unsure_pct}
        return out | {"qc_flags": ";".join(self.qc_flags)}

    def masks(self) -> dict[str, np.ndarray]:
        """Every boolean mask the app can show, by layer name."""
        out = {
            "tissue": muscle(self.a.classes),
            "holes_removed": self.holes,
            "non_muscle": self.a.classes == NON_MUSCLE,
        }
        for k, m in (("a", self.a), ("b", self.b), ("c", self.c)):
            out[f"{k}_dead"] = m.classes == DEAD
            if m.unsure is not None:
                out |= {f"{k}_border": m.classes == BORDER, f"{k}_unsure": m.unsure}
        return out


def qc_flags(file_name, shape, a: MethodMap, holes: np.ndarray) -> tuple[str, ...]:
    """Slice-level QC flags that need no other slice, in the order of QC_FLAGS."""
    checks = (
        not str(file_name).lower().endswith(TIFF_SUFFIXES) or shape[0] * shape[1] > MAX_PIXELS,
        a.many_unsure,
        bool(holes.any()),
    )
    return tuple(flag for flag, on in zip(QC_FLAGS, checks, strict=True) if on)


def assemble(file_name, corrected, a: MethodMap, b: MethodMap, c: MethodMap) -> SliceAnalysis:
    shape = corrected.shape[:2]
    sa = SliceAnalysis(corrected, a, b, c, ())
    return SliceAnalysis(corrected, a, b, c, qc_flags(file_name, shape, a, sa.holes))


def analyse_slice(rgb, file_name, models: Models, progress: Callable[[str], None] | None = None) -> SliceAnalysis:
    """Analyse one photo (RGB uint8). `file_name` decides the non-TIFF flag; `progress` hears each of STAGES."""
    tell = progress or (lambda stage: None)
    tell("front_end")
    shape = rgb.shape[:2]
    scale = math.sqrt(MAX_PIXELS / (shape[0] * shape[1]))
    small = rgb if scale >= 1 else cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    refl = reflectance(small)
    tell("method_a")
    a = MethodMap.from_probabilities(models.unet.probabilities(refl))
    tell("method_b")
    b = MethodMap.from_probabilities(models.trees.probabilities(pixel_features(small)[0]))
    tell("method_c")
    classes, stain = models.rule.classes(refl)
    c = MethodMap(classes, models.rule.paleness(stain), None)
    corrected = corrected_photo(refl)
    if scale < 1:
        a, b, c = (m.enlarged(shape) for m in (a, b, c))
        corrected = cv2.resize(corrected, (shape[1], shape[0]), interpolation=cv2.INTER_LINEAR)
    return assemble(file_name, corrected, a, b, c)
