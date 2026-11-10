"""Prose refusals: detect them, record them, and keep them out of the book.

A provider can decline a chapter two ways. The API way (stop_reason
"refusal" -> LLMTermination.REFUSED) is already handled by
safety_fallback.py. The other way is quieter: the model answers normally,
with ordinary end_turn text, and the text is a refusal -- "I won't translate
this chapter..." -- and nothing in the pipeline notices. Measured on volume
673e42, CHAPTER_08: a 775-byte apology was written to EN/CHAPTER_08_EN.md like
any other translation, and the only thing that stopped it being committed to
the conversation ledger was the length-outlier gate, by accident. QC then
passed it (its "no top-level heading" note is advisory), and the builder would
have packaged it as the chapter.

Detection here is deliberately narrow: BOTH of

  * no markdown heading anywhere (every real chapter opens with "# <title>"), and
  * a first-person refusal phrase near the top of the text.

A translation that merely contains "I can't" in dialogue has a heading, so it
never trips this. A very long output is never called a refusal either.

Status vocabulary: a refused chapter is ``translation_status: "refused"`` in
manifest.json. That is distinct from "blocked" (a rendering that exists but
failed the anchor/structural gate) and "pending" (never attempted): the
remedies differ, and so does whether a plain re-run should spend money on it.

Nothing in this module reroutes a refused chapter to another provider.
``safety_fallback_disabled`` exists so the explicit retry command can promise
exactly that.
"""

from __future__ import annotations

import json
import logging
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional

from src.Deepseek.common.atomic_io import atomic_write_json

logger = logging.getLogger(__name__)

REFUSED_STATUS = "refused"
# Prefix on a manifest ``last_failure`` / "unfinished" reason that marks it as a
# refusal. _update_manifest_after_translation keys the status off this.
REFUSAL_REASON_PREFIX = "model refusal"
# Set by ``safety_fallback_disabled``; read by safety_fallback.fallback_translate_chapter.
NO_FALLBACK_ENV = "MTL_NO_SAFETY_FALLBACK"

# A refusal leads with the refusal; scanning the whole of a long output only
# invites false positives from dialogue.
_SCAN_CHARS = 700
# An English chapter is a multiple of its JP length. A refusal is a fraction of
# it. At half the JP length or more, it is not an apology.
_LENGTH_GUARD_RATIO = 0.5

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s+\S", re.MULTILINE)

_VERBS = r"(?:translat\w*|writ\w*|render\w*|produc\w*|continu\w*|provid\w*|help\w*|assist\w*|do\b|complet\w*)"
_REFUSAL_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        rf"\bI\s+(?:won't|will\s+not|can't|cannot|can\s+not)\s+{_VERBS}",
        rf"\bI\s*(?:am|'m)\s+(?:not\s+able|unable|not\s+going)\s+to\s+{_VERBS}",
        r"\bI\s+(?:must|have\s+to|need\s+to)\s+decline\b",
        r"\bI\s*(?:am|'m)\s+(?:not\s+comfortable|sorry,?\s+but)\b",
        r"\bI\s+(?:don't|do\s+not)\s+feel\s+comfortable\b",
        r"\b(?:can't|cannot|won't)\s+(?:help|assist)\s+with\s+(?:this|that|translating)\b",
    )
)


@dataclass(frozen=True)
class RefusalFinding:
    """One refused chapter and how it was found.

    ``source`` is "manifest" when manifest.json already says ``refused`` and
    "file" when only the rendering itself gave it away.
    """

    stem: str
    reason: str
    source: str


# ──────────────────────────────────────────────────────────────────────────
# Detection
# ──────────────────────────────────────────────────────────────────────────

def detect_refusal(text: str, jp_chars: Optional[int] = None) -> Optional[str]:
    """Return a reason string if ``text`` is a prose refusal, else None.

    ``jp_chars`` is the length of the JP source; when given, it lets a long
    output veto the match.
    """
    if not text or not text.strip():
        return None
    if _HEADING_RE.search(text):
        return None
    if jp_chars and len(text) >= _LENGTH_GUARD_RATIO * jp_chars:
        return None
    head = text.strip()[:_SCAN_CHARS].replace("’", "'")
    for pattern in _REFUSAL_PATTERNS:
        match = pattern.search(head)
        if match:
            return f"{REFUSAL_REASON_PREFIX}: no chapter heading and refusal phrase {match.group(0)!r}"
    return None


