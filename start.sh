#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec "${PYTHON:-python}" -m uvicorn backend.app.main:app --host "${HOST:-127.0.0.1}" --port "${PORT:-8010}"