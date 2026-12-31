#!/usr/bin/env python
"""
LLM Translator — minimal CLI.

9 commands, 3 phases plus a prep step, a QC gate and a refusal retry. Run from the
LLM Translator/ root (or invoke via mtl.bat, which cd's there for you) so the
`src.` import prefix resolves.

    extract <epub_path>      Phase 1: EPUB -> JP chapters (Librarian)
    prep <vol_id>            Unified DeepSeek call: fills context.xml (no Gemini)
    translate <vol_id> [--no-thinking-log] [--dry-run]
                             Phase 2: JP -> EN via the configured provider
                             (translation.provider in config.yaml: deepseek |
                             qwen | openai | anthropic | gemini). Saves the provider's
                             per-chapter reasoning to work/<vol_id>/THINKING/ by
                             default; --no-thinking-log skips that. --dry-run
                             (developer flag) assembles each chapter's full API
                             payload and writes it to work/<vol_id>/DRY_RUN/ instead
                             of sending it — zero API cost, no EN/ output, no
                             manifest changes, and it ignores manifest completion
                             state (every requested chapter is assembled).
    retry-refused <vol_id> [--dry-run]
                              Re-run chapters the model declined in prose (found via
                              manifest.json "refused" state, then via the chapter file
                              itself) through translation.retry_model. The cross-provider
                              safety fallback is switched OFF for this command.
    qc <vol_id>               Filesystem-only sanity gate (zero API cost)
    build <vol_id> [--dry-run] [--profile PROFILE]
                              Phase 4: EN -> EPUB (Builder). --dry-run (developer
                              flag) assembles the EPUB structure and writes it to
                              work/<vol_id>/DRY_RUN/ instead of packaging a .epub —
                              no manifest changes.
    run <epub_path> [--no-thinking-log]
                              Full pipeline: extract -> prep -> translate -> qc -> build
    list                      List volumes in work/
    status <vol_id>           Pipeline state + chapter completion summary

Bible writing (cross-volume continuity) is intentionally MCP/IDE-agent-only,
not a CLI command — see .github/skills/deepseek-translator/SKILL.md for why.
Everything else the main pipeline's CLI has (phase1.5 through phase1.7,
batch, multimodal, config, schema, ...) is out of scope — those phases were
never copied into this client.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.ensure_deps import ensure_dependencies

if not ensure_dependencies():
    sys.exit(1)

from src.Deepseek.common.config import WORK_DIR, ensure_utf8_console, get_config_section
from src.Deepseek.common.refusal_guard import (
    REFUSAL_REASON_PREFIX,
    find_refused_chapters,
    note_retry,
    reconcile_refusals,
    safety_fallback_disabled,
)

# Every command here prints JP titles/names straight to stdout. On Windows,
# a piped/redirected stdout defaults to the console's ANSI codepage, which
# crashes on the first non-ASCII character — see ensure_utf8_console's
# docstring. Must run before any of this module's own print() calls.
ensure_utf8_console()

# Every phase module logs its own progress via logging.getLogger(__name__)
# (chapter-start/chapter-done, cache-hit ratios, conversation truncation
# warnings, ...) instead of print(). With no handler attached, the root
# logger drops all of it — a multi-minute translate call goes completely
# silent on stdout/stderr even though it's working. stream=stderr keeps it
# out of the way of the plain-text summaries cmd_* functions print on
# stdout, and out of anything that greps this CLI's stdout for output paths.
logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")

from src.utility.librarian.agent import LibrarianError, run_librarian
from src.builder.agent import run_builder
from src.builder.device_profiles import PROFILE_NAMES
from src.utility.prep.agent import PrepError, run_prep
from src.utility.qc.agent import run_qc


def _resolve_translate_volume():
    """Import ``translate_volume`` for the configured Phase 2 provider."""
    provider = str(get_config_section("translation").get("provider", "deepseek")).strip().lower()
    if provider == "qwen":
        from src.Qwen.agent import translate_volume as _tv
    elif provider == "openai":
        from src.OpenAI.agent import translate_volume as _tv
    elif provider == "anthropic":
        from src.Anthropic.agent import translate_volume as _tv
    elif provider == "gemini":
        from src.Gemini.agent import translate_volume as _tv
    elif provider == "deepseek":
        from src.Deepseek.translator.agent import translate_volume as _tv
    else:
        raise ValueError(
            f"Unsupported translation provider: {provider!r}; expected deepseek, qwen, openai, anthropic, or gemini"
        )
    return _tv


def _resolve_retry_translate_volume():
    """Return the dedicated refused-chapter route, never translation.provider."""
    retry = get_config_section("translation").get("retry_model", {}) or {}
    provider = str(retry.get("provider") or "").strip().lower()
    if provider != "deepseek":
        raise ValueError(f"Unsupported Retry Model provider: {provider!r}; only deepseek is wired")
    model = str(retry.get("model") or "").strip()
    thinking = retry.get("thinking") or {}
    effort = str(thinking.get("effort") or "").strip().lower()
    if model not in {"deepseek-flash", "deepseek-v4-pro", "deepseek-v4-flash"}:
        raise ValueError(f"Invalid Retry Model model: {model!r}")
    if effort not in {"low", "high", "max"}:
        raise ValueError(f"Invalid Retry Model thinking effort: {effort!r}")
    if not isinstance(thinking.get("enabled"), bool):
        raise ValueError("Retry Model thinking.enabled must be true or false")

    from src.Deepseek.common.prior_chapters import rebuild_prior_conversation
    from src.Deepseek.translator.agent import DeepSeekTranslator

    def translate(volume_id, chapters=None, thinking_log_enabled=None, dry_run=False):
        work_dir = WORK_DIR / volume_id
        results = {}
        for chapter_id in chapters or []:
            chapter_path = work_dir / "JP" / f"{chapter_id}.md"
            if not chapter_path.is_file():
                raise FileNotFoundError(f"Missing JP source for refused chapter: {chapter_path}")
            translator = DeepSeekTranslator(
                work_dir=work_dir, volume_id=volume_id,
                config={"retry_model": {"model": model, "thinking": thinking}},
                thinking_log_enabled=thinking_log_enabled, dry_run=dry_run,
            )
            if not dry_run:
                manager = translator.client.conversation_manager
                if manager is None or not manager.enabled:
                    raise RuntimeError("Retry Model requires the DeepSeek conversation ledger")
                rebuild_prior_conversation(manager, work_dir, chapter_id)
            results[chapter_id] = translator.translate_and_persist_chapter(chapter_path, {"chapter_id": chapter_id})
        return results

    return translate


def cmd_extract(args: argparse.Namespace) -> int:
    manifest = run_librarian(
        epub_path=Path(args.epub_path),
        volume_id=args.volume_id,
        source_lang="ja",
        target_lang="en",
        force_rerun=args.force_rerun,
    )
    print(f"\nManifest saved to: {manifest.volume_id}/manifest.json")
    return 0


def cmd_prep(args: argparse.Namespace) -> int:
    try:
        receipt = run_prep(
            args.volume_id,
            series_id=args.series_id,
            force_rerun=getattr(args, "force_rerun", False),
            create_bible_if_missing=getattr(args, "create_bible", False),
            prequel_volume_ids=getattr(args, "prequel_volumes", None),
        )
    except PrepError as exc:
        print(f"\nPrep failed: {exc}")
        return 1
    print(f"\nPrep complete for {receipt['volume_id']}:")
    print(f"  Chapters:   {receipt['chapter_count']}")
    print(f"  Characters: {receipt['character_count']}")
    if receipt.get("bible_created") and isinstance(receipt.get("bible_generation"), dict):
        gen = receipt["bible_generation"]
        preqs = ", ".join(gen.get("prequel_volumes") or [])
        print(f"  Bible gen:  Created new bible — {gen.get('bible_label') or gen.get('series_id')} "
              f"({gen.get('bound_en_chapters', 0)} EN chapter(s) bound from {preqs})")
    if receipt.get("bible_loaded"):
        label = receipt.get("bible_label") or receipt.get("bible_used") or receipt.get("series_id")
        print(f"  Bible:      Confirmed loaded — {label}")
    else:
        print(f"  Bible:      None loaded (series: {receipt['series_id'] or 'not detected'})")
    print(f"  Blocks populated: {len(receipt['blocks_populated'])}/{receipt['blocks_total']}")
    if receipt["blocks_pending"]:
        print(f"  Still pending:    {', '.join(receipt['blocks_pending'])}")
    return 0


def cmd_qc(args: argparse.Namespace) -> int:
    report = run_qc(args.volume_id)
    status = "PASSED" if report["passed"] else "FAILED"
    print(f"\nQC {status} — {args.volume_id}")
    completeness = report["completeness"]
    print(f"  Completeness: {completeness['en_chapter_count']}/{completeness['jp_chapter_count']} chapters")
    for rec in report["recommendations"]:
        print(f"  - {rec}")
    return 0 if report["passed"] else 1


def cmd_translate(args: argparse.Namespace) -> int:
    results = _resolve_translate_volume()(
        args.volume_id,
        chapters=args.chapters,
        thinking_log_enabled=False if args.no_thinking_log else None,
        dry_run=args.dry_run,
    )
    if args.dry_run:
        print(f"\nDry run — {len(results)} chapter(s), no API calls made:")
        for chapter_id in sorted(results):
            print(f"  {chapter_id} -> work/{args.volume_id}/DRY_RUN/")
        return 0
    # Provider-agnostic backstop: whatever the provider stamped, a prose refusal
    # is not a translation. Runs last so it sees every chapter this run wrote.
    findings = reconcile_refusals(WORK_DIR / args.volume_id)
    refused = {finding.stem for finding in findings}
    translated = {cid: path for cid, path in results.items() if cid not in refused}
    print(f"\nTranslated {len(translated)} chapter(s):")
    for chapter_id, output_path in sorted(translated.items()):
        print(f"  {chapter_id} -> {output_path}")
    _print_refusal_report(args.volume_id, findings)
    return 0


def _print_refusal_report(volume_id: str, findings) -> None:
    """End-of-run notice for chapters the model declined. Silent when there are none."""
    if not findings:
        return
    print(f"\n{len(findings)} chapter(s) REFUSED by the model — NOT translated:")
    for finding in findings:
        print(f"  {finding.stem}: {finding.reason}  [found via {finding.source}]")
    print(
        "  The refusal text stays in EN/ for inspection, is excluded from QC and the build, and is\n"
        f"  skipped by plain translate runs. To try them again: mtl retry-refused {volume_id}"
    )


def cmd_retry_refused(args: argparse.Namespace) -> int:
    work_dir = WORK_DIR / args.volume_id
    if not (work_dir / "manifest.json").exists():
        print(f"No manifest.json for volume {args.volume_id!r} at {work_dir / 'manifest.json'}")
        return 1

    findings = find_refused_chapters(work_dir)
    if not findings:
        print(f"No refused chapters in {args.volume_id}.")
        return 0

    print(f"{len(findings)} refused chapter(s) found:")
    for finding in findings:
        print(f"  {finding.stem}: {finding.reason}  [found via {finding.source}]")
    print(
        "\nRe-submitting each to translation.retry_model, one chapter at a time. The cross-provider\n"
        "safety fallback is OFF for this command: a refusal stays a refusal and is reported as one."
    )

    translate = _resolve_retry_translate_volume()
    failures: dict[str, str] = {}
    with safety_fallback_disabled():
        for finding in findings:
            if not args.dry_run:
                note_retry(work_dir, finding.stem)
            try:
                translate(
                    args.volume_id,
                    chapters=[finding.stem],
                    thinking_log_enabled=None,
                    dry_run=args.dry_run,
                )
            except Exception as exc:  # noqa: BLE001 - one chapter's failure must not strand the rest
                if REFUSAL_REASON_PREFIX not in str(exc):
                    failures[finding.stem] = f"{type(exc).__name__}: {exc}"

    if args.dry_run:
        print(f"\nDry run — {len(findings)} chapter(s) assembled to work/{args.volume_id}/DRY_RUN/, nothing sent.")
        return 0

    still_refused = {finding.stem: finding for finding in reconcile_refusals(work_dir)}
    print("\nRetry outcome:")
    unresolved = 0
    for finding in findings:
        if finding.stem in failures:
            print(f"  {finding.stem}: FAILED — {failures[finding.stem]}")
            unresolved += 1
        elif finding.stem in still_refused:
            print(f"  {finding.stem}: refused again — {still_refused[finding.stem].reason}")
            unresolved += 1
        else:
            print(f"  {finding.stem}: translated")
    return 1 if unresolved else 0


def cmd_build(args: argparse.Namespace) -> int:
    result = run_builder(
        volume_id=args.volume_id,
        output_filename=args.output,
        dry_run=args.dry_run,
        profile=args.profile,
        emit_xtc=args.emit_xtc,
    )
    if result.success and result.dry_run:
        print(f"\nDry run — EPUB structure assembled, no .epub packaged:")
        print(f"  {result.debug_dir}")
        return 0
    if result.success:
        print(f"\nEPUB built successfully: {result.output_path}")
        return 0
    print(f"\nBuild failed: {result.error}")
    return 1


def cmd_run(args: argparse.Namespace) -> int:
    manifest = run_librarian(
        epub_path=Path(args.epub_path),
        volume_id=args.volume_id,
        source_lang="ja",
        target_lang="en",
        force_rerun=args.force_rerun,
    )
    volume_id = manifest.volume_id
    print(f"\n[1/5] Extracted -> {volume_id}/manifest.json")

    try:
        prep_receipt = run_prep(
            volume_id,
            series_id=args.series_id,
            create_bible_if_missing=getattr(args, "create_bible", False),
        )
    except PrepError as exc:
        print(f"[2/5] Prep failed: {exc}")
        return 1
    bible_note = (
        f" · Bible confirmed: {prep_receipt.get('bible_label') or prep_receipt.get('series_id')}"
        if prep_receipt.get("bible_loaded")
        else ""
    )
    print(f"[2/5] Prepped — {len(prep_receipt['blocks_populated'])}/{prep_receipt['blocks_total']} context.xml blocks populated{bible_note}")

    results = _resolve_translate_volume()(
        volume_id,
        thinking_log_enabled=False if args.no_thinking_log else None,
    )
    findings = reconcile_refusals(WORK_DIR / volume_id)
    refused = {finding.stem for finding in findings}
    print(f"[3/5] Translated {len([cid for cid in results if cid not in refused])} chapter(s)")
    _print_refusal_report(volume_id, findings)

    qc_report = run_qc(volume_id)
    qc_status = "passed" if qc_report["passed"] else "FAILED (see recommendations below)"
    print(f"[4/5] QC {qc_status}")
    if not qc_report["passed"]:
        for rec in qc_report["recommendations"]:
            print(f"       - {rec}")

    result = run_builder(volume_id=volume_id)
    if not result.success:
        print(f"[5/5] Build failed: {result.error}")
        return 1
    print(f"[5/5] EPUB built successfully: {result.output_path}")
    return 0 if qc_report["passed"] else 1


def cmd_status(args: argparse.Namespace) -> int:
    manifest_path = WORK_DIR / args.volume_id / "manifest.json"
    if not manifest_path.exists():
        print(f"No manifest.json for volume {args.volume_id!r} at {manifest_path}")
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    chapters = manifest.get("chapters", []) or []
    completed = sum(1 for c in chapters if isinstance(c, dict) and c.get("translation_status") == "completed")

    print(f"Volume:    {args.volume_id}")
    print(f"Chapters:  {completed}/{len(chapters)} translated")
    refused = find_refused_chapters(WORK_DIR / args.volume_id)
    if refused:
        print(f"Refused:   {len(refused)} ({', '.join(f.stem for f in refused)}) — see: mtl retry-refused {args.volume_id}")
    pipeline_state = manifest.get("pipeline_state", {}) or {}
    prep_state = pipeline_state.get("prep") if isinstance(pipeline_state.get("prep"), dict) else {}
    if prep_state.get("bible_loaded"):
        print(f"Bible:     Confirmed loaded — {prep_state.get('bible_label') or prep_state.get('bible_id')}")
    if pipeline_state:
        print("Pipeline state:")
        for phase, state in sorted(pipeline_state.items()):
            status = state.get("status", "unknown") if isinstance(state, dict) else state
            print(f"  {phase}: {status}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    if not WORK_DIR.exists():
        print("No volumes yet — work/ does not exist.")
        return 0
    volumes = sorted(p.name for p in WORK_DIR.iterdir() if p.is_dir())
    if not volumes:
        print("No volumes yet.")
        return 0
    for volume_id in volumes:
        print(volume_id)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mtl",
        description="LLM Translator — lightweight translation client (deepseek | qwen | openai | anthropic).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    p_extract = subparsers.add_parser("extract", help="Phase 1: EPUB -> JP chapters")
    p_extract.add_argument("epub_path", type=str, help="Path to source EPUB file")
    p_extract.add_argument("--volume-id", "-v", type=str, default=None, help="Custom volume ID")
    p_extract.add_argument(
        "--force-rerun", action="store_true", default=False,
        help="Re-extracting over a workspace with translations proceeds automatically into a NEW "
             "derived volume directory (old output preserved) without prompting. Frontends that "
             "cannot answer prompts pass this.",
    )
    p_extract.set_defaults(func=cmd_extract)

    p_prep = subparsers.add_parser("prep", help="Unified DeepSeek call: fills context.xml")
    p_prep.add_argument("volume_id", type=str, help="Volume ID (directory name in work/)")
    p_prep.add_argument(
        "--series-id", type=str, default=None,
        help="Explicit series bible to load (default: auto-detect from bibles/ by JP title match)",
    )
    p_prep.add_argument(
        "--force-rerun", action="store_true", default=False,
        help="Re-ask every multi-turn block instead of reusing the completed artifacts under "
             "work/<vol>/.context/multiturn/. Without this a repeat run costs only the turns "
             "that never finished; pass it to redo a block that parsed but reads badly.",
    )
    p_prep.add_argument(
        "--create-bible", action="store_true", default=False,
        help="If no series bible exists in bibles/, generate a new bible first by merging "
             "matching prequel volume(s) in work/ and binding all their translated EN chapters.",
    )
    p_prep.add_argument(
        "--prequel-volumes", type=str, nargs="+", default=None,
        help="Explicit prequel volume IDs in work/ to bind when --create-bible is set "
             "(default: auto-discover matching translated prequels).",
    )
    p_prep.set_defaults(func=cmd_prep)

    p_translate = subparsers.add_parser("translate", help="Phase 2: JP -> EN via DeepSeek V4 Pro")
    p_translate.add_argument("volume_id", type=str, help="Volume ID (directory name in work/)")
    p_translate.add_argument(
        "--chapters", "-c", type=str, nargs="+", default=None,
        help="Specific chapter IDs to translate (default: all pending)",
    )
    p_translate.add_argument(
        "--no-thinking-log", action="store_true",
        help="Skip saving DeepSeek's per-chapter reasoning to work/<vol_id>/THINKING/ (on by default)",
    )
    p_translate.add_argument(
        "--dry-run", action="store_true",
        help="Developer flag: assemble each chapter's full API payload and write it to "
             "work/<vol_id>/DRY_RUN/ instead of sending it. Zero API cost, no EN/ output, "
             "no manifest changes. Bypasses the manifest completion filter — every "
             "requested chapter is assembled, already-completed or not.",
    )
    p_translate.set_defaults(func=cmd_translate)

    p_retry = subparsers.add_parser(
        "retry-refused",
        help="Re-run chapters the model refused in prose (manifest.json state first, then the chapter itself)",
    )
    p_retry.add_argument("volume_id", type=str, help="Volume ID (directory name in work/)")
    p_retry.add_argument(
        "--dry-run", action="store_true",
        help="Developer flag: list the refused chapters and assemble their API payloads to "
             "work/<vol_id>/DRY_RUN/ without sending anything.",
    )
    p_retry.set_defaults(func=cmd_retry_refused)

    p_qc = subparsers.add_parser("qc", help="Filesystem-only sanity gate (zero API cost)")
    p_qc.add_argument("volume_id", type=str, help="Volume ID (directory name in work/)")
    p_qc.set_defaults(func=cmd_qc)

    p_build = subparsers.add_parser("build", help="Phase 4: EN -> EPUB")
    p_build.add_argument("volume_id", type=str, help="Volume ID (directory name in work/)")
    p_build.add_argument("--output", "-o", type=str, default=None, help="Output filename")
    p_build.add_argument(
        "--dry-run", action="store_true",
        help="Developer flag: assemble the EPUB structure and write it to "
             "work/<vol_id>/DRY_RUN/ instead of packaging a .epub. No manifest changes.",
    )
    p_build.add_argument(
        "--profile", type=str, choices=list(PROFILE_NAMES), default=None,
        help="Target device profile (default: builder.device_profile in config.yaml). "
             "xteink-x3 / xteink-x4 fit images to the panel, convert them to grayscale, "
             "force baseline JPEG and ship the e-ink stylesheet.",
    )
    p_build.add_argument(
        "--emit-xtc", type=str, choices=["xtc", "xtch"], default=None,
        help="Additionally render the CrossPoint native format. Requires an "
             "xteink-* profile and builder.xtc configured with a converter "
             "checkout and a font. Pre-rendered bitmap pages: ~10x the file "
             "size and no reader font/size control. Never fails the build.",
    )
    p_build.set_defaults(func=cmd_build)

    p_run = subparsers.add_parser("run", help="Full pipeline: extract -> prep -> translate -> qc -> build")
    p_run.add_argument("epub_path", type=str, help="Path to source EPUB file")
    p_run.add_argument("--volume-id", "-v", type=str, default=None, help="Custom volume ID")
    p_run.add_argument("--series-id", type=str, default=None, help="Explicit series bible to load for prep")
    p_run.add_argument(
        "--create-bible", action="store_true", default=False,
        help="If no series bible exists in bibles/, generate one first from translated prequel volume(s) in work/",
    )
    p_run.add_argument(
        "--no-thinking-log", action="store_true",
        help="Skip saving DeepSeek's per-chapter reasoning to work/<vol_id>/THINKING/ (on by default)",
    )
    p_run.add_argument(
        "--force-rerun", action="store_true", default=False,
        help="Re-extracting over a workspace with translations proceeds automatically into a NEW "
             "derived volume directory (old output preserved) without prompting. Frontends that "
             "cannot answer prompts pass this.",
    )
    p_run.set_defaults(func=cmd_run)

    p_list = subparsers.add_parser("list", help="List volumes in work/")
    p_list.set_defaults(func=cmd_list)

    p_status = subparsers.add_parser("status", help="Pipeline state + chapter completion summary")
    p_status.add_argument("volume_id", type=str, help="Volume ID (directory name in work/)")
    p_status.set_defaults(func=cmd_status)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    try:
        exit_code = args.func(args)
    except LibrarianError as exc:
        parser.exit(1, f"EPUB extraction failed: {exc}\n")
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
