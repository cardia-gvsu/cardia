# Cardia

Cardia measures infarct size on scanned TTC heart slices automatically, and teaches the science behind it with an interactive 3D heart. It is built as a local web app first (a browser UI plus a Python engine on your own computer) and will become a desktop app for Windows and macOS.

* **Live demo: <https://139-84-209-207.sslip.io>.** The real engine in public mode, redeployed on every push to `main` ([deploy/README.md](deploy/README.md)). Everyone who opens the link shares one library and can see, add and delete hearts (PLAN.md D14); backup, restore, cloud sync and the watch folder are off, and each browser keeps its own settings.
* The plan: [PLAN.md](PLAN.md)
* Setup and the rules that keep results the same everywhere: [below](#setup-on-a-new-machine)

## Layout

| Path | What | In git |
|---|---|---|
| `engine/` | Python engine: `ttc_pipeline/` (analysis), `cardia_api/` (the local API the web app calls, contract in `openapi.json`), `training/` (one-time training and Phase 0 checks), `models/`, `annotations/`, `tests/` | yes |
| `web/` | React + TypeScript web app: the landing page, Analyze (import, library, reports, export, sync), Learn (lessons, quizzes, the 3D heart) and Help. Layout: [web/README.md](web/README.md) | yes |
| `content/` | Learn lessons, glossary and quizzes, in English (`content/en/`) | yes |
| `cloud/` | The Supabase schema for cloud sync, with row-level security per workspace (off until the project's keys exist) | yes |
| `deploy/` | The public demo: server setup, Caddy (HTTPS on sslip.io) and the systemd service; `.github/workflows/deploy.yml` redeploys on every push to `main` | yes |
| `scripts/` | `setup.sh`, `check_data.py`, `study-data.sha256` | yes |
| `data/` | GVSU study scans and `.out` reference files (41 files, checked by SHA-256). Private but not secret: GVSU shared them for us to use as we like, deployment included | yes |
| `reference/` | The notebook's saved results (`results_local/`), the golden set (`golden/`) and Phase 0 outputs (`phase0/`); also, not in git, the notebook itself (team Drive) and a clone of the research repo (`research-repo/`) | yes, except the notebook, its caches and the research repo |

## Quick start

```bash
scripts/setup.sh   # git hooks and engine environment; checks tools and data
cd engine && uv run python -m cardia_api --mock   # the engine API with fake analysis, for UI work
cd engine && uv run python -m cardia_api          # the real engine
cd web && pnpm install --frozen-lockfile && pnpm dev   # the web app, in another terminal
```

The engine listens on 127.0.0.1 only and prints a link that opens the app (the dev server on port 5173) with a fresh token. How the app uses it: [engine/cardia_api/README.md](engine/cardia_api/README.md).

## Setup on a new machine

Clone the repo and run `scripts/setup.sh`. Then:

1. **Tools.** `setup.sh` reports anything missing. You need uv (any recent version; it installs Python 3.14.4 itself), Node 22.21.0 (`.nvmrc`, via nvm or fnm) and pnpm 10.20.0 (`corepack enable`).
2. **Study data.** The GVSU study set (30 scans and 11 `.out` files from 8 hearts) is in `data/`, in git. `python3 scripts/check_data.py` must report `41/41 study files present and identical`. Never edit these files; if one changes, restore it with `git checkout -- data/`.
3. **Reference material and models.** The notebook's saved results (`reference/results_local/`), the golden set (`reference/golden/`), the hand-marked hole outlines (`engine/annotations/`) and the model files (`engine/models/`) are in git. Two things are not: the notebook itself (22 MB, team Drive) and the research repo (`git clone https://github.com/Prince-Kunal/infarct-algorithms reference/research-repo`), which held the retired a\* cut. `uv run python -m training.calibrate_method_c` rebuilds Method C's cut file from the study scans, and `uv run python -m training.export_method_b` retrains and freezes Method B's 10 forests (about 1.5 hours). With the data and outlines in place, `cd engine && uv run python -m training.train_hole_model` rebuilds the hole model byte for byte, and `uv run python -m training.export_method_a` rebuilds Method A's forest file from the notebook's `final_model_K_Means_RF.joblib` in `reference/`.
4. **VS Code.** Select `engine/.venv/bin/python` as the interpreter (Python: Select Interpreter).

Re-run `scripts/setup.sh` whenever something seems off. It must print only `ok` lines.

### Keeping every machine consistent

| What | Pinned by | Rule |
|---|---|---|
| Python 3.14.4 + numpy 2.5.5, OpenCV 5.1.0, scikit-learn 1.9.1 … | `engine/.python-version`, `engine/uv.lock` | Install with `uv sync --locked`. Change versions only in a PR that says why |
| Node 22.21.0, pnpm 10.20.0 | `.nvmrc`, `packageManager` in `web/package.json` | Install with `pnpm install --frozen-lockfile` |
| Line endings, indentation | `.gitattributes`, `.editorconfig` | LF everywhere |
| Study data | `scripts/study-data.sha256` | `check_data.py` must pass before running engine tests |
| Model files | `engine/models/manifest.json` (SHA-256 per file, Phase 0) | The engine refuses a file whose hash doesn't match |
| Formatting and lint | `ruff` (engine); `oxlint` (web) | CI runs them on every PR (`.github/workflows/engine.yml` on macOS + Linux, `.github/workflows/web.yml`) |
| Git hooks | `.githooks/` via `core.hooksPath` | Set by `setup.sh` |

* **Lab data in git (decided 2026-11-23).** The study set, models, hole outlines, notebook results and golden set are committed. The data is private but not secret: GVSU shared it for us to use as we like, deploying it included (confirmed 2026-11-28). Add new lab data only in a PR that says what it is and where it comes from.
* **Engine output is fixed.** Porting code must not change any number (PLAN.md §7). An intended change bumps the pipeline version and regenerates the golden set, and the PR says why.
* **Large files.** The pre-commit hook blocks pickled caches (`*.pkl`) and files over 5 MB, so the notebook (22 MB) and its caches stay on the team Drive.

## Study data at a glance

* 30 slices from 8 hearts. All are RGB TIFFs, about 300–700 px per side, and tagged 1200 dpi (0.0212 mm per pixel).
* References: Ref-0 is the professor's `*InfSize.out` for all 8 hearts. Ref-YHS (`*InfSizeYHS.out`) covers hearts 109, 119 and 129, 11 slices in total.
* 10 hand-marked holes on 8 slices (from notebook Step 21), in `engine/annotations/holes/`.

## Three methods (2026-11-25): A and B compared, C apart

Every slice is measured three ways (PLAN.md D13). The app shows **Method A** and **Method B** side by side, because they are the same machine-learning recipe with a different teacher, and **Method C** apart, because it is a colour rule with no machine learning. Method A is the default headline.

| | Method A: K-Means + RF | **Method B: DBSCAN + RF** | Method C: stain ratio |
|---|---|---|---|
| What decides dead | A random forest on 22 numbers per pixel; p ≥ 0.5 | The same 22 numbers and forest recipe; p ≥ 0.5 | Less than half the red stain of living muscle, leaning cream |
| Taught by | K-Means (3 colour groups) | DBSCAN (dense colour crowds), its settings tuned against Ref-1; 10 forests, p averaged | Nothing: two reference colours from the study photos |
| Source | `GVSU_Infarct_Pipeline_main.ipynb`, frozen forest | `GVSU_Infarct_Pipeline_dbscan_search.ipynb` "Tuned DBSCAN + RF", trained here (model 2.0.0) | Designed 2026-11-24 (was Method B in pipeline 0.5.x) |

**Method B** (`engine/training/method_b.py`, a step-for-step port of the notebook's `DBSCANTuned`, `tune_dbscan` and `fit_model`). DBSCAN's settings are picked on the training hearts in two stages: every colour scale × eps × min points × groups × matching scored by how well DBSCAN alone matches Ref-1, then the best 4 per matching with every example rule and cut-off scored through a small forest. Model 2.0.0 (pipeline 0.7.0, 2026-11-30) does this on the engine's own tissue masks, scoring a setting only where Ref-1 has a label, and repeats it for 10 random seeds (42, 1–9): each seed gets its own DBSCAN settings and its own forest (150 trees, 2,000 pixels per class per slice), and the app averages the 10 forests' dead probabilities. `engine/training/export_method_b.py` tunes and trains them (about 1.5 hours on 24 threads) and freezes them in `engine/models/dbscan_rf/`; its 80 held-out tunings match the research paper's run exactly. Model 1.0.0 tuned on the notebook's tissue masks but trained on the engine's, and one held-out tuning found no colour groups at all.

Held-out results from `engine/training/scorecard.py` (each heart scored by a model that never saw it; heart % weighted by slice weight):

| Check | Method A | **Method B** | Method C |
|---|---|---|---|
| Time-control hearts 108 / 109 / 119 / 129 (YHS: — / 1.5 / 3.0 / 4.4) | 21.8 / 6.7 / 25.0 / 34.2% | 21.1 / 7.0 / 25.0 / 31.1% | 6.6 / 0.5 / 10.7 / 8.8% |
| Infarct hearts 206 / 207 / 208 / 210 (Ref-1: 79.5 / 78.7 / 64.4 / 56.1) | 81.2 / 81.4 / 64.6 / 52.0% | 77.4 / 74.7 / 64.2 / 48.7% | 66.5 / 66.6 / 59.4 / 30.1% |
| Heart MAE vs Ref-1 / vs YHS | 4.1 / 19.0 pp | 4.2 / 18.1 pp | 12.1 / 4.3 pp |
| Dead-area overlap with Ref-1: Dice (ROC AUC) | 0.913 (0.963) | 0.880 (0.947) | 0.746 (0.886) |
| Edge ring, points (Ref-1: 12.1) | 15.4 | 21.4 | −0.5 |
| Mild / strong shadow (75% / 55% light): dead pixels that flip | 41% / 66% | 26% / 45% | 0.14% / 0.33% |
| Rotate + flip + 8% darker: mean (max) shift | 0.26 (0.62) pp | 0.26 (0.69) pp | 0.19 (1.91) pp |
| Shipped model vs held-out, mean slice difference | 2.2 pp | **2.5 pp** | 0.6 pp |

Method B scores each held-out heart with the average of 10 forests, each tuned and trained on the other 7 hearts with its own seed. Averaging matters: one forest's heart error against Ref-1 is 5.6 ± 0.7 pp across the 10 seeds, and a heart's result has a standard deviation of 4.0 pp across seeds on average (1.5 pp for an average of 5 forests). The shipped model, tuned on all 8 hearts, now reads 2.5 pp from its held-out versions per slice (model 1.0.0: 11.2 pp); on the time-control hearts it gives 19.3 / 8.2 / 25.9 / 25.7% (model 1.0.0: 28.0 / 14.3 / 33.8 / 41.2%). **Known limits of Method B:** DBSCAN's best settings still change with the seed and the training hearts (colour scale σ 1, 2 or 4; eps from the 2nd to the 35th percentile; extremes or split groups), which is why it ships as an average. Its settings were chosen to agree with Ref-1, so it is not independent of that reference; its pixel overlap with Ref-1 is below Method A's (Dice 0.880 vs 0.913); and strong shadows flip almost half of its dead pixels (Method A: two thirds). Like Method A, it reads the time-control hearts far above YHS.

Results stored before pipeline 0.7.0 keep the Method B numbers of model 1.0.0; import the heart's scans again to measure it with model 2.0.0 (the new results take the old ones' place). Results stored by pipeline 0.5.x show their stain ratio as Method C and no Method B; results from 0.3.0 or 0.4.0 show Method A only. To get every method, move the heart to the trash and import its scans again.

## Method C, "stain ratio" (2026-11-24; Method B until 2026-11-25)

Method C is a colour rule; the earlier a\* cut and the short-lived "stain hue" method are retired (PLAN.md D12): the a\* cut missed unstained tissue on the infarct hearts, the stain hue still missed the pale-pink and mottled tissue around it, and Method A calls pale pink tissue dead on the control hearts.

Method C asks of each pixel: **does it hold less than half the red stain of living muscle?**

* **Colour as light absorbed.** The paper flat field kept in linear light, unclipped (the 8-bit corrected image clips the red channel of under-exposed scans, 53% of 119IS80's tissue), turned into optical density per channel. Stain s = OD(green) − OD(red): formazan absorbs green, hardly any red. Tint θ = atan2(s, OD(blue) − OD(red)): unstained tissue absorbs blue. A shadow adds the same optical density to every channel, so neither number moves.
* **Dead = less than half the living stain, leaning cream.** Two reference colours come from the 30 study slices: clearly unstained tissue and clearly stained tissue. Tissue holding half the stain lies midway between them in optical density (Beer–Lambert): stain 0.309, tint 35.5°. Pixels below both are dead. The tint condition keeps out whitish-pink pale tissue, about as common on the control hearts as on the infarct hearts. The range and the borderline band are the same rule at 40% and 60% of the stain.
* **The slice edge is filled from inside.** Every slice's outer edge reads pale whatever its state (the tissue thins and the paper shows through). Pixels within 17 px of the outline take the colour from further in; 17 px is where the pale edge has recovered 90% of the way to the slice's plateau.
* **No reference or label sets any number.** With any one heart left out, the cut moves by at most 0.009 in stain and 0.6° in tint. `engine/training/calibrate_method_c.py` reproduces `engine/models/stain_ratio/stain_ratio.json`; YHS is read only afterwards.

Its held-out results are in the table above (they are unchanged from pipeline 0.5.0). By eye, Method C's dead area covers the cream and white-cream tissue and the mottled zones around it, and leaves red and salmon-pink muscle alone. **Known limits:** on the control hearts, pale non-muscle tissue (valves, fat, the base) and pale patches count as dead, so hearts 119 and 129 read 10.7% and 8.8% where YHS reads 3.0% and 4.4%; the line at half the living stain is a definition, not something checked against expert tracings, which cannot be obtained; its range (40–60% of the stain) does not contain YHS on 10 of 11 time-control slices.

## Phase 0 results (2026-11-23)

*Historical: the Method B column is the retired a\* cut, as scored on 2026-11-23. `reference/phase0/` now holds the scorecard of the three current methods (above).*

Both methods as the engine runs them, put through the same checks by `engine/training/scorecard.py`. Every number is held out: Method A scores each heart with a forest trained on the other 7; Method B scores each time-control heart with the cut chosen on the other two. None of the references is ground truth: Ref-0 is the professor's grayscale rule, Ref-1 the same rule inside the real tissue, Ref-YHS a second lab measurement that covers only hearts 109, 119 and 129. Details and decisions: PLAN.md §2d–§2h and §8.

| Check | Method A (K-Means + RF) | Method B (a\* cut) | Phase 0 rule |
|---|---|---|---|
| Time-control slices vs Ref-YHS, MAE | 22.2 pp | **2.4 pp** | B: ≤ 2.9 pp ✓ |
| Heart % vs Ref-YHS / Ref-1 / Ref-0, MAE | 19.0 / **4.0** / **7.7** pp | **2.1** / 24.5 / 20.5 pp | A: ≤ 5 pp vs YHS ✗ |
| Time-control hearts 108 / 109 / 119 / 129 (expected ≈ 0–5%) | 21.4 / 6.7 / 24.9 / 34.2% | 3.5 / 0.8 / 5.1 / 0.9% | |
| High-infarct hearts 206 / 207 / 208 / 210 (Ref-1: 79.5 / 78.7 / 64.4 / 56.1%) | 81.2 / 81.4 / 64.6 / 52.0% | 47.8 / 44.8 / 35.2 / 11.9% | |
| Dead-area overlap with Ref-1: Dice (ROC AUC) | **0.913** (0.963) | 0.562 (0.837) | |
| Edge ring, points (Ref-1: 12.1) | 15.3 | 12.9 | |
| Mild shadow (75% light): verdicts that flip under it | 40.9% | **3.2%** | < 5% (A ✗, B ✓) |
| Rotate + flip + 8% darker: mean (max) shift | 0.26 (0.62) pp | 0.37 (1.29) pp | ≤ 1.0 pp ✓ |
| Outline area vs slice weight, mean within-heart r | 0.930 | 0.950 | ≥ 0.95 (A ✗, B ✓) |
| Range contains YHS on time-control slices; slices ≤ 10 pp wide | 0 of 11; 100% | 6 of 11; 30% | both ✗ |
| Same file twice | bit-identical | bit-identical | ✓ |

* **What it means:** A agrees with the professor-based references, B with YHS, and they differ by 6–40 pp per heart. Expert tracings (Ref-2) are needed to say which is right (PLAN.md §13 items 9 and 13).
* **Decisions (2026-11-23):** both methods are shown side by side with no "methods disagree" flag (a warning was added on 2026-12-22); only Method B's range is shown; Method A ships as is with its limits stated and a shadow warning. Ranges and the A-or-B choice are revisited once the app is built.
* **Port checks:** the shared steps and Method B reproduce the notebook and the research repo exactly; Method A's frozen forest reproduces the notebook's printed results exactly (PLAN.md §2e).
* **Golden set:** the 30 slices as the engine analyses them, in `reference/golden/`, checked by `engine/tests/test_golden.py` against the hashes in `engine/tests/golden/golden.sha256`.
