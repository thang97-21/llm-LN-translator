"""Hybrid prequel bible generator and bible display metadata resolver.

Builds a new series bible when prep runs on a sequel that has no bible yet in
``bibles/``, by:
  1. Running the existing deterministic bible merger (``src.utility.bible.core``)
     against each on-disk prequel volume's ``context.xml``.
  2. Binding every translated chapter (``EN/*.md``, paired with ``JP/*.md``) of
     those prequel volume(s) on disk into one synthesis call on the active
     ``prep.provider`` (DeepSeek, OpenAI, or Gemini) to populate ``lore``,
     verified voice ``samples``, ``series_title_en``, and ``title_rule``.

Kept separate from ``core.py`` because ``core.py`` is stdlib-only and mirrored
byte-for-byte into the standalone ``bible-builder`` skill scripts.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET

from src.Deepseek.common.atomic_io import atomic_write_json
from src.Deepseek.common.config import PIPELINE_ROOT, WORK_DIR, get_config_section
from src.Deepseek.common.refusal_guard import find_refused_chapters
from src.utility.bible.core import (
    BIBLE_FILES,
    BibleError,
    derive_series_title_jp,
    load_bible,
    number_in_title,
    opf_title_jp,
    plan_bible,
    title_key,
    volume_title_jp,
)

logger = logging.getLogger(__name__)

_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)
_VALID_CONTRACTIONS = {"held", "mixed", "open"}
_VALID_BANDS = {"COLD", "COOL", "NEUTRAL", "WARM", "HOT"}
_VOL_DIR_SUFFIX_RE = re.compile(r"_[0-9]{8}_[0-9a-fA-F]{4,10}$")
_DATE_PREFIX_RE = re.compile(r"^\d{1,2}\s*-\s*_?\d{1,2}(?:[_\s]+|(?=[一-龯ぁ-んァ-ヶ]))")
_MD_TABLE_EN_TITLE_RE = re.compile(
    r"\|\s*\*\*Title\s*\(EN[^)]*\)\*\*\s*\|\s*([^|\n]+?)\s*\|", re.IGNORECASE
)
_MD_HEADING_EN_TITLE_RE = re.compile(
    r"^#\s+Series Bible\s+[—–-]\s+.+?\(([^)\n]+)\)\s*$", re.MULTILINE
)


def resolve_bible_dir(prep_cfg: Optional[Dict[str, Any]] = None) -> Path:
    cfg = prep_cfg if prep_cfg is not None else get_config_section("prep")
    raw = Path(str(cfg.get("bible_dir", "bibles/")))
    return raw if raw.is_absolute() else PIPELINE_ROOT / raw


def bible_hash_of(series_id: str) -> str:
    """Return the hash portion of ``series_<hash>`` (or the raw ID if custom)."""
    cleaned = (series_id or "").strip()
    if cleaned.startswith("series_") and len(cleaned) > len("series_"):
        return cleaned[len("series_"):]
    return cleaned


def _extract_title_en_from_markdown(bible_folder: Path) -> str:
    md_path = bible_folder / "SERIES_BIBLE.md"
    if not md_path.is_file():
        return ""
    try:
        head = md_path.read_text(encoding="utf-8")[:4096]
    except OSError:
        return ""
    table_match = _MD_TABLE_EN_TITLE_RE.search(head)
    if table_match and table_match.group(1).strip():
        return table_match.group(1).strip()
    heading_match = _MD_HEADING_EN_TITLE_RE.search(head)
    if heading_match and heading_match.group(1).strip():
        return heading_match.group(1).strip()
    return ""


def _strip_vol_one_suffix(title_en: str) -> str:
    return re.sub(r"(?:,\s*|\s+)(?:Vol(?:ume)?\.?\s*1|1)\s*$", "", title_en, flags=re.IGNORECASE).strip()


def resolve_bible_display_info(
    series_id: Optional[str],
    bible_dir: Optional[Path] = None,
    bible_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build canonical confirmation metadata for a loaded series bible.

    Formats ``bible_label`` as ``"<full EN title key> - <hash number>"``.
    """
    cleaned_id = (series_id or "").strip()
    if not cleaned_id:
        return {
            "bible_loaded": False,
            "bible_id": "",
            "bible_hash": "",
            "bible_title_en": "",
            "bible_label": "",
        }

    resolved_dir = bible_dir if bible_dir is not None else resolve_bible_dir()
    folder = resolved_dir / cleaned_id
    pack: Dict[str, Any] = {}
    if isinstance(bible_data, dict) and isinstance(bible_data.get("series_pack"), dict):
        pack = bible_data["series_pack"]
    elif (folder / "series_pack.json").is_file():
        try:
            loaded = json.loads((folder / "series_pack.json").read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                pack = loaded
        except (OSError, json.JSONDecodeError):
            pack = {}

    title_en = str(pack.get("series_title_en") or "").strip()
    if not title_en:
        vol_titles_en = pack.get("volume_titles_en")
        if isinstance(vol_titles_en, dict) and vol_titles_en:
            ordered_keys = sorted(
                vol_titles_en.keys(),
                key=lambda k: (0, int(k)) if str(k).isdigit() else (1, str(k)),
            )
            first_val = str(vol_titles_en.get(ordered_keys[0]) or "").strip()
            if first_val:
                title_en = _strip_vol_one_suffix(first_val) or first_val
    if not title_en and folder.is_dir():
        title_en = _extract_title_en_from_markdown(folder)
    if not title_en:
        title_en = str(pack.get("series_title_jp") or "").strip()

    b_hash = bible_hash_of(cleaned_id)
    if title_en and title_en != b_hash and title_en != cleaned_id:
        label = f"{title_en} - {b_hash}"
    else:
        title_en = title_en or cleaned_id
        label = f"{title_en} - {b_hash}" if title_en != b_hash else b_hash

    return {
        "bible_loaded": True,
        "bible_id": cleaned_id,
        "bible_hash": b_hash,
        "bible_title_en": title_en,
        "bible_label": label,
    }


# ══════════════════════════════════════════════════════════════════════════
# On-disk prequel discovery
# ══════════════════════════════════════════════════════════════════════════

def _locate_opf_title_jp(volume_dir: Path) -> str:
    extracted = volume_dir / "_epub_extracted"
    if not extracted.is_dir():
        return ""
    container = extracted / "META-INF" / "container.xml"
    opf_path: Optional[Path] = None
    if container.is_file():
        try:
            text = container.read_text(encoding="utf-8", errors="ignore")
            match = re.search(r'full-path\s*=\s*"([^"]+)"', text)
            if match:
                candidate = (extracted / match.group(1)).resolve()
                if str(candidate).startswith(str(extracted.resolve())) and candidate.is_file():
                    opf_path = candidate
        except OSError:
            pass
    if opf_path is None:
        for found in extracted.rglob("*.opf"):
            opf_path = found
            break
    if opf_path is None:
        return ""
    try:
        head = opf_path.read_text(encoding="utf-8", errors="ignore")[:16384]
    except OSError:
        return ""
    match = re.search(r"<(?:dc:)?title(?:\s[^>]*)?>([\s\S]*?)</(?:dc:)?title>", head)
    return match.group(1).strip() if match else ""


def extract_volume_jp_title_and_number(volume_dir: Path) -> Tuple[str, Optional[int], bool]:
    """Return ``(title_jp, volume_number, has_populated_context)`` for a work folder."""
    title_jp = ""
    vol_num: Optional[int] = None
    has_populated_context = False

    context_path = volume_dir / "context.xml"
    if context_path.is_file():
        try:
            root = ET.fromstring(context_path.read_text(encoding="utf-8"))
            title_jp = volume_title_jp(root)
            raw_num = (root.findtext("volume_identity/volume_number") or "").strip()
            if re.fullmatch(r"\d+(?:\.0+)?", raw_num):
                vol_num = int(float(raw_num))
            roster = root.find("character_roster")
            has_populated_context = (
                roster is not None
                and roster.find("pending") is None
                and len(roster.findall("character")) > 0
            )
        except (ET.ParseError, OSError):
            pass

    manifest_path = volume_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            metadata = manifest.get("metadata") or {}
            if not title_jp:
                title_jp = str(metadata.get("title_jp") or metadata.get("title") or "").strip()
            if vol_num is None:
                raw_idx = str(metadata.get("series_index") or "").strip()
                if re.fullmatch(r"\d+(?:\.0+)?", raw_idx):
                    vol_num = int(float(raw_idx))
        except (OSError, json.JSONDecodeError):
            pass

    if not title_jp:
        title_jp = _locate_opf_title_jp(volume_dir)
    if not title_jp:
        raw_stem = _VOL_DIR_SUFFIX_RE.sub("", volume_dir.name)
        title_jp = _DATE_PREFIX_RE.sub("", raw_stem).replace("_", " ").strip()

    if vol_num is None and title_jp:
        vol_num = number_in_title(title_jp)

    return title_jp, vol_num, has_populated_context


def _valid_translated_en_files(volume_dir: Path) -> List[Path]:
    en_dir = volume_dir / "EN"
    if not en_dir.is_dir():
        return []
    try:
        refused_stems = {finding.stem for finding in find_refused_chapters(volume_dir)}
    except Exception:
        refused_stems = set()
    result: List[Path] = []
    for path in sorted(en_dir.glob("*.md")):
        stem_clean = re.sub(r"_EN$", "", path.stem, flags=re.IGNORECASE)
        if path.stem in refused_stems or stem_clean in refused_stems:
            continue
        try:
            if path.stat().st_size > 0:
                result.append(path)
        except OSError:
            continue
    return result


def _chapter_number(path: Path) -> int:
    match = re.search(r"(\d+)", path.stem)
    return int(match.group(1)) if match else 0


def _series_keys_match(target_title_jp: str, target_series_key: str, cand_title_jp: str, cand_series_key: str) -> bool:
    if not target_series_key or not cand_series_key:
        return False
    if cand_series_key == target_series_key:
        return True
    if min(len(target_series_key), len(cand_series_key)) < 4:
        return False
    target_full_key = title_key(target_title_jp)
    cand_full_key = title_key(cand_title_jp)
    return (
        cand_series_key.startswith(target_series_key)
        or target_series_key.startswith(cand_series_key)
        or cand_series_key in target_full_key
        or target_series_key in cand_full_key
    )


def discover_prequel_volumes(
    target_volume_id: str,
    work_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Find translated prequel volume(s) on disk in ``work/`` matching ``target_volume_id``."""
    resolved_work = work_dir if work_dir is not None else WORK_DIR
    target_dir = resolved_work / target_volume_id
    if not target_dir.is_dir() or not resolved_work.is_dir():
        return []

    target_title_jp, target_vol_num, _ = extract_volume_jp_title_and_number(target_dir)
    target_series_jp = derive_series_title_jp(target_title_jp)
    target_series_key = title_key(target_series_jp)
    if not target_series_key:
        return []

    by_vol_number: Dict[int, Dict[str, Any]] = {}
    unnumbered: List[Dict[str, Any]] = []

    for entry in sorted(resolved_work.iterdir()):
        if not entry.is_dir() or entry.name == target_volume_id:
            continue
        en_files = _valid_translated_en_files(entry)
        if not en_files:
            continue

        cand_title_jp, cand_vol_num, has_populated_context = extract_volume_jp_title_and_number(entry)
        cand_series_jp = derive_series_title_jp(cand_title_jp)
        cand_series_key = title_key(cand_series_jp)
        if not _series_keys_match(target_title_jp, target_series_key, cand_title_jp, cand_series_key):
            continue

        eff_vol = cand_vol_num
        if eff_vol is None and target_vol_num is not None and target_vol_num >= 2:
            eff_vol = 1

        if target_vol_num is not None and eff_vol is not None and eff_vol >= target_vol_num:
            continue

        jp_dir = entry / "JP"
        jp_files = sorted(jp_dir.glob("*.md")) if jp_dir.is_dir() else []
        try:
            mtime = (entry / "manifest.json").stat().st_mtime if (entry / "manifest.json").is_file() else entry.stat().st_mtime
        except OSError:
            mtime = 0.0

        record = {
            "volume_id": entry.name,
            "volume_dir": entry,
            "title_jp": cand_title_jp,
            "series_title_jp": cand_series_jp or target_series_jp,
            "volume_number": eff_vol,
            "en_files": en_files,
            "jp_files": jp_files,
            "en_chapter_count": len(en_files),
            "jp_chapter_count": len(jp_files),
            "has_populated_context": has_populated_context,
            "mtime": mtime,
        }

        if eff_vol is not None:
            prior = by_vol_number.get(eff_vol)
            score = (len(en_files), int(has_populated_context), mtime)
            prior_score = (
                (prior["en_chapter_count"], int(prior["has_populated_context"]), prior["mtime"])
                if prior
                else (-1, -1, -1.0)
            )
            if score > prior_score:
                by_vol_number[eff_vol] = record
        else:
            unnumbered.append(record)

    ordered = [by_vol_number[num] for num in sorted(by_vol_number)]
    for idx, rec in enumerate(unnumbered, start=len(ordered) + 1):
        rec = dict(rec)
        rec["volume_number"] = idx
        ordered.append(rec)
    return ordered


# ══════════════════════════════════════════════════════════════════════════
# Prequel chapter binding & LLM synthesis
# ══════════════════════════════════════════════════════════════════════════

def _plain_for_check(text: str) -> str:
    """Mirror ``bible.py::_plain`` so sample verification matches ``bible.py check``."""
    text = re.sub(r"\{[^{}]*\}|<[^>]+>", "", text or "").replace("’", "'").replace("‘", "'")
    return re.sub(r"[\s*_>“”\"「」『』]+", "", text).casefold()


def _bind_prequel_volumes(
    prequels: Sequence[Dict[str, Any]],
) -> Tuple[str, Dict[int, Dict[int, Dict[str, str]]], int]:
    """Bind all translated EN chapters (paired with JP chapters) into XML and an index."""
    parts = ["<prequel_volumes>"]
    plain_index: Dict[int, Dict[int, Dict[str, str]]] = {}
    total_en_chapters = 0

    for item in prequels:
        vol_num = int(item.get("volume_number") or 1)
        vol_id = str(item["volume_id"])
        vol_dir: Path = item["volume_dir"]
        en_files: List[Path] = list(item["en_files"])
        jp_by_num: Dict[int, Path] = {}
        jp_dir = vol_dir / "JP"
        if jp_dir.is_dir():
            for jp_path in sorted(jp_dir.glob("*.md")):
                jp_by_num.setdefault(_chapter_number(jp_path), jp_path)

        parts.append(f'  <volume number="{vol_num}" id="{vol_id}" title_jp="{item.get("title_jp", "")}">')
        vol_plain: Dict[int, Dict[str, str]] = {}

        for en_path in en_files:
            ch_num = _chapter_number(en_path)
            en_text = en_path.read_text(encoding="utf-8").strip()
            jp_path = jp_by_num.get(ch_num)
            jp_text = jp_path.read_text(encoding="utf-8").strip() if jp_path and jp_path.is_file() else ""
            ch_id = re.sub(r"_EN$", "", en_path.stem, flags=re.IGNORECASE)

            parts.append(f'    <chapter number="{ch_num}" id="{ch_id}">')
            if jp_text:
                parts.append("      <jp>")
                parts.append(jp_text)
                parts.append("      </jp>")
            parts.append("      <en>")
            parts.append(en_text)
            parts.append("      </en>")
            parts.append("    </chapter>")

            slot = vol_plain.setdefault(ch_num, {"jp": "", "en": ""})
            slot["jp"] += _plain_for_check(jp_text)
            slot["en"] += _plain_for_check(en_text)
            total_en_chapters += 1

        plain_index[vol_num] = vol_plain
        parts.append("  </volume>")

    parts.append("</prequel_volumes>")
    return "\n".join(parts), plain_index, total_en_chapters


_BIBLE_SYNTHESIS_SYSTEM_PROMPT = """You are the Series Bible Synthesis Architect for a Japanese-to-English light novel translation pipeline.
You are given:
1. `<merged_bible_skeleton>`: the deterministic merge produced from the prequel volume(s)' `context.xml` (`term_lock`, `verbatim_anchors`, `series_pack`).
2. `<prequel_volumes>`: EVERY translated English chapter (`<en>`) paired alongside its Japanese source (`<jp>`) from the prequel volume(s) on disk.

Rules:
- The published English (`<en>`) decides all English wording, names, terms, catchphrases, and voice samples.
- The Japanese (`<jp>`) decides all story facts, secrets, and timeline details.
- Return ONLY one strictly valid JSON object (no markdown fences, no commentary) matching this exact top-level shape:
{
  "series_title_en": "Full English series title (without volume number or subtitle)",
  "title_rule": "1-2 sentences explaining how each volume's English title is formed from series_title_en",
  "author_jp": "Japanese author name if known, else empty string",
  "author_en": "Romanized/English author name if known, else empty string",
  "publisher": "Publisher name if known, else empty string",
  "lore": {
    "as_of_volume": 1,
    "how_to_use": "Story facts as they stand at the end of volume N. They are the starting point for a later volume, not a limit: where that volume's Japanese says something new, follow it. Do not write a volume N event into a chapter that does not mention it.",
    "premise": "2-3 sentences describing the core situation the series runs on",
    "narration": ["Person, tense, POV rules, how thoughts/messages are formatted in the published English"],
    "story_so_far": ["Chronological chapter-by-chapter summary of events with lasting consequences"],
    "who_knows_what": {"Secret or misunderstanding": "Who knows, who does not know, who suspects, and since which chapter"},
    "character_facts": {"Character EN Name": ["Lasting canon facts stated in the text"]},
    "address": {"Speaker to Addressee": "Exact honorific/name form used in published English and any shift point"},
    "places": ["Recurring locations and what the text establishes about them"],
    "running_gags": ["Recurring jokes and their mechanics"],
    "published_wording": {"Japanese phrase": "Established published English rendering"},
    "open_threads": ["Unresolved plot threads at the end of the latest prequel volume"],
    "translation_lessons": ["Concrete consistency instructions derived from the published English"]
  },
  "voice_updates": {
    "Character EN Name": {
      "archetype": "concise archetype tag",
      "register": "casual | polite | formal | mixed",
      "voice_pattern": "Detailed description matching the actual published English prose and dialogue",
      "contraction": {"speech": "open | mixed | held"},
      "samples": [
        {"vol": 1, "ch": 1, "jp": "EXACT verbatim substring copied from <jp>", "en": "EXACT verbatim substring copied from <en>"}
      ]
    }
  },
  "additional_characters": {
    "Japanese Name": {"en": "Published English Name", "reading": "hiragana if known", "notes": "brief role note"}
  },
  "additional_locations": {
    "Japanese Proper Noun": {"en": "Published English Rendering"}
  },
  "additional_terms": {
    "Japanese Term": {"en": "Published English Rendering", "rule": "translate", "notes": "brief usage note"}
  },
  "additional_anchors": [
    {"jp": "Exact recurring JP line", "en": "Exact recurring EN line", "locked": true, "volumes": [1], "forbidden_synonyms": [], "context": "When/how this recurring line is used"}
  ]
}

Critical constraints:
- Every value inside `contraction` MUST be strictly one of `"held"`, `"mixed"`, or `"open"`.
- Every sample's `"jp"` and `"en"` MUST be copied verbatim from the supplied `<chapter number="M">` of `<volume number="N">`. Never paraphrase a sample quote.
"""


def _call_prep_provider_for_bible(
    system_instruction: str,
    user_message: str,
    *,
    volume_id: str,
) -> str:
    """Invoke the currently configured ``prep.provider`` for one-shot bible synthesis."""
    prep_cfg = get_config_section("prep")
    selected_provider = str(prep_cfg.get("provider", "deepseek")).strip().lower()

    if selected_provider == "openai":
        from src.Deepseek.common.token_telemetry import log_call
        from src.OpenAI.client import OpenAIClient
        from src.OpenAI.config import get_openai_prep_config
        from src.OpenAI.prep import _client_config as _openai_client_cfg, _response_stats as _oa_stats

        provider_cfg = get_openai_prep_config(prep_cfg)
        client_cfg = _openai_client_cfg(provider_cfg)
        model = str(client_cfg.get("model", "gpt-6-sol"))
        client = OpenAIClient(config=client_cfg, model=model, dry_run=False)
        response = client.generate(
            prompt=user_message,
            system_instruction=system_instruction,
            stream=False,
        )
        stats = _oa_stats(response)
        log_call(
            phase="bible",
            volume_id=volume_id,
            call_label="openai_bible_synthesis",
            model=model,
            cache_hit_tokens=stats["cache_hit_tokens"],
            fresh_tokens=stats["cache_miss_tokens"],
            output_tokens=stats["output_tokens"],
        )
        return str(getattr(response, "content", "") or "").strip()

    if selected_provider == "gemini":
        from src.Deepseek.common.token_telemetry import log_call
        from src.Gemini.client import GeminiClient
        from src.Gemini.config import get_gemini_prep_config
        from src.Gemini.prep import _client_config as _gemini_client_cfg, _response_stats as _gm_stats

        provider_cfg = get_gemini_prep_config(prep_cfg)
        client_cfg = _gemini_client_cfg(provider_cfg)
        model = str(client_cfg.get("model", "gemini-4-carbon"))
        client = GeminiClient(config=client_cfg, model=model, dry_run=False)
        response = client.generate(
            input=user_message,
            system_instruction=system_instruction,
            response_mime_type="application/json",
        )
        stats = _gm_stats(response)
        log_call(
            phase="bible",
            volume_id=volume_id,
            call_label="gemini_bible_synthesis",
            model=model,
            cache_hit_tokens=stats["cache_hit_tokens"],
            fresh_tokens=stats["cache_miss_tokens"],
            output_tokens=stats["output_tokens"],
        )
        return str(getattr(response, "content", "") or "").strip()

    if selected_provider != "deepseek":
        raise BibleError(
            f"Unsupported prep.provider {selected_provider!r} for bible synthesis; "
            "expected deepseek, openai, or gemini."
        )

    try:
        import anthropic as _anthropic_mod
    except ImportError as exc:
        raise BibleError(
            "DeepSeek bible synthesis requires the Anthropic SDK (pip install anthropic)."
        ) from exc

    api_key_env = str(prep_cfg.get("api_key_env", "DEEPSEEK_API_KEY"))
    api_key = os.getenv(api_key_env)
    if not api_key:
        raise BibleError(f"{api_key_env} not set — cannot run LLM bible synthesis.")

    base_url = str(prep_cfg.get("endpoint", "https://api.deepseek.com/anthropic")).rstrip("/")
    mt_cfg = prep_cfg.get("multi_turn", {}) or {}
    model = str(mt_cfg.get("flash_model") or prep_cfg.get("model", "deepseek-v4-pro"))
    max_output_tokens = int(prep_cfg.get("max_output_tokens", 128000))
    effort = str(prep_cfg.get("effort", "max"))
    timeout_seconds = float(prep_cfg.get("http_timeout_seconds", 900))

    client = _anthropic_mod.Anthropic(
        api_key=api_key,
        base_url=base_url,
        timeout=timeout_seconds,
        max_retries=0,
    )
    client.auth_token = None

    response = client.messages.create(
        model=model,
        max_tokens=max_output_tokens,
        system=system_instruction,
        messages=[{"role": "user", "content": user_message}],
        thinking={"type": "enabled"},
        output_config={"effort": effort},
    )

    text_parts: List[str] = []
    thinking_parts: List[str] = []
    for block in getattr(response, "content", []):
        btype = getattr(block, "type", None)
        if btype == "text":
            text_parts.append(getattr(block, "text", "") or "")
        elif btype == "thinking":
            thinking_parts.append(getattr(block, "thinking", "") or "")

    from src.Deepseek.common.token_telemetry import count_tokens, log_call

    usage = getattr(response, "usage", None)
    cache_hit = int(getattr(usage, "cache_read_input_tokens", 0) or 0) if usage is not None else 0
    total_in = count_tokens(system_instruction + "\n\n" + user_message, model)
    total_out = count_tokens("".join(text_parts) + "".join(thinking_parts), model)
    log_call(
        phase="bible",
        volume_id=volume_id,
        call_label="deepseek_bible_synthesis",
        model=model,
        cache_hit_tokens=cache_hit,
        fresh_tokens=max(0, total_in - cache_hit),
        output_tokens=total_out,
    )
    return "".join(text_parts).strip()


def _parse_synthesis_json(raw: str) -> Dict[str, Any]:
    cleaned = _JSON_FENCE_RE.sub("", (raw or "").strip()).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(cleaned[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            raise BibleError(f"Bible synthesis returned malformed JSON: {exc}") from exc
    raise BibleError("Bible synthesis did not return a JSON object.")


def _sample_is_verified(
    sample: Dict[str, Any],
    plain_index: Dict[int, Dict[int, Dict[str, str]]],
) -> bool:
    jp = _plain_for_check(str(sample.get("jp") or ""))
    en = _plain_for_check(str(sample.get("en") or ""))
    if not jp or not en:
        return False
    try:
        vol = int(sample.get("vol") or 1)
    except (TypeError, ValueError):
        vol = 1
    vol_chapters = plain_index.get(vol)
    if not vol_chapters:
        return False
    ch_raw = sample.get("ch")
    if ch_raw is not None:
        try:
            ch_num = int(ch_raw)
        except (TypeError, ValueError):
            ch_num = 0
        slot = vol_chapters.get(ch_num)
        if slot and en in slot["en"] and (not slot["jp"] or jp in slot["jp"]):
            return True
    for ch_num, slot in vol_chapters.items():
        if en in slot["en"] and (not slot["jp"] or jp in slot["jp"]):
            sample["ch"] = ch_num
            sample["vol"] = vol
            return True
    return False


def _apply_synthesis_to_docs(
    docs: Dict[str, Dict[str, Any]],
    synthesis: Dict[str, Any],
    plain_index: Dict[int, Dict[int, Dict[str, str]]],
    latest_vol: int,
) -> int:
    """Merge validated LLM synthesis fields into the 3 bible JSON documents."""
    term_lock = docs["term_lock"]
    anchors_doc = docs["verbatim_anchors"]
    pack = docs["series_pack"]

    series_title_en = str(synthesis.get("series_title_en") or "").strip()
    if series_title_en and not pack.get("series_title_en"):
        pack["series_title_en"] = series_title_en

    for key in ("title_rule", "author_jp", "author_en", "publisher"):
        val = str(synthesis.get(key) or "").strip()
        if val and not pack.get(key):
            pack[key] = val

    lore = synthesis.get("lore")
    if isinstance(lore, dict) and lore:
        lore = dict(lore)
        lore["as_of_volume"] = latest_vol
        pack["lore"] = lore

    characters = term_lock.setdefault("characters", {})
    locations = term_lock.setdefault("locations", {})
    terms = term_lock.setdefault("terms", {})

    add_chars = synthesis.get("additional_characters")
    if isinstance(add_chars, dict):
        for jp, entry in add_chars.items():
            jp_clean = str(jp).strip()
            if not jp_clean or jp_clean in characters or not isinstance(entry, dict):
                continue
            en_val = str(entry.get("en") or "").strip()
            if not en_val:
                continue
            locations.pop(jp_clean, None)
            terms.pop(jp_clean, None)
            rec: Dict[str, Any] = {"en": en_val, "locked": True, "first_seen_vol": 1}
            if entry.get("reading"):
                rec["reading"] = str(entry["reading"]).strip()
            if entry.get("notes"):
                rec["notes"] = str(entry["notes"]).strip()
            characters[jp_clean] = rec

    add_locs = synthesis.get("additional_locations")
    if isinstance(add_locs, dict):
        for jp, entry in add_locs.items():
            jp_clean = str(jp).strip()
            if not jp_clean or jp_clean in characters or jp_clean in locations or not isinstance(entry, dict):
                continue
            en_val = str(entry.get("en") or "").strip()
            if not en_val:
                continue
            terms.pop(jp_clean, None)
            locations[jp_clean] = {"en": en_val, "locked": True, "first_seen_vol": 1}

    add_terms = synthesis.get("additional_terms")
    if isinstance(add_terms, dict):
        known_names = set(characters) | set(locations)
        for jp, entry in add_terms.items():
            jp_clean = str(jp).strip()
            if not jp_clean or jp_clean in known_names or jp_clean in terms or not isinstance(entry, dict):
                continue
            en_val = str(entry.get("en") or "").strip()
            if not en_val:
                continue
            rule = str(entry.get("rule") or "translate").strip()
            if rule not in {"translate", "keep_as_is"}:
                rule = "translate"
            rec = {"en": en_val, "rule": rule, "first_seen_vol": 1}
            if entry.get("notes"):
                rec["notes"] = str(entry["notes"]).strip()
            terms[jp_clean] = rec

    add_anchors = synthesis.get("additional_anchors")
    if isinstance(add_anchors, list):
        anchors_list = anchors_doc.setdefault("anchors", [])
        seen_jp = {a.get("jp") for a in anchors_list if isinstance(a, dict) and a.get("jp")}
        for item in add_anchors:
            if not isinstance(item, dict):
                continue
            jp_val = str(item.get("jp") or "").strip()
            en_val = str(item.get("en") or "").strip()
            if not jp_val or not en_val or jp_val in seen_jp:
                continue
            seen_jp.add(jp_val)
            forbidden = item.get("forbidden_synonyms")
            clean_forbidden = (
                [str(s).strip() for s in forbidden if str(s).strip()]
                if isinstance(forbidden, list)
                else []
            )
            vols = item.get("volumes")
            clean_vols = (
                sorted({int(v) for v in vols if str(v).isdigit()})
                if isinstance(vols, list)
                else [1]
            ) or [1]
            anchors_list.append({
                "jp": jp_val,
                "en": en_val,
                "locked": bool(item.get("locked", True)),
                "volumes": clean_vols,
                "forbidden_synonyms": clean_forbidden,
                "context": str(item.get("context") or "").strip(),
            })

    verified_samples_count = 0
    voices = pack.setdefault("character_voice_fingerprints", {})
    voice_updates = synthesis.get("voice_updates")
    if isinstance(voice_updates, dict):
        for char_name, upd in voice_updates.items():
            name_clean = str(char_name).strip()
            if not name_clean or not isinstance(upd, dict):
                continue
            slot = voices.setdefault(name_clean, {
                "archetype": str(upd.get("archetype") or "character").strip(),
                "register": str(upd.get("register") or "casual").strip(),
                "voice_pattern": "",
            })
            if upd.get("archetype") and not slot.get("archetype"):
                slot["archetype"] = str(upd["archetype"]).strip()
            if upd.get("register") and not slot.get("register"):
                slot["register"] = str(upd["register"]).strip()
            if upd.get("voice_pattern"):
                slot["voice_pattern"] = str(upd["voice_pattern"]).strip()

            contraction = upd.get("contraction")
            if isinstance(contraction, dict):
                valid_c = {
                    str(mode).strip(): str(val).strip()
                    for mode, val in contraction.items()
                    if str(mode).strip() and str(val).strip() in _VALID_CONTRACTIONS
                }
                if valid_c:
                    slot.pop("contraction_rate", None)
                    existing_c = slot.get("contraction")
                    if isinstance(existing_c, dict):
                        existing_c.update(valid_c)
                    else:
                        slot["contraction"] = valid_c

            raw_samples = upd.get("samples")
            if isinstance(raw_samples, list):
                verified: List[Dict[str, Any]] = []
                for samp in raw_samples:
                    if not isinstance(samp, dict):
                        continue
                    candidate = {
                        "vol": int(samp.get("vol") or 1) if str(samp.get("vol") or "1").isdigit() else 1,
                        "ch": int(samp.get("ch") or 1) if str(samp.get("ch") or "1").isdigit() else 1,
                        "jp": str(samp.get("jp") or "").strip(),
                        "en": str(samp.get("en") or "").strip(),
                    }
                    if _sample_is_verified(candidate, plain_index):
                        verified.append(candidate)
                        verified_samples_count += 1
                if verified:
                    slot["samples"] = verified[:4]

    eps = pack.get("eps_endpoints")
    if isinstance(eps, dict):
        pack["eps_endpoints"] = {k: v for k, v in eps.items() if v in _VALID_BANDS}

    return verified_samples_count


def _seed_fallback_bible_docs(
    series_id: str,
    series_title_jp: str,
    prequels: Sequence[Dict[str, Any]],
    bible_dir: Path,
) -> Tuple[Path, Dict[str, Dict[str, Any]]]:
    """Initialize valid 3-file bible skeleton if a legacy prequel lacks populated context.xml."""
    folder = bible_dir / series_id
    docs = load_bible(folder)
    for name in BIBLE_FILES:
        docs[name].setdefault("series_id", series_id)
    docs["term_lock"].setdefault("romanization_policy", "Standard Hepburn without macrons")
    docs["term_lock"].setdefault("characters", {})
    docs["term_lock"].setdefault("locations", {})
    docs["term_lock"].setdefault("terms", {})
    docs["verbatim_anchors"].setdefault("anchors", [])
    pack = docs["series_pack"]
    if series_title_jp and not pack.get("series_title_jp"):
        pack["series_title_jp"] = series_title_jp
    processed = pack.setdefault("volumes_processed", [])
    vol_titles_jp = pack.setdefault("volume_titles_jp", {})
    for item in prequels:
        vnum = int(item.get("volume_number") or 1)
        if vnum not in processed:
            processed.append(vnum)
            processed.sort()
        if item.get("title_jp"):
            vol_titles_jp.setdefault(str(vnum), str(item["title_jp"]))
    pack.setdefault("character_voice_fingerprints", {})
    pack.setdefault("eps_endpoints", {})
    pack.setdefault("volume_cost_audits", {})
    return folder, docs


def generate_bible_from_prequels(
    target_volume_id: str,
    *,
    series_id: Optional[str] = None,
    prequel_volume_ids: Optional[Sequence[str]] = None,
    work_dir: Optional[Path] = None,
    bible_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Create a new series bible by merging on-disk prequel(s) and binding all translated chapters."""
    resolved_work = work_dir if work_dir is not None else WORK_DIR
    resolved_bibles = bible_dir if bible_dir is not None else resolve_bible_dir()

    if prequel_volume_ids:
        prequels: List[Dict[str, Any]] = []
        for idx, pid in enumerate(prequel_volume_ids, start=1):
            pdir = resolved_work / pid
            if not pdir.is_dir():
                raise BibleError(f"Prequel volume {pid!r} was not found under {resolved_work}.")
            en_files = _valid_translated_en_files(pdir)
            if not en_files:
                raise BibleError(f"Prequel volume {pid!r} has no translated EN/*.md chapters on disk.")
            title_jp, vnum, has_ctx = extract_volume_jp_title_and_number(pdir)
            jp_files = sorted((pdir / "JP").glob("*.md")) if (pdir / "JP").is_dir() else []
            prequels.append({
                "volume_id": pid,
                "volume_dir": pdir,
                "title_jp": title_jp,
                "series_title_jp": derive_series_title_jp(title_jp),
                "volume_number": vnum or idx,
                "en_files": en_files,
                "jp_files": jp_files,
                "en_chapter_count": len(en_files),
                "jp_chapter_count": len(jp_files),
                "has_populated_context": has_ctx,
            })
        prequels.sort(key=lambda item: int(item["volume_number"]))
    else:
        prequels = discover_prequel_volumes(target_volume_id, resolved_work)

    if not prequels:
        raise BibleError(
            f"Cannot generate series bible for {target_volume_id!r}: no translated prequel "
            f"volume with EN/*.md chapters was found in {resolved_work}."
        )

    target_title_jp, _, _ = extract_volume_jp_title_and_number(resolved_work / target_volume_id)
    series_title_jp = (
        derive_series_title_jp(target_title_jp)
        or str(prequels[0].get("series_title_jp") or "")
        or derive_series_title_jp(str(prequels[0].get("title_jp") or ""))
    )
    if not series_title_jp and not series_id:
        raise BibleError("Cannot derive a Japanese series title to key the new series bible.")

    resolved_series_id = (series_id or "").strip() or (
        "series_" + hashlib.sha256(series_title_jp.encode("utf-8")).hexdigest()[:10]
    )

    # Step 1: Deterministic merge using existing bible generator (plan_bible)
    folder = resolved_bibles / resolved_series_id
    merge_receipts: List[Dict[str, Any]] = []
    any_context_merged = False

    for item in prequels:
        if item.get("has_populated_context"):
            folder, docs, m_receipt = plan_bible(
                item["volume_dir"],
                resolved_bibles,
                series_id=resolved_series_id,
                volume_number=int(item["volume_number"]),
            )
            resolved_series_id = m_receipt["series_id"]
            if series_title_jp and not docs["series_pack"].get("series_title_jp"):
                docs["series_pack"]["series_title_jp"] = series_title_jp
            folder.mkdir(parents=True, exist_ok=True)
            for name in BIBLE_FILES:
                atomic_write_json(folder / f"{name}.json", docs[name])
            merge_receipts.append(m_receipt)
            any_context_merged = True

    if not any_context_merged:
        folder, docs = _seed_fallback_bible_docs(
            resolved_series_id, series_title_jp, prequels, resolved_bibles
        )
    else:
        docs = load_bible(folder)
        if series_title_jp and not docs["series_pack"].get("series_title_jp"):
            docs["series_pack"]["series_title_jp"] = series_title_jp

    # Step 2: Bind all translated chapters of the prequel(s) on disk & run LLM synthesis
    bound_xml, plain_index, total_en_chapters = _bind_prequel_volumes(prequels)
    skeleton_json = json.dumps(docs, ensure_ascii=False, indent=2)
    user_message = (
        f"<merged_bible_skeleton>\n{skeleton_json}\n</merged_bible_skeleton>\n\n"
        f"{bound_xml}"
    )

    logger.info(
        "[BIBLE] Generating new bible %s from %d prequel volume(s) (%d translated chapters bound)",
        resolved_series_id,
        len(prequels),
        total_en_chapters,
    )
    raw_synthesis = _call_prep_provider_for_bible(
        _BIBLE_SYNTHESIS_SYSTEM_PROMPT,
        user_message,
        volume_id=target_volume_id,
    )
    synthesis = _parse_synthesis_json(raw_synthesis)
    latest_vol = max(int(item["volume_number"]) for item in prequels)
    verified_samples = _apply_synthesis_to_docs(docs, synthesis, plain_index, latest_vol)

    folder.mkdir(parents=True, exist_ok=True)
    for name in BIBLE_FILES:
        atomic_write_json(folder / f"{name}.json", docs[name])

    display = resolve_bible_display_info(resolved_series_id, resolved_bibles, docs)
    logger.info(
        "[BIBLE] Created series bible %s (%d verified voice samples)",
        display["bible_label"],
        verified_samples,
    )
    return {
        "schema": "BibleGenerationReceipt",
        "series_id": resolved_series_id,
        **display,
        "prequel_volumes": [item["volume_id"] for item in prequels],
        "bound_en_chapters": total_en_chapters,
        "verified_voice_samples": verified_samples,
        "deterministic_merges": len(merge_receipts),
        "bible_path": str(folder),
    }
