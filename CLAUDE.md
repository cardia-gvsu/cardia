# Cardia: notes for Claude Code sessions

Read [PLAN.md](PLAN.md) for the product and [README.md](README.md) for setup.

## Rules

- **No AI attribution, ever.** Never add `Co-Authored-By: Claude`, "Generated with Claude Code", or a Claude session link to a commit message, PR title, PR body or comment. `.claude/settings.json` turns attribution off, and `.githooks/commit-msg` strips it as a backstop.
- Never change the git identity (`user.name` / `user.email`) set on a machine.
- **Lab data is committed (decided 2026-11-23: private but not secret; GVSU shared it for us to use as we like, deployment included, confirmed 2026-11-28).** `data/`, the small model files, `ml/labels/`, `reference/golden/` and `reference/v1/` are in git. Never edit them by hand. No `*.pkl` caches, and nothing over 5 MB (the notebook stays on the team Drive; the U-Net's file is an asset of the GitHub release `models-v2.0.0`).
- **Engine behaviour is pinned to the golden set** (PLAN.md §7, §14). An intended change bumps the pipeline version and regenerates it (`cd engine && uv run python tests/make_golden.py`).
- **The labels are AI-assisted tracings, not checked by an expert.** Write "agrees with AI-assisted tracing", never "accurate". Quote held-out scores only, and say that the U-Net was promoted from comparison to candidate after its first score was seen.
- Commit or push only when asked. Work on a branch and open a PR to `main`.

## Commands

- Setup check: `scripts/setup.sh`
- Engine: `cd engine && uv sync --locked`, then `uv run pytest` and `uv run ruff check .`
- Engine API: `cd engine && uv run python -m cardia_api [--mock]`; after changing the API, `uv run python -m cardia_api.openapi` rewrites the contract
- Models: `cd ml && uv sync`, then `uv run python -m cardia_ml all` (training and comparison; needs a GPU) and `uv run pytest`. `colour.py` and `features.py` must stay identical in `ml/cardia_ml/` and `engine/ttc_pipeline/`
- Web app: `cd web && pnpm install --frozen-lockfile`, then `pnpm dev`, `pnpm lint`, `pnpm test`
- Public demo: <https://139-84-209-207.sslip.io>, redeployed by `.github/workflows/deploy.yml` on every push to `main` (`deploy/README.md`)
- Data check: `python3 scripts/check_data.py`
- Design skill for web work: `npx skills experimental_install -a claude-code -y` restores the taste skill pinned in `skills-lock.json` (not committed: 40 MB of demo photos). It is written for marketing sites; in Cardia follow only its system, motion and access rules (as `web/src/index.css` does), not its heroes, photographs, effects or gate. Lenis stays even though the skill bans smooth-scroll libraries (Prince's call, 2026-11-23).
