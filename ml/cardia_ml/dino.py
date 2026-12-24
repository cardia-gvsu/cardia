"""Frozen DINOv3 features.

Each photo is seen twice: enlarged 2x whole (one patch = 8 photo pixels) and enlarged 4x in overlapping tiles (one patch =
4 photo pixels). The backbone is never trained.
"""

import cv2
import numpy as np
import torch

from .colour import corrected_photo, reflectance
from .config import DINO_IDS

PATCH = 16
MEAN, STD = np.array([0.485, 0.456, 0.406], np.float32), np.array([0.229, 0.224, 0.225], np.float32)
VIEWS = (2, 4)


def device():
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def load_backbone(name, fake=False):
    from transformers import AutoModel, DINOv3ViTConfig, DINOv3ViTModel

    if fake:
        torch.manual_seed(0)
        cfg = DINOv3ViTConfig(hidden_size=48, intermediate_size=96, num_hidden_layers=2, num_attention_heads=3)
        model = DINOv3ViTModel(cfg)
    else:
        model = AutoModel.from_pretrained(DINO_IDS[name])
    return model.eval().requires_grad_(False).to(device())


@torch.inference_mode()
def _patches(model, img):
    """Patch features (h x w x D) of a float image whose sides are multiples of 16."""
    x = torch.from_numpy(((img - MEAN) / STD).transpose(2, 0, 1)[None]).to(device())
    t = model(pixel_values=x).last_hidden_state[0]
    if not torch.isfinite(t).all():
        raise RuntimeError("DINOv3 returned invalid numbers for this photo")
    h, w = img.shape[0] // PATCH, img.shape[1] // PATCH
    return t[-h * w :].reshape(h, w, -1).float()  # what comes before is the class and register tokens


def _starts(n, tile, step):
    if n <= tile:
        return [0]
    return sorted({*range(0, n - tile, step), n - tile})


def _view(model, photo, scale, tile):
    big = cv2.resize(photo, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255
    h, w = big.shape[:2]
    big = cv2.copyMakeBorder(big, 0, -h % PATCH, 0, -w % PATCH, cv2.BORDER_REFLECT_101)
    H, W = big.shape[0] // PATCH, big.shape[1] // PATCH
    T = tile // PATCH
    total, weight = None, torch.zeros(H, W, 1, device=device())
    for y in _starts(H, T, T * 3 // 4):
        for x in _starts(W, T, T * 3 // 4):
            f = _patches(model, big[y * PATCH : (y + T) * PATCH, x * PATCH : (x + T) * PATCH])
            h_, w_ = f.shape[:2]
            # Tile borders lack context, so overlapping tiles are blended with less weight near the border.
            ry = torch.minimum(torch.arange(h_) + 1, h_ - torch.arange(h_)).clamp(max=6)
            rx = torch.minimum(torch.arange(w_) + 1, w_ - torch.arange(w_)).clamp(max=6)
            k = (ry[:, None] * rx[None]).float()[..., None].to(device())
            if total is None:
                total = torch.zeros(H, W, f.shape[-1], device=device())
            total[y : y + h_, x : x + w_] += f * k
            weight[y : y + h_, x : x + w_] += k
    return (total / weight).half().cpu().numpy()


def feature_grids(model, rgb8):
    photo = corrected_photo(reflectance(rgb8))
    return {str(s): _view(model, photo, s, 1536 if s == 2 else 768) for s in VIEWS}


def gather(grids, ys, xs):
    """Features at photo pixels (n x 2D float32 on the device), read between patch centres."""
    dev = device()
    out = []
    y, x = torch.as_tensor(ys, device=dev).float(), torch.as_tensor(xs, device=dev).float()
    for s in VIEWS:
        g = torch.as_tensor(np.asarray(grids[str(s)]), device=dev)
        gy = ((y + 0.5) * s / PATCH - 0.5).clamp(0, g.shape[0] - 1)
        gx = ((x + 0.5) * s / PATCH - 0.5).clamp(0, g.shape[1] - 1)
        y0, x0 = gy.floor().long(), gx.floor().long()
        y1, x1 = (y0 + 1).clamp(max=g.shape[0] - 1), (x0 + 1).clamp(max=g.shape[1] - 1)
        wy, wx = (gy - y0)[:, None], (gx - x0)[:, None]
        top = g[y0, x0].float() * (1 - wx) + g[y0, x1].float() * wx
        low = g[y1, x0].float() * (1 - wx) + g[y1, x1].float() * wx
        out.append(top * (1 - wy) + low * wy)
    return torch.cat(out, 1)
