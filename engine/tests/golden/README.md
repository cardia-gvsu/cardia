# Golden set

The outputs the engine must reproduce (PLAN.md §7, §14): the 30 study slices, run through all three methods by `tests/make_golden.py`. The files are in `reference/golden/`; `golden.sha256` here lists their hashes.

`per_slice.csv`, one row per slice:

| Column | Meaning |
|---|---|
| `file`, `heart`, `weight_mg` | From the file name |
| `image_sha256` | SHA-256 of the input TIFF (must match `scripts/study-data.sha256`) |
| `tissue_px`, `holes_removed_px`, `non_muscle_px` | Method A's muscle, and what it leaves out |
| `a_dead_pct`, `a_border_pct`, `a_unsure_pct`, `a_muscle_px` | Method A (U-Net): shares of its own muscle |
| `b_dead_pct`, `b_border_pct`, `b_unsure_pct`, `b_muscle_px` | Method B (boosted trees) |
| `c_dead_pct`, `c_muscle_px` | Method C (colour rule), which marks no border |
| `qc_flags` | Semicolon-separated flags |

`masks/` holds `tissue`, `holes_removed`, `a_dead`, `a_border`, `b_dead`, `b_border` and `c_dead` for each slice (PNG, 0/255). `meta.json` records the versions and the computer that made the set.

These are the shipped models, which saw all 8 hearts. **They are not a test score**: held-out scores are in `ml/results-unet-check/report.md`.

## Pass rules

`test_golden.py` allows every slice 0.1 points and asks for IoU ≥ 0.99 on every mask, with identical flags, on any computer. The same file twice must give identical output.

To regenerate after an intended change: bump `PIPELINE_VERSION`, then `cd engine && uv run python tests/make_golden.py`, and say why in the PR.
