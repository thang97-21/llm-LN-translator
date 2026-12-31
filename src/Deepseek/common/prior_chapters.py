"""Which earlier chapters a DeepSeek request may inherit, decided from disk.

One survey serves every caller that feeds DeepSeek accepted chapters: the
safety-refusal handoff, ``mtl retry-refused``, and the ordinary DeepSeek route.
manifest.json alone cannot answer the question. A batch run stamps "completed"
late, so a chapter refused mid-run used to be handed over with no history while
its finished neighbours sat in EN/ (volume 0dc375, CHAPTER_06).

Every chapter before the target is looked at, and each is either accepted or
skipped with a reason. A chapter known to be bad is never inherited: a refusal,
an empty file, or a rendering the fidelity gate rejected.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.Deepseek.common.refusal_guard import REFUSED_STATUS, detect_refusal
from src.Deepseek.common.structural_fidelity import (
    parse_chapter_titles,
    structural_blocking_reasons,
    structural_report,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PriorChapters:
    """Chapters before the target: ids to inherit, and why the rest are not."""

    accepted: List[str] = field(default_factory=list)
    skipped: Dict[str, str] = field(default_factory=dict)


def chapter_sort_key(chapter_id: str) -> Tuple[int, str]:
    """Natural sort key so CHAPTER_10 sorts after CHAPTER_09, not after 01."""
    digits = "".join(ch for ch in chapter_id if ch.isdigit())
    return (int(digits) if digits else 0, chapter_id)


def _manifest_statuses(work_dir: Path) -> Dict[str, Tuple[str, str]]:
    try:
        manifest = json.loads((work_dir / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    chapters = manifest.get("chapters") if isinstance(manifest, dict) else None
    return {
        Path(str(entry["source_file"])).stem: (
            str(entry.get("translation_status") or ""), str(entry.get("last_failure") or "")
        )
        for entry in (chapters if isinstance(chapters, list) else [])
        if isinstance(entry, dict) and entry.get("source_file")
    }


def survey_prior_chapters(work_dir: Path, chapter_id: str) -> PriorChapters:
    """Check every chapter before ``chapter_id`` on disk, in reading order."""
    work_dir = Path(work_dir)
    jp_dir, en_dir = work_dir / "JP", work_dir / "EN"
    statuses = _manifest_statuses(work_dir)
    try:
        titles = parse_chapter_titles((work_dir / "context.xml").read_text(encoding="utf-8"))
    except OSError:
        titles = {}
    ids = {path.stem for path in jp_dir.glob("CHAPTER_*.md")}
    ids |= {path.name[: -len("_EN.md")] for path in en_dir.glob("CHAPTER_*_EN.md")}
    target = chapter_sort_key(chapter_id)

    accepted: List[str] = []
    skipped: Dict[str, str] = {}
    for prior_id in sorted(ids, key=chapter_sort_key):
        if chapter_sort_key(prior_id) >= target:
            continue
        en_path, jp_path = en_dir / f"{prior_id}_EN.md", jp_dir / f"{prior_id}.md"
        status, failure = statuses.get(prior_id, ("", ""))
        if not en_path.is_file():
            skipped[prior_id] = "no English file on disk"
            continue
        en_text = en_path.read_text(encoding="utf-8")
        jp_text = jp_path.read_text(encoding="utf-8") if jp_path.is_file() else None
        refusal = detect_refusal(en_text, jp_chars=len(jp_text) if jp_text is not None else None)
        if not en_text.strip():
            skipped[prior_id] = "English file is empty"
        elif refusal:
            skipped[prior_id] = refusal
        elif status in (REFUSED_STATUS, "blocked"):
            skipped[prior_id] = f"manifest status {status}" + (f": {failure}" if failure else "")
        elif status != "completed" and statuses and jp_text is not None:
            # Not stamped yet. Apply the same completeness check that stamps it.
            reasons = structural_blocking_reasons(
                structural_report(jp_text, en_text, title_en=titles.get(prior_id))
            )
            if reasons:
                skipped[prior_id] = "failed the completeness check: " + "; ".join(reasons)
            else:
                accepted.append(prior_id)
        else:
            accepted.append(prior_id)
    return PriorChapters(accepted, skipped)


def rebuild_prior_conversation(manager: Any, work_dir: Path, chapter_id: str) -> PriorChapters:
    """Replace the DeepSeek ledger with every accepted chapter before the target.

    Each chapter is replayed as its full Japanese source and accepted English,
    which is what the batch routes send. Raises FileNotFoundError when an
    accepted chapter has no Japanese file.
    """
    work_dir = Path(work_dir)
    prior = survey_prior_chapters(work_dir, chapter_id)
    turns = []
    for prior_id in prior.accepted:
        jp_path = work_dir / "JP" / f"{prior_id}.md"
        en_path = work_dir / "EN" / f"{prior_id}_EN.md"
        if not jp_path.is_file():
            raise FileNotFoundError(f"Missing JP source for completed {prior_id}: {jp_path}")
        turns.append((prior_id, jp_path.read_text(encoding="utf-8"), en_path.read_text(encoding="utf-8"), en_path))
    manager.rebuild_from_completed_files(turns)
    logger.info(
        "[DEEPSEEK-HISTORY] %s: rebuilt from disk with %d accepted chapter(s): %s",
        chapter_id, len(turns), ", ".join(prior.accepted) or "none",
    )
    if prior.skipped:
        logger.warning(
            "[DEEPSEEK-HISTORY] %s: earlier chapter(s) NOT inherited: %s", chapter_id,
            "; ".join(f"{cid} ({reason})" for cid, reason in prior.skipped.items()),
        )
    return prior


def sync_prior_conversation(manager: Any, work_dir: Path, chapter_id: str) -> bool:
    """Rebuild the ledger only when it differs from the accepted chapters on disk.

    A normal sequential run always matches, so its cached prefix is untouched.
    Returns True when a rebuild happened.
    """
    if list(manager.represented_chapter_ids) == survey_prior_chapters(work_dir, chapter_id).accepted:
        return False
    try:
        rebuild_prior_conversation(manager, work_dir, chapter_id)
    except FileNotFoundError as exc:
        logger.warning("[DEEPSEEK-HISTORY] %s: history left as it was: %s", chapter_id, exc)
        return False
    return True
