#!/bin/sh
set -eu
UI_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PNEUMARX_DIR=${PNEUMARX_ROOT:-$(dirname "$UI_DIR")}
# Use the backend's existing environment; no npm or additional Python packages.
exec "$PNEUMARX_DIR/.venv/bin/python" "$UI_DIR/server.py" --project-root "$PNEUMARX_DIR" "$@"
