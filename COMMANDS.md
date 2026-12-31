# Command Reference — LLM Translator

Complete reference for every command in `scripts/mtl.py`, its underlying `src/`
dispatch target, how it is surfaced in the TypeScript terminal console (`ts/`),
the 20 MCP tools, direct `src/` module entry points, and standalone helper
scripts.

---

## Launchers & Runtime Policy

| Launcher | Purpose |
|---|---|
| `mtl.bat` / `mtl.sh` | Runs `scripts/mtl.py` using system Python (or `LLM_TRANSLATOR_PYTHON` if set), auto-installing `requirements.txt` if core imports are missing. |
| `mtl-ts.bat` / `mtl-ts.sh` | Launches the Ink/React TypeScript TUI (`ts/`), running `npm install` + `npm start`. |
| `python scripts/mtl.py <command>` | Direct invocation from the repository root so `src.` imports resolve. |

Runtime launchers intentionally use **system Python** (never `.venv/`, which is
reserved for `pytest`). Override the interpreter with `LLM_TRANSLATOR_PYTHON`.

---

## CLI vs. TypeScript TUI Matrix (`scripts/mtl.py`)

| `mtl.py` command | `src/` target | In TS TUI (`CLI_CAPABILITIES`) | TS TUI notes |
|---|---|---|---|
| `extract` | `src.utility.librarian.agent.run_librarian` | Yes (`Extract EPUB`, risk: `write`) | Always appends `--force-rerun` automatically so re-extraction never blocks on an interactive prompt. |
| `prep` | `src.utility.prep.agent.run_prep` | Yes (`Prep Volume`, risk: `paid`) | Exposes `volume_id`, `--series-id`, `--create-bible`, `--prequel-volumes`. `--force-rerun` is CLI-only. |
| `translate` | `src.<Provider>.agent.translate_volume` | Yes (`Translate Volume`, risk: `paid`) | Exposes `volume_id`, `--chapters`, `--dry-run`. `--no-thinking-log` is CLI-only. |
| `retry-refused` | `DeepSeekTranslator` via `translation.retry_model` | Yes (`Retry Refused Chapters`, risk: `paid`) | Exposes `volume_id`, `--dry-run`. |
| `qc` | `src.utility.qc.agent.run_qc` | Yes (`QC Volume`, risk: `read`) | Exposes `volume_id`. |
| `build` | `src.builder.agent.run_builder` | Yes (`Build EPUB`, risk: `write`) | Exposes `volume_id`, `--output`, `--dry-run`, `--profile`, `--emit-xtc`. |
| `run` | Chains `extract` → `prep` → `translate` → `qc` → `build` | Yes (`Full Pipeline`, risk: `paid`) | Exposes `epub_path`, `--volume-id`, `--series-id`, `--create-bible`; always appends `--force-rerun`. `--no-thinking-log` is CLI-only. |
| `list` | Reads `work/` directly | Local view (`loadVolumes()`) | Replaced by the live Volumes list in the TUI rather than a subprocess call. |
| `status` | Reads `manifest.json` + `refusal_guard.find_refused_chapters` | Local view (`loadVolumeDetail()`) | Replaced by the live Volume Inspector in the TUI. |

---

## `scripts/mtl.py` Subcommands (9 Commands)

### 1. `extract` — Phase 1: EPUB Extraction

```bash
python scripts/mtl.py extract <epub_path> [--volume-id ID] [--force-rerun]
```

- **Dispatches to**: `src/utility/librarian/agent.py::run_librarian()` (`source_lang="ja"`, `target_lang="en"`).
- **Outputs**: `work/<vol_id>/JP/*.md`, extracted images, `manifest.json`, and a barebone schema 2.0 `context.xml` (`<opf_metadata>` + 13 `<pending/>` blocks).
- **Arguments**:
  - `epub_path` (positional, required): Path to the source Japanese `.epub`.
  - `--volume-id`, `-v`: Custom volume ID (directory name under `work/`).
  - `--force-rerun`: When re-extracting over a workspace with existing translations, automatically creates a new derived volume directory instead of prompting (old output is preserved).
