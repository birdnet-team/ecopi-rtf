#!/usr/bin/env bash
# Run one project instance with gunicorn.
#   scripts/serve.sh swamp 8050 /swamp
#   scripts/serve.sh amic 8051 /amic
set -euo pipefail
cd "$(dirname "$0")/.."
export CONFIG_FILE="configs/$1_config.yaml" PORT="$2" SITE_ROOT="${3-/$1}"
exec .venv/bin/gunicorn -c gunicorn.conf.py app:server