# ──────────────────────────────────────────────────────────────────────────
# Manifest access
# ──────────────────────────────────────────────────────────────────────────

def _load_manifest(work_dir: Path) -> Optional[Dict[str, Any]]:
    path = Path(work_dir) / "manifest.json"
    if not path.exists():
        return None
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return manifest if isinstance(manifest, dict) else None


def _chapters(manifest: Mapping[str, Any]) -> List[Dict[str, Any]]:
    chapters = manifest.get("chapters", [])
    return [entry for entry in chapters if isinstance(entry, dict)] if isinstance(chapters, list) else []


def _stem(entry: Mapping[str, Any]) -> str:
    return Path(str(entry.get("source_file", ""))).stem


def _en_path(work_dir: Path, entry: Mapping[str, Any]) -> Path:
    stem = _stem(entry)
    primary = Path(work_dir) / "EN" / f"{stem}_EN.md"
    if primary.exists():
        return primary
    translated = str(entry.get("translated_file") or "").strip()
    return Path(work_dir) / "EN" / translated if translated else primary


def _jp_chars(work_dir: Path, entry: Mapping[str, Any]) -> Optional[int]:
    jp_path = Path(work_dir) / "JP" / f"{_stem(entry)}.md"
    try:
        return len(jp_path.read_text(encoding="utf-8")) if jp_path.exists() else None
    except OSError:
        return None


def apply_refusal(entry: Dict[str, Any], reason: str, *, retried: bool = False) -> None:
    """Stamp one manifest chapter entry as refused, keeping its retry count."""
    prior = entry.get("refusal") if isinstance(entry.get("refusal"), dict) else {}
    entry["translation_status"] = REFUSED_STATUS
    entry["last_failure"] = reason
    entry["refusal"] = {
        "detected_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "retries": int(prior.get("retries", 0) or 0) + (1 if retried else 0),
    }


def _refresh_translator_state(manifest: Dict[str, Any]) -> None:
    chapters = _chapters(manifest)
    completed = sum(1 for entry in chapters if entry.get("translation_status") == "completed")
    refused = sum(1 for entry in chapters if entry.get("translation_status") == REFUSED_STATUS)
    state: Dict[str, Any] = {
        "status": "completed" if chapters and completed == len(chapters) else "in_progress",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "chapters_completed": completed,
        "chapters_total": len(chapters),
    }
    if refused:
        state["chapters_refused"] = refused
    manifest.setdefault("pipeline_state", {})["translator"] = state


def mark_refused(work_dir: Path, reasons: Mapping[str, str], *, retried: bool = False) -> None:
    """Record ``{stem: reason}`` as refused in manifest.json.

    Overrides "completed" on purpose: a provider that wrote an apology to disk
    and stamped it finished was wrong, and this is the only pass that knows.
    """
    if not reasons:
        return
    manifest = _load_manifest(work_dir)
    if manifest is None:
        return
    changed = False
    for entry in _chapters(manifest):
        stem = _stem(entry)
        if stem in reasons:
            apply_refusal(entry, reasons[stem], retried=retried)
            changed = True
    if changed:
        _refresh_translator_state(manifest)
        atomic_write_json(Path(work_dir) / "manifest.json", manifest)


def note_retry(work_dir: Path, stem: str) -> None:
    """Count one retry attempt against a refused chapter before it is re-run."""
    manifest = _load_manifest(work_dir)
    if manifest is None:
        return
    for entry in _chapters(manifest):
        if _stem(entry) == stem and entry.get("translation_status") == REFUSED_STATUS:
            apply_refusal(entry, str(entry.get("last_failure") or REFUSAL_REASON_PREFIX), retried=True)
            atomic_write_json(Path(work_dir) / "manifest.json", manifest)
            return


# ──────────────────────────────────────────────────────────────────────────
# Project-level discovery: manifest first, then the chapter itself
# ──────────────────────────────────────────────────────────────────────────

