#!/usr/bin/env bash
set -euo pipefail
CLAWD_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd -- "$CLAWD_ROOT"
export QT_QPA_PLATFORM=xcb
if [[ -x "$CLAWD_ROOT/.venv/bin/python" ]]; then
    exec "$CLAWD_ROOT/.venv/bin/python" -m clawd_pet "$@"
fi
exec /usr/bin/python3 -m clawd_pet "$@"
