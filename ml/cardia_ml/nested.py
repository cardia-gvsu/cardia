"""Nested leave-one-heart-out testing.

Outer loop: one heart is set aside and scored once, at the end. Inner loop: the setting is chosen with the other hearts
only, by leaving out one of them in turn. A model that leaves out hearts A and B serves both "A outside, B inside" and the
reverse, so each pair is trained once.

Everything is saved under ml/outputs, so an interrupted run carries on where it stopped.
"""

import dataclasses
import itertools
import json
import time

import joblib
import numpy as np
import torch

from . import dino, unet
from .data import K
from .features import pixel_features
from .metrics import brier, near_tissue, percentages, slice_scores, to_map
from .models import ColourRule, Head, Trees, sample_pixels

CANDIDATES = ("trees", "dino")
CHUNK = 40_000


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


class Progress:
    def __init__(self, what, total):
        self.what, self.total, self.n, self.t0 = what, total, 0, time.time()

    def step(self, extra=""):
        self.n += 1
        left = (time.time() - self.t0) / self.n * (self.total - self.n)
        log(f"{self.what}: {self.n}/{self.total}, about {left / 60:.0f} min left {extra}")


class Study:
    """Slices, their inputs and the training pixels, for one run of the comparison."""

    def __init__(self, slices, cfg, out):
        self.slices, self.cfg, self.out = slices, cfg, out
        self.hearts = sorted({s.heart for s in slices})
        self._grids, self._samples = {}, {}
        out.mkdir(parents=True, exist_ok=True)
        # Saved steps are only reused for exactly the same settings.
        f, now = out / "config.json", json.dumps(dataclasses.asdict(cfg), indent=1)
        if not f.exists():
            f.write_text(now)
        elif f.read_text() != now:
            raise SystemExit(f"The settings changed since {out} was started. Move that folder away and run again.")

    # ---------- inputs ----------
    def prepare(self):
        d = self.out / "inputs"
        d.mkdir(exist_ok=True)
        for s in self.slices:
            f = d / f"{s.name}.pixels.npy"
            if not f.exists():
                x, names = pixel_features(s.rgb)
                _save_npy(f, x)
                (d / "pixel_feature_names.json").write_text(json.dumps(names))
        for b in sorted({c["backbone"] for c in self.cfg.dino_settings}):
            todo = [s for s in self.slices if not (d / f"{s.name}.{b}.npz").exists()]
            if not todo:
                continue
            log(f"Loading DINOv3 {b} on {dino.device()}")
            model = dino.load_backbone(b, self.cfg.fake_backbone)
            p = Progress(f"DINOv3 {b} features", len(todo))
            for s in todo:
                _save_npz(d / f"{s.name}.{b}.npz", **dino.feature_grids(model, s.rgb))
                p.step()
            del model

    def pixels(self, s):
        return np.load(self.out / "inputs" / f"{s.name}.pixels.npy", mmap_mode="r")

    def grids(self, s, b):
        if (s.name, b) not in self._grids:
            with np.load(self.out / "inputs" / f"{s.name}.{b}.npz") as z:
                self._grids[s.name, b] = {k: z[k] for k in z.files}
        return self._grids[s.name, b]

    def x(self, kind, setting, s, ys, xs, pixels=None, grids=None):
        px = np.asarray((self.pixels(s) if pixels is None else pixels)[ys, xs])
        if kind == "trees":
            return px
        g = dino.gather(self.grids(s, setting["backbone"]) if grids is None else grids, ys, xs)
        return torch.cat([g, torch.from_numpy(px).to(g.device)], 1)

    def training_set(self, kind, setting, slices, seed):
        X, Y = [], []
        for s in slices:
            key = (kind, setting.get("backbone"), s.name, seed)
            if key not in self._samples:
                ys, xs = sample_pixels(s, self.cfg.samples_per_slice, seed)
                x = self.x(kind, setting, s, ys, xs)
                self._samples[key] = (x if kind == "trees" else x.half().cpu(), s.votes[ys, xs])
            x, y = self._samples[key]
            X.append(x)
            Y.append(y)
        Y = np.concatenate(Y)
        if kind == "trees":
            return np.concatenate(X), Y
        X = torch.cat(X).to(dino.device())
        return X, torch.from_numpy(Y).to(X.device)

    # ---------- training and prediction ----------
    def fit(self, kind, setting, slices, seed):
        return (Trees if kind == "trees" else Head)(setting, self.cfg, seed).fit(
            *self.training_set(kind, setting, slices, seed)
        )

    def predict(self, kind, setting, model, s, stride=1, **inputs):
        h, w = s.truth.shape if "pixels" not in inputs else inputs["pixels"].shape[:2]
        yy, xx = np.mgrid[0:h:stride, 0:w:stride]
        ys, xs = yy.ravel(), xx.ravel()
        p = [
            model.predict(self.x(kind, setting, s, ys[i : i + CHUNK], xs[i : i + CHUNK], **inputs))
            for i in range(0, len(ys), CHUNK)
        ]
        return np.concatenate(p).reshape(*yy.shape, K).astype(np.float32)

    # ---------- inner loop ----------
    def inner(self, kind):
        settings = getattr(self.cfg, f"{kind}_settings")
        d = self.out / "inner" / kind
        d.mkdir(parents=True, exist_ok=True)
        pairs = list(itertools.combinations(self.hearts, 2))
        todo = [(p, n) for n in range(len(settings)) for p in pairs if not (d / f"{'-'.join(p)}.{n}.npz").exists()]
        bar = Progress(f"{kind}, choosing settings", len(todo))
        for pair, n in todo:
            model = self.fit(kind, settings[n], [s for s in self.slices if s.heart not in pair], 0)
            probs = {
                s.name: _pack(self.predict(kind, settings[n], model, s, self.cfg.inner_stride))
                for s in self.slices if s.heart in pair
            }  # fmt: skip
            _save_npz(d / f"{'-'.join(pair)}.{n}.npz", **probs)
            bar.step()

    def inner_probs(self, kind, n, outer, val):
        with np.load(self.out / "inner" / kind / f"{'-'.join(sorted((outer, val)))}.{n}.npz") as z:
            return {s.name: _unpack(z[s.name]) for s in self.slices if s.heart == val}

    def _inner_score(self, get):
        """(mean Brier, mean heart gap in dead %) over the inner hearts. `get(val)` gives that heart's probabilities."""
        st, b, gap = self.cfg.inner_stride, [], []
        for val, probs in get:
            ss = [s for s in self.slices if s.heart == val]
            b.append(np.mean([
                brier(probs[s.name], s.votes[::st, ::st], near_tissue(s.truth)[::st, ::st]) for s in ss
            ]))  # fmt: skip
            w = np.array([s.weight_mg for s in ss])
            diff = [percentages(probs[s.name].argmax(-1))[0] - percentages(s.truth)[0] for s in ss]
            gap.append(abs((w * diff).sum() / w.sum()))
        return float(np.mean(b)), float(np.mean(gap))

    def choose(self):
        """For each outer heart: the best setting of each candidate, and which candidate looked best from inside."""
        f = self.out / "chosen.json"
        if f.exists():
            return json.loads(f.read_text())
        chosen = {}
        for h in self.hearts:
            vals = [v for v in self.hearts if v != h]
            c = {}
            for kind in CANDIDATES:
                table = [
                    self._inner_score((v, self.inner_probs(kind, n, h, v)) for v in vals)
                    for n in range(len(getattr(self.cfg, f"{kind}_settings")))
                ]
                n = int(np.argmin([t[0] for t in table]))
                c[kind] = dict(setting=n, brier=table[n][0], gap=table[n][1], all=table)
            mixed = self._inner_score(
                (v, _mean(*(self.inner_probs(k, c[k]["setting"], h, v) for k in CANDIDATES))) for v in vals
            )
            c["average"] = dict(brier=mixed[0], gap=mixed[1])
            c["pick"] = min((*CANDIDATES, "average"), key=lambda k: c[k]["gap"])
            chosen[h] = c
            log(f"Heart {h} set aside: " + ", ".join(f"{k} setting {c[k]['setting']}" for k in CANDIDATES))
        f.write_text(json.dumps(chosen, indent=1))
        return chosen

    # ---------- outer loop ----------
    def outer(self, chosen):
        d = self.out / "outer"
        d.mkdir(exist_ok=True)
        todo = [
            (k, h, sd) for k in CANDIDATES for h in self.hearts for sd in self.cfg.seeds
            if not (d / f"{k}.{h}.{sd}.npz").exists()
        ]  # fmt: skip
        bar = Progress("Final test on hearts never seen", len(todo))
        for kind, h, sd in todo:
            setting = getattr(self.cfg, f"{kind}_settings")[chosen[h][kind]["setting"]]
            model = self.fit(kind, setting, [s for s in self.slices if s.heart != h], sd)
            if sd == self.cfg.seeds[0]:
                self.save_model(kind, h, model)
            probs = {s.name: _pack(self.predict(kind, setting, model, s)) for s in self.slices if s.heart == h}
            _save_npz(d / f"{kind}.{h}.{sd}.npz", **probs)
            bar.step()

    def outer_probs(self, kind, h, sd):
        if kind == "average":
            return _mean(*(self.outer_probs(k, h, sd) for k in CANDIDATES))
        with np.load(self.out / "outer" / f"{kind}.{h}.{sd}.npz") as z:
            return {k: _unpack(z[k]) for k in z.files}

    def save_model(self, kind, h, model):
        d = self.out / "models"
        d.mkdir(exist_ok=True)
        if kind == "trees":
            joblib.dump(model, d / f"{kind}.{h}.joblib", compress=3)
        else:
            torch.save(model.to("cpu"), d / f"{kind}.{h}.pt")
            model.to(dino.device())

    def load_model(self, kind, h):
        d = self.out / "models"
        if kind == "trees":
            return joblib.load(d / f"{kind}.{h}.joblib")
        return torch.load(d / f"{kind}.{h}.pt", weights_only=False).to(dino.device())

    # ---------- comparisons ----------
    def rule(self):
        f = self.out / "rule.npz"
        cuts = {}
        if not f.exists():
            inp = {s.name: ColourRule.inputs(s.rgb) for s in self.slices}
            maps = {}
            for h in self.hearts:
                train = [s for s in self.slices if s.heart != h]
                r = ColourRule().fit(train, [inp[s.name] for s in train])
                cuts[h] = dict(tissue=r.tissue, dead=r.cuts[0], border=r.cuts[1], tint=r.cuts[2])
                maps |= {s.name: r.predict_map(inp[s.name]) for s in self.slices if s.heart == h}
            (self.out / "rule_cuts.json").write_text(json.dumps(cuts, indent=1))
            _save_npz(f, **maps)
        with np.load(f) as z:
            return {k: z[k] for k in z.files}

    def unet_file(self, h, seed):
        return self.out / "unet" / (f"{h}.npz" if seed == 0 else f"{h}.{seed}.npz")

    def unet(self, seeds=(0,)):
        """Seed 0 belongs to the planned comparison. More seeds are the follow-up, which also tries changed photos."""
        (self.out / "unet").mkdir(exist_ok=True)
        last = seeds[-1]
        rows = self.out / "unet" / "robustness"
        rows.mkdir(exist_ok=True)
        extra = len(seeds) > 1
        todo = [
            (h, sd) for sd in seeds for h in self.hearts
            if not self.unet_file(h, sd).exists() or (extra and sd == last and not (rows / f"{h}.json").exists())
        ]  # fmt: skip
        bar = Progress("U-Net", len(todo))
        for h, sd in todo:
            net = unet.fit([s for s in self.slices if s.heart != h], self.cfg, sd, not self.cfg.fake_backbone)
            test = [s for s in self.slices if s.heart == h]
            _save_npz(self.unet_file(h, sd), **{s.name: _pack(unet.predict(net, s.rgb)) for s in test})
            if extra and sd == last:
                moved = []
                for s in test:
                    base = to_map(unet.predict(net, s.rgb))
                    for name, (change, undo) in CHANGES.items():
                        m = undo(to_map(unet.predict(net, np.ascontiguousarray(change(s.rgb)))))
                        moved.append(_moved("unet", name, s, base, m))
                (rows / f"{h}.json").write_text(json.dumps(moved))
            bar.step()

    def unet_robustness(self):
        d = self.out / "unet" / "robustness"
        return [r for h in self.hearts for r in json.loads((d / f"{h}.json").read_text())]

    def unet_probs(self, h, seed=0):
        with np.load(self.unet_file(h, seed)) as z:
            return {k: _unpack(z[k]) for k in z.files}

    # ---------- does a small change to the photo change the answer? ----------
    def robustness(self, chosen):
        f = self.out / "robustness.json"
        if f.exists():
            return json.loads(f.read_text())
        backbones = {}
        rows, bar = [], Progress("Changed photos", len(self.slices))
        for h in self.hearts:
            models = {k: self.load_model(k, h) for k in CANDIDATES}
            setting = {k: getattr(self.cfg, f"{k}_settings")[chosen[h][k]["setting"]] for k in CANDIDATES}
            b = setting["dino"]["backbone"]
            if b not in backbones:
                backbones[b] = dino.load_backbone(b, self.cfg.fake_backbone)
            for s in (s for s in self.slices if s.heart == h):
                base = {}
                for name, (change, undo) in {"none": (lambda x: x, lambda x: x), **CHANGES}.items():
                    img = np.ascontiguousarray(change(s.rgb))
                    px = pixel_features(img)[0]
                    p = {"trees": self.predict("trees", setting["trees"], models["trees"], s, 2, pixels=px)}
                    grids = dino.feature_grids(backbones[b], img)
                    p["dino"] = self.predict("dino", setting["dino"], models["dino"], s, 2, pixels=px, grids=grids)
                    p["average"] = (p["trees"] + p["dino"]) / 2
                    for k, v in p.items():
                        m = undo(to_map(v))
                        if name == "none":
                            base[k] = m
                            continue
                        rows.append(_moved(k, name, s, base[k], m))
                bar.step()
        f.write_text(json.dumps(rows))
        return rows


