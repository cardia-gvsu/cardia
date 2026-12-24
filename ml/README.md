# Cardia v2: model comparison

Finds the best way to measure dead tissue in the 30 TTC slices, learning from AI-assisted tracings.

**What the labels are.** `labels/` holds the 3 to 5 independent AI tracings of each slice and their combination. No expert
checked them, so every score here means "agrees with AI-assisted tracing", never "is accurate".

**How they were traced.** [TRACING_RULE.md](TRACING_RULE.md) is the rule every tracer followed. Each slice was traced from
scratch 3 times, each time by a new instance of the AI model working from coded photos. If the dead share differed by more
than 5 points between runs, the slice got 2 more (5 slices), which makes 100 tracings. In the combined tracing a pixel takes
the class most runs gave it, or border if there is no majority.

## Run it

```bash
cd ml
uv sync                              # once, a few GB
uv run hf auth login                 # once, for DINOv3 (the key stays on this computer)
uv run python -m cardia_ml all       # checks access, GPU and labels, then runs the whole comparison
```

Afterwards, in this order:

```bash
uv run python -m cardia_ml unet      # gives the U-Net the same 5 seeds and changed-photo test (results-unet-check/)
uv run python -m cardia_ml final     # trains the winner on all 8 hearts (final/)
uv run python -m cardia_ml export    # writes the app's model files (engine/models/)
```

If it is interrupted, run the last command again: it carries on where it stopped. Results go to `results/` (`report.md`,
`summary.json`, tables, and pictures with dead in blue, border in yellow and non-muscle in orange); working files go to `outputs/`, which can be deleted afterwards.

## What it compares

| Method | Role |
| --- | --- |
| Forest or boosted trees on stain, colour and texture | candidate |
| Frozen DINOv3 with a small trained layer | candidate |
| Average of the two | candidate |
| U-Net | planned as a comparison with one seed; judged as a candidate only after its first score was seen |
| Colour rule refitted here, Cardia v1 Methods A, B and C | comparison only |

## How it is tested

- One heart is set aside and scored by a model that never saw it, eight times, with 5 random seeds.
- The settings of each candidate are chosen with the other seven hearts only (nested testing).
- Main score: average distance per heart between the measured and the traced dead %. Within 1 point, the better overlap on
  infarct hearts wins; if that is also equal (within 0.01), the simpler method wins.
- Everything in `cardia_ml/config.py` was fixed before the first score. Later changes must be reported as extra attempts.

Tests: `uv run pytest`. Code check: `uv run ruff check .`. Quick trial of the whole path with a fake backbone:
`uv run python -m cardia_ml all --smoke`.
