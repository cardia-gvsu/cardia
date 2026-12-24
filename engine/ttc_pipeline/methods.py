"""The three methods. Each turns a photo into class probabilities (A, B) or a class map (C)."""

import json

import cv2
import joblib
import numpy as np
import onnxruntime
import sklearn

from .classes import ALIVE, DEAD, NOT_TISSUE, K
from .colour import corrected_photo, optical_density, rough_tissue
from .models import MODELS_DIR, RULE, TREES, UNET, ModelFileError, verified_path

# The network's encoder started from ImageNet weights, which expect colours on this scale.
MEAN, STD = np.array([0.485, 0.456, 0.406]), np.array([0.229, 0.224, 0.225])
FLIPS = ((), (2,), (3,), (2, 3))
CHUNK = 100_000


def softmax(x: np.ndarray, axis: int) -> np.ndarray:
    e = np.exp(x - x.max(axis, keepdims=True))
    return e / e.sum(axis, keepdims=True)


class UNet:
    """Method A. The photo is read four times (as it is, mirrored, upside down, both) and the answers averaged."""

    def __init__(self, path, threads: int = 0):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        options.enable_cpu_mem_arena = False  # give memory back after each slice: the demo server has 2 GB
        self.session = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])

    @classmethod
    def load(cls, models_dir=MODELS_DIR) -> UNet:
        return cls(verified_path(UNET, models_dir))

    def probabilities(self, refl: np.ndarray) -> np.ndarray:
        x = ((corrected_photo(refl) / 255.0 - MEAN) / STD).transpose(2, 0, 1).astype(np.float32)[None]
        h, w = x.shape[-2:]
        x = np.pad(x, ((0, 0), (0, 0), (0, -h % 32), (0, -w % 32)), mode="reflect")
        total = 0
        for flip in FLIPS:
            scores = self.session.run(None, {"photo": np.ascontiguousarray(np.flip(x, flip))})[0]
            total = total + np.flip(softmax(scores, 1), flip)
        return (total[0, :, :h, :w] / len(FLIPS)).transpose(1, 2, 0)


class Trees:
    """Method B: boosted decision trees on 30 numbers per pixel (features.py)."""

    def __init__(self, model):
        self.model = model

    @classmethod
    def load(cls, models_dir=MODELS_DIR) -> Trees:
        saved = joblib.load(verified_path(TREES, models_dir))
        if saved["sklearn_version"] != sklearn.__version__:
            raise ModelFileError(
                f"The trees were saved with scikit-learn {saved['sklearn_version']}, but the engine runs "
                f"{sklearn.__version__}. Use the pinned environment (uv sync --locked)."
            )
        return cls(saved["model"])

    def probabilities(self, features: np.ndarray) -> np.ndarray:
        h, w, f = features.shape
        x = features.reshape(-1, f)
        p = np.zeros((len(x), K), np.float32)
        for i in range(0, len(x), CHUNK):
            p[i : i + CHUNK, self.model.classes_] = self.model.predict_proba(x[i : i + CHUNK])
        return p.reshape(h, w, K)


class ColourRule:
    """Method C, no machine learning: tissue is what has colour; dead is cream with little stain.

    Its best fit to the tracings marks no border tissue, so it never reports any."""

    def __init__(self, info: dict):
        self.info = info
        self.tissue, self.dead = float(info["tissue"]), float(info["dead"])
        self.tint = float(info["tint"])

    @classmethod
    def load(cls, models_dir=MODELS_DIR) -> ColourRule:
        return cls(json.loads(verified_path(RULE, models_dir).read_text()))

    def classes(self, refl: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(class map, stain per pixel)"""
        od = optical_density(refl).astype(np.float32)
        od2 = cv2.GaussianBlur(od, (0, 0), 2)
        stain, cream = od2[..., 1] - od2[..., 0], od2[..., 2] - od2[..., 0]
        pale = np.degrees(np.arctan2(stain, cream + 1e-4)) < self.tint
        m = np.where((stain < self.dead) & pale, DEAD, ALIVE)
        return np.where(rough_tissue(od, self.tissue), m, NOT_TISSUE).astype(np.uint8), stain

    def paleness(self, stain: np.ndarray) -> np.ndarray:
        """0 at twice the dead cut-off or more, 0.5 at the cut-off, 1 without any stain."""
        return np.clip(1 - stain / (2 * self.dead), 0, 1)