- **TS TUI**: `Extract EPUB` (`id: extract`, risk: `write`). Fields: `EPUB` (project-scoped), `Volume ID override`. Always appends `--force-rerun`.

---

### 2. `prep` — Pre-Translation `context.xml` Build

```bash
python scripts/mtl.py prep <volume_id> [--series-id ID] [--force-rerun] [--create-bible] [--prequel-volumes VOL ...]
```

- **Dispatches to**: `src/utility/prep/agent.py::run_prep()`, which routes by `prep.provider` in `config.yaml`:
  - `deepseek` → `src/utility/prep/multiturn_agent.py` (default), `parallel_agent.py`, or unified call.
  - `openai` → `src/OpenAI/prep.py::run_openai_prep`.
  - `gemini` → `src/Gemini/prep.py::run_gemini_prep`.
- **Outputs**: Populates 11 blocks in `work/<vol_id>/context.xml` (schema 2.0), runs `source_checks.py`, writes `TRANSLATION_BRIEF.md`, and updates `manifest.json`.
- **Arguments**:
  - `volume_id` (positional, required): Volume directory name in `work/`.
  - `--series-id`: Explicit series bible ID under `bibles/` (default: auto-detected by JP title match against `bibles/*/series_pack.json`).
  - `--force-rerun`: Re-runs every multi-turn block instead of resuming completed JSON artifacts. (CLI-only.)
  - `--create-bible`: If no series bible exists in `bibles/`, generates one first from translated prequel volume(s) in `work/` via `src/utility/bible/generator.py`.
  - `--prequel-volumes`: One or more explicit prequel volume IDs in `work/` to bind when `--create-bible` is set (default: auto-discover matching translated prequels).
- **Exit code**: `0` on success, `1` on `PrepError`.
- **TS TUI**: `Prep Volume` (`id: prep`, risk: `paid`). Fields: `Volume`, `Series ID`, `Create new bible from prequel if missing`, `Prequel volume ID(s) override` (comma-separated).

---

### 3. `translate` — Phase 2: Chapter Translation

```bash
python scripts/mtl.py translate <volume_id> [--chapters CH ...] [--no-thinking-log] [--dry-run]
```

- **Dispatches to**: `scripts/mtl.py::_resolve_translate_volume()` → active `translation.provider` in `config.yaml`:
  - `deepseek` → `src/Deepseek/translator/agent.py::translate_volume`
  - `qwen` → `src/Qwen/agent.py::translate_volume`
  - `openai` → `src/OpenAI/agent.py::translate_volume`
  - `anthropic` → `src/Anthropic/agent.py::translate_volume`
  - `gemini` → `src/Gemini/agent.py::translate_volume`
- **Post-step**: Runs `src/Deepseek/common/refusal_guard.py::reconcile_refusals()` to catch prose-level refusals and report any refused chapters.
- **Outputs**: `work/<vol_id>/EN/*.md`, `LOG/token_log_*.md`, `THINKING/*_THINKING.md` + `THINKING/density_map.html` (unless disabled), updated `manifest.json`.
- **Arguments**:
  - `volume_id` (positional, required): Volume directory name in `work/`.
  - `--chapters`, `-c`: Specific chapter IDs to translate (default: all pending chapters).
  - `--no-thinking-log`: Disables saving per-chapter reasoning logs to `work/<vol_id>/THINKING/`. (CLI-only.)
  - `--dry-run`: Assembles each requested chapter's full API payload into `work/<vol_id>/DRY_RUN/` without sending any API call, writing `EN/`, or updating `manifest.json`. Ignores manifest completion state.
- **TS TUI**: `Translate Volume` (`id: translate`, risk: `paid`). Fields: `Volume`, `Chapters` (comma-separated), `Dry Run`.

---

### 4. `retry-refused` — Re-run Prose-Refused Chapters

```bash
python scripts/mtl.py retry-refused <volume_id> [--dry-run]
```

