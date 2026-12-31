"""Google Gemini Interactions / Batch provider for the preparation phase.

Deliberately shares the exact DeepSeek prep prompt and JSON-node output
contract via ``build_multiturn_system_prompt`` and
``build_multiturn_task_suffix``. Every request forces a strict JSON Schema
response:

* **Sync mode** (``batch.enabled: false``): Gemini Interactions API with
  ``response_format`` (``type: "text"``, ``mime_type: "application/json"``,
  ``schema: ...``). Runs sequentially in ``MULTITURN_BLOCK_ORDER``, chaining
  via ``previous_interaction_id`` over Gemini's implicit cache.
* **Batch mode** (``batch.enabled: true``): ``generateContent`` Batch API
  packing **all 11 blocks into a single batch job**, each with
  ``response_mime_type: "application/json"`` and ``response_json_schema``
  locking the root ``tag`` to the requested block.

In both modes, every node conforms to the ``json_xml_node`` envelope (``tag``,
optional ``attrs``/``text``/``children``, ``additionalProperties: False``).
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as ET

from src.Deepseek.common.atomic_io import atomic_write_json, atomic_write_text
from src.Deepseek.common.config import PIPELINE_ROOT, WORK_DIR, get_config_section
from src.Deepseek.common.llm_types import LLMTermination
from src.Gemini.batch import (
    DEFAULT_INLINE_LIMIT_BYTES,
    TERMINAL_STATES,
    BatchLedger,
    poll_batch,
    retrieve_batch_results,
    submit_batch,
)
from src.Gemini.client import GeminiClient
from src.Gemini.config import get_gemini_prep_config
from src.utility.prep.agent import (
    PrepError,
    _finalize_and_write,
    _read_jp_chapters,
    _replace_prep_block,
    _wrap_jp_chapters,
    build_prep_shell,
    discover_series_bible,
)
from src.utility.prep.block_prompts import (
    MULTITURN_BLOCK_ORDER,
    block_contract_signature,
    block_extra_note,
    build_multiturn_system_prompt,
    build_multiturn_task_suffix,
)
from src.utility.prep.json_xml_node import JsonNodeError, extract_json_node, node_to_element
from src.utility.prep.web_search_chain import MetadataSearchChain

logger = logging.getLogger(__name__)

_ARTIFACT_DIR_NAME = "gemini_prep"
_DEFAULT_MODEL = "gemini-4-carbon"
_DEFAULT_API_KEY_ENV = "GEMINI_API_KEY"
_DEFAULT_RESPONSE_MIME_TYPE = "application/json"


class GeminiPrepError(PrepError):
    """Raised when Gemini prep cannot produce a complete context document."""


def _artifacts_dir(work_dir: Path) -> Path:
    return work_dir / ".context" / _ARTIFACT_DIR_NAME


def _extract_opf_search_fields(context_xml_text: str) -> Tuple[str, str]:
    try:
        root = ET.fromstring(context_xml_text)
        opf = root.find("opf_metadata")
        data = json.loads(opf.text or "{}") if opf is not None else {}
    except (ET.ParseError, json.JSONDecodeError, TypeError):
        return "", ""
    return (
        str(data.get("dc_title_jp") or data.get("title") or "").strip(),
        str(data.get("author_jp") or data.get("author") or "").strip(),
    )


def _build_prep_inputs(
    work_dir: Path,
    prep_cfg: Dict[str, Any],
    series_id: Optional[str],
) -> Tuple[str, List[Tuple[str, str]], Optional[Tuple[str, Dict[str, Any]]], str, str]:
    context_path = work_dir / "context.xml"
    if not context_path.exists():
        raise GeminiPrepError(f"No context.xml at {context_path} — run extract first.")
    existing_context_xml = context_path.read_text(encoding="utf-8")
    build_prep_shell(existing_context_xml)  # fail before any spend if unreadable
    chapters = _read_jp_chapters(work_dir)

    bible_dir = Path(prep_cfg.get("bible_dir", "bibles/"))
    if not bible_dir.is_absolute():
        bible_dir = PIPELINE_ROOT / bible_dir
    bible_match = discover_series_bible(existing_context_xml, bible_dir, series_id)
    bible_block = ""
    if bible_match:
        _, bible_data = bible_match
        bible_block = (
            "<bible_context>\n" + json.dumps(bible_data, ensure_ascii=False, indent=2)
            + "\n</bible_context>"
        )

    title_jp, author_jp = _extract_opf_search_fields(existing_context_xml)
    search_result = MetadataSearchChain(prep_cfg.get("web_search", {}) or {}).search(
        title_jp, author_jp
    )
    context_dir = work_dir / ".context"
    context_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(context_dir / "prep_web_search.json", search_result.to_dict())
    return (
        existing_context_xml,
        chapters,
        bible_match,
        search_result.to_prompt_block(),
        bible_block,
    )


def _client_config(provider_cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize the ``prep.gemini`` YAML block to ``GeminiClient``'s schema."""
    cfg = copy.deepcopy(provider_cfg)
    cfg.setdefault("model", _DEFAULT_MODEL)
    cfg.setdefault("api_key_env", _DEFAULT_API_KEY_ENV)
    cfg.setdefault("http_timeout_seconds", 900)
    cfg.setdefault("service_tier", "standard")

    generation = copy.deepcopy(cfg.get("generation", {}) or {})
    if "max_output_tokens" in cfg and "max_output_tokens" not in generation:
        generation["max_output_tokens"] = cfg["max_output_tokens"]
    generation.setdefault("max_output_tokens", 65_536)
    cfg["generation"] = generation

    thinking = copy.deepcopy(cfg.get("thinking", {}) or {})
    thinking.setdefault("level", "high")
    thinking.setdefault("summaries", "auto")
    cfg["thinking"] = thinking

    # MetadataSearchChain already runs URL-locked web search once and injects
    # results into the system prompt; keep built-in google_search off by
    # default to avoid duplicate queries and JSON-mode/tool conflicts.
    grounding = copy.deepcopy(cfg.get("grounding", {}) or {})
    grounding.setdefault("google_search", False)
    cfg["grounding"] = grounding

    streaming = copy.deepcopy(cfg.get("streaming", {}) or {})
    streaming.setdefault("enabled", True)
    cfg["streaming"] = streaming

    # Prep returns one JSON block per call; default long_decode off unless
    # explicitly opted in.
    long_decode = copy.deepcopy(cfg.get("long_decode", {}) or {})
    long_decode.setdefault("enabled", False)
    cfg["long_decode"] = long_decode

    long_context = copy.deepcopy(cfg.get("long_context", {}) or {})
    long_context.setdefault("enabled", True)
    cfg["long_context"] = long_context
    return cfg


