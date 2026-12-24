"""Frozen model files.

The engine loads a model file only if `models/manifest.json` lists it and its SHA-256 matches, so the same input always
gives the same number and every report can name the exact model used. The small files are in git. The U-Net is 98 MB, so
git leaves it out: it is downloaded once from the address in the manifest and checked like the others.

    uv run python -m ttc_pipeline.models      # download and check every model file now
"""

import hashlib
import json
import shutil
import urllib.request
import uuid
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parents[1] / "models"
MANIFEST = "manifest.json"
UNET = "unet/unet.onnx"
TREES = "trees/trees.joblib"
RULE = "rule/rule.json"


class ModelFileError(RuntimeError):
    """A model file is missing, unlisted, changed, or was made for a different engine."""


def sha256_file(path) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read_manifest(models_dir=MODELS_DIR) -> dict:
    path = Path(models_dir) / MANIFEST
    if not path.exists():
        return {"files": {}}
    return json.loads(path.read_text())


def _download(url: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}-{uuid.uuid4().hex}")
    try:
        with urllib.request.urlopen(url, timeout=60) as src, open(tmp, "wb") as out:
            shutil.copyfileobj(src, out)
        tmp.replace(path)
    except OSError as e:
        raise ModelFileError(f"Could not download models/{path.name} from {url}: {e}") from e
    finally:
        tmp.unlink(missing_ok=True)


def verified_path(rel, models_dir=MODELS_DIR) -> Path:
    """The path of a model file, after checking it against the manifest. Raises ModelFileError otherwise."""
    entry = read_manifest(models_dir)["files"].get(rel)
    if entry is None:
        raise ModelFileError(f"models/{rel} is not listed in models/{MANIFEST}")
    path = Path(models_dir) / rel
    if not path.exists():
        if "url" not in entry:
            raise ModelFileError(f"models/{rel} is missing. It is in git: git checkout -- engine/models/{rel}")
        _download(entry["url"], path)
    actual = sha256_file(path)
    if actual != entry["sha256"]:
        raise ModelFileError(
            f"models/{rel} has SHA-256 {actual[:12]}…, but the manifest expects {entry['sha256'][:12]}…. "
            "Refusing to load a model file that is not the frozen one."
        )
    return path


if __name__ == "__main__":
    for rel in read_manifest()["files"]:
        print(verified_path(rel))