- **Dispatches to**: `scripts/mtl.py::_resolve_retry_translate_volume()` → `DeepSeekTranslator` configured from `translation.retry_model` in `config.yaml` (independent of `translation.provider`).
- **Behavior**:
  - Locates refused chapters via `refusal_guard.find_refused_chapters()` (checks `manifest.json` `"refused"` status first, then inspects `EN/` files).
  - Rebuilds prior-chapter conversation state from disk via `src/Deepseek/common/prior_chapters.py::rebuild_prior_conversation()`.
  - Runs with `safety_fallback_disabled()` so refusals are reported cleanly rather than triggering cross-provider fallback.
- **Arguments**:
  - `volume_id` (positional, required): Volume directory name in `work/`.
  - `--dry-run`: Lists refused chapters and writes assembled payloads to `work/<vol_id>/DRY_RUN/` without sending anything.
- **Exit code**: `0` if no refused chapters remain (or on `--dry-run`), `1` if `manifest.json` is missing or any retried chapter fails/refuses again.
- **TS TUI**: `Retry Refused Chapters` (`id: retry_refused`, risk: `paid`). Fields: `Volume`, `Dry Run`.

---

### 5. `qc` — Filesystem-Only Sanity Gate

```bash
python scripts/mtl.py qc <volume_id>
```

- **Dispatches to**: `src/utility/qc/agent.py::run_qc()`.
- **Behavior**: Zero API calls, zero API-key dependency. Checks JP/EN completeness (excluding prose-refused chapters), truncation heuristics, JP:EN token-ratio outliers, structural headings/scene breaks, and locked-name fuzzy drift against `context.xml`.
- **Arguments**:
  - `volume_id` (positional, required): Volume directory name in `work/`.
- **Exit code**: `0` if `report["passed"]` is true, `1` otherwise.
- **TS TUI**: `QC Volume` (`id: qc`, risk: `read`). Fields: `Volume`.

---

### 6. `build` — Phase 4: EPUB Assembly (+ Optional XTC/XTCH)

```bash
python scripts/mtl.py build <volume_id> [--output FILE] [--dry-run] [--profile PROFILE] [--emit-xtc xtc|xtch]
```

- **Dispatches to**: `src/builder/agent.py::run_builder()`.
- **Outputs**: `output/<filename>.epub` (and optional `.xtc`/`.xtch` companion when `--emit-xtc` is passed). Applies `builder.refused_chapter_policy` (`skip | placeholder`) to refused chapters.
- **Arguments**:
  - `volume_id` (positional, required): Volume directory name in `work/`.
  - `--output`, `-o`: Custom output filename.
  - `--dry-run`: Assembles the EPUB directory structure into `work/<vol_id>/DRY_RUN/` without zipping a `.epub` or updating `manifest.json`.
  - `--profile`: Target device profile from `src/builder/device_profiles.py::PROFILE_NAMES` (`standard`, `passthrough`, `xteink-x3`, `xteink-x4`). Omit to use `builder.device_profile` from `config.yaml`.
  - `--emit-xtc`: Also render CrossPoint native bitmap format (`xtc` or `xtch`). Requires an `xteink-*` profile and external `epub-to-xtc-converter` configured under `builder.xtc`. Non-fatal if export fails.
- **Exit code**: `0` on success, `1` on build failure.
- **TS TUI**: `Build EPUB` (`id: build`, risk: `write`). Fields: `Volume`, `Output filename`, `Dry Run`, `Device profile`, `Also emit XTC`.

---

### 7. `run` — Full 5-Phase Pipeline

```bash
python scripts/mtl.py run <epub_path> [--volume-id ID] [--series-id ID] [--create-bible] [--no-thinking-log] [--force-rerun]
```

- **Dispatches to**: Chains `[1/5] extract` → `[2/5] prep` → `[3/5] translate` (+ `reconcile_refusals`) → `[4/5] qc` → `[5/5] build`.
- **Arguments**:
  - `epub_path` (positional, required): Path to the source `.epub`.
  - `--volume-id`, `-v`: Custom volume ID.
  - `--series-id`: Explicit series bible ID for prep.
  - `--create-bible`: Generate a missing series bible from translated prequel volumes before prep.
  - `--no-thinking-log`: Disable per-chapter thinking logs. (CLI-only.)
  - `--force-rerun`: Auto-create a new derived volume directory if re-extracting over an existing workspace.
