"""
Bible Writer — persists one volume's populated context.xml into a flat,
cumulative series bible for cross-volume continuity (PLANNING.md Step 6.6).

The bible is three plain, diff-able JSON files under bibles/<series_id>/: no
database, no vector store, and NOT the main pipeline's
publisher/author/anime-metadata bibles/*.json. term_lock.json holds names and
terms, verbatim_anchors.json the fixed lines, and series_pack.json the titles,
voices, closing bands, and lore.

context.xml remains the per-volume source of truth; the bible only ever reads
it. This writer covers what a context.xml can supply. The lore and the sample
lines need someone to read the volume: the receipt's left_to_write says what is
missing, and the bible-builder skill says how to write it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from src.Deepseek.common.atomic_io import atomic_write_json
from src.Deepseek.common.config import PIPELINE_ROOT, WORK_DIR, get_config_section
from src.utility.bible.core import BibleError, plan_bible
from src.utility.bible.generator import (
    bible_hash_of,
    discover_prequel_volumes,
    generate_bible_from_prequels,
    resolve_bible_display_info,
)

__all__ = [
    "BibleError",
    "bible_hash_of",
    "discover_prequel_volumes",
    "generate_bible_from_prequels",
    "resolve_bible_display_info",
    "run_write_bible",
]


def _bible_dir() -> Path:
    raw = get_config_section("prep").get("bible_dir", "bibles/")
    path = Path(raw)
    return path if path.is_absolute() else PIPELINE_ROOT / path


def run_write_bible(
    volume_id: str,
    series_id: Optional[str] = None,
    volume_number: Optional[int] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Merge this volume's context.xml into its series bible and return a receipt.

    With dry_run, nothing is written and the receipt shows what would be.
    """
    folder, docs, receipt = plan_bible(WORK_DIR / volume_id, _bible_dir(), series_id, volume_number)
    if receipt["changed"] and not dry_run:
        folder.mkdir(parents=True, exist_ok=True)
        for name, doc in docs.items():
            atomic_write_json(folder / f"{name}.json", doc)
    receipt["written"] = receipt["changed"] and not dry_run
    return receipt
