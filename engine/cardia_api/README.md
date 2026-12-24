# Cardia engine API

The local server the web app talks to (PLAN.md §6, milestone 1). It analyses slices on the computer it runs on and sends them nowhere else unless cloud sync is on; with `--public` that computer is the server visitors upload to. The contract is [`openapi.json`](openapi.json) (OpenAPI 3.1). This page is the short version.

## Run it

```bash
cd engine
uv run python -m cardia_api --mock      # fake analysis: no model files or lab data needed (for UI work)
uv run python -m cardia_api             # the real engine
```

It listens on `http://127.0.0.1:8765` and prints a link for the app:

```
Open the app: http://localhost:5173/#engine=http%3A%2F%2F127.0.0.1%3A8765&token=<token>
```

Options: `--open` opens that link in the browser, `--port`, `--origin <url>` (repeatable; the UI origins allowed, default the Vite dev server on port 5173), `--data-dir`, `--workers`.

**Mock mode** returns the real JSON shapes and real PNG layers. Its numbers are made up: "tissue" is the colourful pixels and "dead" the pale ones. Every result says `"mock": true` and `pipeline_version: "mock"`, so the UI should show a "demo data" badge. Any picture of a pink or red shape on white paper works as input.

## Connecting from the UI

1. Read `engine` and `token` from `location.hash`, keep them in `sessionStorage`, then clear the hash.
2. Send `Authorization: Bearer <token>` on every call. `GET /api/v1/engine` confirms the token works.
3. The token changes at every launch. If a call returns 401, ask the user to reopen the link the engine printed.

`GET /api/v1/health` needs no token and tells you whether the engine is up. While it runs, the engine also writes `<data dir>/engine.json` (`url`, `token`, `pid`), readable only by your user, for local tools such as a Vite plugin or, later, the desktop shell.

The engine refuses requests whose `Origin` is not an allowed UI origin (403) and whose `Host` is not `127.0.0.1` or `localhost` (400).

## The flow