- **Exit code**: `0` if build succeeds and QC passes; `1` if prep/build fails or QC does not pass.
- **TS TUI**: `Full Pipeline` (`id: run`, risk: `paid`). Fields: `EPUB`, `Volume ID override`, `Series ID`, `Create new bible from prequel if missing`. Always appends `--force-rerun`.

---

### 8. `list` — List Working Volumes

```bash
python scripts/mtl.py list
```

- **Behavior**: Prints sorted subdirectory names under `work/`.
- **TS TUI**: Handled natively by `ts/src/core/mtls.ts::loadVolumes()` (not a subprocess command).

---

### 9. `status` — Volume Pipeline & Chapter Summary

```bash
python scripts/mtl.py status <volume_id>
```

- **Behavior**: Reads `work/<volume_id>/manifest.json` and `refusal_guard.find_refused_chapters()`. Prints completed chapter count, any refused chapters (with `mtl retry-refused <vol_id>` hint), confirmed series bible status, and per-phase `pipeline_state`.
- **Exit code**: `0` on success, `1` if `manifest.json` does not exist.
- **TS TUI**: Handled natively by `ts/src/core/mtls.ts::loadVolumeDetail()`.

---

## TypeScript TUI — MCP Tool Capabilities (20 Tools)

In addition to the 7 `CLI_CAPABILITIES` above, the TypeScript console connects
to `python -m src.Deepseek.mcp.server` over stdio and exposes all 20 MCP tools
defined in `src/Deepseek/mcp/servers/*.py` (overlaid with operator labels and
risk tiers in `ts/src/core/capabilities.ts::MCP_TOOL_OVERLAY`).

| Group | Tool name | Risk | Parameters | Source module |
|---|---|---|---|---|
| **Librarian** | `extract_epub` | `write` | `epub_path`, `volume_id`, `source_lang` (`ja`), `target_lang` (`en`), `ref_validate` | `mcp/servers/librarian_server.py` |
| **Librarian** | `parse_opf_metadata` | `read` | `opf_path` | `mcp/servers/librarian_server.py` |
| **Librarian** | `parse_toc` | `read` | `nav_path` | `mcp/servers/librarian_server.py` |
| **Librarian** | `convert_xhtml_to_markdown` | `read` | `xhtml_content`, `source_file`, `chapter_title`, `publisher_profile` | `mcp/servers/librarian_server.py` |
| **Librarian** | `detect_publisher` | `read` | `metadata` (JSON object) | `mcp/servers/librarian_server.py` |
| **Librarian** | `catalog_images` | `read` | `epub_dir`, `publisher` | `mcp/servers/librarian_server.py` |
| **Librarian** | `split_content` | `read` | `spine_items` (JSON array), `content`, `max_tokens` (`2000`), `min_tokens` (`800`) | `mcp/servers/librarian_server.py` |
| **Librarian** | `run_librarian` | `write` | `epub_path`, `volume_id`, `source_lang` (`ja`), `target_lang` (`en`) | `mcp/servers/librarian_server.py` |
| **Prep** | `prep_volume` | `paid` | `volume_id`, `series_id`, `force_rerun` (MCP arg), `create_bible_if_missing` | `mcp/servers/prep_server.py` |
| **Translator** | `translate_chapter` | `paid` | `volume_id`, `chapter_id`, `thinking_log` (MCP arg), `dry_run` | `mcp/servers/translator_server.py` |
| **Translator** | `run_translator` | `paid` | `volume_id`, `chapters`, `thinking_log` (MCP arg), `dry_run` | `mcp/servers/translator_server.py` |
| **QC** | `qc_volume` | `read` | `volume_id` | `mcp/servers/qc_server.py` |
| **Continuity** | `write_bible` | `write` | `volume_id`, `series_id`, `volume_number` (MCP arg), `dry_run` (MCP arg) | `mcp/servers/bible_server.py` |
| **Builder** | `markdown_to_xhtml` | `read` | `md_content`, `chapter_id`, `skip_illustrations` | `mcp/servers/builder_server.py` |
| **Builder** | `generate_opf` | `read` | `manifest` (JSON object), `volume_id` | `mcp/servers/builder_server.py` |
| **Builder** | `generate_nav` | `read` | `manifest` (JSON object), `volume_id` | `mcp/servers/builder_server.py` |
| **Builder** | `merge_translated_shards` | `write`* | `volume_id`, `target_language` (`en`), `apply_manifest` (*elevates risk to `overwrite`) | `mcp/servers/builder_server.py` |
| **Builder** | `optimize_image` | `overwrite` | `image_path`, `max_width` (`1600`), `profile` | `mcp/servers/builder_server.py` |
| **Builder** | `package_epub` | `write`* | `volume_id`, `output_filename`, `skip_qc` (*elevates risk to `overwrite`), `include_header_illustrations`, `dry_run`, `profile`, `emit_xtc` | `mcp/servers/builder_server.py` |
| **Builder** | `run_builder` | `write`* | `volume_id`, `output_filename`, `skip_qc` (*elevates risk to `overwrite`), `include_header_illustrations`, `dry_run`, `profile`, `emit_xtc` | `mcp/servers/builder_server.py` |

