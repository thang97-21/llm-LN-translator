# Architecture Map — LLM Translator (Lightweight Client)

Reference document for anyone maintaining this codebase. Every claim below is grounded
in a file actually opened in this repo — paths and line numbers are cited so you can
verify or re-anchor after a refactor shifts them.

## Scope Disambiguation

**This repo is the standalone "LLM Translator" lightweight client.** It is a
deliberately small, self-contained pipeline: extract → prep → translate → qc → build
(plus `retry-refused` for prose-level refusals). It is **not** the larger "MTL_STUDIO"
production pipeline (Librarian/Metadata Processor/Planner/Post-Processor/Auditors,
Gemini+Anthropic two-family routing, `WORK/<vol>/PLANS/`, ChromaDB vector stores)
described by an unrelated, differently-scoped reference elsewhere. Some terminology
overlaps by convention (both use `context.xml`, `manifest.json`, `work/<volume_id>/`),
but the module layouts, phase numbering, and provider architecture are independent.
Do not import assumptions from that other pipeline into this one.

## Pipeline Overview

```mermaid
flowchart LR
    A[raw/*.epub] -->|mtl.py extract| B[Librarian\nsrc/utility/librarian/]
    B -->|JP/*.md, manifest.json,\ncontext.xml 2.0 skeleton| W[(work/vol_id/)]
    W -->|mtl.py prep| C[Prep\ndeepseek / openai / gemini]
    C -->|fills 11 context.xml blocks| W
    W -->|mtl.py translate| D[Translator — Phase 2\n5-provider isolated routes]
    D -->|EN/*.md| W
    W -.prose refusals.-> R[mtl.py retry-refused\ntranslation.retry_model]
    R -->|EN/*.md| W
    W -->|mtl.py qc| E[QC gate\nsrc/utility/qc/]
    W -->|mtl.py build| F[Builder\nsrc/builder/]
    F -->|.epub| O[(output/*.epub)]
    F -.optional --emit-xtc.-> X[External Node CLI\nepub-to-xtc-converter]
    X --> OX[(output/*.xtc)]
```

Composite entry point `mtl.py run <epub_path>` chains all five phases in order
(`scripts/mtl.py:311-360`). Each phase — plus `retry-refused` — is independently
invocable.

## Directory Map

```
llm-LN-translator/
├── scripts/
│   ├── mtl.py                      # CLI entry point — 9 subcommands (see Entry Points)
│   ├── echo_report.py              # Utility: list lines repeated in later chapters
│   ├── name_sheet.py               # Utility: inspect/edit foreign katakana names pre-translation
│   └── reinject_illustrations.py   # Utility: restore dropped illustration tags into EN/
├── mtl.bat / mtl.sh                # Python CLI launchers (system Python, dep auto-install)
├── mtl-ts.bat / mtl-ts.sh          # TypeScript TUI launchers (npm install + npm start)
├── config.yaml                     # Master runtime config (1,566 lines — see Config Reference)
├── requirements.txt                # Python deps (anthropic, openai, google-genai, pyyaml, lxml, bs4, Pillow, tiktoken, mcp)
├── raw/                            # Input EPUBs (JP source)
├── work/                           # Per-volume working dirs (JP/, EN/, context.xml, manifest.json, THINKING/, LOG/, QC/)
├── output/                         # Final built EPUBs (+ optional .xtc/.xtch)
├── bibles/                         # Cross-volume series continuity (term_lock.json, verbatim_anchors.json, series_pack.json)
├── dev/                            # Reference material, not shipped logic (RAGs/, integration notes, font assets)
├── tests/                          # 40 pytest suites covering all 5 providers, 3 prep routes, bible, librarian, builder, common checks
├── src/
│   ├── __init__.py
│   ├── Deepseek/                   # DeepSeek Phase-2 route + ALL shared cross-provider infrastructure
│   │   ├── translator/             # DeepSeekTranslator + DRDI/DOVB/CCT optimization + prompt/conversation/dry_run/thinking
│   │   ├── prompt/                 # DeepSeek + shared prep master prompts (XML/MD)
│   │   ├── common/                 # Shared cross-provider infra (config, atomic_io, llm_types, token_telemetry,
│   │   │                           #   context_view, chapter_signals, chapter_lint, structural_fidelity, verbatim_anchors,
│   │   │                           #   voice_modes, ateji, foreign_names, source_checks, illustration_reinjection,
│   │   │                           #   refusal_guard, prior_chapters, safety_fallback, data/japanese_readings.json)
│   │   └── mcp/                    # MCP server + 6 tool-server modules (server.py, harness.py, runtime.py, servers/*.py)
│   ├── Qwen/                       # Qwen Phase-2 route (client, agent, conversation, context, optimization, prompts/)
│   ├── OpenAI/                     # OpenAI Responses Phase-2 + Prep route (client, agent, conversation, batch, prep, response, prompts/)
│   ├── Anthropic/                  # Anthropic Messages Phase-2 route (client, agent, conversation, batch, advisor_prompts, response, prompts/)
│   ├── Gemini/                     # Gemini Interactions/Batch Phase-2 + Prep route (client, agent, conversation, batch, caching, prep, response, prompts/)
│   ├── builder/                    # Phase-4 EPUB assembly + device profiles + SNS/chat formatting + XTC/XTCH export
│   └── utility/
│       ├── librarian/              # Phase-1 EPUB extraction (3,609-line agent.py + gaiji resolution + publisher profiles)
│       ├── prep/                   # context.xml builder (DeepSeek multi_turn/parallel/unified; dispatches openai & gemini prep)
│       ├── bible/                  # Cross-volume series bible writer + prequel bible generator (agent.py, core.py, generator.py)
│       └── qc/                     # Filesystem-only QC gate (zero API calls)
└── ts/                             # Standalone Ink/React terminal UI — pure client, no pipeline logic of its own
```