def _moved(method, change, s, before, after):
    a = before[: after.shape[0], : after.shape[1]]
    b = after[: a.shape[0], : a.shape[1]]
    return dict(
        method=method, change=change, slice=s.name, shift=percentages(b)[0] - percentages(before)[0],
        flipped=100 * float((a != b)[a != 0].mean()),
    )  # fmt: skip


def _shadow(x):
    ramp = np.linspace(1.0, 0.55, x.shape[1], dtype=np.float32)[None, :, None]
    lin = (x / 255.0) ** 2.2 * ramp
    return (lin ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)


def _gain(*g):
    return lambda x: np.clip(x * np.array(g, np.float32) + 0.5, 0, 255).astype(np.uint8)


def _same(m):
    return m


CHANGES = {
    "mirrored": (lambda x: x[:, ::-1], lambda m: m[:, ::-1]),
    "upside down": (lambda x: x[::-1, ::-1], lambda m: m[::-1, ::-1]),
    "8% darker": (_gain(0.92, 0.92, 0.92), _same),
    "shadow on one side": (_shadow, _same),
    "warmer colours": (_gain(1.0, 0.97, 0.92), _same),
}


def _pack(p):
    return (np.clip(p, 0, 1) * 255 + 0.5).astype(np.uint8)


def _unpack(q):
    p = q.astype(np.float32) + 1e-6
    return p / p.sum(-1, keepdims=True)


def _mean(a, b):
    return {k: (a[k] + b[k]) / 2 for k in a}


def _save_npy(f, x):
    tmp = f.with_suffix(".tmp.npy")
    np.save(tmp, x)
    tmp.replace(f)


def _save_npz(f, **arrays):
    tmp = f.with_name(f.name + ".tmp.npz")
    np.savez_compressed(tmp, **arrays)
    tmp.replace(f)


def score_all(study, methods, probs_or_map):
    """Rows of slice scores for each (method, heart, seed) that `probs_or_map` can supply."""
    rows = []
    for name, seeds in methods.items():
        for h in study.hearts:
            for sd in seeds:
                got = probs_or_map(name, h, sd)
                for s in study.slices:
                    if s.heart == h:
                        x = got[s.name]
                        r = slice_scores(s, x) if x.ndim == 2 else slice_scores(s, to_map(x), x)
                        rows.append(dict(method=name, seed=sd, **r))
    return rows
