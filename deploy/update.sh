#!/usr/bin/env bash
# Run on the server by the GitHub Actions deploy (as root, through sudo): pull, reinstall, restart.
set -euo pipefail
cd /opt/cardia
# Match main exactly: a plain pull stops if main's history was ever rewritten.
sudo -u cardia git fetch origin main
sudo -u cardia git reset --hard origin/main
cd engine
sudo -u cardia -H uv sync --frozen --no-dev
systemctl restart cardia
systemctl is-active cardia
