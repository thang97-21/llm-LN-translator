"""
DeepSeekPrepAgent — cached multi-turn context.xml preparation.

The active path preserves the Librarian context shell, full JP volume text,
optional series bible, and metadata-search evidence in one stable system
prefix. It returns one JSON node per generated block in a persisted sequential
conversation, then converts and assembles the nodes into context.xml
atomically. No Gemini, ChromaDB, or main-pipeline subprocess is involved.

The legacy unified and parallel callers remain available only as explicitly
selected recovery paths. Prep-specific conversation history is kept separate
from chapter-translation history so a prior ledger cannot be misread.
"""

from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

from src.Deepseek.common.atomic_io import atomic_write_json, atomic_write_text
from src.Deepseek.common.config import WORK_DIR, get_config_section
from src.utility.prep.block_prompts import MULTITURN_BLOCK_ORDER

logger = logging.getLogger(__name__)

_XML_FENCE_RE = re.compile(r"^```(?:xml)?\s*|\s*```$", re.MULTILINE)


class PrepError(RuntimeError):
    """Raised when prep cannot proceed (missing context.xml, malformed model output, ...)."""


# ══════════════════════════════════════════════════════════════════════════
# Minimal one-shot DeepSeek call (not DeepSeekClient — see module docstring)
# ══════════════════════════════════════════════════════════════════════════

def _call_deepseek_prep(system_instruction: str, user_message: str, *, volume_id: str) -> str:
    try:
        import anthropic as _anthropic_mod
    except ImportError as exc:
        raise PrepError(
            "Prep requires the Anthropic SDK (pip install anthropic) — "
            "DeepSeek uses an Anthropic-compatible API format."
        ) from exc

    cfg = get_config_section("prep")
    api_key_env = str(cfg.get("api_key_env", "DEEPSEEK_API_KEY"))
    api_key = os.getenv(api_key_env)
    if not api_key:
        raise PrepError(f"{api_key_env} not set — cannot run prep.")

    base_url = str(cfg.get("endpoint", "https://api.deepseek.com/anthropic")).rstrip("/")
    model = str(cfg.get("model", "deepseek-v4-pro"))
    max_output_tokens = int(cfg.get("max_output_tokens", 128000))
    effort = str(cfg.get("effort", "max"))
    timeout_seconds = float(cfg.get("http_timeout_seconds", 900))

    # Same env-var conflict avoidance as DeepSeekClient.__init__: the Anthropic
    # SDK auto-discovers ANTHROPIC_AUTH_TOKEN / ANTHROPIC_API_KEY, which may hold
    # Claude Code / platform keys that 401 against the DeepSeek endpoint.
    saved_auth_token = os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
    saved_api_key = os.environ.get("ANTHROPIC_API_KEY")
    try:
        os.environ["ANTHROPIC_API_KEY"] = api_key
        client = _anthropic_mod.Anthropic(
            base_url=base_url,
            timeout=timeout_seconds,
            max_retries=0,
        )
    finally:
        if saved_auth_token is not None:
            os.environ["ANTHROPIC_AUTH_TOKEN"] = saved_auth_token
        if saved_api_key is not None:
            os.environ["ANTHROPIC_API_KEY"] = saved_api_key
        else:
            os.environ.pop("ANTHROPIC_API_KEY", None)

    response = client.messages.create(
        model=model,
        max_tokens=max_output_tokens,
        system=system_instruction,
        messages=[{"role": "user", "content": user_message}],
        thinking={"type": "enabled"},  # DeepSeek ignores budget_tokens
        output_config={"effort": effort},
    )

    text_parts: List[str] = []
    thinking_parts: List[str] = []
    for block in getattr(response, "content", []):
        block_type = getattr(block, "type", None)
        if block_type == "text":
            text_parts.append(getattr(block, "text", "") or "")
        elif block_type == "thinking":
            thinking_parts.append(getattr(block, "thinking", "") or "")

    from src.Deepseek.common.token_telemetry import count_tokens, log_call
    usage = getattr(response, "usage", None)
    cache_hit_tokens = int(getattr(usage, "cache_read_input_tokens", 0) or 0) if usage is not None else 0
    total_input_tokens = count_tokens(system_instruction + "\n\n" + user_message, model)
    output_tokens = count_tokens("".join(text_parts) + "".join(thinking_parts), model)
    log_call(
        phase="prep",
        volume_id=volume_id,
        call_label="unified",
        model=model,
        cache_hit_tokens=cache_hit_tokens,
        fresh_tokens=max(0, total_input_tokens - cache_hit_tokens),
        output_tokens=output_tokens,
    )

    return "".join(text_parts).strip()


