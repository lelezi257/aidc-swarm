#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ -n "${AIDC_E2E_PYTHON:-}" ]; then
    exec "$AIDC_E2E_PYTHON" tests/integration/run_e2e.py "$@"
fi
exec uv run --frozen --extra test python tests/integration/run_e2e.py "$@"