| Step | Call | Notes |
|---|---|---|
| Import | `POST /api/v1/jobs` (multipart, field `files`, one or more; optional field `meta`) | Returns `202` and a `Job` right away. Heart ID and weight come from names like `206IS89mg.tif`; `meta` is a JSON list, one `{"heart_id"?, "weight_mg"?}` per file, for what the user typed where the name had nothing |
| Progress | `GET /api/v1/jobs/{job_id}` every ~0.5 s until `finished_at` is set | Each slice has `state`, `stage` and `progress` (0–1); the job has `progress` and `counts` |
| Cancel | `POST /api/v1/jobs/{job_id}/cancel` | Slices not yet started are cancelled; running ones (a few seconds each) finish and are kept |
| Slice report | `GET /api/v1/slices/{slice_id}` | `SliceResult`: tissue, Methods A, B and C, QC flags, versions, layer names |
| Layers | `GET /api/v1/slices/{slice_id}/layers/{layer}` | PNG at full resolution; see below |
| Library | `GET /api/v1/hearts?q=&group=&tag=&favourite=&trash=` | Hearts with their slices and numbers, most recently changed first. When a job finishes, its slices are filed into the heart with the same heart ID (made if needed), in upload order; each job slice then has `heart_key` |
| Heart report | `GET /api/v1/hearts/{heart_key}` | Details, slices in order (each with its weight and where it came from) and `summary`, the heart numbers |
| Edit a heart | `PATCH /api/v1/hearts/{heart_key}` | Only the fields sent change: experiment details, tags, favourite, and `slices` (new order, typed weights; slices left out are taken out of the heart) |
| Trash | `DELETE /api/v1/hearts/{heart_key}`, `POST …/restore` | Hearts stay in the trash 30 days (`purge_after`), then go for good. Slice results stay on disk |
| Any slices | `POST /api/v1/hearts/summary` with `{"slices": [{"slice_id": …, "weight_mg"?: …}]}` | Heart numbers for slices you choose, e.g. a preview before saving |
| Settings | `GET` / `PUT /api/v1/settings` | Headline method, theme, reduced motion, watch folder (the language fields stay `"en"`: the app is English only). Kept by the engine, so every browser sees the same. With `--public` it always answers the defaults and `PUT` is refused (`403`); each browser keeps its own |
| Watch folder | `GET /api/v1/watch` | Set `watch_folder` (absolute path) and `watch_enabled` in the settings. New scans saved there are imported within seconds as `source: "watch_folder"` jobs; files already there when the folder is chosen are not |
| All results | `GET /api/v1/slices` | Every stored slice result, newest first. Jobs are kept only until the engine stops; results and the library stay on disk |
| Methods paragraph | `GET /api/v1/hearts/{heart_key}/methods` | One English paragraph per method, the headline method first, with the pipeline version, model versions and SHA-256s, and the cut-offs. Demo (`--mock`) results get a warning instead. `409` when the slices come from different pipeline versions |
| CSV | `GET /api/v1/hearts/{heart_key}/slices.csv`, `GET /api/v1/hearts.csv?q=&group=&tag=&favourite=` | One row per slice of a heart; one row per library heart. Decimal point `.` always, empty cell for no value; only the ranges reports show (Methods A and B) |
| ZIP bundle | `GET /api/v1/hearts/{heart_key}/export.zip` | The original scans, every slice's `result.json` and layer PNGs, `heart.json`, both CSVs, `methods.txt`, `settings.json` and `manifest.json` (versions, model hashes, and the SHA-256 of every file in the bundle) |
| Study set | `GET /api/v1/study-set` | The hearts the pipeline was checked on (from `reference/golden`), each with every method's %, plus the pipeline version and model hash they were measured with. A report compares a heart with them only when those match. `404` in a build without the reference folder |
| Demo heart | `GET /api/v1/demo`, `GET /api/v1/demo/{name}` | Heart 206 from the study set (four real TTC scans), for the walkthrough: the list, then each scan byte for byte as `image/tiff`. The app imports them like any other scan. `404` in a build without the `data/` folder |
| Backup | `GET /api/v1/library/backup.zip` | The whole library in one ZIP: `library.sqlite3` (a consistent snapshot), every scan in `images/`, every slice folder in `slices/`, and `manifest.json` with the SHA-256 and size of each file. Never the engine's token |
| Restore | `POST /api/v1/library/restore` (multipart, field `backup`) | Adds a backup's hearts; never overwrites. Hearts already here (by key) are skipped, as are slices already filed in another heart; images and slice folders are copied only when missing; settings stay. Every file is checked against the manifest first, and a damaged or foreign file is refused (`400`) before anything changes. Returns a `RestoreReport` |
| Cloud sync | `GET /api/v1/sync`; `POST /sync/sign-in` `{email, password, create_account?}`, `POST /sync/sign-out`, `PUT /sync/workspace` `{workspace_id}`, `POST /sync/workspaces` `{name}`, `POST /sync/now` | `SyncStatus`: `state` (`not_configured`, `signed_out`, `syncing`, `synced`, `offline`, `error`), who is signed in, the workspace and the others, `read_only` for a viewer, `pending` changes, `last_sync_at`, `error`, devices. Off (`409` on sign-in) until the engine has `CARDIA_SUPABASE_URL` and `CARDIA_SUPABASE_ANON_KEY`, or runs with `--fake-cloud`. The engine syncs in the background every 30 s; `/sync/now` syncs and waits. See `cloud/README.md` |
| Learn progress | `GET` / `PUT /api/v1/learn-progress` `{progress}` | The Learn section's progress, kept by the engine so cloud sync can carry it; the app merges its own copy in before sending. With `--public` it is always `null` and `PUT` is refused (`403`) |

Downloads need the token too, so fetch them with the header and save the blob (`URL.createObjectURL` and a temporary `<a download>`). Each sends `Content-Disposition` with a file name. The PDF report is the web app's report page printed (PLAN.md §6).

A problem with one file fails that slice and leaves the rest of the job running. Each failed slice gets an `error.code`:

| `error.code` | Meaning |
|---|---|
| `unsupported_file` | The file type is not accepted |
| `file_too_large` | The file is over the size limit (`max_upload_mb`) |
| `duplicate` | The same image was already in this upload |
| `unreadable_image` | The file could not be read as an image |
| `analysis_failed` | The analysis itself failed |
| `engine_stopped` | The engine stopped before the slice finished |

Uploading a scan that was already analysed returns the stored result at once (`cached: true`, same `slice_id`).