# ══════════════════════════════════════════════════════════════════════════
# Input assembly
# ══════════════════════════════════════════════════════════════════════════

def _read_jp_chapters(work_dir: Path) -> List[Tuple[str, str]]:
    jp_dir = work_dir / "JP"
    if not jp_dir.is_dir():
        raise PrepError(f"No JP/ directory for this volume at {jp_dir} — run extract first.")
    chapters = []
    for path in sorted(jp_dir.glob("*.md")):
        chapters.append((path.stem, path.read_text(encoding="utf-8")))
    if not chapters:
        raise PrepError(f"JP/ directory at {jp_dir} has no chapter files.")
    return chapters


def _wrap_jp_chapters(chapters: List[Tuple[str, str]]) -> str:
    parts = ["<jp_chapters>"]
    for chapter_id, text in chapters:
        parts.append(f'  <chapter id="{chapter_id}">')
        parts.append(text.strip())
        parts.append("  </chapter>")
    parts.append("</jp_chapters>")
    return "\n".join(parts)


def _extract_opf_title_jp(context_xml_text: str) -> str:
    try:
        root = ET.fromstring(context_xml_text)
    except ET.ParseError:
        return ""
    opf = root.find("opf_metadata")
    if opf is None or not opf.text:
        return ""
    try:
        opf_data = json.loads(opf.text)
    except (json.JSONDecodeError, TypeError):
        return ""
    for key in ("dc_title_jp", "title", "dc:title"):
        value = opf_data.get(key)
        if value:
            return str(value).strip()
    return ""


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


_EDITION_TAG_RE = re.compile(r"[【［\[][^】］\]]*(?:特典|特別版|電子|限定)[^】］\]]*[】］\]]")
_LABEL_TAG_RE = re.compile(r"[(（][^)）]*文庫[^)）]*[)）]")
# A volume marker ends the title or is set off from a subtitle by a space or a
# wave dash; a number inside the title itself (クラスで2番目) is neither.
_VOLUME_MARKER_RE = re.compile(
    r"^(?P<series>.+?)[\s　]*(?:第?[0-9０-９]{1,2}巻?|[①-⑳]|[Ⅰ-Ⅻ])(?:[\s　～〜~].*)?$"
)


def derive_series_title_jp(title_jp: str) -> str:
    """A volume's JP title without edition tags, label, volume number, or the
    subtitle that follows the number."""
    title = _LABEL_TAG_RE.sub("", _EDITION_TAG_RE.sub("", title_jp or "")).strip()
    match = _VOLUME_MARKER_RE.match(title)
    return match.group("series").strip() if match else title


def _title_key(title: str) -> str:
    """Comparison form: width-folded, with punctuation and spacing removed.
    Stores and hand-written bibles disagree on both."""
    title = re.sub(r"[【［][^】］]*[】］]", "", title or "")
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", title)).lower()