## Phase 1 — Librarian (`src/utility/librarian/`)

Entry point: `run_librarian()` (`agent.py:3533`) → `LibrarianAgent.process_epub()`
(`agent.py:193`). Pipeline: `EPUBExtractor.extract` → `MetadataParser.parse_opf` →
`TOCParser`/`SpineParser` → multi-act/publisher-profile spine-fallback heuristics →
`XHTMLToMarkdownConverter` (with inline gaiji resolution) → image cataloging →
barebone schema 2.0 `context.xml` (`<opf_metadata>` + 13 `<pending/>` blocks) →
`Manifest` save.

| Module | Purpose |
|---|---|
| `agent.py` | Orchestrator (3,609 lines); `ChapterEntry`/`PipelineState`/`Manifest` dataclasses; `_write_context_placeholder` (13-block schema 2.0 shell). Has its own `-m` CLI entry (used by the MCP server's subprocess shell-out), separate from `scripts/mtl.py`. |
| `epub_extractor.py` | Zip extraction, working-dir layout, OPF metadata → feeds `context.xml`'s `<opf_metadata>`. |
| `content_parser.py` / `content_splitter.py` | Per-file title/body parsing; token-budget, inline afterword, and Kodansha-format chapter splitting. |
| `file_discovery.py` | Filename-pattern fallback chapter discovery, independent of TOC/spine. |
| `gaiji.py` / `gaiji_glyphs.json` | Inline gaiji resolution — maps inline glyph images back into Unicode characters. |
| `image_extractor.py` | JPEG magic-byte detection, dimension/orientation, cover/kuchie/illustration cataloging. |
| `metadata_parser.py` | OPF title/author/creator roles/language; sequel detection (`detect_sequel_from_opf`/`_from_title`); `load_previous_metadata`/`merge_metadata` remain marked deprecated legacy. |
| `spine_parser.py` / `toc_parser.py` | Reading-order and TOC/NCX parsing. |
| `xhtml_to_markdown.py` | XHTML → clean Markdown converter — ruby/furigana handling, gaiji integration. |
| `publisher_profiles/manager.py` | Publisher-detection/pattern-matching engine driving TOC-fallback heuristics across 9 JP imprint profiles. |

Reads `config.yaml`'s `paths:` (lines 13–18) block; no other top-level key.

## Prep — `context.xml` Builder (`src/utility/prep/`, `src/OpenAI/prep.py`, `src/Gemini/prep.py`)

`translator/context_manager.py` only **reads** an existing `context.xml`
(`load_context_xml`) — it never builds one. A schema 2.0 file reaches every reader
through `src/Deepseek/common/context_view.py::legacy_view`, presenting the 1.0 shape
they parse.

The builder entry point is `src/utility/prep/agent.py::run_prep()` (`agent.py:607`).
If `create_bible_if_missing=True` (`--create-bible`) and no series bible exists in
`bibles/`, `run_prep` first calls `src/utility/bible/generator.py::generate_bible_from_prequels()`
to synthesize a new bible from matching translated prequel volumes in `work/` before
dispatching prep.

`_dispatch_prep_route()` reads `prep.provider` (`config.yaml:39`, enum
`deepseek | openai | gemini`) and dispatches to one of three routes (any other value
raises `PrepError` rather than falling through — MiniMax and GLM prep tiers are
retired):

1. **`openai`** → `src/OpenAI/prep.py::run_openai_prep`. Reuses the DeepSeek prep
   prompt (`prep_prompt_deepseek_en.xml`) and per-block JSON-node contract. Submits
   the 11 active blocks in two durable OpenAI Batch waves (`FOUNDATION_BLOCKS` —
   `volume_identity` through `voice_fingerprints` — first, then the 6 dependent
   blocks that cite them), or runs the same two waves synchronously when
   `prep.openai.batch.enabled` is false. Completed JSON nodes persist under
   `.context/openai_prep/` for resume.
2. **`gemini`** → `src/Gemini/prep.py::run_gemini_prep`. Shares the exact same prep
   prompt, block schemas, and JSON-node output contract, enforcing strict JSON Schema
   output (`response_mime_type: application/json`, `strict_json_schema: true`) with
   optional Google Search grounding. Runs either as a single generateContent Batch job
   packing all 11 blocks (`prep.gemini.batch.enabled: true`, tracked in
   `.context/gemini_prep_batch_state.json`) or sequentially via Interactions
   (`previous_interaction_id` chaining over Gemini's implicit cache).
3. **`deepseek`** (default) → dispatches in order:
   - `prep.multi_turn.enabled` → `multiturn_agent.run_multiturn_prep` — one persisted
     sequential DeepSeek conversation, **11 JSON-node turns** in
     `block_prompts.py::MULTITURN_BLOCK_ORDER` (`block_prompts.py:67`:
     `volume_identity`, `world_setting`, `name_map`, `character_roster`,
     `voice_fingerprints`, `relationship_graph`, `verbatim_anchors`,
     `chapter_titles_en`, `ateji_ledger`, `chapter_plan`, `translation_brief`),
     assembled deterministically into schema 2.0 XML.
   - `prep.parallel.enabled` — disabled by default and mutually exclusive with
     multi-turn prep; kept as an explicitly selected legacy strategy.
   - Unified one-shot Pro call — automatic fallback is disabled by default so failed
     runs fail closed and preserve JSON artifacts for explicit retry.

`prep/agent.py` deliberately does **not** reuse `DeepSeekClient` — it has its own
minimal Anthropic-SDK caller and prep-specific conversation history so translator
client changes cannot silently alter prep's stable-prefix contract. Sequel detection
(`discover_series_bible`, `agent.py:157`) matches the volume's JP title against
`bibles/<series_id>/series_pack.json`. Before model calls begin,
`web_search_chain.py::MetadataSearchChain` runs deterministic, host-allowlisted
metadata grounding (`bookwalker.jp` and `ndlsearch.ndl.go.jp` only) and persists
evidence to `.context/prep_web_search.json`. All routes converge on
`_finalize_and_write` (`agent.py:333`), which writes `context.xml` (schema 2.0)
atomically, runs cross-block and source-grounded checks (`source_checks.py`), updates
`manifest.json.pipeline_state.prep`, and extracts `TRANSLATION_BRIEF.md`.

Reads `config.yaml`'s `prep:` block (lines 34–273) in full.

### Series Continuity (`src/utility/bible/`)

A separate, wired module split across three files:
- `core.py` — converts one volume's populated `context.xml` into the three flat JSON
  files (`term_lock.json`, `verbatim_anchors.json`, `series_pack.json`).
- `agent.py` (`run_write_bible`) — merges a volume into `bibles/<series_id>/` (exposed
  via MCP `write_bible` tool).
- `generator.py` (`generate_bible_from_prequels`) — hybrid prequel bible generator
  invoked by `prep --create-bible` / `run --create-bible`, plus bible display metadata
  resolution.

Note: `src/Deepseek/mcp/runtime.py` still carries a stale comment claiming series
bibles are out of scope — `bible_server.py` and `src/utility/bible/` are real and
MCP-wired.

## Phase 2 — Translator: 5-Provider Isolated-Route Architecture

**Five providers are wired: DeepSeek, Qwen, OpenAI, Anthropic, Gemini.** All five are
self-contained, dispatched packages. MiniMax and GLM routes are retired.

### Dispatch

Single source of truth: `src/Deepseek/translator/provider.py::get_translator_class()`
(`provider.py:6`) / `get_volume_translator()` (`provider.py:35`) — 5 branches each
(`qwen`, `openai`, `anthropic`, `gemini`, `deepseek`) — and
`scripts/mtl.py::_resolve_translate_volume()` (`mtl.py:84`, same 5 branches). Both
read `config.yaml`'s `translation.provider` (`config.yaml:283`); an unrecognized value
raises `ValueError` naming all five.

Refused-chapter retries use a separate dispatcher,
`scripts/mtl.py::_resolve_retry_translate_volume()` (`mtl.py:104`), which reads
`translation.retry_model` (currently DeepSeek-only) and rebuilds prior-chapter
conversation state from disk via `src/Deepseek/common/prior_chapters.py`.

### Isolated-Route Convention

Each provider is a **fully self-contained package** under `src/<Provider>/` — its own
`client.py` (request construction + retry), `config.py` (`config.yaml` reader),
`prompt_loader.py`, `conversation.py` (replay/persistence ledger), `errors.py`
(exception classification), `context.py` (`context.xml` parsers), `optimization.py`
(chapter guidance), `agent.py` (`<Provider>Translator` + `translate_volume` entry
point), and `prompts/`. **No shared base class** — each route owns its parsers,
prompt assembly, and logging hooks so changes in one provider cannot silently alter
another.

| Provider | Package | Default model (`config.yaml`) | Native reasoning & key controls | Route-specific modules |
|---|---|---|---|---|
| DeepSeek | `src/Deepseek/translator/` | `deepseek-flash` (`deepseek-v4-pro` also selectable) | `thinking.type` toggle + `output_config.effort` (`low\|high\|max`; `budget_tokens` ignored) + DRDI/DOVB prose-injected guidance + `web_search` server tool (`web_search_20250305`) | `deepseek_optimization.py` (DRDI/DOVB/CCT), `thinking_density.py`, `scene_break_formatter.py` |
| Qwen | `src/Qwen/` | `qwen3.7-max` | Native hybrid thinking (`budget_tokens`), explicit `cache_control` (5m TTL), partial-mode continuation | `prompts/inherit_decisions_prompt.xml` (used by shared `safety_fallback.py`) |
| OpenAI | `src/OpenAI/` | `gpt-6.1-sol` (`gpt-6-luna` fallback; Astra selectable; Batch default) | Native Responses API (`store: false`, encrypted reasoning replay), `reasoning.effort` + `reasoning.summary` (opt-in paraphrase, requires org verification), `chapter_signals` → `configuration_update`, explicit 30m prefix cache | `batch.py`, `prep.py`, `response.py`, model-scoped fallback ledgers |
| Anthropic | `src/Anthropic/` | `claude-sonnet-5-6` (9 Claude-5 models: `claude-opus-5-6`, `claude-sonnet-5-6`, `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-sonnet-5`, `claude-opus-5`, `claude-fable-5-1`, `claude-fable-5-2`, `claude-haiku-5-5`) | Adaptive thinking (always on for Opus 5.5/5.6, Sonnet 5.6, Fable 5.1/5.2; `between_tools` for Sonnet 5.5; `disabled` allowed on Opus 5/Sonnet 5/Haiku 5.5), explicit effort, 128K output uniform, Proofreading Mode (`advisor_20260301` + `advisor.caching`), `web_search`, `fidelity_gate`, Batch wavefront + `cache_pilot: auto` | `batch.py`, `advisor_prompts.py`, `response.py` |
| Gemini | `src/Gemini/` | `gemini-4-neon` (`gemini-4-argon`, `gemini-4-carbon`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.1-pro-preview`) | Interactions API sync (`previous_interaction_id`, implicit caching) + generateContent Batch API (`max_output_sync_fallback`), `thinking_level` with thought summaries, `google_search` grounding, Long Context + Long Decode (background, >64K output on Neon/Argon/Carbon), `fidelity_gate` | `batch.py`, `caching.py`, `prep.py`, `response.py` |

### Shared Cross-Provider Infrastructure (`src/Deepseek/common/` & `translator/`)

Despite living under `src/Deepseek/`, these modules are shared across all five routes:

| Module | Purpose |
|---|---|
| `common/config.py`, `os_config.py`, `interactive.py` | `config.yaml` loader, OS-specific path helpers, non-blocking prompt helpers. |
| `common/llm_types.py` | Provider-neutral `LLMResponse` / `LLMUsage` / `LLMTermination` / `LLMApiFamily` contract. |
| `common/token_telemetry.py`, `deepseek_pricing.json` | Pricing tables (including DeepSeek peak/off-peak and tool search pricing) + `log_call()` → `work/<vol>/LOG/token_log_*.md`. |
| `common/atomic_io.py` | Windows-lock-retry safe `atomic_write_text` / `atomic_write_json`. |
| `common/context_view.py` | Schema 2.0 → 1.0 read bridge so every consumer reads both versions uniformly. |
| `common/chapter_signals.py` | Shared categorical chapter-risk signals (`ambiguity`, `ateji`, `multi_speaker`, `voice_contrast`, `subculture_reference`) used for tool gating (`advisor`, `web_search`, OpenAI `configuration_update`). |
| `common/voice_modes.py`, `verbatim_anchors.py` | Shared voice-mode contraction settings and two-way verbatim anchor reconciliation. |
| `common/ateji.py`, `foreign_names.py`, `source_checks.py`, `data/japanese_readings.json` | Ateji ruby detection, foreign katakana name checks/sheets, and `context.xml`-vs-JP verification. |
| `common/chapter_lint.py`, `structural_fidelity.py`, `illustration_reinjection.py` | Post-generation lint, deterministic completeness/illustration-plate parity checks (`fidelity_gate`), and exact-position illustration restoration. |
| `common/safety_fallback.py` | Shared non-DeepSeek → DeepSeek API content-refusal fallback with decision inheritance (`<translation_inheritance>` + `QC/inheritance_translator.json`). |
| `common/refusal_guard.py`, `prior_chapters.py` | Prose-level refusal detection/reconciliation (`translation_status: "refused"`) and on-disk prior-chapter conversation reconstruction for `mtl.py retry-refused`. |
| `translator/thinking_output.py`, `thinking_density.py`, `dry_run.py` | Shared thinking extraction/merging (`THINKING/*.md`), density-map HTML report (`THINKING/density_map.html`), and dry-run payload writer (`DRY_RUN/`). |

Reads `config.yaml`'s `translation:` block (lines 275–1454) — see Config Reference.

## Phase QC — Filesystem-Only Gate (`src/utility/qc/agent.py`)

`run_qc(volume_id)` (`agent.py:117`) — zero API calls, zero API-key dependency,
&lt;5s per volume. Checks: `EN/` output existence per JP chapter (excluding chapters
flagged as prose refusals by `refusal_guard.py`), trailing-punctuation truncation
heuristic, JP:EN token-ratio outliers (`tiktoken` with char-count fallback), missing
heading/scene-break structural flags, and locked-name-vs-EN-text fuzzy drift
(`difflib.SequenceMatcher` against `context.xml`'s `name_map`/`character_roster`).
Explicitly **not** a re-implementation of any heavier multi-model QC system — a fast,
deterministic sanity gate only.

## Phase 4 — Builder (`src/builder/`)

Entry point: `run_builder()` (`agent.py:3199`) → `BuilderAgent.build_epub()`
(`agent.py:694`, an 8-step `[STEP N/8]` pipeline): load `manifest.json` → build
OEBPS tree in a temp dir → convert markdown chapters (including SNS/messaging chat
blocks via `markdown_to_xhtml.py` + `stylesheets.py`) → apply `refused_chapter_policy`
(`skip` or `placeholder`, never packaging refusal text or JP source) → copy/optimize
images → generate nav/OPF → `EPUBPackager.package_epub` (`epub_packager.py:17`) →
`EPUBPackager.validate_epub_structure` → optional XTC/XTCH export.

### Device Profiles (`device_profiles.py`)

Single source of truth for target-hardware presets. `PROFILES` registry
(`device_profiles.py:130`, 4 entries):

| Profile | Screen | Notes |
|---|---|---|
| `passthrough` | — | Byte-for-byte pre-refactor behavior; not for shipping. |
| `standard` | — | 300 PPI (Kindle/Kobo/tablets); `image_box=(1200,1800)`, baseline JPEG forced. |
| `xteink-x3` | 528×792, 259 PPI | CrossPoint firmware; 8-bit grayscale (never pre-dithered — firmware dithers itself), SVG unwrapped, tables flattened, `EINK_CSS`. |
| `xteink-x4` | 480×800, 219 PPI | Same shape as x3, different panel size. |

`resolve_profile(name)` (`device_profiles.py:200`) raises `UnknownProfileError` on an
unknown name — resolved **eagerly at `BuilderAgent.__init__`** so a bad `--profile`
fails before any work starts. `device_budgets.py` is a **warning-only** auditor
checking chapter byte size, anchor-ID count, table presence, and unsupported CSS
against the profile's `Budgets`. `stylesheets.py::EINK_CSS` documents CrossPoint's
CSS engine (9 properties, non-cascading 4-level selector priority: inline > class >
tag > default).

### XTC/XTCH Export (`xtc_export.py`) — External Dependency

Optional, non-fatal companion artifact (`BuildResult.xtc_ok`: `None`=not requested,
`False`=requested+failed, `True`=succeeded). Delegates to
`bigbag/epub-to-xtc-converter` (Node/CREngine-WASM CLI), **deliberately never
vendored into this repo**.

Three precondition resolvers (`_resolve_node`/`_resolve_cli`/`_resolve_font`) each
raise a human-readable `XtcPreconditionError` caught by `export_xtc()` and returned
as `XtcResult(ok=False, error=...)`.

- **Font contract**: `.ttf`/`.otf` only. CrossPoint's native `.cpfont` bitmap format
  is rejected by design (CREngine's FreeType rasterizer requires an outline font).
- **Single-face limitation**: the converter calls `registerFontFromMemory()` once per
  run; CREngine synthesizes bold/italic algorithmically from the single Regular face.
- **`builder.xtc.enabled` is advisory only** — `BuilderAgent.build_epub` branches
  purely on whether `emit_xtc` (CLI `--emit-xtc xtc|xtch`) was passed.

Reads `config.yaml`'s `builder:` block (lines 1456–1525) — see Config Reference.

## Entry Points

### CLI (`scripts/mtl.py`, launched via `mtl.bat`/`mtl.sh`)

9 subcommands (`build_parser()`, `mtl.py:402-532`):

| Command | Dispatches to |
|---|---|
| `extract <epub_path> [-v ID] [--force-rerun]` | `src.utility.librarian.agent.run_librarian` |
| `prep <volume_id> [--series-id ID] [--force-rerun] [--create-bible] [--prequel-volumes ...]` | `src.utility.prep.agent.run_prep` |
| `translate <volume_id> [-c ...] [--no-thinking-log] [--dry-run]` | `_resolve_translate_volume()` → active provider's `translate_volume` |
| `retry-refused <volume_id> [--dry-run]` | `_resolve_retry_translate_volume()` → `translation.retry_model` (safety fallback disabled) |
| `qc <volume_id>` | `src.utility.qc.agent.run_qc` |
| `build <volume_id> [-o FILE] [--dry-run] [--profile P] [--emit-xtc xtc\|xtch]` | `src.builder.agent.run_builder` |
| `run <epub_path> [-v ID] [--series-id ID] [--create-bible] [--no-thinking-log] [--force-rerun]` | All five phases in sequence, `[n/5]` progress |
| `list` | Iterates `WORK_DIR` subdirectories directly |
| `status <volume_id>` | Reads `manifest.json` + `find_refused_chapters()` |

Standalone utility scripts under `scripts/`: `echo_report.py` (cross-chapter repeated
lines), `name_sheet.py` (foreign katakana name review/override before translation),
and `reinject_illustrations.py` (restore dropped illustration tags into `EN/`).

**Interpreter policy.** Runtime launchers (`mtl.bat`, `mtl.sh`,
`ts/src/core/mtls.ts::pythonCommand`) use **system Python** (or
`LLM_TRANSLATOR_PYTHON` when set) and carry **no project-venv probe**. `.venv/` is
for development and testing (`pytest`) only; do not re-add a venv probe, because
launchers auto-`pip install` into whichever interpreter they resolve.

### MCP Server (`src/Deepseek/mcp/`)

`server.py::create_mcp_server()`/`main()` — stdio/http/sse transports via
`MCP_TRANSPORT` env var. Registers 6 tool-server modules under `mcp/servers/`:
`librarian_server.py` (8 tools), `prep_server.py` (1), `translator_server.py` (2:
`translate_chapter`, `run_translator`), `qc_server.py` (1), `bible_server.py` (1:
`write_bible`), `builder_server.py` (7) — **20 tools total**. `harness.py` prepends
the central persona file (`mcp_harness.persona.file`, `config.yaml:1537-1542`) to
every system instruction the MCP server builds. `mcp_config.py::redact_config()`
strips API keys/tokens/secrets before any config is echoed back.

### TypeScript TUI (`ts/`, launched via `mtl-ts.bat`/`mtl-ts.sh`)

Standalone Ink (React-for-terminals) console — **pure client, zero pipeline logic of
its own** (`core/mtls.ts`: "Python and MCP remain authoritative"). Capabilities route
via: (a) CLI subprocess (`scripts/mtl.py`) for 7 capabilities (`extract`, `prep`,
`translate`, `retry_refused`, `qc`, `build`, `run`), (b) MCP stdio (`python -m
src.Deepseek.mcp.server`) overlaying the 20 MCP tools with operator metadata
(`core/capabilities.ts`), or (c) local filesystem reads for dashboard, volumes,
bibles (`core/bibles.ts`), pricing (`core/pricing.ts`, `core/deepseekPricing.ts`),
Proofreading Mode compatibility (`core/proofreading.ts`), and diagnostics views.
`core/configSchema.ts` mirrors ~274 editable `config.yaml` leaves;
`core/configFile.ts` rewrites one line in place per edit, preserving indentation and
comments.

**Visual layer.** `ui/components.tsx` centralizes status/severity color as a `Tone`
lookup; `ui/table.ts` pads columns by terminal display width (`string-width`) for
full-width Japanese titles; `ui/Splash.tsx` renders a one-time launch screen;
`core/syncStdout.ts::synchronizedOutputStdout` wraps Ink's stdout in DEC private mode
2026 ("Synchronized Output") markers for flicker-free frames.

## Config Reference (`config.yaml`, 1,566 lines)

### Top-Level Keys

| Key | Lines | Purpose |
|---|---|---|
| `project` | 7–10 | `target_language` / `name` / `version` identity |
| `paths` | 13–18 | input/work/output/prompt/log directory roots |
| `phase_routing` | 20–27 (commented out) | Optional override for `mcp/harness.py`'s phase→MCP-tool routing |
| `prep` | 34–273 | `context.xml` builder config — `provider` selector (`deepseek \| openai \| gemini`), `gemini:`, `openai:`, DeepSeek multi-turn/parallel/unified knobs, `web_search`, `bible_dir`, `thinking_log` |
| `translation` | 275–1454 | Phase 2 — provider selector, `retry_model`, all 5 provider menus, `safety_fallback` (see below) |
| `builder` | 1456–1525 | EPUB assembly — `fonts`, `device_profile`, `refused_chapter_policy`, `images`, `xtc` |
| `logging` | 1527–1534 | `level`, `file`, `cost_tracking` |
| `mcp_harness` | 1536–1562 | Persona injection + per-phase MCP subagent enable/model knobs |
| `qc` | 1564–1566 | Optional `golden_samples.registry_dir` locator for the `translation-evaluator` skill |

### `translation:` Second-Level Keys

| Key | Lines | Purpose |
|---|---|---|
| `provider` | 283 | Route selector: `deepseek \| qwen \| openai \| anthropic \| gemini` |
| `retry_model` | 286–292 | Dedicated route for `mtl.py retry-refused` (currently DeepSeek) |
| `master_prompt` | 301 | DeepSeek-route-**only** prompt path (ignored by the other 4 routes) |
| `master_prompt_v2` | 306 | V2 literacy-anchor variant, auto-selected for sequel volumes |
| `thinking_log` | 316–331 | `enabled` / `output_dir` / `density_map` — shared across all 5 routes |
| `deepseek` | 334–581 | DeepSeek route menu — model/endpoint/generation/thinking/caching/`web_search`/conversation/continuation/DRDI+DOVB+CCT/post_processing/retry |
| `qwen` | 583–648 | Qwen route menu — model/endpoint/master_prompt/generation/thinking/caching/conversation/continuation/retry/optimizations |
| `openai` | 650–854 | OpenAI Responses route menu — model/`chapter_signals`/fallback/routing/generation/reasoning/caching/batch/conversation/continuation/retry |
| `anthropic` | 856–1262 | Anthropic Messages route menu — model/endpoint/generation/adaptive-thinking/caching/batch/telemetry/`advisor`/`web_search`/`fidelity_gate`/conversation/continuation/retry |
| `gemini` | 1264–1431 | Gemini Interactions/Batch route menu — model/service_tier/generation/thinking/streaming/`grounding`/conversation/`long_context`/`long_decode`/caching/batch/telemetry/`fidelity_gate`/continuation/retry |
| `safety_fallback` | 1433–1454 | Shared non-DeepSeek → DeepSeek API safety-refusal inheritance fallback (`fallback_provider: deepseek`) |

## Testing

40 test suites under `tests/` run via `.venv/Scripts/python.exe -m pytest tests/`
(pass `--basetemp=<clean dir>` on Windows if `%LOCALAPPDATA%\Temp\pytest-of-<user>`
hits a `WinError 5` permission error).

Conventions across provider tests: clients instantiate with `dry_run=True`
(credential-free, no network calls), assertions read live config accessors rather
than hardcoded model names where models roll, and `tmp_path` isolates conversation
ledgers, `THINKING/` logs, and `context.xml` fixtures. No `pytest.ini`/`conftest.py`
exists; config accessors re-read `config.yaml` on every call with no caching.

Coverage breakdown:
- **DeepSeek**: `test_deepseek_pricing.py`, `test_deepseek_thinking_payload.py`,
  `test_deepseek_translator_guards.py`, `test_deepseek_web_search.py`,
  `test_dovb_contraction.py`.
- **Anthropic**: `test_anthropic_continuity.py`, `test_anthropic_fable_5_2_haiku_5_5.py`,
  `test_anthropic_opus_5_5.py`, `test_anthropic_opus_5_6_sonnet_5_6.py`,
  `test_anthropic_thinking_visibility.py`.
- **OpenAI**: `test_openai_provider.py`, `test_openai_prep.py`.
- **Gemini**: `test_gemini_route.py`, `test_gemini_prep.py`.
- **Qwen**: `test_qwen_provider.py`.
- **Prep & Schema 2.0**: `test_prep_schema_2.py`, `test_prep_shell.py`,
  `test_multiturn_resume.py`, `test_json_xml_node.py`, `test_context_view.py`,
  `test_source_checks.py`.
- **Series Bible**: `test_bible_writer.py`, `test_prequel_bible_generation.py`,
  `test_series_bible_discovery.py`, `test_series_titles.py`.
- **Librarian & Builder**: `test_gaiji_resolution.py`, `test_opf_creator_roles.py`,
  `test_inline_afterword_split.py`, `test_builder_sns_messaging.py`.
- **Shared Guards, Signals & Checks**: `test_refusal_guard.py`, `test_chapter_lint.py`,
  `test_chapter_output_sanitizer.py`, `test_chapter_signals.py`,
  `test_cjk_leak_filter.py`, `test_echo_report.py`, `test_foreign_names.py`,
  `test_manifest_reconciliation.py`, `test_output_shape_gate.py`,
  `test_verbatim_anchors.py`, `test_voice_modes_guidance.py`.

## Known Gaps & Dead Code (for maintainer awareness)

- **`css_processor.py` / `font_processor.py`** (`src/builder/`) — exist and are
  referenced only in `src/builder/config.py`, with no live callers in `agent.py`.
- **`get_fonts_to_embed()`** (`src/builder/config.py`) — names four `GoogleSans-*.ttf`
  files that do not exist on disk and are never embedded into built EPUBs.
- **`builder.xtc.enabled`** — documented key in `config.yaml`, never read by any code
  path; `--emit-xtc` / `emit_xtc=` is the real trigger.
- **`src/Deepseek/mcp/runtime.py`** — carries a stale comment claiming series bibles
  are out of scope (`bible_server.py` and `src/utility/bible/` are real and wired).
- **`metadata_parser.py`** — `load_previous_metadata` / `merge_metadata` remain marked
  "Deprecated legacy helper" in their docstrings.

## Maintenance Recipes

### Adding a 6th Provider (or any new route)

1. Scaffold `src/<Provider>/` mirroring an existing package of the same wire family
   (OpenAI Responses, Anthropic Messages, or Gemini Interactions): `client.py`,
   `config.py`, `agent.py` (`<Provider>Translator` + `translate_volume`),
   `conversation.py`, `errors.py`, `context.py`, `optimization.py`,
   `prompt_loader.py`, `prompts/`.
2. Add a `translation.<provider>:` block to `config.yaml` mirroring the closest
   existing route's shape.
3. Add the dispatch branch in **both** `scripts/mtl.py::_resolve_translate_volume()`
   (`mtl.py:84-101`) and `src/Deepseek/translator/provider.py::get_translator_class()`
   / `get_volume_translator()` (`provider.py:6-32`, `35-65`).
4. Update `config.yaml:283`'s comment and the `ValueError` message in both dispatch
   sites.
5. Add `tests/test_<provider>_provider.py` with credential-free `dry_run=True`
   payload, config-contract, and conversation-replay tests.
6. If exposing via the TypeScript TUI, add field specs to
   `ts/src/core/configSchema.ts` and preflight checks to `ts/src/core/preflight.ts`.

### Adding a Device Profile

Add an entry to `PROFILES` in `src/builder/device_profiles.py` (screen dims,
`image_box`/`cover_box`, `jpeg_quality`, `grayscale`, `stylesheet`, `budgets`).
`resolve_profile()`, the CLI's `--profile` choices (`PROFILE_NAMES`), and `ts`'s
profile picker all read the registry dynamically.

### Debugging a Translation Failure

Check `work/<volume_id>/manifest.json` (`pipeline_state`) and
`work/<volume_id>/LOG/token_log_*.md` first. For a specific provider's payload shape,
use `--dry-run` (writes the exact assembled request to
`work/<vol>/DRY_RUN/<run-stamp>/<chapter_id>.md` with zero API cost). For reasoning
visibility, check `work/<vol>/THINKING/<chapter_id>_THINKING.md` (gated by
`translation.thinking_log.enabled`, on by default) and `THINKING/density_map.html`.
For prose refusals, check `mtl.py status <vol_id>` and re-run them via
`mtl.py retry-refused <vol_id>`.