def build_json_node_schema(block_name: str) -> Dict[str, Any]:
    """Build the strict JSON Schema for one prep block's JSON-node envelope.

    Uses ``$defs``/``$ref`` with ``additionalProperties: False`` and keeps
    ``children`` optional so Gemini's structured-output state machine can
    terminate recursion cleanly. The root ``tag`` is locked to ``block_name``
    so a turn cannot emit a mismatched top-level element.
    """
    node_schema: Dict[str, Any] = {
        "type": "object",
        "properties": {
            "tag": {"type": "string"},
            "attrs": {
                "type": "object",
                "additionalProperties": {"type": "string"},
            },
            "text": {"type": "string"},
            "children": {
                "type": "array",
                "items": {"$ref": "#/$defs/Node"},
            },
        },
        "required": ["tag"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {
            "tag": {"type": "string", "enum": [block_name]},
            "attrs": {
                "type": "object",
                "additionalProperties": {"type": "string"},
            },
            "text": {"type": "string"},
            "children": {
                "type": "array",
                "items": {"$ref": "#/$defs/Node"},
            },
        },
        "required": ["tag"],
        "additionalProperties": False,
        "$defs": {"Node": node_schema},
    }


def build_response_format(
    block_name: str,
    *,
    response_mime_type: str = _DEFAULT_RESPONSE_MIME_TYPE,
    schema_override: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Wrap a JSON Schema in Gemini Interactions' ``TextResponseFormat``."""
    return {
        "type": "text",
        "mime_type": response_mime_type,
        "schema": schema_override if schema_override is not None else build_json_node_schema(block_name),
    }


def _prompt_signature(
    model: str,
    system_prompt: str,
    response_mime_type: str,
    *,
    strict_json_schema: bool,
) -> str:
    mode = "strict_schema" if strict_json_schema else "mime_only"
    payload = f"{model}\0{response_mime_type}\0{mode}\0{system_prompt}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:24]


def _accepted_blocks_text(
    artifacts: Dict[str, Dict[str, Any]], block_names: Sequence[str]
) -> str:
    if not block_names:
        return ""
    blocks = "\n".join(
        ET.tostring(node_to_element(artifacts[name]), encoding="unicode")
        for name in block_names
        if name in artifacts
    )
    if not blocks:
        return ""
    return f"<accepted_blocks>\n{blocks}\n</accepted_blocks>"


def _block_prompt(block_name: str, accepted_blocks: str, extra_note: str = "") -> str:
    task = build_multiturn_task_suffix(block_name, extra_note=extra_note)
    return f"{accepted_blocks}\n\n{task}" if accepted_blocks else task


def _response_stats(response: Any) -> Dict[str, int]:
    usage = getattr(response, "usage", None)
    input_tokens = int(getattr(usage, "input_tokens", 0) or 0) if usage is not None else 0
    cache_read = int(getattr(usage, "cache_read_tokens", 0) or 0) if usage is not None else 0
    output_tokens = int(getattr(usage, "output_tokens", 0) or 0) if usage is not None else 0
    return {
        "cache_hit_tokens": max(0, cache_read),
        "cache_miss_tokens": max(0, input_tokens - cache_read),
        "output_tokens": max(0, output_tokens),
    }


def _log_response_usage(volume_id: str, block_name: str, model: str, response: Any) -> None:
    from src.Deepseek.common.token_telemetry import log_call

    stats = _response_stats(response)
    log_call(
        phase="prep",
        volume_id=volume_id,
        call_label=f"gemini_prep_{block_name}",
        model=model,
        cache_hit_tokens=stats["cache_hit_tokens"],
        fresh_tokens=stats["cache_miss_tokens"],
        output_tokens=stats["output_tokens"],
    )


def _dump_failed_response(artifacts_dir: Path, block_name: str, attempt: int, raw: str) -> None:
    try:
        atomic_write_text(artifacts_dir / f"{block_name}.attempt{attempt}.raw.txt", raw)
    except OSError as exc:
        logger.warning("[PREP:gemini] could not save failed response for %s: %s", block_name, exc)


def _parse_response(response: Any, block_name: str) -> Dict[str, Any]:
    termination = getattr(response, "termination", None)
    if termination in {LLMTermination.REFUSED, LLMTermination.ERROR, LLMTermination.MAX_OUTPUT}:
        raise GeminiPrepError(
            f"Gemini response for block '{block_name}' ended with {termination.value}"
        )
    try:
        node = extract_json_node(
            str(getattr(response, "content", "") or ""), expected_tag=block_name
        )
        node_to_element(node)
        return node
    except JsonNodeError as exc:
        raise GeminiPrepError(
            f"Gemini returned invalid JSON for block '{block_name}': {exc}"
        ) from exc


def _write_thinking_log(work_dir: Path, prep_cfg: Dict[str, Any], block_name: str, response: Any) -> None:
    thinking = str(getattr(response, "thinking_content", "") or "").strip()
    log_cfg = prep_cfg.get("thinking_log", {}) or {}
    if not thinking or not log_cfg.get("enabled", True) or not log_cfg.get("capture_reasoning", True):
        return
    output_dir = work_dir / str(log_cfg.get("output_dir", "THINKING")) / "prep"
    atomic_write_text(output_dir / f"{block_name}.md", thinking)


def _write_artifact(
    work_dir: Path,
    prep_cfg: Dict[str, Any],
    block_name: str,
    node: Dict[str, Any],
    response: Any,
    signature: str,
) -> Path:
    artifacts_dir = _artifacts_dir(work_dir)
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    path = artifacts_dir / f"{block_name}.json"
    atomic_write_text(path, json.dumps(node, ensure_ascii=False, indent=2))
    atomic_write_text(path.with_suffix(".sha256"), signature)
    _write_thinking_log(work_dir, prep_cfg, block_name, response)
    return path


def _load_artifact(
    work_dir: Path, block_name: str, signature: str
) -> Optional[Dict[str, Any]]:
    path = _artifacts_dir(work_dir) / f"{block_name}.json"
    if not path.exists():
        return None
    try:
        saved = path.with_suffix(".sha256").read_text(encoding="utf-8").strip()
    except OSError:
        saved = ""
    if saved != signature:
        logger.info(
            "[PREP:gemini] %s was written under a different prep prompt or different "
            "upstream state — asking again.",
            path.name,
        )
        return None
    try:
        node = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(node, dict) and node.get("tag") == block_name:
            node_to_element(node)
            return node
        logger.warning("[PREP:gemini] ignoring artifact %s with the wrong tag", path)
    except (OSError, json.JSONDecodeError, JsonNodeError) as exc:
        logger.warning("[PREP:gemini] ignoring unreadable artifact %s: %s", path, exc)
    return None


def _extract_interaction_id(response: Any) -> Optional[str]:
    metadata = getattr(response, "provider_metadata", None) or {}
    interaction_id = metadata.get("interaction_id") or getattr(response, "response_id", None)
    return str(interaction_id).strip() if interaction_id else None


def _state_path(work_dir: Path, batch_cfg: Dict[str, Any]) -> Path:
    raw = Path(str(batch_cfg.get("persistence_file", ".context/gemini_prep_batch_state.json")))
    return raw if raw.is_absolute() else work_dir / raw


def _completion_window_seconds(value: Any) -> float:
    text = str(value or "48h").strip().lower()
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    units = {"s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}
    for suffix, multiplier in units.items():
        if text.endswith(suffix):
            try:
                return max(0.0, float(text[:-1]) * multiplier)
            except ValueError:
                break
    return 172_800.0


def build_prep_batch_requests(
    client: GeminiClient,
    system_prompt: str,
    block_names: Sequence[str] = MULTITURN_BLOCK_ORDER,
    *,
    extra_notes: Optional[Dict[str, str]] = None,
    response_mime_type: str = _DEFAULT_RESPONSE_MIME_TYPE,
    strict_json_schema: bool = True,
    schema_override: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Build one ``generateContent`` Batch request per prep block.

    All blocks are intended to be submitted in a single batch job. Each request
    carries the shared DeepSeek-derived ``system_prompt`` and forces JSON
    output with ``response_mime_type`` and (when ``strict_json_schema`` is
    enabled) ``response_json_schema``.
    """
    requests: List[Dict[str, Any]] = []
    for block_name in block_names:
        prompt = _block_prompt(block_name, "", (extra_notes or {}).get(block_name, ""))
        schema = (
            (schema_override if schema_override is not None else build_json_node_schema(block_name))
            if strict_json_schema
            else schema_override
        )
        neutral = client.build_generate_content_request(
            contents=[{"role": "user", "parts": [{"text": prompt}]}],
            system_instruction=system_prompt,
            response_mime_type=response_mime_type,
            response_json_schema=schema,
        )
        requests.append({"key": block_name, "neutral": neutral})
    return requests


def _await_batch(
    client: GeminiClient,
    job_name: str,
    *,
    poll_seconds: float,
    deadline_seconds: float,
) -> Optional[str]:
    started = time.monotonic()
    while True:
        state = poll_batch(client, job_name)
        if state in TERMINAL_STATES:
            return state
        if time.monotonic() - started >= deadline_seconds:
            return None
        time.sleep(max(0.0, poll_seconds))


def _settle_batch(
    client: GeminiClient,
    ledger: BatchLedger,
    entry: Dict[str, Any],
    expected_blocks: Sequence[str],
    *,
    work_dir: Path,
    prep_cfg: Dict[str, Any],
    volume_id: str,
    model: str,
    poll_seconds: float,
    deadline_seconds: float,
    attempt: int,
    signatures: Dict[str, str],
) -> Tuple[set[str], Dict[str, str], Optional[str], List[Dict[str, Any]]]:
    job_name = str(entry.get("job_name") or "")
    if not job_name:
        return set(expected_blocks), {}, None, []
    if str(entry.get("status") or "") == "submitted":
        state = _await_batch(
            client,
            job_name,
            poll_seconds=poll_seconds,
            deadline_seconds=deadline_seconds,
        )
        if state is None:
            return set(expected_blocks), {}, job_name, []
        ledger.record_ended(job_name, state)

    outcome = retrieve_batch_results(
        client,
        job_name,
        model=model,
        chapter_ids=list(expected_blocks),
    )
    retryable = set(outcome.retryable)
    permanent = dict(outcome.permanent)
    log: List[Dict[str, Any]] = []

    for block_name in expected_blocks:
        response = outcome.succeeded.get(block_name)
        if response is None:
            continue
        try:
            node = _parse_response(response, block_name)
        except GeminiPrepError as exc:
            retryable.add(block_name)
            _dump_failed_response(
                _artifacts_dir(work_dir),
                block_name,
                attempt,
                str(getattr(response, "content", "")),
            )
            logger.warning("[PREP:gemini] %s attempt %d failed validation: %s", block_name, attempt, exc)
            continue
        _write_artifact(work_dir, prep_cfg, block_name, node, response, signatures[block_name])
        _log_response_usage(volume_id, block_name, model, response)
        log.append({"call": f"batch_{block_name}", **_response_stats(response), "batch_pricing": True})

    for block_name, reason in outcome.unfinished.items():
        if block_name in expected_blocks and block_name not in permanent:
            retryable.add(block_name)
            logger.warning("[PREP:gemini] %s unresolved in batch %s: %s", block_name, job_name, reason)
    return retryable, permanent, None, log


def _run_batch_prep(
    *,
    client: GeminiClient,
    work_dir: Path,
    volume_id: str,
    prep_cfg: Dict[str, Any],
    batch_cfg: Dict[str, Any],
    model: str,
    existing_context_xml: str,
    chapters: List[Tuple[str, str]],
    bible_match: Optional[Tuple[str, Dict[str, Any]]],
    resolved_series_id: Optional[str],
    system_prompt: str,
    prompt_sig: str,
    response_mime_type: str,
    strict_json_schema: bool,
    response_format_override: Optional[Dict[str, Any]],
    resume: bool,
    force_rerun: bool,
) -> Dict[str, Any]:
    """Pack all remaining prep blocks (all 11 on a fresh run) into one batch."""
    max_attempts = max(1, int(batch_cfg.get("max_attempts", 2) or 2))
    poll_seconds = max(0.0, float(batch_cfg.get("poll_seconds", 60) or 60))
    deadline_seconds = max(
        0.0,
        float(
            batch_cfg.get(
                "max_wait_seconds",
                _completion_window_seconds(batch_cfg.get("completion_window", "48h")),
            )
            or 0
        ),
    )
    inline_limit_bytes = int(batch_cfg.get("inline_limit_bytes", DEFAULT_INLINE_LIMIT_BYTES) or DEFAULT_INLINE_LIMIT_BYTES)

    ledger = BatchLedger(
        _state_path(work_dir, batch_cfg),
        volume_id=volume_id,
        model=model,
    )
    if force_rerun:
        open_batches = ledger.open_batches()
        if open_batches:
            open_ids = ", ".join(str(entry.get("job_name") or "") for entry in open_batches)
            raise GeminiPrepError(
                f"Cannot force-rerun Gemini prep while Batch job(s) {open_ids} are still running; "
                f"re-run after completion to avoid duplicate submissions."
            )

    extra_notes = {name: block_extra_note(name, chapters) for name in MULTITURN_BLOCK_ORDER}
    upstream_sig = f"batch_prompt={prompt_sig}"
    signatures = {
        name: block_contract_signature(name, upstream=upstream_sig, extra_note=extra_notes[name])
        for name in MULTITURN_BLOCK_ORDER
    }

    artifacts: Dict[str, Dict[str, Any]] = {}
    if resume:
        for block_name in MULTITURN_BLOCK_ORDER:
            cached = _load_artifact(work_dir, block_name, signatures[block_name])
            if cached is not None:
                artifacts[block_name] = cached

    remaining = [name for name in MULTITURN_BLOCK_ORDER if name not in artifacts]
    call_log: List[Dict[str, Any]] = []
    submitted_blocks: List[str] = []

    def settle(entry: Dict[str, Any], expected: List[str], attempt: int) -> List[str]:
        retryable, failed, still_open, batch_log = _settle_batch(
            client,
            ledger,
            entry,
            expected,
            work_dir=work_dir,
            prep_cfg=prep_cfg,
            volume_id=volume_id,
            model=model,
            poll_seconds=poll_seconds,
            deadline_seconds=deadline_seconds,
            attempt=attempt,
            signatures=signatures,
        )
        call_log.extend(batch_log)
        if still_open:
            raise GeminiPrepError(
                f"Gemini Batch {still_open} is still running; its accepted requests are "
                f"recorded in {ledger.path}. Re-run after it reaches a terminal state "
                "instead of submitting duplicate blocks."
            )
        if failed:
            raise GeminiPrepError(
                "Gemini Batch returned permanent failures: "
                + "; ".join(f"{name} ({reason})" for name, reason in sorted(failed.items()))
            )
        for name in expected:
            if name not in artifacts:
                cached = _load_artifact(work_dir, name, signatures[name])
                if cached is not None:
                    artifacts[name] = cached
        return [name for name in expected if name in retryable or name not in artifacts]

    for entry in [] if force_rerun else ledger.recoverable_batches():
        if not remaining:
            break
        recorded = entry.get("signatures") or {}
        wanted = [str(name) for name in entry.get("chapter_ids") or [] if str(name) in remaining]
        expected = [name for name in wanted if recorded.get(name) == signatures[name]]
        if len(expected) < len(wanted):
            logger.warning(
                "[PREP:gemini] not using Batch %s for %s: it was submitted under a "
                "different prep prompt.",
                entry.get("job_name"),
                ", ".join(name for name in wanted if name not in expected),
            )
        if expected:
            undelivered = settle(entry, expected, attempt=0)
            remaining = [name for name in remaining if name in undelivered or name not in expected]

    for attempt in range(1, max_attempts + 1):
        if not remaining:
            break
        requests = build_prep_batch_requests(
            client,
            system_prompt,
            remaining,
            extra_notes=extra_notes,
            response_mime_type=response_mime_type,
            strict_json_schema=strict_json_schema,
            schema_override=response_format_override,
        )
        submitted = submit_batch(
            client,
            requests,
            model=model,
            display_name=f"mtls_prep_{volume_id}_a{attempt}",
            inline_limit_bytes=inline_limit_bytes,
        )
        job_name = str(submitted.get("job_name") or "")
        if not job_name:
            raise GeminiPrepError("Gemini Batch submission returned no job name.")
        submitted_blocks.extend(remaining)
        ledger.record_submitted(
            job_name,
            wave=1,
            chapter_ids=list(remaining),
            src_kind=str(submitted.get("src_kind") or "inline"),
            signatures={name: signatures[name] for name in remaining},
        )
        entry = {"job_name": job_name, "status": "submitted"}
        remaining = settle(entry, list(remaining), attempt)

    if remaining:
        raise GeminiPrepError(
            "Gemini Batch prep exhausted retries for blocks: " + ", ".join(remaining)
        )

    missing = [name for name in MULTITURN_BLOCK_ORDER if name not in artifacts]
    if missing:
        raise GeminiPrepError(
            "Gemini Batch prep cannot assemble context.xml; missing blocks: " + ", ".join(missing)
        )

    return _assemble_and_finalize(
        work_dir,
        existing_context_xml,
        chapters,
        artifacts,
        resolved_series_id=resolved_series_id,
        bible_match=bible_match,
        generated_by="gemini_prep_batch",
        receipt_extra={
            "model": model,
            "mode": "batch",
            "response_mime_type": response_mime_type,
            "strict_json_schema": strict_json_schema,
            "blocks_submitted": submitted_blocks,
            "block_count": len(MULTITURN_BLOCK_ORDER),
            "prompt_signature": prompt_sig,
            "batch_state_path": str(ledger.path),
            "calls": call_log,
        },
    )


def _assemble_and_finalize(
    work_dir: Path,
    existing_context_xml: str,
    chapters: List[Tuple[str, str]],
    artifacts: Dict[str, Dict[str, Any]],
    *,
    resolved_series_id: Optional[str],
    bible_match: Optional[Tuple[str, Dict[str, Any]]],
    receipt_extra: Dict[str, Any],
    generated_by: str = "gemini_prep",
) -> Dict[str, Any]:
    root = ET.fromstring(existing_context_xml)
    for block_name in MULTITURN_BLOCK_ORDER:
        try:
            _replace_prep_block(root, node_to_element(artifacts[block_name]))
        except (KeyError, JsonNodeError) as exc:
            raise GeminiPrepError(
                f"block '{block_name}' artifact is malformed: {exc}; "
                f"artifacts are kept under {_artifacts_dir(work_dir)}"
            ) from exc

    receipt = _finalize_and_write(
        work_dir,
        work_dir / "context.xml",
        root,
        resolved_series_id=resolved_series_id,
        chapters=chapters,
        bible_match=bible_match,
        generated_by=generated_by,
    )
    receipt["gemini_prep"] = {
        **receipt_extra,
        "validation_warnings": receipt["validation_warnings"],
    }
    return receipt


def run_gemini_prep(
    volume_id: str,
    series_id: Optional[str] = None,
    *,
    force_rerun: bool = False,
) -> Dict[str, Any]:
    """Fill every active prep block through Google Gemini with forced JSON output."""
    prep_cfg = get_config_section("prep")
    provider_cfg = get_gemini_prep_config(prep_cfg)
    client_cfg = _client_config(provider_cfg)
    model = str(client_cfg.get("model", _DEFAULT_MODEL))
    response_mime_type = str(
        provider_cfg.get("response_mime_type", _DEFAULT_RESPONSE_MIME_TYPE)
        or _DEFAULT_RESPONSE_MIME_TYPE
    ).strip()
    strict_json_schema = bool(provider_cfg.get("strict_json_schema", True))
    response_format_override = provider_cfg.get("response_format")
    if response_format_override is not None and not isinstance(response_format_override, dict):
        raise GeminiPrepError("prep.gemini.response_format must be a JSON Schema object or null.")

    batch_cfg = provider_cfg.get("batch", {}) or {}
    use_batch = bool(batch_cfg.get("enabled", False))
    use_chain = bool(provider_cfg.get("use_previous_interaction", True))
    resume = (
        bool(batch_cfg.get("resume_completed_blocks", provider_cfg.get("resume_completed_blocks", True)))
        if use_batch
        else bool(provider_cfg.get("resume_completed_blocks", True))
    ) and not force_rerun
    max_attempts = max(1, int(provider_cfg.get("max_attempts", 2) or 2))

    work_dir = WORK_DIR / volume_id
    (
        existing_context_xml,
        chapters,
        bible_match,
        web_search_block,
        bible_block,
    ) = _build_prep_inputs(work_dir, prep_cfg, series_id)
    resolved_series_id = bible_match[0] if bible_match else series_id

    system_prompt = build_multiturn_system_prompt(
        existing_context_xml=build_prep_shell(existing_context_xml),
        jp_chapters_block=_wrap_jp_chapters(chapters),
        bible_block=bible_block,
        web_search_block=web_search_block,
        independent_requests=use_batch or not use_chain,
    )
    prompt_sig = _prompt_signature(
        model,
        system_prompt,
        response_mime_type,
        strict_json_schema=strict_json_schema,
    )
    client = GeminiClient(config=client_cfg, model=model, dry_run=False)
    logger.info(
        "[PREP:gemini] %s — %d chapters, mode=%s, sequel=%s, bible=%s",
        volume_id,
        len(chapters),
        "batch" if use_batch else ("interactions_chain" if use_chain else "interactions_independent"),
        bool(bible_match),
        bible_match[0] if bible_match else "none",
    )
    if use_batch:
        return _run_batch_prep(
            client=client,
            work_dir=work_dir,
            volume_id=volume_id,
            prep_cfg=prep_cfg,
            batch_cfg=batch_cfg,
            model=model,
            existing_context_xml=existing_context_xml,
            chapters=chapters,
            bible_match=bible_match,
            resolved_series_id=resolved_series_id,
            system_prompt=system_prompt,
            prompt_sig=prompt_sig,
            response_mime_type=response_mime_type,
            strict_json_schema=strict_json_schema,
            response_format_override=response_format_override,
            resume=resume,
            force_rerun=force_rerun,
        )
    client.log_implicit_cache_plan(system_prompt)

    artifacts: Dict[str, Dict[str, Any]] = {}
    call_log: List[Dict[str, Any]] = []
    previous_interaction_id: Optional[str] = None
    completed_before_chain: List[str] = []

    for index, block_name in enumerate(MULTITURN_BLOCK_ORDER):
        earlier = MULTITURN_BLOCK_ORDER[:index]
        name_map = node_to_element(artifacts["name_map"]) if "name_map" in artifacts else None
        extra_note = block_extra_note(block_name, chapters, name_map)
        upstream_sig = f"prompt={prompt_sig}"
        signature = block_contract_signature(
            block_name, upstream=upstream_sig, extra_note=extra_note
        )

        if resume:
            cached_node = _load_artifact(work_dir, block_name, signature)
            if cached_node is not None:
                artifacts[block_name] = cached_node
                completed_before_chain.append(block_name)
                logger.info("[PREP:gemini] %s — reusing completed artifact for %s", volume_id, block_name)
                continue

        # Chain off the previous live interaction when available. If earlier
        # blocks came from disk (resume) or chaining is disabled, inject them
        # explicitly inside <accepted_blocks> so later blocks stay anchored.
        inject_names = earlier if (not use_chain or previous_interaction_id is None) else completed_before_chain
        accepted_blocks = _accepted_blocks_text(artifacts, inject_names)
        prompt = _block_prompt(block_name, accepted_blocks, extra_note)

        req_response_format = (
            build_response_format(
                block_name,
                response_mime_type=response_mime_type,
                schema_override=response_format_override,
            )
            if strict_json_schema
            else response_format_override
        )
        req_mime_type = None if req_response_format is not None else response_mime_type

        last_error: Optional[Exception] = None
        for attempt in range(1, max_attempts + 1):
            response = None
            try:
                response = client.generate(
                    input=prompt,
                    system_instruction=system_prompt,
                    previous_interaction_id=previous_interaction_id if use_chain else None,
                    response_mime_type=req_mime_type,
                    response_format=req_response_format,
                )
                node = _parse_response(response, block_name)
                _write_artifact(work_dir, prep_cfg, block_name, node, response, signature)
                _log_response_usage(work_dir.name, block_name, model, response)
                call_log.append(
                    {"call": f"gemini_{block_name}", **_response_stats(response)}
                )
                artifacts[block_name] = node
                if use_chain:
                    next_id = _extract_interaction_id(response)
                    if next_id:
                        previous_interaction_id = next_id
                        completed_before_chain = []
                break
            except Exception as exc:  # noqa: BLE001 - retry only this block
                last_error = exc
                raw = str(getattr(response, "content", "") or exc)
                _dump_failed_response(_artifacts_dir(work_dir), block_name, attempt, raw)
                if attempt < max_attempts:
                    logger.warning("[PREP:gemini] retrying block %s after: %s", block_name, exc)

        if block_name not in artifacts:
            raise GeminiPrepError(
                f"Gemini prep failed for block '{block_name}' after "
                f"{max_attempts} attempt(s): {last_error}"
            ) from last_error

    missing = [name for name in MULTITURN_BLOCK_ORDER if name not in artifacts]
    if missing:
        raise GeminiPrepError(
            "Gemini prep cannot assemble context.xml; missing blocks: " + ", ".join(missing)
        )

    return _assemble_and_finalize(
        work_dir,
        existing_context_xml,
        chapters,
        artifacts,
        resolved_series_id=resolved_series_id,
        bible_match=bible_match,
        receipt_extra={
            "model": model,
            "mode": "interactions_chain" if use_chain else "interactions_independent",
            "response_mime_type": response_mime_type,
            "strict_json_schema": strict_json_schema,
            "block_count": len(MULTITURN_BLOCK_ORDER),
            "prompt_signature": prompt_sig,
            "calls": call_log,
        },
    )