---

## Direct `src/` Module Entry Points (`python -m`)

Four modules under `src/` define `if __name__ == "__main__":` entry points:

| Invocation | Purpose |
|---|---|
| `python -m src.Deepseek.mcp.server` | Starts the 20-tool MCP server. Transport controlled by `MCP_TRANSPORT` (`stdio` default, `http`, or `sse`). |
| `python -m src.utility.librarian.agent <epub> [flags]` | Standalone Librarian CLI (used by `librarian_server.py` subprocesses). Supports `-v/--volume-id`, `-w/--work-dir`, `-s/--source-lang`, `-t/--target-lang`, and validation flags. |
| `python -m src.builder.agent <volume_id> [flags]` | Standalone Builder CLI (used by `builder_server.py` subprocesses). Supports `-o/--output`, `-w/--work-dir`, `--output-dir`, `--skip-qc`, `--include-header-illustrations`, `--dry-run`, `--profile`, `--emit-xtc`. |
| `python -m src.Deepseek.common.config` | Prints resolved config/path diagnostics from `config.yaml`. |

---

## Standalone Utility Scripts (`scripts/`)

These scripts live alongside `scripts/mtl.py` and are CLI-only (not wired into
the TS TUI):

| Command | Purpose |
|---|---|
| `python scripts/ensure_deps.py [--check] [--quiet]` | Detects missing Python dependencies from `requirements.txt` and auto-installs them (also called automatically by `mtl.py`, `mtl.bat`/`mtl.sh`, and `mtl-ts.bat`/`mtl-ts.sh`; set `LLM_TRANSLATOR_SKIP_DEP_CHECK=1` to bypass). |
| `python scripts/echo_report.py <volume_id> [--print]` | Lists lines repeated in later chapters of a volume (`--print` prints without writing a report file). |
| `python scripts/name_sheet.py <volume_id> [--set "JP=English"]...` | Inspects a volume's foreign katakana names from `context.xml` or overrides spellings before translation (`--set` is repeatable). |
| `python scripts/reinject_illustrations.py <work/vol_id> [--chapter CH] [--apply]` | Restores illustration tags dropped during translation into `EN/` (dry-run by default; pass `--apply` to write). |

---

## TypeScript Console npm Scripts (`ts/package.json`)

Run from inside `ts/`:

| Script | Purpose |
|---|---|
| `npm start` | Launches the Ink/React TUI (`tsx src/app/index.tsx`). |
| `npm run dev` | Launches the TUI in watch mode (`tsx watch`). |
| `npm run typecheck` | Runs `tsc -b` across `core`, `ui`, and `app`. |
| `npm run typecheck:watch` | Continuous `tsc -b --watch`. |
| `npm run clean` | Cleans TypeScript build info (`tsc -b --clean`). |
| `npm test` | Runs the TypeScript unit test suite (`tests/run.ts`). |
| `npm run test:smoke` | Runs the MCP handshake smoke test (`tests/mcp-smoke.ts`, verifying all 20 MCP tools). |
| `npm run knip` | Checks for unused files, exports, and dependencies. |