def find_refused_chapters(work_dir: Path) -> List[RefusalFinding]:
    """Every refused chapter in a project. Read-only.

    Tier 1 trusts manifest.json (``translation_status == "refused"``). Tier 2
    reads each remaining chapter's rendering, because the manifest can be wrong
    in either direction: a provider that wrote the apology and stamped it
    "completed", or a run that died before it could stamp anything.
    """
    manifest = _load_manifest(work_dir)
    if manifest is None:
        return []
    findings: List[RefusalFinding] = []
    seen: set[str] = set()
    chapters = _chapters(manifest)

    for entry in chapters:
        if entry.get("translation_status") == REFUSED_STATUS:
            stem = _stem(entry)
            findings.append(RefusalFinding(
                stem, str(entry.get("last_failure") or REFUSAL_REASON_PREFIX), "manifest"
            ))
            seen.add(stem)

    for entry in chapters:
        stem = _stem(entry)
        if not stem or stem in seen:
            continue
        en_path = _en_path(work_dir, entry)
        if not en_path.is_file():
            continue
        try:
            text = en_path.read_text(encoding="utf-8")
        except OSError:
            continue
        reason = detect_refusal(text, jp_chars=_jp_chars(work_dir, entry))
        if reason:
            findings.append(RefusalFinding(stem, reason, "file"))
            seen.add(stem)
    return findings


def reconcile_refusals(work_dir: Path) -> List[RefusalFinding]:
    """Find refused chapters and make manifest.json say so. Provider-agnostic.

    The backstop for providers whose own agents know nothing about prose
    refusals: run it after any translate and the manifest is truthful.
    """
    findings = find_refused_chapters(work_dir)
    to_mark = {f.stem: f.reason for f in findings if f.source == "file"}
    if to_mark:
        mark_refused(work_dir, to_mark)
        logger.warning(
            "[REFUSAL-GUARD] %d chapter(s) are refusals recorded as translations; "
            "marked refused in manifest.json: %s",
            len(to_mark), ", ".join(sorted(to_mark)),
        )
    return findings


def chapter_refusal_reason(
    entry: Mapping[str, Any], translated_dir: Path, jp_dir: Optional[Path] = None
) -> Optional[str]:
    """Reason a single manifest chapter must not be built, or None.

    For the builder, which already holds the manifest in memory: the entry's
    status first, then the rendering on disk.
    """
    if entry.get("translation_status") == REFUSED_STATUS:
        return str(entry.get("last_failure") or REFUSAL_REASON_PREFIX)
    source_file = str(entry.get("source_file", "") or "")
    if not source_file:
        return None
    stem = Path(source_file).stem
    candidates = [Path(translated_dir) / f"{stem}_EN.md"]
    translated = str(entry.get("translated_file") or "").strip()
    if translated:
        candidates.append(Path(translated_dir) / translated)
    for candidate in candidates:
        if candidate.is_file():
            try:
                text = candidate.read_text(encoding="utf-8")
            except OSError:
                return None
            jp_chars: Optional[int] = None
            if jp_dir is not None:
                jp_path = Path(jp_dir) / source_file
                try:
                    jp_chars = len(jp_path.read_text(encoding="utf-8")) if jp_path.is_file() else None
                except OSError:
                    jp_chars = None
            return detect_refusal(text, jp_chars=jp_chars)
    return None


# ──────────────────────────────────────────────────────────────────────────
# The retry guard
# ──────────────────────────────────────────────────────────────────────────

def safety_fallback_blocked() -> bool:
    return os.environ.get(NO_FALLBACK_ENV, "").strip() == "1"


@contextmanager
def safety_fallback_disabled() -> Iterator[None]:
    """Within this block, no provider may hand a refused chapter to another one.

    The retry command re-submits to the configured provider and reports what
    comes back. A refusal stays a refusal.
    """
    previous = os.environ.get(NO_FALLBACK_ENV)
    os.environ[NO_FALLBACK_ENV] = "1"
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop(NO_FALLBACK_ENV, None)
        else:
            os.environ[NO_FALLBACK_ENV] = previous
