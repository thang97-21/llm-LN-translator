# LLM Translator - DeepSeek/Qwen/OpenAI/Anthropic/Gemini-Powered

**Selectable-provider pipeline** for Japanese → English light novel translation.
Extract, prep, translate, QC, build — and remember the series for next time.

Phase 2 selects one isolated translation route through `translation.provider`:
`deepseek`, `qwen`, `openai`, `anthropic`, or `gemini`. Each route owns its native
client, prompt, conversation ledger, cache policy, continuation behavior, and
error handling; selecting one does not silently alter any of the others.
Preparation (`prep.provider`) independently supports `deepseek`, `openai`, or
`gemini`.

A content-safety refusal mid-volume does not end the run: an API moderation
refusal hands the chapter to DeepSeek with the source provider's already-established
decisions inherited, and prose-level refusals are isolated and retried via
`retry-refused`. See [Safety-Refusal Fallback & Prose Refusals](#safety-refusal-fallback--prose-refusals).

---

## Navigation

- [LLM Translator - DeepSeek/Qwen/OpenAI/Anthropic/Gemini-Powered](#llm-translator---deepseekqwenopenaianthropicgemini-powered)
  - [Navigation](#navigation)
  - [What It Is](#what-it-is)
  - [What It Is NOT](#what-it-is-not)
  - [Quick Start](#quick-start)
  - [Architecture](#architecture)
    - [Providers](#providers)
    - [OpenAI Responses — Application and Cache Telemetry](#openai-responses--application-and-cache-telemetry)
    - [Proofreading Mode — Powered by Anthropic's Advisor Tool](#proofreading-mode--powered-by-anthropics-advisor-tool)
    - [Safety-Refusal Fallback & Prose Refusals](#safety-refusal-fallback--prose-refusals)
    - [Prep — Cached Multi-turn Path (DeepSeek)](#prep--cached-multi-turn-path-deepseek)
    - [Prep — OpenAI Responses / Batch Path](#prep--openai-responses--batch-path)
    - [Prep — Gemini Interactions / Batch Path](#prep--gemini-interactions--batch-path)
    - [Series Continuity — The Bible Writer](#series-continuity--the-bible-writer)
  - [Configuration](#configuration)
  - [File Structure](#file-structure)
  - [CLI Reference](#cli-reference)
  - [MCP Tools](#mcp-tools)
  - [Requirements](#requirements)
  - [context.xml](#contextxml)

---

## What It Is

A self-contained translation pipeline that ingests a Japanese EPUB, builds a
full character/voice/continuity reference (`context.xml`, schema 2.0) through
a cache-oriented prep pass, translates every chapter through a high-capacity
language model with prefix caching, runs deterministic fidelity/sanity gates,
and outputs a finished English EPUB (with optional e-ink device profiles and
XTC/XTCH export). On a sequel volume, it recalls the previous volume's names
and voices without being told twice.

## What It Is NOT

- It does **not** require vector stores or retrieval-augmented modules at
  runtime — the translation prompt carries all policy inline, and preparation
  is a bounded 11-block metadata build, not a multi-phase pipeline.
- It does **not** run multi-model quality-evaluation fan-out in the CLI — the
  post-translation `qc` gate is filesystem-only sanity checks with zero API
  cost.
- It does **not** maintain a publisher/author/anime-metadata database — series
  continuity is three flat JSON files (name locks, recurring phrase anchors,
  cross-volume state), a continuity aid, not a database.
- It does **not** run multiple translation providers per volume by default —
  every API call in a given run uses the same single configured provider unless
  a content-safety refusal triggers the DeepSeek fallback or you explicitly run
  `retry-refused`.

## Quick Start

```bash
# 1. Clone or enter the repository directory
cd llm-LN-translator

# 2. Install Python dependencies
#    Windows / non-PEP-668 Python:
pip install -r requirements.txt
#    Ubuntu 24.04/26.04 LTS & Debian 12+ (PEP 668 externally-managed Python):
#    sudo apt install python3 python3-venv python3-pip
#    Then launch via ./mtl.sh or ./mtl-ts.sh, which auto-creates .venv-runtime/
#    and installs requirements.txt (keeping .venv/ separate for pytest).

# 3. Set your API key(s) in .env, matching whichever provider(s) you use:
#    DEEPSEEK_API_KEY, DASHSCOPE_API_KEY (Qwen), OPENAI_API_KEY,
#    ANTHROPIC_API_KEY, GEMINI_API_KEY (or GOOGLE_API_KEY)

# 4. Drop an EPUB in raw/
copy "C:\path\to\your-light-novel.epub" raw\      # Windows
# cp /path/to/your-light-novel.epub raw/            # Linux/macOS

# 5. Run the full pipeline
python scripts/mtl.py run raw/your-light-novel.epub

# Or step by step:
python scripts/mtl.py extract raw/your-light-novel.epub   # -> work/<vol_id>/JP/ + barebone context.xml (schema 2.0)
python scripts/mtl.py prep <vol_id>                        # -> fills 11 context.xml blocks (deepseek | openai | gemini)
python scripts/mtl.py translate <vol_id>                   # -> work/<vol_id>/EN/
python scripts/mtl.py retry-refused <vol_id>               # -> optional: re-run prose-refused chapters via retry_model
python scripts/mtl.py qc <vol_id>                          # -> QC report (stdout, zero API cost)
python scripts/mtl.py build <vol_id>                       # -> output/<vol_id>.epub
```

`--dry-run` on `translate`, `retry-refused`, and `build` (and the equivalent
MCP tool flags) assembles the exact request payload or EPUB tree without
sending anything or modifying `manifest.json`.

Writing the series bible from a finished volume is an MCP/IDE-agent action
(`write_bible`), though `prep --create-bible` / `run --create-bible` can
synthesize a new bible on the fly from already-translated prequel volumes in
`work/` — see [Series Continuity](#series-continuity--the-bible-writer).

A TypeScript Ink/React terminal console (`ts/`) is available as an alternative
operator UI — `npm install` inside `ts/`, then run `mtl-ts.bat` / `mtl-ts.sh`
from the project root.

---

## Architecture

```
raw/                          ← Drop EPUBs here
    │
    ▼
[Phase 1: Librarian]          ← src/utility/librarian/ (deterministic, zero LLM calls)
    JP chapter .md extraction, gaiji resolution, TOC parsing, illustration export
    Writes barebone schema 2.0 context.xml + manifest.json
    │
    ▼
[Prep: 11-Block Context Build] ← src/utility/prep/, src/OpenAI/prep.py, src/Gemini/prep.py
    Selectable prep.provider: deepseek | openai | gemini
    Deterministic Bookwalker/NDL metadata grounding + optional series bible injection
    11 JSON-node blocks assembled deterministically into schema 2.0 context.xml
    │
    ▼
[Phase 2: Translator]         ← src/Deepseek/, src/Qwen/, src/OpenAI/, src/Anthropic/, src/Gemini/
    One isolated route per provider — own client, prompt, conversation ledger, cache policy
    Optional retry-refused pass on translation.retry_model for prose refusals
    │
    ▼
[QC Gate]                     ← src/utility/qc/ (filesystem-only, zero API cost)
    Completeness, truncation, token-count outliers, name-spelling drift, structural checks
    │
    ▼
[Bible Writer / Generator]    ← src/utility/bible/
    Merges into bibles/<series_id>/{term_lock,verbatim_anchors,series_pack}.json
    │
    ▼
[Phase 4: Builder]            ← src/builder/ (deterministic, zero LLM calls)
    EPUB3 packaging, XHTML/SNS chat styling, device profiles, optional XTC/XTCH export
    │
    ▼
output/<vol_id>.epub          ← Finished English light novel
```

### Providers

llm-LN-translator runs Phase 2 on frontier-class LLMs, one isolated route per
provider, selected by `translation.provider`. Model IDs, context limits, and
reasoning settings change with every provider release, so `config.yaml` is the
source of truth for what each route currently calls.

| Provider | Route | Specialized tooling |
|---|---|---|
| DeepSeek | `src/Deepseek/` | DRDI (EPS-band reasoning directives) + DOVB voice blocks + server-side `web_search` (`web_search_20250305`); also serves as the safety-fallback and `retry-refused` target |
| Qwen | `src/Qwen/` | Native hybrid thinking (`budget_tokens`), explicit 5m caching, partial-mode continuation |
| OpenAI | `src/OpenAI/` | Native Responses API with encrypted-reasoning replay, Batch waves, `chapter_signals` (`configuration_update`), and cache telemetry. See [OpenAI Responses](#openai-responses--application-and-cache-telemetry) |
| Anthropic | `src/Anthropic/` | **Proofreading Mode** (`advisor_20260301` with advisor prompt caching), server-side `web_search`, deterministic `fidelity_gate`, and Batch wavefronts with `cache_pilot: auto`. See [Proofreading Mode](#proofreading-mode--powered-by-anthropics-advisor-tool) |
| Google Gemini | `src/Gemini/` | Interactions API sync (`previous_interaction_id`, implicit caching) + generateContent Batch API (`max_output_sync_fallback`), Google Search grounding, Long Context + Long Decode (background, >64K output on Neon/Argon/Carbon), and `fidelity_gate` |

Every route receives the same prepared `context.xml` (voice guidance,
terminology locks, ateji ledger, scene/emotional guidance) through the
`context_view.py` bridge and enforces the same source-first contract; only the
transport, cache policy, and reasoning controls differ per provider API.

### OpenAI Responses — Application and Cache Telemetry

The OpenAI route is a native Responses API implementation under `src/OpenAI/`,
not an OpenAI-compatible wrapper around another provider. `agent.py` assembles
chapter requests and continuations, `client.py` owns the wire payload and cache
monitor, `conversation.py` maintains local replay state, `batch.py` manages
Batch waves, and `response.py` normalizes Responses output and usage into the
shared MTLS boundary types.

**Request and conversation shape.** The route uses `store: false` and persists
the complete replay ledger at the configured path. Fallback and alternate
profiles use model-scoped ledgers such as
`.context/openai_conversation_gpt_6_astra.json`. Every request starts with a
developer message containing the OpenAI master prompt plus the volume's
prepared `context.xml`, followed by up to two recent chapter turns and the
current Japanese chapter. Replay retains complete output items — including
encrypted reasoning content required by the next Responses turn — while only
visible output text is written as translated prose. Changed `chapter_signals`
profiles emit a Responses `configuration_update` item in `reasoning.mode=standard`.

**Explicit fixed-prefix caching.** The default cache policy is `explicit` with
a 30-minute TTL. MTLS adds one explicit breakpoint to the developer
`input_text` block and sends a deterministic `prompt_cache_key` derived from
the configured model, prompt profile, and complete developer prefix. The key
contains no title or user-identifying text and changes automatically when the
model, master prompt, or injected context changes. Conversation replay and the
current chapter come after the breakpoint, so low total cache coverage can be
normal even when the intended breakpoint is recovered perfectly.

| OpenAI metric | Calculation | Interpretation |
|---|---|---|
| **Breakpoint Success Rate** | Successful recoveries ÷ eligible repeat calls | Health of the explicit developer-prefix breakpoint (cold first call excluded). |
| **Prefix Recovery** | Recovered expected-prefix tokens ÷ total expected-prefix opportunity tokens | Weighted measure of how completely the fixed prefix was recovered. |
| **Total Cache Coverage** | Cache-read tokens ÷ all input tokens | Cost-coverage information, not an OpenAI health warning. |
| **Cache Economics** | Read, write, and ordinary input tokens plus baseline cost, actual cost, and net savings | Shows whether later reads repay the priced cache write, plus read-to-write ratio. |

The OpenAI monitor warns only when **Breakpoint Success Rate** or **Prefix
Recovery** falls below `0.90` after at least two eligible repeat calls.

**Fallback & Batch.** `gpt-6.1-sol` is the configured primary model, with
`gpt-6-luna` as its operational fallback (Astra remains selectable). An
eligible access or transport failure can pin the volume to Luna at a clean
chapter boundary; `allow_mixed_model_volume: true` permits continuing after
committed primary chapters with a model-scoped ledger.

`translation.openai.batch.enabled` is on by default. Batch requests run in
waves (`wave_size: 4`, `seed_chapters: 1`): each wave freezes one replay
prefix, submits chapter requests as JSONL to `/v1/responses`, and commits raw
output (including encrypted reasoning items) in chapter order before assembling
the next wave. `batch.persistence_file` stores submitted job IDs atomically so
interrupted runs drain accepted work without duplicating jobs.

### Proofreading Mode — Powered by Anthropic's Advisor Tool

**Proofreading Mode** is the operator-facing name for
`translation.anthropic.advisor` (in this README and in the TypeScript console's
Configuration screen under `Translation → Anthropic → Proofreading Mode`).
Under the hood it uses Anthropic's beta `advisor_20260301` tool: a second,
higher-intelligence model consulted mid-generation by the executor itself on
its own judgment of need — serving both real-world reference grounding and
craft/proofreading judgment (name-form drift, locked-anchor collisions,
register calls) in a single consult.

**Default state & model compatibility.** Proofreading Mode is **off by default**
(`advisor.enabled: false` in `config.yaml`). When enabled, `advisor.model`
selects the consulting model against the active executor per Anthropic's
executor/advisor compatibility table (`ADVISOR_COMPATIBILITY` in
`src/Anthropic/client.py`). Plaintext `advisor_result` output is available on
`claude-sonnet-5` with `claude-opus-4-8` or `claude-sonnet-5` as advisor; newer
Claude-5 executors (such as `claude-sonnet-5-6`, `claude-opus-5-6`,
`claude-sonnet-5-5`, `claude-fable-5-2`) return encrypted
`advisor_redacted_result` blocks. Effort below `high` fails fast when
Proofreading Mode is enabled.

**Advisor caching & economic gating.** `advisor.caching.enabled: true` sends
Anthropic's `caching` block on the advisor tool definition (inheriting the
route's `caching.ttl`, default `1h`) so repeated consults across a volume read
the stable prefix instead of re-paying fresh input on every call.
`advisor.require_signal: true` activates Proofreading Mode only on chapters
carrying a `chapter_signals` risk entry (ambiguity, ateji, multi-speaker,
voice-contrast, or subculture reference) combined with a WARM/HOT EPS band.
`max_uses: 2` caps consults per request and `max_tokens: 24000` bounds each
consult's output.

**Pause-turn resumption.** A deep consult can end a turn early with
`stop_reason: pause_turn`. Both synchronous and Batch paths resend the
unchanged assistant message (`agent.py::_resolve_pauses`) up to
`max_pause_resumes` (default 2), preserving all text already generated.

**Fidelity gate & `web_search`.**
- `fidelity_gate` (`enabled: true`, `block_on: [structural]`) runs a zero-cost
  deterministic completeness check on every finished chapter before stamping it
  completed — catching dropped illustration plates (`structural`) and logging
  anchor warnings (`QC/anchor_warnings.md`) without burning tokens.
- `web_search` (`web_search_20250305`, `require_signal: true`, `max_uses: 5`)
  is an independent, non-beta server tool that can run alongside, instead of,
  or without Proofreading Mode.

### Safety-Refusal Fallback & Prose Refusals

Two distinct refusal paths are handled automatically:

**1. API moderation refusals (`safety_fallback.py`).** Any non-DeepSeek
provider can reject a chapter at the API gate on content-safety grounds. The
refusal is treated as deterministic — the route does not retry. Instead:

1. The refusal code is captured for the audit trail.
2. An **inheritance agent** (one DeepSeek call on the `prep` config) reads
   every EN chapter already produced and summarizes the decisions the source
   provider established — names, honorifics, landmarks, epithets, voice,
   terminology.
3. That summary is injected into `<translation_inheritance>` in `context.xml`
   so DeepSeek finishes the chapter without drifting mid-book.
4. If the inheritance step fails, the original refusal is re-raised rather than
   falling through to a cold translation.

Every firing writes `work/<vol_id>/QC/inheritance_translator.json`. Enabled by
default for all non-DeepSeek providers (`translation.safety_fallback.enabled`).

**2. Prose-level refusals (`refusal_guard.py` + `retry-refused`).** When a
model returns HTTP 200 but declines the chapter in prose instead of translating
it, `reconcile_refusals()` detects it at the end of the run and marks the
chapter `translation_status: "refused"` in `manifest.json`. Refusal text stays
in `EN/` for inspection, is excluded from `qc` and `build` (controlled by
`builder.refused_chapter_policy: skip | placeholder`), and is skipped by plain
`translate` runs. Re-run only those chapters with:

```bash
python scripts/mtl.py retry-refused <vol_id>
```

`retry-refused` routes each refused chapter through `translation.retry_model`
(default DeepSeek) with the cross-provider safety fallback turned off,
rebuilding prior-chapter conversation context from disk (`prior_chapters.py`).

### Prep — Cached Multi-turn Path (DeepSeek)

`src/utility/prep/agent.py::run_prep()` builds `context.xml` before
translation starts. With `prep.provider: deepseek` (the default), multi-turn is
the active path (`prep.multi_turn.enabled`); parallel cache-warmed fan-out
remains available as an explicitly selected legacy strategy, and a one-shot
unified call is the final fallback. The active path fails closed — a turn or
assembly error preserves its JSON artifacts for explicit retry rather than
silently spending on a second strategy.

**The 13-block shell (11 filled by prep).** The Librarian
(`librarian/agent.py::_write_context_placeholder`) writes `context.xml`
(schema 2.0) immediately after extraction: `<opf_metadata>` populated in place
from the EPUB's OPF data, plus thirteen further blocks seeded `<pending/>`.
Of those thirteen, **eleven** are filled by prep (`block_prompts.py::MULTITURN_BLOCK_ORDER`:
`volume_identity`, `world_setting`, `name_map`, `character_roster`,
`voice_fingerprints`, `relationship_graph`, `verbatim_anchors`,
`chapter_titles_en`, `ateji_ledger`, `chapter_plan`, `translation_brief`),
assembled deterministically into schema 2.0 XML, then checked for cross-block
agreement and source consistency (`source_checks.py`). The remaining two stay
outside prep's own accounting: `character_attribute_anchors` is permanently
omitted in this lightweight client, and `translation_inheritance` stays
`<pending/>` unless the Safety-Refusal Fallback fires.

**Metadata search.** Before the conversation starts, prep resolves the
volume's Japanese title/author against `web_search_chain.py`'s
`MetadataSearchChain` — deterministic retrieval kept separate from model
reasoning. It tries Bookwalker directly (`bookwalker_direct`), then falls
through configured providers in fixed order on the first hit — Brave
(`site:bookwalker.jp`), Japan's National Diet Library catalog (NDL), SerpAPI,
Tavily, Exa. Results are host-allowlisted to `bookwalker.jp` and
`ndlsearch.ndl.go.jp` only, and persisted to `.context/prep_web_search.json`.

Every model turn — prep's eleven block turns and any search calls — writes a
row to the per-volume cost ledger under `work/<volume_id>/LOG/`.

### Prep — OpenAI Responses / Batch Path

Selecting `prep.provider: openai` dispatches to `src/OpenAI/prep.py` using the
same `prep_prompt_deepseek_en.xml` contract and JSON-node schemas. With
`prep.openai.batch.enabled: true`, the 11 blocks are submitted in two durable
OpenAI Batch waves — foundation blocks (`volume_identity` through
`voice_fingerprints`) first, then the six dependent blocks that cite them —
tracked in `prep.openai.batch.persistence_file`. Completed JSON nodes persist
under `.context/openai_prep/` so interrupted runs resume without resubmitting
finished blocks. Set `batch.enabled: false` for the same two waves over
synchronous Responses calls.

### Prep — Gemini Interactions / Batch Path

Selecting `prep.provider: gemini` dispatches to `src/Gemini/prep.py` using the
same prep prompt and 11-block JSON-node contract, enforcing strict JSON Schema
output (`response_mime_type: application/json`, `strict_json_schema: true`)
with optional Google Search grounding. With `prep.gemini.batch.enabled: true`,
all 11 blocks are packed into one durable generateContent Batch job (tracked in
`.context/gemini_prep_batch_state.json`). With `batch.enabled: false`, blocks
run sequentially via the Interactions API with `previous_interaction_id`
chaining over Gemini's implicit cache.

### Series Continuity — The Bible Writer

`bibles/<series_id>/` holds three flat, human-readable JSON files:

| File | Content |
|------|---------|
| `term_lock.json` | JP→EN name table for characters and every other locked term |
| `verbatim_anchors.json` | Recurring signature phrases and locked wording |
| `series_pack.json` | Volumes processed, merged voice fingerprints, last-known emotional-proximity band per character |

On the *next* volume of a series, prep matches its JP title against every
`series_pack.json`; a match loads the bible and injects it so the model reuses
locked names and voices instead of reinventing them.

Writing a bible from a finished volume is an MCP/IDE-agent action
(`write_bible`). If you are prepping a sequel and no bible exists yet in
`bibles/`, pass `--create-bible` (and optionally `--prequel-volumes`) to
`mtl.py prep` or `mtl.py run` to generate one automatically from matching
already-translated prequel volumes in `work/` (`src/utility/bible/generator.py`).

---

## Configuration

One control surface per provider in `config.yaml`, selected by
`prep.provider` (`deepseek | openai | gemini`) and `translation.provider`
(`deepseek | qwen | openai | anthropic | gemini`):

```yaml
prep:
  provider: deepseek        # deepseek | openai | gemini

translation:
  provider: anthropic       # deepseek | qwen | openai | anthropic | gemini

  retry_model:
    provider: deepseek
    model: deepseek-v4-pro
    thinking:
      enabled: true
      effort: max

  deepseek:
    model: deepseek-flash   # deepseek-flash | deepseek-v4-pro
    thinking:
      enabled: true
      effort: max           # max | high | low

  safety_fallback:
    enabled: true           # default ON for every non-DeepSeek provider
```

See `config.yaml` for the full documented parameter set per provider —
generation limits, thinking/effort controls, caching, batch wavefronts,
fidelity gates, conversation compaction, and continuation behavior are all
configured independently per route.

---

## File Structure

```
llm-LN-translator/
├── config.yaml                  ← Master config: prep + 5 translation routes + builder + MCP
├── requirements.txt             ← Python dependencies
├── README.md                    ← This file
├── ARCHITECTURE.md              ← Maintainer architecture map with code/line citations
├── mtl.bat / mtl.sh             ← Python CLI launchers (Windows / Linux+macOS)
├── mtl-ts.bat / mtl-ts.sh       ← TypeScript TUI launchers
│
├── src/
│   ├── Deepseek/                ← Shared cross-provider infra (common/, mcp/) + DeepSeek route
│   │   └── common/
│   │       ├── config.py, atomic_io.py, llm_types.py, context_view.py
│   │       ├── token_telemetry.py, chapter_signals.py, chapter_lint.py
│   │       ├── structural_fidelity.py, verbatim_anchors.py, voice_modes.py
│   │       ├── ateji.py, foreign_names.py, source_checks.py, illustration_reinjection.py
│   │       └── safety_fallback.py, refusal_guard.py, prior_chapters.py
│   ├── Qwen/                    ← Qwen route
│   ├── OpenAI/                  ← OpenAI Responses translation + prep route
│   ├── Anthropic/               ← Anthropic Messages route (Proofreading Mode, Batch, fidelity gate)
│   ├── Gemini/                  ← Gemini Interactions/Batch translation + prep route
│   ├── utility/
│   │   ├── librarian/           ← Phase 1: EPUB extraction + gaiji resolution
│   │   ├── prep/                ← context.xml builder (schema 2.0)
│   │   ├── bible/               ← Series bible writer + prequel bible generator
│   │   └── qc/                  ← Filesystem-only sanity gate
│   └── builder/                 ← Phase 4: EPUB assembly, device profiles, XTC/XTCH export
│
├── scripts/
│   ├── mtl.py                   ← CLI: extract, prep, translate, retry-refused, qc, build, run, list, status
│   ├── echo_report.py           ← Cross-chapter repeated-line audit
│   ├── name_sheet.py            ← Pre-translation foreign katakana name review/override
│   └── reinject_illustrations.py ← Restore dropped illustration tags into EN/
│
├── tests/                       ← 40 pytest suites (run via .venv/Scripts/python.exe -m pytest)
└── ts/                          ← TypeScript Ink/React terminal console (optional)
```

---

## CLI Reference

```bash
python scripts/mtl.py extract <epub_path> [--volume-id ID] [--force-rerun]
python scripts/mtl.py prep <vol_id> [--series-id ID] [--force-rerun] [--create-bible] [--prequel-volumes ...]
python scripts/mtl.py translate <vol_id> [-c CH ...] [--no-thinking-log] [--dry-run]
python scripts/mtl.py retry-refused <vol_id> [--dry-run]
python scripts/mtl.py qc <vol_id>
python scripts/mtl.py build <vol_id> [-o FILE] [--dry-run] [--profile standard|passthrough|xteink-x3|xteink-x4] [--emit-xtc xtc|xtch]
python scripts/mtl.py run <epub_path> [--volume-id ID] [--series-id ID] [--create-bible] [--no-thinking-log] [--force-rerun]
python scripts/mtl.py list
python scripts/mtl.py status <vol_id>
```

---

## MCP Tools

An MCP server exposes every phase (Librarian, Prep, Translator, QC, Bible
Writer, Builder) as callable tools for IDE-agent integration (20 tools total):

| Server | Phase | Key tools |
|--------|-------|-----------|
| Librarian | 1 | `run_librarian`, `extract_epub`, `parse_opf_metadata`, `parse_toc`, `convert_xhtml_to_markdown`, `detect_publisher`, `catalog_images`, `split_content` |
| Prep | 1.P | `prep_volume(volume_id, series_id=None)` |
| Translator | 2 | `translate_chapter`, `run_translator` (both take `dry_run`) |
| QC | Gate | `qc_volume(volume_id)` |
| Bible | Continuity | `write_bible(volume_id, series_id=None)` |
| Builder | 4 | `run_builder`, `markdown_to_xhtml`, `generate_opf`, `generate_nav`, `merge_translated_shards`, `optimize_image`, `package_epub` |

Start the server: `python -m src.Deepseek.mcp.server`

---

## Requirements

- **Python** 3.11+ (on Ubuntu/Debian, install `python3-venv` and `python3-pip` so `./mtl.sh` / `./mtl-ts.sh` can bootstrap `.venv-runtime/` on PEP 668 systems)
- **Node.js** 20+ (TypeScript console and optional XTC/XTCH converter only; optional per-machine overrides: `XTC_CONVERTER_PATH`, `XTC_FONT_PATH`)
- An API key for whichever provider(s) you configure, set via `.env`

Python packages (`requirements.txt`): `anthropic>=0.100.0`, `openai>=2.0.0`,
`google-genai>=2.3.0`, `pyyaml>=6.0`, `python-dotenv>=1.0`, `lxml>=5.0`,
`beautifulsoup4>=4.12`, `Pillow>=10.0`, `tiktoken>=0.7`, `mcp>=2.0.0`.

---

## context.xml

Every volume gets a `context.xml` at `work/<volume_id>/context.xml` — the
translator's entire continuity/voice/terminology reference. `extract` writes a
barebone schema 2.0 shell; `prep` fills the 11 generated blocks. Root shape:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<mtls_project_context schema_version="2.0" volume_id="..." series_id="..." target_language="en">
  <opf_metadata format="json">{...raw OPF passthrough...}</opf_metadata>
  <volume_identity>...</volume_identity>
  <world_setting type="...">...</world_setting>
  <name_map>...</name_map>                       <!-- locked names and cultural terms -->
  <character_roster>...</character_roster>
  <voice_fingerprints>...</voice_fingerprints>
  <relationship_graph>...</relationship_graph>
  <verbatim_anchors>...</verbatim_anchors>
  <chapter_titles_en>...</chapter_titles_en>
  <ateji_ledger>...</ateji_ledger>               <!-- dual-meaning ruby / ateji ledger -->
  <chapter_plan>...</chapter_plan>               <!-- cast, narrators, scenes, risk signals -->
  <translation_brief>...</translation_brief>
  <character_attribute_anchors status="pending"><pending/></character_attribute_anchors>
  <translation_inheritance status="pending"><pending/></translation_inheritance>
</mtls_project_context>
```

Older volumes use schema 1.0, and both load the same way:
`src/Deepseek/common/context_view.py` gives every reader the 1.0 shape.

`character_attribute_anchors` and `translation_inheritance` stay `<pending/>`
until their owning feature runs — the former is permanently omitted in this
client, the latter populates only on a safety-refusal fallback. You can
translate without running prep at all (the master prompt carries inline
guidance), though the translator logs a warning because character voice, locked
names, and continuity anchors are inactive in that mode.
