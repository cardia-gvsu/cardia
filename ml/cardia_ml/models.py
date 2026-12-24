"""The two ML candidates and the colour rule. Each learns from training slices only."""

import itertools

import cv2
import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestRegressor

from .colour import optical_density, reflectance, rough_tissue
from .data import ALIVE, BORDER, DEAD, NOT_TISSUE, K


def sample_pixels(s, n, seed):
    """Training pixels of one slice: 70% tissue, 15% close to its edge, 15% anywhere else. (ys, xs)"""
    rng = np.random.default_rng([seed, *s.name.encode()])
    tissue = s.truth != NOT_TISSUE
    near = cv2.dilate(tissue.astype(np.uint8), np.ones((31, 31), np.uint8)).astype(bool) & ~tissue
    out = []
    for m, share in ((tissue, 0.7), (near, 0.15), (~tissue & ~near, 0.15)):
        idx = np.flatnonzero(m)
        if len(idx):
            out.append(rng.choice(idx, min(int(n * share), len(idx)), replace=False))
    return np.unravel_index(np.concatenate(out), s.truth.shape)


class Trees:
    """Random forest or boosted trees on the hand-made pixel numbers."""

    def __init__(self, setting, cfg, seed):
        self.setting, self.cfg, self.seed = setting, cfg, seed

    def fit(self, X, Y):
        if self.setting["kind"] == "forest":  # learns the vote shares directly
            self.m = RandomForestRegressor(
                self.cfg.n_trees, min_samples_leaf=self.setting["leaf"], max_features="sqrt", max_samples=0.5,
                n_jobs=-1, random_state=self.seed,
            ).fit(X, Y)  # fmt: skip
        else:  # one row per class a pixel got votes for, weighted by its share
            r, c = np.nonzero(Y)
            self.m = HistGradientBoostingClassifier(
                max_iter=self.cfg.boost_rounds, max_leaf_nodes=self.setting["leaves"], learning_rate=0.08,
                l2_regularization=1.0, min_samples_leaf=100, max_features=0.5, early_stopping=False,
                random_state=self.seed,
            ).fit(X[r], c, sample_weight=Y[r, c])  # fmt: skip
        return self

    def predict(self, X):
        if self.setting["kind"] == "forest":
            p = self.m.predict(X)
        else:
            p = np.zeros((len(X), K))
            p[:, self.m.classes_] = self.m.predict_proba(X)
        p = np.clip(p, 0, None).astype(np.float32)
        return p / p.sum(1, keepdims=True)


class Head:
    """The small trained layer on top of frozen features."""

    def __init__(self, setting, cfg, seed):
        self.setting, self.cfg, self.seed = setting, cfg, seed

    def fit(self, X, Y):
        torch.manual_seed(self.seed)
        dev = X.device
        self.mean, self.std = X.float().mean(0), X.float().std(0) + 1e-3
        d = X.shape[1]
        if self.setting["head"] == "linear":
            self.net = torch.nn.Sequential(torch.nn.Dropout(0.3), torch.nn.Linear(d, K))
        else:
            self.net = torch.nn.Sequential(
                torch.nn.Dropout(0.3), torch.nn.Linear(d, 128), torch.nn.GELU(), torch.nn.Dropout(0.5), torch.nn.Linear(128, K)
            )  # fmt: skip
        self.net.to(dev).train()
        batch, epochs = 2048, self.cfg.head_epochs
        steps = epochs * -(-len(X) // batch)
        opt = torch.optim.AdamW(self.net.parameters(), lr=1e-3, weight_decay=0.05)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, steps)
        for _ in range(epochs):
            for i in torch.randperm(len(X), device=dev).split(batch):
                loss = torch.nn.functional.cross_entropy(self.net((X[i].float() - self.mean) / self.std), Y[i])
                opt.zero_grad()
                loss.backward()
                opt.step()
                sched.step()
        self.net.eval()
        return self

    @torch.inference_mode()
    def predict(self, X):
        return self.net((X.float() - self.mean) / self.std).softmax(1).cpu().numpy()

    def to(self, dev):
        self.net.to(dev)
        self.mean, self.std = self.mean.to(dev), self.std.to(dev)
        return self


class ColourRule:
    """No ML: tissue is what has colour; dead is cream with little stain; border has a bit more. Cut-offs from training."""

    @staticmethod
    def inputs(rgb8):
        od = optical_density(reflectance(rgb8)).astype(np.float32)
        od2 = cv2.GaussianBlur(od, (0, 0), 2)
        stain, cream = od2[..., 1] - od2[..., 0], od2[..., 2] - od2[..., 0]
        return od, stain, np.degrees(np.arctan2(stain, cream + 1e-4))

    def fit(self, slices, inputs, seed=0):
        def overlap(cut):
            r = []
            for s, (od, _, _) in zip(slices, inputs):
                m, t = rough_tissue(od, cut), s.truth != NOT_TISSUE
                r.append((m & t).sum() / (m | t).sum())
            return np.mean(r)

        self.tissue = max((0.06, 0.09, 0.12, 0.15), key=overlap)
        px = []
        for s, (_, st, ti) in zip(slices, inputs):
            m = np.isin(s.truth, (ALIVE, DEAD, BORDER))
            idx = np.random.default_rng(seed).choice(np.flatnonzero(m), 3000)
            px.append((st.ravel()[idx], ti.ravel()[idx], s.truth.ravel()[idx]))
        st, ti, t = (np.stack(a) for a in zip(*px))
        hearts = np.array([s.heart for s in slices])
        weight = np.array([1 / (hearts == h).sum() for h in hearts])
        best = -1.0
        for dead, border, tint in itertools.product(
            np.arange(0.12, 0.42, 0.02), np.arange(0.0, 0.18, 0.02), (35, 40, 45, 50, 60, 90)
        ):
            p = np.where((st < dead) & (ti < tint), DEAD, np.where((st < dead + border) & (ti < tint), BORDER, ALIVE))
            score = (weight * (p == t).mean(1)).sum() / weight.sum()
            if score > best:
                best, self.cuts = score, (float(dead), float(border), float(tint))
        return self

    def predict_map(self, inputs):
        od, st, ti = inputs
        dead, border, tint = self.cuts
        m = np.where((st < dead) & (ti < tint), DEAD, np.where((st < dead + border) & (ti < tint), BORDER, ALIVE))
        return np.where(rough_tissue(od, self.tissue), m, NOT_TISSUE).astype(np.uint8)


