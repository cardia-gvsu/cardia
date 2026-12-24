"""What the engine tells the UI about its methods and image layers."""

from ttc_pipeline import ColourRule
from ttc_pipeline.analysis import UNSURE_BELOW, UNSURE_FLAG_PCT

from .schemas import Layer, LayerInfo, MethodInfo

# The range runs from dead tissue alone to dead and border tissue together. Method C marks no border.
RANGE_SHOWN = {"a": True, "b": True, "c": False}
METHOD_NAMES = {"a": "Method A: U-Net", "b": "Method B: boosted trees", "c": "Method C: colour rule"}
# Saved with the settings, so a headline letter saved when it meant another method is recognised (app.py).
METHODS_MARK, METHOD_LETTERS = "methods", "a=unet b=trees c=rule"
LEARNED_RULE = (
    f"border tissue is reported beside dead; unsure: the most likely class has a probability under {UNSURE_BELOW:g}"
)


def dead_range(method: str, dead_pct: float | None, border_pct: float | None) -> dict:
    """A method's PctRange: dead alone to dead and border together."""
    if dead_pct is None or border_pct is None:
        return {"low_pct": None, "high_pct": None, "shown": False}
    return {"low_pct": dead_pct, "high_pct": dead_pct + border_pct, "shown": RANGE_SHOWN[method]}


def methods(rule: ColourRule) -> list[MethodInfo]:
    """In display order: the two learned methods side by side, then the colour rule."""
    return [
        MethodInfo(
            key="a",
            name=METHOD_NAMES["a"],
            kind="machine_learning",
            dead_rule="dead is the most likely of five classes (a neural network fine-tuned on AI-assisted tracings of "
            "the 30 study slices)",
            unsure_rule=f"{LEARNED_RULE}; more than {UNSURE_FLAG_PCT:g}% unsure flags the slice",
            range_shown=RANGE_SHOWN["a"],
        ),
        MethodInfo(
            key="b",
            name=METHOD_NAMES["b"],
            kind="machine_learning",
            dead_rule="dead is the most likely of five classes (boosted decision trees on 30 numbers per pixel, taught "
            "by the same tracings)",
            unsure_rule=LEARNED_RULE,
            range_shown=RANGE_SHOWN["b"],
        ),
        MethodInfo(
            key="c",
            name=METHOD_NAMES["c"],
            kind="colour_rule",
            dead_rule=f"little stain, leaning cream: stain under {rule.dead:.2g} and tint under {rule.tint:g}° (light "
            "absorbed, so shadows do not count)",
            unsure_rule="no machine learning: it marks no border and no unsure tissue",
            range_shown=RANGE_SHOWN["c"],
        ),
    ]


LAYERS = [
    LayerInfo(key=Layer.original, kind="photo", title="Original", description="The scan as imported"),
    LayerInfo(
        key=Layer.corrected,
        kind="photo",
        title="Lighting corrected",
        description="After the paper-based lighting correction; every method starts from it",
    ),
    LayerInfo(
        key=Layer.tissue,
        kind="mask",
        title="Muscle",
        description="Living, dead and border tissue found by Method A: what percentages are taken of",
    ),
    LayerInfo(
        key=Layer.holes_removed,
        kind="mask",
        title="Holes",
        description="Chambers and tears inside the slice, not counted",
    ),
    LayerInfo(
        key=Layer.non_muscle,
        kind="mask",
        title="Not muscle",
        description="Fat, vessels and connective tissue, not counted",
    ),
    *(
        info
        for letter in ("a", "b")
        for info in (
            LayerInfo(
                key=Layer(f"{letter}_dead"),
                kind="mask",
                title=f"Method {letter.upper()} dead",
                description="Dead is the most likely class",
            ),
            LayerInfo(
                key=Layer(f"{letter}_border"),
                kind="mask",
                title=f"Method {letter.upper()} border",
                description="Between dead and living; reported beside dead, not inside it",
            ),
            LayerInfo(
                key=Layer(f"{letter}_unsure"),
                kind="mask",
                title=f"Method {letter.upper()} unsure",
                description=f"The most likely class has a probability under {UNSURE_BELOW:g}",
            ),
            LayerInfo(
                key=Layer(f"{letter}_probability"),
                kind="heatmap",
                title=f"Method {letter.upper()} probability",
                description="Probability of dead for every muscle pixel",
            ),
        )
    ),
    LayerInfo(key=Layer.c_dead, kind="mask", title="Method C dead", description="Little stain, leaning cream"),
    LayerInfo(
        key=Layer.c_paleness,
        kind="heatmap",
        title="Method C paleness",
        description="How little stain each pixel holds: yellow = none, dark = twice Method C's cut-off or more",
    ),
    # Only in results stored before pipeline 2.0.0.
    LayerInfo(key=Layer.holes_uncertain, kind="mask", title="Uncertain holes", description="Cardia v1 only"),
    LayerInfo(key=Layer.filled, kind="mask", title="Filled in", description="Cardia v1 only"),
    LayerInfo(key=Layer.c_borderline, kind="mask", title="Method C borderline", description="Cardia v1 only"),
    LayerInfo(key=Layer.c_stain_missing, kind="heatmap", title="Method C stain missing", description="Cardia v1 only"),
]
