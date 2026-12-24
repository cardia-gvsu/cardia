"""Planned as a comparison, now the product (README.md): a U-Net whose encoder starts from ImageNet weights, trained end to end with heavy augmentation."""

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from .colour import corrected_photo, reflectance
from .data import K
from .dino import MEAN, STD, device


class UNet(nn.Module):
    def __init__(self, pretrained=True):
        super().__init__()
        from torchvision.models import ResNet34_Weights, resnet34

        r = resnet34(weights=ResNet34_Weights.IMAGENET1K_V1 if pretrained else None)
        self.enc = nn.ModuleList(
            [nn.Sequential(r.conv1, r.bn1, r.relu), nn.Sequential(r.maxpool, r.layer1), r.layer2, r.layer3, r.layer4]
        )
        ch = [64, 64, 128, 256, 512]
        self.dec = nn.ModuleList([self._block(ch[i] + ch[i - 1], ch[i - 1]) for i in range(4, 0, -1)])
        self.out = nn.Sequential(self._block(64, 32), nn.Dropout2d(0.2), nn.Conv2d(32, K, 1))

    @staticmethod
    def _block(i, o):
        return nn.Sequential(nn.Conv2d(i, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(),
                             nn.Conv2d(o, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU())  # fmt: skip

    def forward(self, x):
        skips, size = [], x.shape[-2:]
        for e in self.enc:
            x = e(x)
            skips.append(x)
        for d, s in zip(self.dec, reversed(skips[:-1])):
            x = d(torch.cat([F.interpolate(x, size=s.shape[-2:], mode="bilinear"), s], 1))
        return self.out(F.interpolate(x, size=size, mode="bilinear"))


def _input(rgb8):
    return torch.from_numpy(((corrected_photo(reflectance(rgb8)) / 255.0 - MEAN) / STD).transpose(2, 0, 1)).float()


def _crop(x, y, size, rng):
    """A random crop with random turn, zoom, flip, brightness and colour cast."""
    a, z = rng.uniform(0, 2 * np.pi), rng.uniform(0.75, 1.35)
    h, w = x.shape[-2:]
    c, s = np.cos(a) / z, np.sin(a) / z * rng.choice([-1, 1])
    t = torch.tensor([[c * size / w, -s * size / w, rng.uniform(-0.6, 0.6)], [s * size / h, c * size / h, rng.uniform(-0.6, 0.6)]])
    grid = F.affine_grid(t[None].float(), (1, 1, size, size), align_corners=False).to(x.device)
    x = F.grid_sample(x[None], grid, padding_mode="reflection", align_corners=False)[0]
    y = F.grid_sample(y[None], grid, padding_mode="reflection", align_corners=False)[0]
    gain = torch.tensor(rng.uniform(0.85, 1.15, (3, 1, 1)), device=x.device).float()
    return x * gain + float(rng.uniform(-0.3, 0.3)), y


def fit(slices, cfg, seed, pretrained=True):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    dev = device()
    data = [(_input(s.rgb).to(dev), torch.from_numpy(s.votes.transpose(2, 0, 1)).to(dev)) for s in slices]
    net = UNet(pretrained).to(dev).train()
    opt = torch.optim.AdamW(net.parameters(), lr=3e-4, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, cfg.unet_steps)
    scaler = torch.amp.GradScaler(dev.type, enabled=dev.type == "cuda")
    for _ in range(cfg.unet_steps):
        x, y = zip(*(_crop(*data[rng.integers(len(data))], 256, rng) for _ in range(8)))
        with torch.autocast(dev.type, torch.float16, enabled=dev.type == "cuda"):
            loss = F.cross_entropy(net(torch.stack(x)), torch.stack(y))
        opt.zero_grad()
        scaler.scale(loss).backward()
        scaler.step(opt)
        scaler.update()
        sched.step()
    return net.eval()


@torch.inference_mode()
def predict(net, rgb8):
    x = _input(rgb8)[None].to(device())
    h, w = x.shape[-2:]
    x = F.pad(x, (0, -w % 32, 0, -h % 32), mode="reflect")
    p = sum(net(x.flip(d)).softmax(1).flip(d) for d in ([], [2], [3], [2, 3])) / 4
    return p[0, :, :h, :w].permute(1, 2, 0).cpu().numpy()
