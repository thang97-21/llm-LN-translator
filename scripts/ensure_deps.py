#!/usr/bin/env python
"""
Runtime dependency detector and auto-installer for LLM Translator.

Uses only the Python standard library so it can run safely on a fresh machine
before any third-party package (dotenv, yaml, provider SDKs, etc.) is installed.

Usage:
    python scripts/ensure_deps.py           # Check and auto-install from requirements.txt
    python scripts/ensure_deps.py --check   # Check only (exit 1 if anything is missing)
    python scripts/ensure_deps.py --quiet   # Quiet pip install

Set LLM_TRANSLATOR_SKIP_DEP_CHECK=1 to bypass the check.
"""

from __future__ import annotations

import argparse
import importlib
import importlib.util
import os
import subprocess
import sys
import sysconfig
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_REQUIREMENTS = REPO_ROOT / "requirements.txt"
SKIP_ENV_VAR = "LLM_TRANSLATOR_SKIP_DEP_CHECK"

# (import_name, requirements.txt distribution name)
REQUIRED_MODULES: Tuple[Tuple[str, str], ...] = (
    ("anthropic", "anthropic"),
    ("openai", "openai"),
    ("google.genai", "google-genai"),
    ("yaml", "pyyaml"),
    ("dotenv", "python-dotenv"),
    ("lxml", "lxml"),
    ("bs4", "beautifulsoup4"),
    ("PIL", "Pillow"),
    ("tiktoken", "tiktoken"),
    ("mcp", "mcp"),
)


def _is_module_available(module_name: str) -> bool:
    """Return True if ``module_name`` can be resolved without importing it."""
    try:
        return importlib.util.find_spec(module_name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def _is_externally_managed(python_executable: Optional[str] = None) -> bool:
    """Return True if running on a PEP 668 externally-managed system Python."""
    if python_executable and Path(python_executable).resolve() != Path(sys.executable).resolve():
        return False
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        return False
    stdlib = sysconfig.get_path("stdlib")
    return bool(stdlib and (Path(stdlib) / "EXTERNALLY-MANAGED").is_file())


def find_missing_modules(
    required: Iterable[Tuple[str, str]] = REQUIRED_MODULES,
) -> List[Tuple[str, str]]:
    """Return ``(import_name, dist_name)`` pairs that are not installed."""
    return [(mod, dist) for mod, dist in required if not _is_module_available(mod)]


def ensure_dependencies(
    *,
    auto_install: bool = True,
    quiet: bool = False,
    requirements_path: Optional[Path] = None,
    python_executable: Optional[str] = None,
    required: Sequence[Tuple[str, str]] = REQUIRED_MODULES,
) -> bool:
    """Verify runtime dependencies and optionally install ``requirements.txt``.

    Returns True when all required modules are available (or the check is
    explicitly skipped via ``LLM_TRANSLATOR_SKIP_DEP_CHECK=1``), False otherwise.
    """
    if os.environ.get(SKIP_ENV_VAR, "").strip().lower() in {"1", "true", "yes"}:
        return True

    missing = find_missing_modules(required)
    if not missing:
        return True

    missing_names = ", ".join(dist for _, dist in missing)
    req_path = Path(requirements_path) if requirements_path is not None else DEFAULT_REQUIREMENTS
    py_exe = python_executable or sys.executable

    if not auto_install:
        if not quiet:
            print(
                f"Missing Python dependencies: {missing_names}\n"
                f"Run: \"{py_exe}\" -m pip install -r \"{req_path}\"",
                file=sys.stderr,
            )
        return False

    if not req_path.is_file():
        print(
            f"ERROR: Missing Python dependencies ({missing_names}), "
            f"and requirements file not found at {req_path}",
            file=sys.stderr,
        )
        return False

    if _is_externally_managed(py_exe):
        print(
            f"ERROR: Missing Python dependencies ({missing_names}), and {py_exe} is "
            "externally managed (PEP 668).\n"
            "Run via ./mtl.sh (which creates .venv-runtime/ automatically), or create a "
            "virtual environment and set LLM_TRANSLATOR_PYTHON to its python binary.",
            file=sys.stderr,
        )
        return False

    print(
        f"Missing Python dependencies ({missing_names}). "
        f"Installing from {req_path.name}...",
        file=sys.stderr,
    )
    cmd = [py_exe, "-m", "pip", "install", "-r", str(req_path)]
    if quiet:
        cmd.append("-q")

    proc = subprocess.run(cmd, check=False)
    importlib.invalidate_caches()
    still_missing = find_missing_modules(required)

    if proc.returncode != 0 or still_missing:
        still_names = ", ".join(dist for _, dist in still_missing) or missing_names
        hint = ""
        if sys.platform.startswith("linux") and not _is_module_available("pip"):
            hint = (
                "On Ubuntu/Debian, install pip/venv first:\n"
                "  sudo apt install python3-pip python3-venv\n"
                "Then re-run via ./mtl.sh (or ./mtl-ts.sh).\n"
            )
        print(
            f"\nERROR: Failed to install required Python dependencies ({still_names}).\n"
            f"{hint}"
            f"Please run manually:\n  \"{py_exe}\" -m pip install -r \"{req_path}\"\n",
            file=sys.stderr,
        )
        return False

    if not quiet:
        print("Python dependencies installed.", file=sys.stderr)
    return True


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ensure_deps",
        description="Detect missing LLM Translator Python dependencies and install requirements.txt.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check only; report missing packages and exit 1 without running pip.",
    )
    parser.add_argument(
        "--quiet", "-q",
        action="store_true",
        help="Pass -q to pip and suppress non-error status output.",
    )
    parser.add_argument(
        "--requirements",
        type=Path,
        default=DEFAULT_REQUIREMENTS,
        help=f"Path to requirements file (default: {DEFAULT_REQUIREMENTS.name}).",
    )
    args = parser.parse_args(argv)
    ok = ensure_dependencies(
        auto_install=not args.check,
        quiet=args.quiet,
        requirements_path=args.requirements,
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