def discover_series_bible(
    context_xml_text: str,
    bible_dir: Path,
    explicit_series_id: Optional[str] = None,
) -> Optional[Tuple[str, Dict[str, Any]]]:
    """
    Best-effort sequel detection: match this volume's JP title against every
    bibles/<series_id>/series_pack.json's series_title_jp. Simplified sibling
    of the main pipeline's build_context_xml.py::_discover_series_id — good
    enough for "did we already translate volume 1 of this," not a general
    fuzzy-matching engine.
    """
    if not bible_dir.exists():
        return None

    if explicit_series_id:
        candidate = bible_dir / explicit_series_id
        if candidate.is_dir():
            return explicit_series_id, _load_bible_json(candidate)
        return None

    title_jp = _extract_opf_title_jp(context_xml_text)
    if not title_jp:
        return None
    title_key = _title_key(title_jp)
    series_key = _title_key(derive_series_title_jp(title_jp))

    for folder in sorted(bible_dir.iterdir()):
        if not folder.is_dir():
            continue
        pack_path = folder / "series_pack.json"
        if not pack_path.exists():
            continue
        try:
            pack = json.loads(pack_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        pack_key = _title_key(str(pack.get("series_title_jp") or ""))
        if pack_key and series_key and (pack_key in title_key or pack_key.startswith(series_key)):
            return folder.name, _load_bible_json(folder)

    return None


def _load_bible_json(bible_folder: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for name in ("term_lock.json", "verbatim_anchors.json", "series_pack.json"):
        path = bible_folder / name
        if path.exists():
            try:
                result[name.replace(".json", "")] = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
    return result


# ══════════════════════════════════════════════════════════════════════════
# Output parsing
# ══════════════════════════════════════════════════════════════════════════

def _strip_fences(text: str) -> str:
    return _XML_FENCE_RE.sub("", text).strip()


def _block_text(root: ET.Element, tag: str) -> str:
    el = root.find(tag)
    if el is None:
        return ""
    return (el.text or "").strip()


def _is_pending(root: ET.Element, tag: str) -> bool:
    el = root.find(tag)
    if el is None:
        return True
    return el.find("pending") is not None


def _build_manifest_metadata(root: ET.Element) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Flat v3.0-style metadata/metadata_en pair — the fields Builder's
    _resolve_book_title() checks first, before any legacy nested-schema branch."""
    identity = root.find("volume_identity")
    if identity is None:
        return {}, {}

    def field(name: str) -> str:
        el = identity.find(name)
        return (el.text or "").strip() if el is not None else ""

    metadata = {
        "title": field("title_jp"),
        "author": field("author_jp"),
        "publisher": field("publisher"),
        "series": field("series_en"),
        "series_index": field("volume_number"),
    }
    metadata_en = {
        "title_en": field("title_en"),
        "author_en": field("author_en"),
    }
    return metadata, metadata_en


def _extract_translation_brief(root: ET.Element) -> str:
    brief = root.find("translation_brief")
    if brief is None:
        return ""
    raw = brief.find("raw")
    if raw is not None and raw.text:
        return raw.text.strip()
    return "".join(brief.itertext()).strip()


def _count_characters(root: ET.Element) -> int:
    roster = root.find("character_roster")
    if roster is None:
        return 0
    return len(roster.findall("character"))


# Prep generates ten blocks. opf_metadata comes from the Librarian and passes
# through unchanged; the two runtime blocks belong to other features.
SCHEMA_VERSION = "2.0"
PREP_BLOCK_NAMES = tuple(MULTITURN_BLOCK_ORDER)
PREP_DATA_BLOCK_NAMES = ("opf_metadata", *PREP_BLOCK_NAMES)
RUNTIME_BLOCK_NAMES = ("character_attribute_anchors", "translation_inheritance")
# Schema 1.0 blocks prep no longer writes; dropped on the next prep. chapter_plan
# replaced three of them and name_map took in cultural_glossary. The rest
# repeated another block, or guessed at pictures prep cannot see.
RETIRED_BLOCK_NAMES = (
    "validation_audit",
    "cultural_glossary",
    "eps_arc_tracker",
    "scene_plans",
    "eps_signals",
    "chapter_signals",
    "illustration_context",
)
# Compatibility alias for the parallel path's active-block logging.
_BLOCK_NAMES = PREP_BLOCK_NAMES


# ══════════════════════════════════════════════════════════════════════════
# Orchestration
# ══════════════════════════════════════════════════════════════════════════

def _normalize_document(root: ET.Element) -> None:
    """Give the document its 2.0 version, drop retired blocks, and order the rest:
    OPF metadata, prep's blocks, then everything prep does not own."""
    root.set("schema_version", SCHEMA_VERSION)
    order = {name: index for index, name in enumerate(PREP_DATA_BLOCK_NAMES)}
    root[:] = sorted(
        (block for block in root if block.tag not in RETIRED_BLOCK_NAMES),
        key=lambda block: order.get(block.tag, len(order)),
    )


def _finalize_and_write(
    work_dir: Path,
    context_path: Path,
    root: ET.Element,
    *,
    resolved_series_id: Optional[str],
    chapters: List[Tuple[str, str]],
    bible_match: Optional[Tuple[str, Dict[str, Any]]],
    generated_by: str,
) -> Dict[str, Any]:
    """Shared tail of both prep paths: stamp root attrs, write context.xml,
    update manifest.json, extract the translation brief, build the receipt.
    Split out so the parallel cache-warmed path (parallel_agent.py) doesn't
    reimplement it — same output contract, different way of filling blocks."""
    from src.utility.prep.block_assembler import validate_cross_block_consistency

    _normalize_document(root)
    warnings = validate_cross_block_consistency(root, [chapter_id for chapter_id, _ in chapters])
    for warning in warnings:
        logger.warning("[PREP] %s — check: %s", work_dir.name, warning)
    root.set("generated_by", generated_by)
    root.set("generated_at", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    if resolved_series_id:
        root.set("series_id", resolved_series_id)

    ET.indent(root, space="  ")
    final_xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    atomic_write_text(context_path, final_xml)

    metadata, metadata_en = _build_manifest_metadata(root)
    manifest_path = work_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest["metadata"] = metadata
    manifest["metadata_en"] = metadata_en
    opf_populated = root.find("opf_metadata") is not None
    blocks_populated_count = int(opf_populated) + sum(
        1 for name in PREP_BLOCK_NAMES if not _is_pending(root, name)
    )
    manifest.setdefault("pipeline_state", {})["prep"] = {
        "status": "completed",
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "blocks_populated": blocks_populated_count,
        "blocks_total": len(PREP_DATA_BLOCK_NAMES),
        "model_turns": len(PREP_BLOCK_NAMES),
        "runtime_owned_blocks": list(RUNTIME_BLOCK_NAMES),
        "schema_version": SCHEMA_VERSION,
        "validation": {"status": "warnings" if warnings else "passed", "warnings": warnings},
    }
    atomic_write_json(manifest_path, manifest)

    brief_text = _extract_translation_brief(root)
    if brief_text:
        atomic_write_text(work_dir / "TRANSLATION_BRIEF.md", brief_text)

    blocks_populated = (["opf_metadata"] if opf_populated else []) + [
        name for name in PREP_BLOCK_NAMES if not _is_pending(root, name)
    ]
    return {
        "volume_id": work_dir.name,
        "chapter_count": len(chapters),
        "character_count": _count_characters(root),
        "series_id": resolved_series_id or "",
        "is_sequel": bool(bible_match),
        "bible_used": bible_match[0] if bible_match else "",
        "blocks_populated": blocks_populated,
        "blocks_pending": [n for n in PREP_BLOCK_NAMES if n not in blocks_populated],
        "blocks_total": len(PREP_DATA_BLOCK_NAMES),
        "model_turns": len(PREP_BLOCK_NAMES),
        "runtime_owned_blocks": list(RUNTIME_BLOCK_NAMES),
        "validation_warnings": warnings,
    }


# What the model may see of the existing context.xml. Everything else in it is
# either an empty placeholder or an earlier run's answer.
_SHELL_BLOCKS = ("opf_metadata", "translation_policy")


def build_prep_shell(existing_context_xml: str, *, placeholders: bool = False) -> str:
    """The existing context.xml without the blocks an earlier prep run filled.

    Prepping a finished volume again must not show the model its old answers: it
    would repeat them instead of reading the source. Assembly still starts from
    the real file, so nothing is lost from disk.

    ``placeholders`` is for the unified path, whose model returns the whole
    document: every prep block is present and pending, and other blocks are kept.
    """
    try:
        root = ET.fromstring(existing_context_xml)
    except ET.ParseError as exc:
        raise PrepError(f"context.xml does not parse ({exc}) — repair or re-extract it first.") from exc
    for name in ("generated_by", "generated_at"):
        root.attrib.pop(name, None)
    for block in list(root):
        if block.tag in PREP_BLOCK_NAMES or not (placeholders or block.tag in _SHELL_BLOCKS):
            root.remove(block)
    if placeholders:
        for name in PREP_BLOCK_NAMES:
            block = ET.SubElement(root, name, {"status": "pending"})
            ET.SubElement(block, "pending").text = "Awaiting owning agent."
    _normalize_document(root)
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode")


def _replace_prep_block(root: ET.Element, new_element: ET.Element) -> None:
    for index, child in enumerate(root):
        if child.tag == new_element.tag:
            root.remove(child)
            root.insert(index, new_element)
            return
    root.append(new_element)


def run_prep(
    volume_id: str,
    series_id: Optional[str] = None,
    *,
    force_rerun: bool = False,
) -> Dict[str, Any]:
    """Full pre-translation prep for one volume. See module docstring.

    Dispatches to one of two alternative paths before falling through to the
    unified single-call path below, each gated by its own config.yaml flag
    and each with its own fallback_to_unified safety net on failure:

      1. prep.multi_turn.enabled — the persisted, sequential DeepSeek-
         conversation path (multiturn_agent.py). Checked FIRST: do not
         enable this alongside prep.parallel at the same time.
      2. prep.parallel.enabled — the cache-warmed concurrent fan-out path
         (parallel_agent.py). See PARALLEL_PREP_GUIDE.md.

    force_rerun re-asks every block on the multi-turn path even where a
    completed artifact exists. Only that path resumes per block, so the flag
    is inert for the other two — they have nothing partial to resume from.
    """
    prep_cfg = get_config_section("prep")

    selected_provider = str(prep_cfg.get("provider", "deepseek")).strip().lower()
    if selected_provider == "openai":
        from src.OpenAI.prep import run_openai_prep

        return run_openai_prep(
            volume_id, series_id=series_id, force_rerun=force_rerun
        )
    if selected_provider != "deepseek":
        # Fail loud: everything below is DeepSeek and bills as such, so a
        # stale config naming a retired route (minimax, glm) must not fall
        # through into it.
        raise PrepError(
            f"Unsupported prep provider: {selected_provider!r}; expected deepseek or openai "
            "(the MiniMax and GLM cache-loop prep routes are retired)."
        )

    multi_turn_cfg = prep_cfg.get("multi_turn", {}) or {}
    parallel_cfg = prep_cfg.get("parallel", {}) or {}
    if multi_turn_cfg.get("enabled", False) and parallel_cfg.get("enabled", False):
        raise PrepError(
            "prep.multi_turn and prep.parallel are mutually exclusive; "
            "disable one strategy before running prep to avoid duplicate API spend."
        )

    if multi_turn_cfg.get("enabled", False):
        from src.utility.prep.multiturn_agent import run_multiturn_prep

        try:
            return run_multiturn_prep(
                volume_id, series_id=series_id, force_rerun=force_rerun
            )
        except Exception as exc:
            if not multi_turn_cfg.get("fallback_to_unified", True):
                raise
            logger.warning(
                "[PREP] %s — multi-turn path failed (%s); falling back to unified Pro call.",
                volume_id, exc,
            )

    if parallel_cfg.get("enabled", False):
        from src.utility.prep.parallel_agent import run_parallel_prep

        try:
            return run_parallel_prep(volume_id, series_id=series_id)
        except Exception as exc:
            if not parallel_cfg.get("fallback_to_unified", True):
                raise
            logger.warning(
                "[PREP] %s — parallel path failed (%s); falling back to unified Pro call.",
                volume_id, exc,
            )

    work_dir = WORK_DIR / volume_id
    context_path = work_dir / "context.xml"
    if not context_path.exists():
        raise PrepError(f"No context.xml at {context_path} — run extract first.")

    existing_context_xml = context_path.read_text(encoding="utf-8")
    chapters = _read_jp_chapters(work_dir)

    bible_dir = Path(prep_cfg.get("bible_dir", "bibles/"))
    if not bible_dir.is_absolute():
        from src.Deepseek.common.config import PIPELINE_ROOT
        bible_dir = PIPELINE_ROOT / bible_dir

    bible_match = discover_series_bible(existing_context_xml, bible_dir, series_id)
    resolved_series_id = bible_match[0] if bible_match else series_id

    shell = build_prep_shell(existing_context_xml, placeholders=True)
    user_parts = [f"<existing_context_xml>\n{shell}\n</existing_context_xml>"]
    if bible_match:
        _, bible_data = bible_match
        user_parts.append(
            "<bible_context>\n" + json.dumps(bible_data, ensure_ascii=False, indent=2) + "\n</bible_context>"
        )
    user_parts.append(_wrap_jp_chapters(chapters))
    user_message = "\n\n".join(user_parts)

    prep_prompt_path = Path(prep_cfg.get("prompt", "src/Deepseek/prompt/prep_prompt_deepseek_en.xml"))
    if not prep_prompt_path.is_absolute():
        from src.Deepseek.common.config import PIPELINE_ROOT
        prep_prompt_path = PIPELINE_ROOT / prep_prompt_path
    system_instruction = prep_prompt_path.read_text(encoding="utf-8")

    logger.info("[PREP] %s — sending %d chapters to DeepSeek (sequel=%s)",
                volume_id, len(chapters), bool(bible_match))
    raw_response = _call_deepseek_prep(system_instruction, user_message, volume_id=volume_id)
    populated_xml = _strip_fences(raw_response)

    try:
        root = ET.fromstring(populated_xml)
    except ET.ParseError as exc:
        raise PrepError(
            f"DeepSeek returned malformed context.xml ({exc}) — refusing to overwrite "
            f"the existing file. Raw response saved for inspection."
        ) from exc

    if root.tag != "mtls_project_context":
        raise PrepError(
            f"DeepSeek response root is <{root.tag}>, expected <mtls_project_context> — refusing to write."
        )

    receipt = _finalize_and_write(
        work_dir, context_path, root,
        resolved_series_id=resolved_series_id, chapters=chapters,
        bible_match=bible_match, generated_by="deepseek_prep",
    )
    logger.info("[PREP] %s — done. %d/%d blocks populated.",
                volume_id, len(receipt["blocks_populated"]), len(_BLOCK_NAMES))
    return receipt