## Numbers

* Percentages are 0–100; `null` means the method found no tissue. mm² values are `null` when the image has no DPI; mg values are `null` without a weight.
* Three methods (API 0.9.0, pipeline 2.0.0; PLAN.md §14). `GET /api/v1/engine` lists them with a `kind`: **Method A** "U-Net" (the default headline) and **Method B** "boosted trees" are `machine_learning`; **Method C** "colour rule" is a `colour_rule`, shown apart as a check. `headline_method` accepts `a` or `b` only.
* Percentages are shares of each method's own muscle (`muscle_px`: living + dead + border). `border_pct` is beside `dead_pct`, never inside it.
* Each method carries `range.shown`. **Show a range only when `shown` is true.** It runs from dead alone to dead and border together (A and B). Method C marks no border, so it has none.
* **Version 1 results** (`pipeline_version` starting with `0.`) came from different methods under the same letters. When the engine starts it measures them again from the stored scans; one whose scan is gone still opens, with `border_*` and `muscle_px` null and its old layers (`holes_uncertain`, `filled`, `c_borderline`, `c_stain_missing`). `method_b` and `method_c` may be null there. A heart with mixed pipeline versions has no summary.
* A headline method saved before API 0.9.0 meant another method under the same letter, so it falls back to Method A.
* `qc_flags`: `unvalidated_input` (not a TIFF, or over 600,000 pixels), `many_unsure` (Method A: > 15% of the muscle unsure), `holes_removed`; `uncertain_holes` only on version 1 results.
* A heart summary's `weighting` is `slice_weight`, or `tissue_area` when any weight is missing. The `weights_missing` flag marks the second case. `mixed_heart_ids` means the slices came from different heart IDs.
* Every result names the `pipeline_version`, the model files with their SHA-256, and the image's SHA-256. Show them in reports and exports (PLAN.md §1e).

## Layers

`GET /api/v1/engine` lists the layers with a title, a description and a `kind`:

| kind | PNG | How to show it |
|---|---|---|
| `photo` | RGB (`original`, `corrected`) | As the base image. Browsers can't show TIFF, so use these |
| `mask` | white where true, transparent elsewhere | Tint it with the theme colour: `background: var(--dead); mask-image: url(blob:…)` (or draw it on a canvas) |
| `heatmap` | RGBA, viridis colour map from p = 0 (dark blue) to 1 (yellow), transparent outside the tissue | Draw it as is; draw the legend from the same colour map |

An `<img src>` can't send the token, so fetch each layer with the header and show it through `URL.createObjectURL(blob)`. A layer never changes for a given `slice_id`, so cache it as long as you like.

## Types for the web app

Generate TypeScript types from the contract rather than writing them by hand, e.g. `pnpm dlx openapi-typescript ../engine/cardia_api/openapi.json -o src/api/engine.d.ts`. The `operationId`s (`createJob`, `getJob`, `getSlice`, `summariseHeart`, …) give function names to generated clients.

## Changing the API

Edit `schemas.py` / `app.py`, then run `uv run python -m cardia_api.openapi` to rewrite `openapi.json` and commit both. `tests/test_api.py` fails while the two differ. Until 1.0.0, `/api/v1` changes only by adding fields; anything else goes to the team first.

## Inside

| File | What |
|---|---|
| `app.py` | Routes |
| `schemas.py` | The contract's types |
| `security.py` | Host, origin and token checks |
| `jobs.py` | Job queue: a pool of worker processes (`spawn`), progress, cancel |
| `worker.py` | One slice in a worker: `ttc_pipeline.analyse_slice` (the function the golden set is made with), then the layers and `result.json` |
| `store.py` | The data folder: images by SHA-256 and one folder per slice |
| `library.py` | The library in SQLite (`<data dir>/library.sqlite3`): hearts, their slices, details, trash, settings |
| `hearts.py` | Heart records and heart numbers from stored results |
| `export/` | CSV tables, the ZIP bundle and the Methods paragraph |
| `watch.py` | The watch folder |
| `mock.py` | Fake analysis for `--mock` |

`tests/test_api_golden.py` runs the 30 study scans through the API and checks every number and mask against the golden set (it needs the U-Net's file, which it downloads once).
