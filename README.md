# Cardia

Cardia measures infarct size on scanned TTC heart slices automatically, and teaches the science behind it with an interactive 3D heart. It is built as a local web app first (a browser UI plus a Python engine on your own computer) and will become a desktop app for Windows and macOS.

* **Live demo: <https://139-84-209-207.sslip.io>.** The real engine in public mode, redeployed on every push to `main` ([deploy/README.md](deploy/README.md)). Everyone who opens the link shares one library and can see, add and delete hearts (PLAN.md D14); backup, restore, cloud sync and the watch folder are off, and each browser keeps its own settings.
* The plan: [PLAN.md](PLAN.md)
* Setup and the rules that keep results the same everywhere: [below](#setup-on-a-new-machine)

## Layout

| Path | What | In git |
|---|---|---|
| `engine/` | Python engine: `ttc_pipeline/` (analysis), `cardia_api/` (the local API the web app calls, contract in `openapi.json`), `models/`, `tests/` | yes, except the U-Net's file (98 MB, downloaded) |
| `ml/` | Training and comparison of the methods on the AI-assisted tracings, with the tracings (`labels/`) and the reports | yes, except the trained weights |
| `web/` | React + TypeScript web app: the landing page, Analyze (import, library, reports, export, sync), Learn (lessons, quizzes, the 3D heart) and Help. Layout: [web/README.md](web/README.md) | yes |
| `content/` | Learn lessons, glossary and quizzes, in English (`content/en/`) | yes |
| `cloud/` | The Supabase schema for cloud sync, with row-level security per workspace (off until the project's keys exist) | yes |
| `deploy/` | The public demo: server setup, Caddy (HTTPS on sslip.io) and the systemd service; `.github/workflows/deploy.yml` redeploys on every push to `main` | yes |
| `scripts/` | `setup.sh`, `check_data.py`, `study-data.sha256` | yes |
| `data/` | GVSU study scans, and the old `.out` files that nothing uses any more (41 files, checked by SHA-256). Private but not secret: GVSU shared them for us to use as we like, deployment included | yes |
| `reference/` | The golden set (`golden/`): what the engine must reproduce. `tracings.csv`: the reference percentages. `v1/`: version 1's outputs and the notebook's saved results | yes, except the notebook (team Drive) |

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
3. **Models.** Method B's and C's files are in `engine/models/`, in git. The U-Net's file is downloaded the first time the engine or its tests need it (98 MB, checked by SHA-256); `cd engine && uv run python -m ttc_pipeline.models` fetches it on its own. Retraining: [ml/README.md](ml/README.md).
4. **VS Code.** Select `engine/.venv/bin/python` as the interpreter (Python: Select Interpreter).

Re-run `scripts/setup.sh` whenever something seems off. It must print only `ok` lines.

### Keeping every machine consistent

| What | Pinned by | Rule |
|---|---|---|
| Python 3.14.4 + numpy 2.5.5, OpenCV 5.1.0, scikit-learn 1.10.0, ONNX Runtime … | `engine/.python-version`, `engine/uv.lock` | Install with `uv sync --locked`. Change versions only in a PR that says why |
| Node 22.21.0, pnpm 10.20.0 | `.nvmrc`, `packageManager` in `web/package.json` | Install with `pnpm install --frozen-lockfile` |
| Line endings, indentation | `.gitattributes`, `.editorconfig` | LF everywhere |
| Study data | `scripts/study-data.sha256` | `check_data.py` must pass before running engine tests |
| Model files | `engine/models/manifest.json` (SHA-256 per file) | The engine refuses a file whose hash doesn't match |
| Formatting and lint | `ruff` (engine); `oxlint` (web) | CI runs them on every PR (`.github/workflows/engine.yml` on macOS + Linux, `.github/workflows/web.yml`) |
| Git hooks | `.githooks/` via `core.hooksPath` | Set by `setup.sh` |

* **Lab data in git (decided 2026-11-23).** The study set, tracings, small model files, version 1 results and golden set are committed. The data is private but not secret: GVSU shared it for us to use as we like, deploying it included (confirmed 2026-11-28). Add new lab data only in a PR that says what it is and where it comes from.
* **Engine output is fixed.** A change that is not meant to must not move any number (golden set, PLAN.md §7). An intended change bumps the pipeline version and regenerates the golden set, and the PR says why.
* **Large files.** The pre-commit hook blocks pickled caches (`*.pkl`) and files over 5 MB, so the notebook (22 MB) and its caches stay on the team Drive.

## Study data at a glance

* 30 slices from 8 hearts. All are RGB TIFFs, about 300–700 px per side, and tagged 1200 dpi (0.0212 mm per pixel).
* **Reference: AI-assisted tracings** of all 30 slices, 3 to 5 per slice and combined, in `ml/labels/`, made under the rule in [`ml/TRACING_RULE.md`](ml/TRACING_RULE.md); the percentages are in `reference/tracings.csv`. The methods learn from them, are scored against them, and the app shows them beside the study hearts. No expert has checked them.
* The 11 `.out` files in `data/` come from a fixed brightness cut-off. They were version 1's reference and nothing uses them now; they stay as part of the data GVSU shared.

## The analysis, version 2 (2026-12-24)

Every slice is measured three ways. **Method A is the result; B and C are a check on it.** Full account: PLAN.md §14.

| | **Method A: U-Net** | Method B: boosted trees | Method C: colour rule |
|---|---|---|---|
| What it is | A neural network (ResNet-34 encoder, ImageNet start), fine-tuned end to end | Boosted decision trees on 30 numbers per pixel | Three cut-offs on the red stain, no machine learning |
| Taught by | AI-assisted tracings of the 30 slices | The same tracings | The same tracings (cut-offs only) |
| Gap to the tracings, per heart, mean (worst) | **1.8 (6.6) points** | 2.8 (8.9) | 3.6 (8.5) |
| Overlap with traced dead tissue, infarct hearts (Dice) | **0.877** | 0.865 | 0.832 |

Every score is **held out**: each heart was measured by a model trained on the other seven, with settings chosen inside those seven (nested leave-one-heart-out) and 5 random seeds. For scale, one tracing differs from the others by 2.1 points (Dice 0.899), and the version 1 methods from the same tracings by 21.8, 19.6 and 7.1 points.

Read these limits with the scores:

* **The labels are AI-assisted tracings, not checked by an expert.** No expert tracing of these slices was available. A score means "agrees with AI-assisted tracing", never "is accurate". The tracing was only partly blind: the tracers could see which heart numbers were controls.
* **The U-Net was promoted after its first score was seen.** The plan had it as a comparison with one seed. It then got the same 5 seeds and tests as the others and won by the rule written beforehand, which was not changed. The planned candidates' best result was 2.4 points (the average of trees and frozen DINOv3 features, which is not shipped).
* **Eight hearts, one lab.** The lead over the colour rule (p ≈ 0.08, Wilcoxon over 8 hearts) could still be luck; over the trees it is clearer (p ≈ 0.02). Expect larger errors on scans from elsewhere.
* **Heart 208** reads about 6.6 points too high: border and connective tissue are called dead.
* The shipped models saw all 8 hearts, so the numbers the app shows for the study hearts fit better than they would on a new heart.

Where things are: [`ml/`](ml/README.md) trains and compares the models and writes the app's model files; its reports are in `ml/results/` and `ml/results-unet-check/`. `engine/ttc_pipeline/` runs them. The U-Net's file (98 MB) is too big for git, so it is an asset of the GitHub release `models-v2.0.0`; the engine downloads it once and checks its SHA-256.

**Results stored by version 1** (pipeline 0.x) are measured again when the engine starts, if it still has the scan. Until then the app says they are not comparable.

Version 1 (K-Means + RF, DBSCAN + RF, stain ratio) learned from a fixed brightness cut-off instead of tracings, and read the control hearts as up to 34% dead. Its code and full scores are in git history before this change; its outputs are in `reference/v1/`.

## License

The code and the tracing rule are under the [MIT License](LICENSE). It does **not** cover:

* **The study photographs from GVSU, and files made from them:** `data/`, the tracings (`ml/labels/`, `reference/tracings.csv`), the trained models, and pictures and results that show or derive from the slices (`reference/`, `ml/results*/`). They are here so the results can be checked. Terms for reusing them are not settled yet, so please ask first.
* **The 3D heart models** in `web/public/models/`, by their authors under CC BY 4.0 ([credits](web/public/models/CREDITS.md)).
* Fonts and other third-party packages, which keep their own licenses.
