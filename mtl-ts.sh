#!/usr/bin/env bash
# ============================================
# LLM Translator - macOS/Linux TypeScript TUI Launcher
# ============================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MENU_DIR="$SCRIPT_DIR/ts"
RUNTIME_VENV="$SCRIPT_DIR/.venv-runtime"

if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    echo >&2
    echo "ERROR: Node.js 20+ and npm are required to launch the TypeScript TUI." >&2
    echo "On Ubuntu/Debian, install Node.js 20+ (e.g. via NodeSource, nvm, or apt) and re-run." >&2
    echo >&2
    exit 1
fi

PYTHON_CMD=""
if [ -n "${LLM_TRANSLATOR_PYTHON:-}" ] && [ -x "${LLM_TRANSLATOR_PYTHON}" ]; then
    PYTHON_CMD="$LLM_TRANSLATOR_PYTHON"
elif [ -x "$RUNTIME_VENV/bin/python" ]; then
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
    fi
fi

if [ -n "$PYTHON_CMD" ]; then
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
else
    echo "WARNING: Python 3.11+ not found on PATH. Install python3 python3-venv python3-pip so the TUI can run pipeline phases." >&2
fi

if [ ! -d "$MENU_DIR/node_modules" ]; then
    echo "Installing TypeScript menu dependencies..."
    (cd "$MENU_DIR" && npm install)
fi

cd "$MENU_DIR"
exec npm start
