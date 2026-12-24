"""Every choice that was fixed before the first score. Changing one after seeing results must be reported as extra work."""

from dataclasses import dataclass, field

DINO_IDS = {
    "small": "facebook/dinov3-vits16-pretrain-lvd1689m",
    "base": "facebook/dinov3-vitb16-pretrain-lvd1689m",
}


@dataclass(frozen=True)
class Config:
    seeds: tuple = (0, 1, 2, 3, 4)
    samples_per_slice: int = 4000  # training pixels drawn from each slice
    inner_stride: int = 3  # inner validation looks at every 3rd pixel in x and y
    trees_settings: tuple = (
        dict(kind="forest", leaf=5),
        dict(kind="forest", leaf=30),
        dict(kind="boosting", leaves=8),
        dict(kind="boosting", leaves=31),
    )
    n_trees: int = 200
    boost_rounds: int = 150
    dino_settings: tuple = (
        dict(backbone="small", head="linear"),
        dict(backbone="small", head="mlp"),
        dict(backbone="base", head="linear"),
        dict(backbone="base", head="mlp"),
    )
    head_epochs: int = 20
    unet_steps: int = 2000
    fake_backbone: bool = False  # random small network instead of DINOv3, for the smoke test only
    hearts: tuple = field(default=())  # empty = all 8
    slices_per_heart: int = 0  # 0 = all


SMOKE = Config(
    seeds=(0,),
    samples_per_slice=300,
    inner_stride=9,
    trees_settings=(dict(kind="forest", leaf=5), dict(kind="boosting", leaves=8)),
    n_trees=10,
    boost_rounds=5,
    dino_settings=(dict(backbone="small", head="linear"), dict(backbone="small", head="mlp")),
    head_epochs=2,
    unet_steps=2,
    fake_backbone=True,
    hearts=("109", "129", "208", "210"),
    slices_per_heart=1,
)
