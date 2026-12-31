#!/usr/bin/env bash
# ============================================
# LLM Translator - macOS/Linux CLI Launcher
# ============================================
# Usage:
#   ./mtl.sh extract <epub>
#   ./mtl.sh translate <volume_id>
#   ./mtl.sh build <volume_id>
#   ./mtl.sh run <epub>
#   ./mtl.sh list
# ============================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# -----------------------------------------------------------------------------
# Runtime interpreter resolution.
# Priority:
#   1. LLM_TRANSLATOR_PYTHON (explicit user override)
#   2. $SCRIPT_DIR/.venv-runtime/bin/python (dedicated Linux/macOS runtime venv,
#      auto-created when system Python is PEP 668 EXTERNALLY-MANAGED, e.g.
#      Ubuntu 24.04/26.04 LTS; kept separate from .venv/ which is for pytest)
#   3. python3 / python on PATH
# -----------------------------------------------------------------------------
PYTHON_CMD=""
RUNTIME_VENV="$SCRIPT_DIR/.venv-runtime"

if [ -n "${LLM_TRANSLATOR_PYTHON:-}" ] && [ -x "${LLM_TRANSLATOR_PYTHON}" ]; then
    PYTHON_CMD="$LLM_TRANSLATOR_PYTHON"
elif [ -x "$RUNTIME_VENV/bin/python" ]; then
    # Guard against a partial venv left behind by a failed ensurepip on Ubuntu
    # when python3-venv was missing on an earlier run.
    if "$RUNTIME_VENV/bin/python" -m pip --version >/dev/null 2>&1; then
        PYTHON_CMD="$RUNTIME_VENV/bin/python"
    else
        echo "Removing incomplete runtime venv at .venv-runtime/..." >&2
        rm -rf "$RUNTIME_VENV"
    fi
fi

if [ -z "$PYTHON_CMD" ]; then
    if command -v python3 >/dev/null 2>&1; then
        PYTHON_CMD="python3"
    elif command -v python >/dev/null 2>&1; then
        PYTHON_CMD="python"
    else
        echo >&2
        echo "ERROR: Python 3.11+ is required but not found." >&2
        echo "Install it via your OS package manager (e.g. sudo apt install python3 python3-venv python3-pip) and re-run." >&2
        echo >&2
        exit 1
    fi
fi

# On PEP 668 externally-managed system Pythons (Ubuntu 24.04/26.04 LTS, Debian 12+),
# pip cannot install into /usr/bin/python3. Bootstrap a dedicated .venv-runtime/ once.
if [ -z "${LLM_TRANSLATOR_PYTHON:-}" ] && [ "$PYTHON_CMD" != "$RUNTIME_VENV/bin/python" ]; then
    if "$PYTHON_CMD" -c "import pathlib, sys, sysconfig; sys.exit(0 if (sys.prefix == getattr(sys, 'base_prefix', sys.prefix) and (pathlib.Path(sysconfig.get_path('stdlib')) / 'EXTERNALLY-MANAGED').is_file()) else 1)" 2>/dev/null; then
        echo "System Python is externally managed (PEP 668). Creating runtime venv at .venv-runtime/..." >&2
        if ! "$PYTHON_CMD" -m venv "$RUNTIME_VENV"; then
            rm -rf "$RUNTIME_VENV"
            echo >&2
            echo "ERROR: Failed to create $RUNTIME_VENV. On Ubuntu/Debian, install python3-venv:" >&2
            echo "  sudo apt install python3-venv" >&2
            echo >&2
            exit 1
        fi
        PYTHON_CMD="$RUNTIME_VENV/bin/python"
    fi
fi

"$PYTHON_CMD" "$SCRIPT_DIR/scripts/ensure_deps.py" --quiet

exec "$PYTHON_CMD" "$SCRIPT_DIR/scripts/mtl.py" "$@"
