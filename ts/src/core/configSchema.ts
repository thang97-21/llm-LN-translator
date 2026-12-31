// Every editable knob in config.yaml, hand-described rather than scraped
// from the file's own comments: the source comments run multi-paragraph in
// places (the compaction ladder alone is ~15 lines) and the Configuration
// screen needs one terse line per field, not a wall of prose under each row.
// `path` must match the dot-joined YAML key nesting exactly — it's the join
// key against configFile.ts's line index, so a typo here just silently
// fails to find the field rather than throwing.

export type ConfigFieldKind = 'boolean' | 'integer' | 'float' | 'enum' | 'text';

export type ConfigFieldSpec = {
  readonly path: string;
  readonly section: string;
  readonly menu: string;
  readonly label: string;
  readonly description: string;
  readonly kind: ConfigFieldKind;
  readonly choices?: readonly string[];
  readonly choiceLabels?: readonly string[];
  readonly min?: number;
  readonly max?: number;
};

// deepseek-flash leads because config.yaml selects it. deepseek-v4-flash stays
// listed only so an older config isn't an unselectable value: DeepSeek retired
// that model and serves the name as the 1017 build at Flash rates.
const MODEL_CHOICES = ['deepseek-flash', 'deepseek-v4-pro', 'deepseek-v4-flash'] as const;
const MODEL_LABELS = ['DeepSeek-V4.1-Flash-1017', 'DeepSeek-V4-Pro-0813', 'deepseek-v4-flash — retired alias of V4.1-Flash-1017'] as const;
const PROVIDER_CHOICES = ['deepseek', 'qwen', 'openai', 'anthropic', 'gemini'] as const;
const PROVIDER_LABELS = ['DeepSeek', 'Qwen', 'OpenAI', 'Anthropic', 'Google Gemini'] as const;
// Mirrors SUPPORTED_MODELS / THINKING_LEVELS in src/Gemini/client.py. "minimal"
// is offered because 3.6 Flash accepts it; the client rejects it at startup on
// 3.8 Flash, 3.1 Pro and 4 Argon rather than letting every request 400.
// Neon leads because config.yaml selects it — an absent default is an
// unselectable default (the same trap the Qwen note below describes).
const GEMINI_MODEL_CHOICES = ['gemini-4-neon', 'gemini-4-argon', 'gemini-4-carbon', 'gemini-3.8-flash', 'gemini-3.6-flash', 'gemini-3.1-pro-preview'] as const;
const GEMINI_MODEL_LABELS = ['Gemini 4 Neon — 1M shared window, long decode', 'Gemini 4 Argon — superseded by Neon', 'Gemini 4 Carbon — Argon-family specs assumed (unverified, partner access)', 'Gemini 3.8 Flash', 'Gemini 3.6 Flash', 'Gemini 3.1 Pro Preview'] as const;
const GEMINI_THINKING_LEVEL_CHOICES = ['high', 'xhigh', 'medium', 'low', 'minimal'] as const;
const GEMINI_SUMMARY_CHOICES = ['auto', 'none'] as const;
const GEMINI_TIER_CHOICES = ['standard', 'flex', 'priority'] as const;
const GEMINI_CACHE_MODE_CHOICES = ['auto', 'always', 'never'] as const;
// Frontier-class (*-max) names roll between versions, so both live here —
// qwen3.7-max was configured but absent from this list, which made the
// currently-set model unselectable in the menu. Pricing follows the CLASS, not
// the version: token_telemetry bills any other *-max at frontier rates.
const QWEN_MODEL_CHOICES = ['qwen3.7-max', 'qwen3.8-max', 'qwen3.7-plus', 'qwen3.7-flash'] as const;
const QWEN_MODEL_LABELS = ['Qwen 3.7 Max — frontier-class', 'Qwen 3.8 Max — frontier-class', 'Qwen 3.7 Plus — balanced', 'Qwen 3.7 Flash — economy'] as const;
const ENDPOINT_CHOICES = ['https://api.deepseek.com/anthropic', 'https://api.deepseek.com'] as const;
const ENDPOINT_LABELS = ['Anthropic', 'OpenAI'] as const;
// DeepSeek documents low | high | max; medium and xhigh are silently remapped to high.
const EFFORT_CHOICES = ['max', 'high', 'low'] as const;
const OPENAI_REASONING_MODE_CHOICES = ['standard', 'pro'] as const;
const OPENAI_REASONING_EFFORT_CHOICES = ['none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max'] as const;
const OPENAI_REASONING_CONTEXT_CHOICES = ['auto', 'current_turn', 'all_turns'] as const;
const OPENAI_CACHE_MODE_CHOICES = ['explicit', 'implicit', 'disabled'] as const;
const OPENAI_VERBOSITY_CHOICES = ['low', 'medium', 'high'] as const;
// Mirrors PROFILES in src/builder/device_profiles.py, which is the single
// source of panel geometry. No blank choice here, unlike the launch form's
// per-run override: this IS the default, so it has to name a real profile.
const DEVICE_PROFILE_CHOICES = ['standard', 'xteink-x3', 'xteink-x4', 'passthrough'] as const;
const DEVICE_PROFILE_LABELS = ['Standard 300 PPI', 'XTEINK X3 — 528×792', 'XTEINK X4 — 480×800', 'Passthrough — no changes'] as const;
const XTC_FORMAT_CHOICES = ['xtc', 'xtch'] as const;
const XTC_FORMAT_LABELS = ['XTC — 1-bit mono', 'XTCH — 2-bit grayscale, ~2× size'] as const;
// The Anthropic route is deliberately scoped to the Claude-5 family that
// shares one capability profile end to end (adaptive thinking, 1M context,
// 128K output) — Claude Haiku 4.5 (manual budget_tokens thinking, 200K/64K)
// is out of scope by design, so it is never offered here. Claude Haiku 5.5
// shed all three of those constraints, so it is offered.
// Wire ids, not display names: Anthropic model ids never contain a dot, so
// the id is 'claude-fable-5-1' while the label reads 'Claude Fable 5.1'.
// Mirrors SUPPORTED_MODELS in src/Anthropic/client.py.
const ANTHROPIC_MODEL_CHOICES = ['claude-opus-5-6', 'claude-sonnet-5-6', 'claude-opus-5-5', 'claude-sonnet-5-5', 'claude-sonnet-5', 'claude-opus-5', 'claude-fable-5-1', 'claude-fable-5-2', 'claude-haiku-5-5'] as const;
const ANTHROPIC_MODEL_LABELS = ['Claude Opus 5.6', 'Claude Sonnet 5.6', 'Claude Opus 5.5', 'Claude Sonnet 5.5', 'Claude Sonnet 5', 'Claude Opus 5', 'Claude Fable 5.1', 'Claude Fable 5.2', 'Claude Haiku 5.5'] as const;
const ANTHROPIC_DISPLAY_CHOICES = ['summarized', 'omitted'] as const;
const ANTHROPIC_EFFORT_CHOICES = ['max', 'xhigh', 'high', 'medium', 'low'] as const;
const ANTHROPIC_TTL_CHOICES = ['5m', '1h'] as const;
// Proofreading Mode's advisor model is a separate compatibility table from
// the executor choices above (ADVISOR_COMPATIBILITY in client.py) — Opus 4.8
// is valid here as an ADVISOR even though it is never offered as an executor.
// Which of these is listed for a given executor is ADVISOR_COMPATIBILITY's
// call (core/proofreading.ts); an unlisted pick saves with a warning, and
// client.py logs the same warning and lets the API decide.
const ADVISOR_MODEL_CHOICES = ['claude-opus-4-8', 'claude-sonnet-5', 'claude-sonnet-5-5', 'claude-opus-5', 'claude-opus-5-5', 'claude-fable-5-1', 'claude-fable-5-2', 'claude-haiku-5-5', 'claude-opus-5-6', 'claude-sonnet-5-6'] as const;
const ADVISOR_MODEL_LABELS = [
  'Claude Opus 4.8 — plaintext, Sonnet 5 executor only',
  'Claude Sonnet 5 — plaintext, same-tier peer',
  'Claude Sonnet 5.5 — same-tier peer for a Sonnet 5.5 executor',
  'Claude Opus 5 — encrypted result',
  'Claude Opus 5.5 — live-confirmed on Opus 5.5; listed for Sonnet 5/5.5, Opus 5',
  'Claude Fable 5.1 — encrypted, Anthropic’s own pick for max quality lift',
  'Claude Fable 5.2 — encrypted, valid for every executor; the only pick for a Fable 5.2 executor',
  'Claude Haiku 5.5 — self-pairing for a Haiku 5.5 executor only',
  'Claude Opus 5.6 — encrypted, valid for every executor except Fable',
  'Claude Sonnet 5.6 — encrypted, for Sonnet 5/5.5/5.6 and Haiku 5.5 executors',
] as const;
const PREP_PROVIDER_CHOICES = ['deepseek', 'openai', 'gemini'] as const;
const PREP_PROVIDER_LABELS = [
  'DeepSeek — cached multi-turn (unified / parallel recovery)',
  'OpenAI — Responses / Batch',
  'Google Gemini — Interactions / Batch (strict JSON Schema)',
] as const;
const OPENAI_MODEL_CHOICES = ['gpt-6-sol', 'gpt-6-luna', 'gpt-6-astra'] as const;

export const CONFIG_FIELDS: readonly ConfigFieldSpec[] = [
// ─── Project ─────────────────────────────────────────────────────────────────────
  { path: 'project.target_language', menu: 'Project', section: 'Project', label: 'Target Language', kind: 'text',
    description: "Not actually read at runtime — get_target_language() in src/common/config.py always returns 'en' regardless of this value." },
  { path: 'project.name', menu: 'Project', section: 'Project', label: 'Project Name', kind: 'text', description: 'Display name for this pipeline instance. Cosmetic only.' },
  { path: 'project.version', menu: 'Project', section: 'Project', label: 'Config Version', kind: 'text', description: 'Version tag for this config file. Cosmetic only, not read for compatibility checks.' },

// ─── Paths ───────────────────────────────────────────────────────────────────────
  { path: 'paths.input_dir', menu: 'Paths', section: 'File System Paths', label: 'Input Directory', kind: 'text', description: 'Where extract/run look for source EPUBs.' },
  { path: 'paths.work_dir', menu: 'Paths', section: 'File System Paths', label: 'Work Directory', kind: 'text', description: 'Per-volume working directories (JP/EN/manifest.json/etc.) live under here.' },
  { path: 'paths.output_dir', menu: 'Paths', section: 'File System Paths', label: 'Output Directory', kind: 'text', description: 'Final assembled EPUBs are written here.' },
  { path: 'paths.prompt_dir', menu: 'Paths', section: 'File System Paths', label: 'Prompt Directory', kind: 'text', description: 'Base directory for the master translation prompt XML files.' },
  { path: 'paths.log_dir', menu: 'Paths', section: 'File System Paths', label: 'Log Directory', kind: 'text', description: 'Debug and cost logs are written here.' },

// ─── Prep ────────────────────────────────────────────────────────────────────────
  { path: 'prep.provider', menu: 'Prep', section: 'Provider', label: 'Provider', kind: 'enum', choices: PREP_PROVIDER_CHOICES, choiceLabels: PREP_PROVIDER_LABELS,
    description: 'DeepSeek runs the cached multi-turn context build, with unified and parallel recovery routes. OpenAI runs Responses / Batch. Google Gemini runs Interactions (chained) or single-batch generateContent with strict JSON Schema. Any other value is refused at run time.' },
  { path: 'prep.gemini.model', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Model', kind: 'enum', choices: GEMINI_MODEL_CHOICES, choiceLabels: GEMINI_MODEL_LABELS, description: 'Google Gemini model used for every prep block.' },
  { path: 'prep.gemini.api_key_env', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'API Key Variable', kind: 'text', description: 'Environment variable holding the Gemini API key (falls back to GOOGLE_API_KEY).' },
  { path: 'prep.gemini.prompt', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Prompt File', kind: 'text', description: 'Prep prompt whose DeepSeek-derived block schemas are reused verbatim.' },
  { path: 'prep.gemini.http_timeout_seconds', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Request Timeout', kind: 'integer', min: 1, description: 'HTTP timeout for Gemini prep API calls, in seconds.' },
  { path: 'prep.gemini.service_tier', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Service Tier', kind: 'enum', choices: GEMINI_TIER_CHOICES, description: 'standard | flex (Batch-rate, relaxed latency) | priority (~1.8× standard).' },
  { path: 'prep.gemini.response_mime_type', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Response MIME Type', kind: 'text', description: 'Forced output MIME type (normally application/json).' },
  { path: 'prep.gemini.strict_json_schema', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Strict JSON Schema', kind: 'boolean', description: 'Enforce the per-block json_xml_node JSON Schema (root tag pinned, additionalProperties: false). Off falls back to MIME-type-only JSON mode.' },
  { path: 'prep.gemini.max_attempts', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Maximum Attempts', kind: 'integer', min: 1, description: 'Maximum attempts per block in sync Interactions mode.' },
  { path: 'prep.gemini.resume_completed_blocks', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Resume Completed Blocks', kind: 'boolean', description: 'Reuse validated local JSON-node artifacts on restart.' },
  { path: 'prep.gemini.use_previous_interaction', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Chain Interactions', kind: 'boolean', description: 'Sync mode only: chain turns via previous_interaction_id so later blocks see earlier decisions over the implicit cache.' },
  { path: 'prep.gemini.generation.max_output_tokens', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Maximum Output Tokens', kind: 'integer', min: 1, description: 'Per-block output ceiling (thinking included; generateContent Batch clamps to 32K on Carbon/Argon).' },
  { path: 'prep.gemini.thinking.level', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Thinking Level', kind: 'enum', choices: GEMINI_THINKING_LEVEL_CHOICES, description: 'Reasoning depth for Gemini prep calls (rejected at startup if unsupported by the selected model).' },
  { path: 'prep.gemini.thinking.summaries', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Thinking Summaries', kind: 'enum', choices: GEMINI_SUMMARY_CHOICES, description: 'auto captures thought summaries under THINKING/prep/; none suppresses them.' },
  { path: 'prep.gemini.grounding.google_search', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Google Search Grounding', kind: 'boolean', description: 'Keep off by default: MetadataSearchChain already injects URL-locked search results into the system prompt.' },
  { path: 'prep.gemini.streaming.enabled', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Streaming', kind: 'boolean', description: 'Sync mode only: stream for connection liveness, then read back the stored interaction.' },
  { path: 'prep.gemini.long_decode.enabled', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Long Decode', kind: 'boolean', description: 'Sync mode only: enable background decoding past 64K (normally off since prep returns one block per call).' },
  { path: 'prep.gemini.batch.enabled', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Batch API', kind: 'boolean', description: 'Pack all 11 prep blocks into a single generateContent Batch job (half-price, 24h target); off uses the sequential Interactions chain.' },
  { path: 'prep.gemini.batch.completion_window', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Completion Window', kind: 'text', description: 'Gemini Batch completion window, normally 48h.' },
  { path: 'prep.gemini.batch.poll_seconds', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Poll Interval (seconds)', kind: 'integer', min: 0, description: 'Interval between Batch status checks.' },
  { path: 'prep.gemini.batch.max_wait_seconds', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Maximum Wait (seconds)', kind: 'integer', min: 0, description: 'Local polling deadline; accepted jobs remain in the ledger when it expires.' },
  { path: 'prep.gemini.batch.max_attempts', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Maximum Batch Attempts', kind: 'integer', min: 1, description: 'Maximum submissions including bounded retries for unresolved blocks.' },
  { path: 'prep.gemini.batch.inline_limit_bytes', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Inline Limit (bytes)', kind: 'integer', min: 1, description: 'Payload ceiling before switching from inline Batch submission to an uploaded JSONL file.' },
  { path: 'prep.gemini.batch.resume_completed_blocks', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Resume Batch Blocks', kind: 'boolean', description: 'Reuse validated local JSON-node artifacts on restart before submitting a new job.' },
  { path: 'prep.gemini.batch.persistence_file', menu: 'Prep', section: 'Gemini — Interactions & Batch', label: 'Batch Ledger Path', kind: 'text', description: 'Durable local record of accepted Gemini prep Batch jobs.' },
  { path: 'prep.openai.model', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Model', kind: 'enum', choices: OPENAI_MODEL_CHOICES, description: 'OpenAI Responses model used for every prep block.' },
  { path: 'prep.openai.endpoint', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Endpoint', kind: 'text', description: 'OpenAI Responses API base URL.' },
  { path: 'prep.openai.api_key_env', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'API Key Variable', kind: 'text', description: 'Environment variable holding the OpenAI API key.' },
  { path: 'prep.openai.prompt', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Prompt File', kind: 'text', description: 'Prep prompt whose DeepSeek-derived block schemas are reused verbatim.' },
  { path: 'prep.openai.generation.max_output_tokens', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Maximum Output Tokens', kind: 'integer', min: 1, description: 'Per-block Responses output ceiling.' },
  { path: 'prep.openai.reasoning.effort', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Reasoning Effort', kind: 'enum', choices: OPENAI_REASONING_EFFORT_CHOICES, description: 'Reasoning effort applied to each prep block.' },
  { path: 'prep.openai.batch.enabled', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Batch API', kind: 'boolean', description: 'Submit all active prep blocks as one durable OpenAI Batch job; off uses synchronous Responses calls.' },
  { path: 'prep.openai.batch.completion_window', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Completion Window', kind: 'text', description: 'OpenAI Batch completion window, normally 24h.' },
  { path: 'prep.openai.batch.poll_seconds', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Poll Interval (seconds)', kind: 'integer', min: 0, description: 'Interval between Batch status checks.' },
  { path: 'prep.openai.batch.max_wait_seconds', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Maximum Wait (seconds)', kind: 'integer', min: 0, description: 'Local polling deadline; accepted jobs remain in the ledger when it expires.' },
  { path: 'prep.openai.batch.max_attempts', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Maximum Batch Attempts', kind: 'integer', min: 1, description: 'Maximum submissions including bounded retries for unresolved blocks.' },
  { path: 'prep.openai.batch.resume_completed_blocks', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Resume Completed Blocks', kind: 'boolean', description: 'Reuse validated local JSON-node artifacts on restart.' },
  { path: 'prep.openai.batch.persistence_file', menu: 'Prep', section: 'OpenAI — Responses & Batch', label: 'Batch Ledger Path', kind: 'text', description: 'Durable local record of accepted OpenAI Batch jobs.' },
  { path: 'prep.model', menu: 'Prep', section: 'Context Build', label: 'Model', kind: 'enum', choices: MODEL_CHOICES, choiceLabels: MODEL_LABELS,
    description: 'Model for the single call that fills context.xml. Flash trades instruction-following for throughput — Pro is required for reliable 15-block structured output.' },
  { path: 'prep.endpoint', menu: 'Prep', section: 'Context Build', label: 'Endpoint', kind: 'enum', choices: ENDPOINT_CHOICES, choiceLabels: ENDPOINT_LABELS,
    description: 'The client only speaks the Anthropic SDK request format — leave this on Anthropic.' },
  { path: 'prep.api_key_env', menu: 'Prep', section: 'Context Build', label: 'API Key Variable', kind: 'text', description: 'Environment variable holding the DeepSeek API key for prep calls.' },
  { path: 'prep.prompt', menu: 'Prep', section: 'Context Build', label: 'Prompt File', kind: 'text', description: "Prep prompt XML that fills the Librarian's barebone context.xml." },
  { path: 'prep.max_output_tokens', menu: 'Prep', section: 'Context Build', label: 'Maximum Output Tokens', kind: 'integer', min: 1, description: "Output ceiling for the prep call's structured XML response." },
  { path: 'prep.http_timeout_seconds', menu: 'Prep', section: 'Context Build', label: 'Request Timeout', kind: 'integer', min: 1, description: 'HTTP timeout for the single prep API call, in seconds.' },
  { path: 'prep.bible_dir', menu: 'Prep', section: 'Context Build', label: 'Series Bible Directory', kind: 'text', description: 'Cross-volume series bibles live here; sequels load prior term_lock/voice data from here.' },
  { path: 'prep.parallel.enabled', menu: 'Prep', section: 'Context Build', label: 'Parallel Context Build', kind: 'boolean',
    description: 'Cache-warmed 14-call Pro+Flash fan-out (PARALLEL_PREP_GUIDE.md) instead of the single unified Pro call above. Falls back to the unified call on failure if fallback_to_unified stays on.' },
  { path: 'prep.multi_turn.enabled', menu: 'Prep', section: 'Context Build', label: 'Multi-turn Context Build', kind: 'boolean',
    description: 'One persisted, sequential DeepSeek conversation (same prefix-cache mechanism the translator uses) — one call per block, in placeholder order, each turn able to see every earlier block it already committed. Checked before Parallel Context Build; do not enable both at once. Falls back to the unified call on failure if fallback_to_unified stays on.' },
  { path: 'prep.thinking_log.enabled', menu: 'Prep', section: 'Thinking Log', label: 'Status', kind: 'boolean',
    description: 'Archive prep reasoning to disk. Reasoning tokens bill either way; this only controls the audit trail.' },
  { path: 'prep.thinking_log.output_dir', menu: 'Prep', section: 'Thinking Log', label: 'Output Directory', kind: 'text',
    description: "Subdirectory under the volume's work dir where prep thinking logs are written." },
  { path: 'prep.thinking_log.capture_reasoning', menu: 'Prep', section: 'Thinking Log', label: 'Capture Reasoning', kind: 'boolean',
    description: 'Persist reasoning per block for assembler validation and LPPM-style review.' },

// ─── Translation ─────────────────────────────────────────────────────────────────
  { path: 'translation.provider', menu: 'Translation', section: 'Provider', label: 'Provider', kind: 'enum', choices: PROVIDER_CHOICES, choiceLabels: PROVIDER_LABELS,
    description: 'Phase 2 translation provider. DeepSeek, Qwen, and OpenAI each own their client, prompt, conversation, and optimization modules.' },
  { path: 'translation.master_prompt', menu: 'Translation', section: 'Prompts', label: 'Primary Translation Prompt', kind: 'text',
    description: 'DeepSeek-route master prompt. Qwen and OpenAI read their own provider-specific prompt path.' },
  { path: 'translation.master_prompt_v2', menu: 'Translation', section: 'Prompts', label: 'Continuity Translation Prompt', kind: 'text',
    description: "Literacy-anchor variant, auto-selected for sequels whose context.xml carries prior_volume_anchors." },
  { path: 'translation.thinking_log.enabled', menu: 'Translation', section: 'Thinking Log', label: 'Status', kind: 'boolean',
    description: "Archive DeepSeek's reasoning_content per chapter to disk. Reasoning tokens are billed either way — this only controls whether the audit trail is saved." },
  { path: 'translation.thinking_log.output_dir', menu: 'Translation', section: 'Thinking Log', label: 'Output Directory', kind: 'text',
    description: "Subdirectory (under the volume's work dir) where thinking logs are written." },
  { path: 'translation.deepseek.model', menu: 'Translation', section: 'DeepSeek — Model & Connection', label: 'Model', kind: 'enum', choices: MODEL_CHOICES, choiceLabels: MODEL_LABELS,
    description: 'Phase 2 translation model. Flash (V4.1-1017) is ~3-4x cheaper than Pro; Pro is the production quality tier. Peak hours bill 2x.' },
  { path: 'translation.deepseek.endpoint', menu: 'Translation', section: 'DeepSeek — Model & Connection', label: 'Endpoint', kind: 'enum', choices: ENDPOINT_CHOICES, choiceLabels: ENDPOINT_LABELS,
    description: 'Same Anthropic-vs-OpenAI route choice as Prep, scoped to translation. The client only builds Anthropic-format requests.' },
  { path: 'translation.deepseek.api_key_env', menu: 'Translation', section: 'DeepSeek — Model & Connection', label: 'API Key Variable', kind: 'text', description: 'Environment variable holding the API key for translation calls.' },
  { path: 'translation.deepseek.http_timeout_seconds', menu: 'Translation', section: 'DeepSeek — Model & Connection', label: 'Request Timeout', kind: 'integer', min: 1,
    description: 'Per-call HTTP timeout, in seconds. Must cover the worst-case max-output chapter with thinking enabled.' },
  { path: 'translation.deepseek.generation.max_output_tokens', menu: 'Translation', section: 'DeepSeek — Generation', label: 'Maximum Output Tokens', kind: 'integer', min: 1,
    description: "Output ceiling per translation turn. 384K is DeepSeek V4's hard cap." },
  { path: 'translation.deepseek.generation.top_p', menu: 'Translation', section: 'DeepSeek — Generation', label: 'Sampling Nucleus (top_p)', kind: 'float', min: 0, max: 1,
    description: 'Nucleus sampling; higher = more creative. Temperature is omitted automatically when thinking is enabled — top_p still applies.' },
  { path: 'translation.deepseek.thinking.enabled', menu: 'Translation', section: 'DeepSeek — Thinking', label: 'Status', kind: 'boolean',
    description: "Master toggle for DeepSeek's chain-of-thought, sent as thinking.type. DeepSeek thinks by default, so off is sent explicitly. There is no token budget — DeepSeek ignores budget_tokens." },
  { path: 'translation.deepseek.thinking.effort', menu: 'Translation', section: 'DeepSeek — Thinking', label: 'Effort', kind: 'enum', choices: EFFORT_CHOICES,
    description: 'output_config.effort — the only reasoning-depth control DeepSeek honors. Sent only while thinking is on.' },
  { path: 'translation.deepseek.web_search.enabled', menu: 'Translation', section: 'DeepSeek — Web Search', label: 'Status', kind: 'boolean',
    description: 'Search & Fetch fact-check tool (DeepSeek-V4.1-Flash-1017 era), run server-side on the /anthropic endpoint. $0.75 per 1,000 successful searches. When on, the tool is declared on every chapter so the cached prefix stays stable; Require Chapter Signal only switches tool_choice.' },
  { path: 'translation.deepseek.web_search.type', menu: 'Translation', section: 'DeepSeek — Web Search', label: 'Tool Version', kind: 'text',
    description: 'web_search_20250305 is the only server-tool type DeepSeek documents.' },
  { path: 'translation.deepseek.web_search.max_uses', menu: 'Translation', section: 'DeepSeek — Web Search', label: 'Maximum Searches Per Request', kind: 'integer', min: 1,
    description: 'Per-request search cap. Attempts past it are rejected server-side (and not billed).' },
  { path: 'translation.deepseek.web_search.require_signal', menu: 'Translation', section: 'DeepSeek — Web Search', label: 'Require Chapter Signal', kind: 'boolean',
    description: 'Same chapter-risk gate as the Anthropic route (shared chapter_qualifies_for_tools). Off = search allowed on every chapter.' },
  { path: 'translation.deepseek.caching.enabled', menu: 'Translation', section: 'DeepSeek — Caching', label: 'Status', kind: 'boolean',
    description: "DeepSeek's automatic longest-stable-prefix caching. No cache_control markers needed — the system prompt + context.xml form the stable prefix." },
  { path: 'translation.deepseek.caching.cache_monitor.enabled', menu: 'Translation', section: 'DeepSeek — Caching — Cache Monitor', label: 'Status', kind: 'boolean',
    description: 'Track prefix stability and cache-hit ratio per chapter.' },
  { path: 'translation.deepseek.caching.cache_monitor.warn_threshold_cache_hit_ratio', menu: 'Translation', section: 'DeepSeek — Caching — Cache Monitor', label: 'Cache Warning Threshold', kind: 'float', min: 0, max: 1,
    description: 'Log a warning when the cache hit ratio drops below this fraction.' },
  { path: 'translation.deepseek.caching.thinking_analytics.enabled', menu: 'Translation', section: 'DeepSeek — Caching — Thinking Analytics', label: 'Status', kind: 'boolean',
    description: 'Track thinking-token count vs EPS intensity for cost/quality analytics.' },
  { path: 'translation.deepseek.conversation.enabled', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Status', kind: 'boolean',
    description: 'Persistent, append-only transcript across chapters for voice/plot continuity. Off = fully independent per-chapter translation.' },
  { path: 'translation.deepseek.conversation.recent_verbatim_chapters', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Recent Verbatim Chapters', kind: 'integer', min: 0,
    description: 'How many most-recent chapters are included full JP+EN verbatim each turn; older ones summarize into a checkpoint.' },
  { path: 'translation.deepseek.conversation.include_exact_jp_task', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Include Exact JP Source', kind: 'boolean',
    description: 'Include the exact JP source of recent chapters, not just EN output, so DeepSeek can cross-reference its own prior translations.' },
  { path: 'translation.deepseek.conversation.persistence_file', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Conversation Ledger Path', kind: 'text',
    description: "Path (under the volume's work dir) where the conversation transcript is persisted." },
  { path: 'translation.deepseek.conversation.checkpoint_trigger_ratio', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Checkpoint Trigger', kind: 'float', min: 0, max: 1,
    description: 'Fraction of the context window at which the paid checkpoint summarizer fires and resets the prefix cache.' },
  { path: 'translation.deepseek.conversation.checkpoint_max_output_tokens', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Checkpoint Maximum Output', kind: 'integer', min: 0,
    description: "Output ceiling for the checkpoint summarizer's own compressed continuity XML." },
  { path: 'translation.deepseek.conversation.checkpoint_stuck_guard_turns', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Checkpoint Stuck Guard', kind: 'integer', min: 0,
    description: 'Pause auto-checkpointing after this many consecutive checkpoint-triggering turns so the prefix cache can warm back up. 0 disables the guard.' },
  { path: 'translation.deepseek.conversation.soft_notice_ratio', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Soft Notice Threshold', kind: 'float', min: 0, max: 1,
    description: 'Lowest compaction-ladder rung: log a warning only, no mutation, no cost.' },
  { path: 'translation.deepseek.conversation.tool_snip_ratio', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Tool Trim Threshold', kind: 'float', min: 0, max: 1,
    description: 'Compaction-ladder rung: drop stale tool round-trips from turns outside the recent-verbatim window.' },
  { path: 'translation.deepseek.conversation.checkpoint_force_ratio', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Forced Checkpoint Threshold', kind: 'float', min: 0, max: 1,
    description: 'Highest compaction-ladder rung: override the stuck guard. Must stay strictly below 1.0.' },
  { path: 'translation.deepseek.conversation.fail_closed_on_checkpoint_error', menu: 'Translation', section: 'DeepSeek — Conversation', label: 'Fail Closed On Checkpoint Error', kind: 'boolean',
    description: 'If the checkpoint summarizer itself fails: on aborts the translation (safe), off continues without a checkpoint (risks context overflow).' },
  { path: 'translation.deepseek.optimizations.drdi.enabled', menu: 'Translation', section: 'DeepSeek — Optimizations — DRDI', label: 'Status', kind: 'boolean',
    description: 'Reasoning Directive Injection — EPS-band CoT scaffolding injected into the user turn, since DeepSeek ignores the Anthropic effort parameter natively.' },
  { path: 'translation.deepseek.optimizations.dovb.enabled', menu: 'Translation', section: 'DeepSeek — Optimizations — DOVB', label: 'Status', kind: 'boolean',
    description: 'Voice Block — explicit contraction/forbidden-vocab/register templates. Off = voice guidance comes only from context.xml and the master prompt.' },
  { path: 'translation.deepseek.optimizations.concurrent_chapters.enabled', menu: 'Translation', section: 'DeepSeek — Optimizations — Concurrent Chapters', label: 'Status', kind: 'boolean',
    description: 'Opt-in parallel chapter translation. Not wired into the default flow — conversation history is ordered/append-only and cannot be shared across concurrent chapters.' },
  { path: 'translation.deepseek.optimizations.concurrent_chapters.max_concurrent', menu: 'Translation', section: 'DeepSeek — Optimizations — Concurrent Chapters', label: 'Maximum Concurrent Chapters', kind: 'integer', min: 1,
    description: 'Parallel chapter cap. Forced to 1 in code regardless of this value — kept for a future safe implementation.' },
  { path: 'translation.deepseek.streaming.enabled', menu: 'Translation', section: 'DeepSeek — Streaming', label: 'Status', kind: 'boolean',
    description: 'Stream text/thinking deltas as they arrive instead of waiting for the full response.' },
  { path: 'translation.deepseek.post_processing.scene_break_formatting', menu: 'Translation', section: 'DeepSeek — Post-Processing', label: 'Scene-Break Formatting', kind: 'boolean',
    description: 'Normalize scene breaks (＊ ＊ ＊ → centered asterism, etc.) in translated output.' },
  { path: 'translation.deepseek.post_processing.cjk_cleanup', menu: 'Translation', section: 'DeepSeek — Post-Processing', label: 'CJK Cleanup', kind: 'boolean',
    description: 'Strip CJK artifact characters (fullwidth punctuation, ideographic spaces) that leak into EN output.' },
  { path: 'translation.deepseek.post_processing.salvage_reasoning_leaked_answer', menu: 'Translation', section: 'DeepSeek — Post-Processing', label: 'Recover Leaked Reasoning Answers', kind: 'boolean',
    description: 'Recover chapters DeepSeek accidentally emitted into reasoning_content instead of content — a known API edge case.' },
  { path: 'translation.deepseek.retry.max_retries', menu: 'Translation', section: 'DeepSeek — Retry', label: 'Maximum Retries', kind: 'integer', min: 0, description: 'Maximum retry attempts on a failed API call.' },
  { path: 'translation.deepseek.retry.base_delay_ms', menu: 'Translation', section: 'DeepSeek — Retry', label: 'Retry Base Delay (ms)', kind: 'integer', min: 0, description: 'Starting backoff delay between retries.' },
  { path: 'translation.deepseek.retry.max_delay_ms', menu: 'Translation', section: 'DeepSeek — Retry', label: 'Retry Maximum Delay (ms)', kind: 'integer', min: 0, description: 'Backoff delay ceiling.' },
  { path: 'translation.deepseek.retry.jitter_factor', menu: 'Translation', section: 'DeepSeek — Retry', label: 'Retry Jitter', kind: 'float', min: 0, max: 1, description: 'Random jitter fraction applied to each backoff delay, to avoid retry storms.' },
  { path: 'translation.deepseek.retry.max_529_retries', menu: 'Translation', section: 'DeepSeek — Retry', label: 'Maximum Overload Retries', kind: 'integer', min: 0, description: 'Separate, tighter retry cap specifically for 529 Overloaded responses.' },
  { path: 'translation.qwen.model', menu: 'Translation', section: 'Qwen — Model & Connection', label: 'Model', kind: 'enum', choices: QWEN_MODEL_CHOICES, choiceLabels: QWEN_MODEL_LABELS,
    description: 'Qwen Phase 2 model. Qwen 3.8 Max is the quality tier; Plus and Flash trade quality for throughput.' },
  { path: 'translation.qwen.endpoint', menu: 'Translation', section: 'Qwen — Model & Connection', label: 'Endpoint', kind: 'text',
    description: 'Qwen Anthropic-compatible Messages endpoint. Keep the base URL at /apps/anthropic; the SDK appends /v1/messages.' },
  { path: 'translation.qwen.api_key_env', menu: 'Translation', section: 'Qwen — Model & Connection', label: 'API Key Variable', kind: 'text',
    description: 'Environment variable holding the Qwen/DashScope API key.' },
  { path: 'translation.qwen.master_prompt', menu: 'Translation', section: 'Qwen — Model & Connection', label: 'Primary Translation Prompt', kind: 'text',
    description: 'Qwen-route master prompt, used when translation.provider is qwen. The general translation.master_prompt field is DeepSeek-only and never reaches this route.' },
  { path: 'translation.qwen.thinking.enabled', menu: 'Translation', section: 'Qwen — Thinking', label: 'Status', kind: 'boolean',
    description: 'Enable Qwen reasoning for translation turns. Partial-prefix continuation is unavailable while thinking is enabled.' },
  { path: 'translation.qwen.thinking.budget_tokens', menu: 'Translation', section: 'Qwen — Thinking', label: 'Thinking Token Budget', kind: 'integer', min: 0,
    description: 'Maximum Qwen reasoning tokens per turn.' },
  { path: 'translation.qwen.caching.enabled', menu: 'Translation', section: 'Qwen — Caching', label: 'Status', kind: 'boolean',
    description: 'Enable Qwen prompt caching behavior.' },
  { path: 'translation.qwen.caching.explicit', menu: 'Translation', section: 'Qwen — Caching', label: 'Explicit Cache Markers', kind: 'boolean',
    description: 'Place Qwen ephemeral cache markers on the stable system prompt. Cache validity is provider-controlled and short-lived.' },
  { path: 'translation.openai.model', menu: 'Translation', section: 'OpenAI — Model & Connection', label: 'Model', kind: 'enum', choices: OPENAI_MODEL_CHOICES,
    description: 'GPT-6 Responses model. Sol is the default; Luna is the operational fallback; Astra remains selectable.' },
  { path: 'translation.openai.endpoint', menu: 'Translation', section: 'OpenAI — Model & Connection', label: 'Endpoint', kind: 'text',
    description: 'Native OpenAI API base URL used by the Responses client.' },
  { path: 'translation.openai.api_key_env', menu: 'Translation', section: 'OpenAI — Model & Connection', label: 'API Key Variable', kind: 'text',
    description: 'Environment variable holding the OpenAI API key.' },
  { path: 'translation.openai.organization_env', menu: 'Translation', section: 'OpenAI — Model & Connection', label: 'Organization Variable', kind: 'text',
    description: 'Optional environment variable holding the OpenAI organization identifier.' },
  { path: 'translation.openai.project_env', menu: 'Translation', section: 'OpenAI — Model & Connection', label: 'Project Variable', kind: 'text',
    description: 'Optional environment variable holding the OpenAI project identifier.' },
  { path: 'translation.openai.http_timeout_seconds', menu: 'Translation', section: 'OpenAI — Model & Connection', label: 'Request Timeout', kind: 'integer', min: 1,
    description: 'Per-call Responses API timeout, in seconds.' },
  { path: 'translation.openai.master_prompt', menu: 'Translation', section: 'OpenAI — Model & Connection', label: 'Primary Translation Prompt', kind: 'text',
    description: 'Hybrid Markdown/XML prompt used only by the OpenAI Responses route.' },
  { path: 'translation.openai.fallback.enabled', menu: 'Translation', section: 'OpenAI — Fallback', label: 'Status', kind: 'boolean',
    description: 'Allow an eligible primary-model availability failure to use the configured GPT-6 fallback.' },
  { path: 'translation.openai.fallback.model', menu: 'Translation', section: 'OpenAI — Fallback', label: 'Fallback Model', kind: 'enum', choices: OPENAI_MODEL_CHOICES,
    description: 'GPT-6 model used after retryable primary access or transport failures.' },
  { path: 'translation.openai.fallback.master_prompt', menu: 'Translation', section: 'OpenAI — Fallback', label: 'Fallback Prompt', kind: 'text',
    description: 'Prompt path for the fallback profile; keep it pinned to the established translation contract.' },
  { path: 'translation.openai.fallback.allow_mixed_model_volume', menu: 'Translation', section: 'OpenAI — Fallback', label: 'Allow Mixed-Model Volume', kind: 'boolean',
    description: 'Permit automatic fallback after chapters from the primary model have already been committed.' },
  { path: 'translation.openai.fallback.resume_pending', menu: 'Translation', section: 'OpenAI — Fallback', label: 'Resume Pending Fallback', kind: 'boolean',
    description: 'Explicitly resume a volume recorded as fallback_pending using the fallback model.' },
  { path: 'translation.openai.routing.persistence_file', menu: 'Translation', section: 'OpenAI — Fallback', label: 'Route State Path', kind: 'text',
    description: 'Per-volume route decision ledger used to pin the selected model across restarts.' },
  { path: 'translation.openai.batch.enabled', menu: 'Translation', section: 'OpenAI — Batch', label: 'Batch Enabled', kind: 'boolean',
    description: 'Submit GPT-6 translation waves through Batch by default; disable for synchronous Responses calls.' },
  { path: 'translation.openai.batch.wave_size', menu: 'Translation', section: 'OpenAI — Batch', label: 'Wave Size', kind: 'integer', min: 1,
    description: 'Chapters submitted per frozen-prefix wave. Smaller waves preserve more chapter awareness; larger waves improve throughput.' },
  { path: 'translation.openai.batch.seed_chapters', menu: 'Translation', section: 'OpenAI — Batch', label: 'Seed Chapters', kind: 'integer', min: 0,
    description: 'Fresh-volume chapters committed before later waves are assembled, establishing continuity for the batch route.' },
  { path: 'translation.openai.batch.seed_via_batch', menu: 'Translation', section: 'OpenAI — Batch', label: 'Batch Seed', kind: 'boolean',
    description: 'Submit the continuity seed through Batch at the discounted rate instead of a synchronous call.' },
  { path: 'translation.openai.batch.poll_seconds', menu: 'Translation', section: 'OpenAI — Batch', label: 'Poll Interval (s)', kind: 'integer', min: 1,
    description: 'Seconds between Batch status checks.' },
  { path: 'translation.openai.batch.completion_window', menu: 'Translation', section: 'OpenAI — Batch', label: 'Completion Window', kind: 'text',
    description: 'OpenAI Batch completion window. The API currently supports 24h.' },
  { path: 'translation.openai.batch.persistence_file', menu: 'Translation', section: 'OpenAI — Batch', label: 'Batch Ledger Path', kind: 'text',
    description: 'Durable per-volume record of submitted Batch jobs used for restart recovery without duplicate billing.' },
  { path: 'translation.openai.generation.max_output_tokens', menu: 'Translation', section: 'OpenAI — Generation', label: 'Maximum Output Tokens', kind: 'integer', min: 1,
    description: 'Combined visible-output and reasoning token ceiling for one Responses turn.' },
  { path: 'translation.openai.generation.service_tier', menu: 'Translation', section: 'OpenAI — Generation', label: 'Service Tier', kind: 'text',
    description: 'Responses service tier passed directly to OpenAI.' },
  { path: 'translation.openai.generation.text.verbosity', menu: 'Translation', section: 'OpenAI — Generation', label: 'Text Verbosity', kind: 'enum', choices: OPENAI_VERBOSITY_CHOICES,
    description: 'Requested visible-output detail; high is the literary-translation default.' },
  { path: 'translation.openai.reasoning.mode', menu: 'Translation', section: 'OpenAI — Reasoning', label: 'Mode', kind: 'enum', choices: OPENAI_REASONING_MODE_CHOICES,
    description: 'Reasoning mode. Pro is the configured literary-translation default.' },
  { path: 'translation.openai.reasoning.effort', menu: 'Translation', section: 'OpenAI — Reasoning', label: 'Effort', kind: 'enum', choices: OPENAI_REASONING_EFFORT_CHOICES,
    description: 'Native Responses reasoning effort. XHigh is the configured literary-translation default.' },
  { path: 'translation.openai.reasoning.context', menu: 'Translation', section: 'OpenAI — Reasoning', label: 'Context Carryover', kind: 'enum', choices: OPENAI_REASONING_CONTEXT_CHOICES,
    description: 'Reasoning context retained across replayed Responses turns.' },
  { path: 'translation.openai.reasoning.include_encrypted_content', menu: 'Translation', section: 'OpenAI — Reasoning', label: 'Replay Encrypted Reasoning', kind: 'boolean',
    description: 'Request encrypted reasoning items so stateless local conversation replay remains valid.' },
  { path: 'translation.openai.caching.mode', menu: 'Translation', section: 'OpenAI — Caching', label: 'Cache Mode', kind: 'enum', choices: OPENAI_CACHE_MODE_CHOICES,
    description: 'Explicit places an OpenAI cache breakpoint; implicit uses the provider default; disabled omits cache options.' },
  { path: 'translation.openai.caching.ttl', menu: 'Translation', section: 'OpenAI — Caching', label: 'Cache TTL', kind: 'text',
    description: 'Explicit prompt-cache lifetime. GPT-6 Astra, Sol, and Luna support 30m.' },
  { path: 'translation.openai.caching.cache_monitor.enabled', menu: 'Translation', section: 'OpenAI — Caching — Cache Monitor', label: 'Status', kind: 'boolean',
    description: 'Track breakpoint health, total coverage, and cache economics across translation calls.' },
  { path: 'translation.openai.caching.cache_monitor.warn_threshold_breakpoint_success_rate', menu: 'Translation', section: 'OpenAI — Caching — Cache Monitor', label: 'Breakpoint Success Threshold', kind: 'float', min: 0, max: 1,
    description: 'Warn when too few repeat calls recover the fixed explicit breakpoint.' },
  { path: 'translation.openai.caching.cache_monitor.warn_threshold_prefix_recovery', menu: 'Translation', section: 'OpenAI — Caching — Cache Monitor', label: 'Prefix Recovery Threshold', kind: 'float', min: 0, max: 1,
    description: 'Warn when recovered fixed-prefix tokens fall below this weighted fraction.' },
  { path: 'translation.openai.caching.cache_monitor.min_repeat_calls_before_warning', menu: 'Translation', section: 'OpenAI — Caching — Cache Monitor', label: 'Minimum Repeat Calls', kind: 'integer', min: 1,
    description: 'Wait for this many eligible repeat calls before evaluating cache-health warnings.' },
  { path: 'translation.openai.streaming.enabled', menu: 'Translation', section: 'OpenAI — Streaming', label: 'Status', kind: 'boolean',
    description: 'Stream native Responses events rather than wait for the final response object.' },
  { path: 'translation.openai.conversation.enabled', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Status', kind: 'boolean',
    description: 'Persist a local replay ledger across chapters. Off makes each chapter independent.' },
  { path: 'translation.openai.conversation.store', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Store Remote Responses', kind: 'boolean',
    description: 'Allow OpenAI to retain remote response state. Off keeps the route fully local and replays complete output items.' },
  { path: 'translation.openai.conversation.persistence_file', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Conversation Ledger Path', kind: 'text',
    description: 'Path under the volume work directory for replay-safe Responses state.' },
  { path: 'translation.openai.conversation.recent_verbatim_chapters', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Recent Verbatim Chapters', kind: 'integer', min: 0,
    description: 'Number of most-recent chapter turns replayed in full before local compaction.' },
  { path: 'translation.openai.conversation.context_window', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Context Window', kind: 'integer', min: 1,
    description: 'Model context window used to calculate local replay pressure.' },
  { path: 'translation.openai.conversation.max_input_tokens', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Maximum Input Tokens', kind: 'integer', min: 1,
    description: 'Input ceiling used to compact local replay before the Responses API limit.' },
  { path: 'translation.openai.conversation.max_verbatim_chapters', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Maximum Verbatim Chapters', kind: 'integer', min: 1,
    description: 'Soft ceiling for the append-only replay window before a continuity summary fold.' },
  { path: 'translation.openai.conversation.verbatim_ceiling_ratio', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Verbatim Ceiling Pressure', kind: 'float', min: 0, max: 1,
    description: 'Context-pressure fraction required before the verbatim chapter ceiling folds older turns.' },
  { path: 'translation.openai.conversation.previous_chapter_tail_chars', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Predecessor Tail Characters', kind: 'integer', min: 0,
    description: 'Ending characters from a predecessor chapter supplied when the ledger only has a summary or a frozen batch wave cannot replay it.' },
  { path: 'translation.openai.conversation.summary_head_chars', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Summary Head Characters', kind: 'integer', min: 0,
    description: 'Opening characters retained for each folded chapter continuity entry.' },
  { path: 'translation.openai.conversation.summary_tail_chars', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Summary Tail Characters', kind: 'integer', min: 0,
    description: 'Ending characters retained for each folded chapter continuity entry.' },
  { path: 'translation.openai.conversation.soft_notice_ratio', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Soft Notice Threshold', kind: 'float', min: 0, max: 1,
    description: 'Replay-pressure fraction that logs only; no state is discarded.' },
  { path: 'translation.openai.conversation.compact_ratio', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Compaction Threshold', kind: 'float', min: 0, max: 1,
    description: 'Replay-pressure fraction that folds older visible chapter output into a local continuity summary.' },
  { path: 'translation.openai.conversation.hard_trim_ratio', menu: 'Translation', section: 'OpenAI — Conversation', label: 'Hard Trim Threshold', kind: 'float', min: 0, max: 1,
    description: 'Replay-pressure fraction that retains only the recent verbatim window after summarizing older chapters.' },
  { path: 'translation.openai.continuation.enabled', menu: 'Translation', section: 'OpenAI — Continuation', label: 'Status', kind: 'boolean',
    description: 'Continue a chapter when the Responses API reports an output-token incomplete state.' },
  { path: 'translation.openai.continuation.max_continuations', menu: 'Translation', section: 'OpenAI — Continuation', label: 'Maximum Continuations', kind: 'integer', min: 0,
    description: 'Maximum completion turns permitted after one chapter reaches its output limit.' },
  { path: 'translation.openai.retry.max_retries', menu: 'Translation', section: 'OpenAI — Retry', label: 'Maximum Retries', kind: 'integer', min: 0,
    description: 'Maximum retry attempts for transient OpenAI transport failures.' },
  { path: 'translation.openai.retry.base_delay_ms', menu: 'Translation', section: 'OpenAI — Retry', label: 'Retry Base Delay (ms)', kind: 'integer', min: 0,
    description: 'Initial exponential-backoff delay.' },
  { path: 'translation.openai.retry.max_delay_ms', menu: 'Translation', section: 'OpenAI — Retry', label: 'Retry Maximum Delay (ms)', kind: 'integer', min: 0,
    description: 'Maximum exponential-backoff delay.' },
  { path: 'translation.openai.retry.jitter_factor', menu: 'Translation', section: 'OpenAI — Retry', label: 'Retry Jitter', kind: 'float', min: 0, max: 1,
    description: 'Randomized backoff fraction that prevents retry stampedes.' },
  { path: 'translation.openai.retry.max_429_retries', menu: 'Translation', section: 'OpenAI — Retry', label: 'Maximum Rate-Limit Retries', kind: 'integer', min: 0,
    description: 'Tighter retry cap for HTTP 429 responses.' },
  { path: 'translation.openai.optimizations.eps_guidance', menu: 'Translation', section: 'OpenAI — Optimizations', label: 'EPS Guidance', kind: 'boolean',
    description: 'Inject the current chapter’s emotional-proximity guidance.' },
  { path: 'translation.openai.optimizations.voice_block', menu: 'Translation', section: 'OpenAI — Optimizations', label: 'Voice Block', kind: 'boolean',
    description: 'Inject only active-character voice fingerprints into the current translation turn.' },

  { path: 'translation.anthropic.model', menu: 'Translation', section: 'Anthropic — Model & Connection', label: 'Model', kind: 'enum', choices: ANTHROPIC_MODEL_CHOICES, choiceLabels: ANTHROPIC_MODEL_LABELS,
    description: 'Claude-5 family model. Scoped to claude-opus-5-6/sonnet-5-6/opus-5-5 (default)/sonnet-5-5/sonnet-5/opus-5/fable-5-1/fable-5-2/haiku-5-5 — all nine share one adaptive-thinking, 1M-context, 128K-output capability profile. Sonnet 5.5 turns thinking off via between_tools rather than "disabled", and always returns advisor advice encrypted. Fable 5.2 accepts only a Fable 5.2 / Mythos 5.2 advisor. Haiku 5.5 bills prompts over 100K tokens (cache included) at 5x. Opus 5.6 and Sonnet 5.6 cost the same as their 5.5 versions, always think, and always return advisor advice encrypted.' },
  { path: 'translation.anthropic.endpoint', menu: 'Translation', section: 'Anthropic — Model & Connection', label: 'Endpoint', kind: 'text',
    description: 'Anthropic Messages API base URL.' },
  { path: 'translation.anthropic.api_key_env', menu: 'Translation', section: 'Anthropic — Model & Connection', label: 'API Key Variable', kind: 'text',
    description: 'Environment variable holding the Anthropic API key.' },
  { path: 'translation.anthropic.anthropic_version', menu: 'Translation', section: 'Anthropic — Model & Connection', label: 'API Version', kind: 'text',
    description: 'Anthropic API version header sent with every request.' },
  { path: 'translation.anthropic.http_timeout_seconds', menu: 'Translation', section: 'Anthropic — Model & Connection', label: 'Request Timeout', kind: 'integer', min: 1,
    description: 'Per-call Messages API timeout, in seconds.' },
  { path: 'translation.anthropic.master_prompt', menu: 'Translation', section: 'Anthropic — Model & Connection', label: 'Primary Translation Prompt', kind: 'text',
    description: 'Hybrid Markdown/XML prompt used only by the Anthropic Messages route.' },
  { path: 'translation.anthropic.generation.max_output_tokens', menu: 'Translation', section: 'Anthropic — Generation', label: 'Maximum Output Tokens', kind: 'integer', min: 1,
    description: '128K is the shared output ceiling across all supported models, and thinking counts toward it even when not returned. temperature/top_p/top_k are never sent — non-default values are a hard 400 on every model this route supports.' },
  { path: 'translation.anthropic.thinking.enabled', menu: 'Translation', section: 'Anthropic — Thinking', label: 'Status', kind: 'boolean',
    description: 'Master toggle for adaptive thinking. claude-fable-5-1, claude-fable-5-2, claude-opus-5-5, claude-opus-5-6 and claude-sonnet-5-6 reject thinking:{type:"disabled"} outright (thinking is always on), so the client keeps it on for those models regardless of this setting — lower Effort instead.' },
  { path: 'translation.anthropic.thinking.display', menu: 'Translation', section: 'Anthropic — Thinking', label: 'Thinking Display', kind: 'enum', choices: ANTHROPIC_DISPLAY_CHOICES,
    description: 'Summarized returns readable thinking text into THINKING/*.md logs; omitted returns an empty thinking field for faster time-to-first-text-token. Billed identically either way.' },
  { path: 'translation.anthropic.thinking.effort', menu: 'Translation', section: 'Anthropic — Thinking', label: 'Effort', kind: 'enum', choices: ANTHROPIC_EFFORT_CHOICES,
    description: 'output_config.effort — steers adaptive-thinking depth and overall response thoroughness. Always sent explicitly. The API default is high, except medium on claude-opus-5-5, claude-opus-5-6, claude-sonnet-5-6 and claude-haiku-5-5 — Opus 5.5 also thinks more per turn than Opus 5 at the same level.' },
  { path: 'translation.anthropic.caching.enabled', menu: 'Translation', section: 'Anthropic — Caching', label: 'Status', kind: 'boolean',
    description: 'Place an ephemeral cache_control breakpoint on the system prompt.' },
  { path: 'translation.anthropic.caching.ttl', menu: 'Translation', section: 'Anthropic — Caching', label: 'Cache TTL', kind: 'enum', choices: ANTHROPIC_TTL_CHOICES,
    description: '5m is the default (1.25x write / 0.1x read pricing); 1h costs 2x on write but survives longer thinking-heavy sessions.' },
  { path: 'translation.anthropic.caching.cache_monitor.enabled', menu: 'Translation', section: 'Anthropic — Caching — Cache Monitor', label: 'Status', kind: 'boolean',
    description: 'Track prompt-cache reads across translation calls.' },
  { path: 'translation.anthropic.caching.cache_monitor.warn_threshold_cache_hit_ratio', menu: 'Translation', section: 'Anthropic — Caching — Cache Monitor', label: 'Cache Warning Threshold', kind: 'float', min: 0, max: 1,
    description: 'Log a warning when the accumulated cache hit ratio falls below this fraction.' },
  { path: 'translation.anthropic.telemetry.enabled', menu: 'Translation', section: 'Anthropic — Telemetry', label: 'Status', kind: 'boolean',
    description: 'Per-call token and cost accounting for the most expensive route in the project. Each call appends a row to the volume token log with fresh, cache-read and cache-write counts and the actual cost at today\'s rates. On by default.' },
  { path: 'translation.anthropic.telemetry.cache_quality', menu: 'Translation', section: 'Anthropic — Telemetry', label: 'Cache Quality Columns', kind: 'boolean',
    description: 'Adds breakpoint success rate, prefix recovery, cache coverage and net cache savings. Watch prefix recovery: a cache write costs 1.25x fresh input, so a prefix that keeps missing is more expensive than not caching at all. Synchronous path only — batch results belong to no session.' },
  { path: 'translation.anthropic.batch.enabled', menu: 'Translation', section: 'Anthropic — Batch', label: 'Status', kind: 'boolean',
    description: 'Opt-in: submit every pending chapter as one Message Batches job instead of translating sequentially. Never an automatic fallback from the synchronous path.' },
  { path: 'translation.anthropic.batch.wave_size', menu: 'Translation', section: 'Anthropic — Batch', label: 'Wave Size (chapters)', kind: 'integer', min: 1,
    description: 'Chapters per batch job. A batch submits every request before any runs, so chapters in the same wave cannot see each other — they share one frozen prefix of already-translated history. 1 gives the synchronous path\'s continuity at batch prices; a wave as large as the volume gives none.' },
  { path: 'translation.anthropic.batch.seed_chapters', menu: 'Translation', section: 'Anthropic — Batch', label: 'Seed Chapters', kind: 'integer', min: 0,
    description: 'Chapters translated synchronously before the first wave, so later waves inherit their decisions. Only spends on a fresh volume; a resumed one already has ledger history. 0 batches from the first chapter and accepts a blind opening wave.' },
  { path: 'translation.anthropic.batch.poll_seconds', menu: 'Translation', section: 'Anthropic — Batch', label: 'Poll Interval (seconds)', kind: 'integer', min: 1,
    description: 'How often the batch translator checks job status while waiting for results.' },
  { path: 'translation.anthropic.batch.completion_window', menu: 'Translation', section: 'Anthropic — Batch', label: 'Completion Window', kind: 'text',
    description: 'Anthropic Batch API completion-window setting.' },

  { path: 'translation.anthropic.advisor.enabled', menu: 'Translation', section: 'Anthropic — Proofreading Mode', label: 'Status', kind: 'boolean',
    description: 'On-the-fly cultural validation and proofreading: a second, higher-intelligence model the executor consults mid-generation on its own judgment of need — real-world reference checks (does a named subculture reference or public figure actually check out) and craft calls (name-form drift, locked-anchor collisions, em-dash/register discipline) in one consult. Eleven manual dry runs validated it with a claude-sonnet-5 executor; Opus 5.5 advising Opus 5.5 was live-confirmed 2026-09-24. Refused below Effort "high" (the backend fails fast there); a pairing outside the compatibility table saves with a warning instead — also toggled from the Dashboard with p.' },
  { path: 'translation.anthropic.advisor.model', menu: 'Translation', section: 'Anthropic — Proofreading Mode', label: 'Advisor Model', kind: 'enum', choices: ADVISOR_MODEL_CHOICES, choiceLabels: ADVISOR_MODEL_LABELS,
    description: 'Should be on the executor/advisor compatibility table for the Model chosen above — listed pairings cycle first. An unlisted pairing is saved and run with a warning (client.py logs it too); the API returns a 400 on the first request if Anthropic really rejects it. Opus 4.8 is listed only for a claude-sonnet-5 executor.' },
  { path: 'translation.anthropic.advisor.max_tokens', menu: 'Translation', section: 'Anthropic — Proofreading Mode', label: 'Advisor Output Ceiling', kind: 'integer', min: 1,
    description: 'Output ceiling for each advisor consult, not the executor turn itself. 24,000 is the validated default.' },
  { path: 'translation.anthropic.advisor.max_uses', menu: 'Translation', section: 'Anthropic — Proofreading Mode', label: 'Maximum Consults Per Request', kind: 'integer', min: 1,
    description: 'Per-request cap on advisor consults. The tool itself has no per-conversation cap.' },
  { path: 'translation.anthropic.advisor.max_pause_resumes', menu: 'Translation', section: 'Anthropic — Proofreading Mode', label: 'Maximum Pause Resumes', kind: 'integer', min: 0,
    description: 'A deep consult can end the turn early with stop_reason: pause_turn. This bounds how many times the unchanged assistant turn is resent (sync or Batch) before the chapter is left unfinished for manual re-run.' },
  { path: 'translation.anthropic.advisor.require_signal', menu: 'Translation', section: 'Anthropic — Proofreading Mode', label: 'Require Chapter Signal', kind: 'boolean',
    description: 'On: wires the advisor in only for a chapter carrying an actual risk signal (ambiguity, ateji, multi-speaker, voice-contrast, subculture reference) plus a WARM/HOT EPS band — the economical gate this session\'s evidence validated. Off restores "any WARM/HOT chapter," measured and rejected as uneconomical.' },
  { path: 'translation.anthropic.advisor.caching.enabled', menu: 'Translation', section: 'Anthropic — Proofreading Mode', label: 'Advisor Cache Reuse', kind: 'boolean',
    description: 'Off by default: Anthropic\'s own break-even sits around 3 advisor calls per conversation, and this route calls it 0-2 times per chapter.' },

  { path: 'translation.anthropic.web_search.enabled', menu: 'Translation', section: 'Anthropic — Web Search', label: 'Status', kind: 'boolean',
    description: 'Independent, non-beta tool a chapter can need alongside, instead of, or without the Proofreading Mode advisor (all four combinations validated in Run 9). Opt-in: its $10/1,000-search cost and query-level economy guardrail are unvalidated at the same standard the advisor cleared.' },
  { path: 'translation.anthropic.web_search.type', menu: 'Translation', section: 'Anthropic — Web Search', label: 'Tool Version', kind: 'text',
    description: 'web_search_20250305 is the validated version. Later versions add dynamic filtering via code execution — untested here.' },
  { path: 'translation.anthropic.web_search.max_uses', menu: 'Translation', section: 'Anthropic — Web Search', label: 'Maximum Searches Per Request', kind: 'integer', min: 1,
    description: 'Per-request search cap. 5 covered every real-world reference in a dense validated test chapter.' },
  { path: 'translation.anthropic.web_search.require_signal', menu: 'Translation', section: 'Anthropic — Web Search', label: 'Require Chapter Signal', kind: 'boolean',
    description: 'Same economical chapter-risk gate as the Proofreading Mode advisor above, applied independently.' },

  { path: 'translation.anthropic.streaming.enabled', menu: 'Translation', section: 'Anthropic — Streaming', label: 'Status', kind: 'boolean',
    description: 'Stream the Messages response rather than wait for the full response object.' },
  { path: 'translation.anthropic.conversation.enabled', menu: 'Translation', section: 'Anthropic — Conversation', label: 'Status', kind: 'boolean',
    description: 'Persist a local role:user/assistant message ledger across chapters. Off makes each chapter independent.' },
  { path: 'translation.anthropic.conversation.persistence_file', menu: 'Translation', section: 'Anthropic — Conversation', label: 'Conversation Ledger Path', kind: 'text',
    description: 'Path under the volume work directory for the persisted message ledger.' },
  { path: 'translation.anthropic.conversation.recent_verbatim_chapters', menu: 'Translation', section: 'Anthropic — Conversation', label: 'Recent Verbatim Chapters', kind: 'integer', min: 0,
    description: 'Number of most-recent chapter turns replayed in full before local compaction.' },
  { path: 'translation.anthropic.conversation.context_window', menu: 'Translation', section: 'Anthropic — Conversation', label: 'Context Window', kind: 'integer', min: 1,
    description: 'Model context window used to calculate local replay pressure.' },
  { path: 'translation.anthropic.conversation.soft_notice_ratio', menu: 'Translation', section: 'Anthropic — Conversation', label: 'Soft Notice Threshold', kind: 'float', min: 0, max: 1,
    description: 'Replay-pressure fraction that logs only; no state is discarded.' },
  { path: 'translation.anthropic.conversation.compact_ratio', menu: 'Translation', section: 'Anthropic — Conversation', label: 'Compaction Threshold', kind: 'float', min: 0, max: 1,
    description: 'Replay-pressure fraction that folds older visible chapter output into a local continuity summary.' },
  { path: 'translation.anthropic.conversation.hard_trim_ratio', menu: 'Translation', section: 'Anthropic — Conversation', label: 'Hard Trim Threshold', kind: 'float', min: 0, max: 1,
    description: 'Replay-pressure fraction that retains only the recent verbatim window after summarizing older chapters.' },
  { path: 'translation.anthropic.continuation.enabled', menu: 'Translation', section: 'Anthropic — Continuation', label: 'Status', kind: 'boolean',
    description: 'Continue a chapter when the Messages API stops at the output-token ceiling.' },
  { path: 'translation.anthropic.continuation.max_continuations', menu: 'Translation', section: 'Anthropic — Continuation', label: 'Maximum Continuations', kind: 'integer', min: 0,
    description: 'Maximum completion turns permitted after one chapter reaches its output limit.' },
  { path: 'translation.anthropic.retry.max_retries', menu: 'Translation', section: 'Anthropic — Retry', label: 'Maximum Retries', kind: 'integer', min: 0,
    description: 'Maximum retry attempts for transient Anthropic transport failures.' },
  { path: 'translation.anthropic.retry.base_delay_ms', menu: 'Translation', section: 'Anthropic — Retry', label: 'Retry Base Delay (ms)', kind: 'integer', min: 0,
    description: 'Initial exponential-backoff delay.' },
  { path: 'translation.anthropic.retry.max_delay_ms', menu: 'Translation', section: 'Anthropic — Retry', label: 'Retry Maximum Delay (ms)', kind: 'integer', min: 0,
    description: 'Maximum exponential-backoff delay.' },
  { path: 'translation.anthropic.retry.jitter_factor', menu: 'Translation', section: 'Anthropic — Retry', label: 'Retry Jitter', kind: 'float', min: 0, max: 1,
    description: 'Randomized backoff fraction that prevents retry stampedes.' },
  { path: 'translation.anthropic.retry.max_429_retries', menu: 'Translation', section: 'Anthropic — Retry', label: 'Maximum Rate-Limit Retries', kind: 'integer', min: 0,
    description: 'Tighter retry cap for HTTP 429 rate_limit_error responses.' },
  { path: 'translation.anthropic.retry.max_529_retries', menu: 'Translation', section: 'Anthropic — Retry', label: 'Maximum Overload Retries', kind: 'integer', min: 0,
    description: "Tighter retry cap for HTTP 529 overloaded_error responses — Anthropic's distinct transient-capacity signal." },
  { path: 'translation.anthropic.optimizations.eps_guidance', menu: 'Translation', section: 'Anthropic — Optimizations', label: 'EPS Guidance', kind: 'boolean',
    description: 'Inject the current chapter’s emotional-proximity guidance.' },
  { path: 'translation.gemini.model', menu: 'Translation', section: 'Gemini — Model & Connection', label: 'Model', kind: 'enum', choices: GEMINI_MODEL_CHOICES, choiceLabels: GEMINI_MODEL_LABELS,
    description: 'Gemini 4 Neon supersedes Argon: 1,048,576 tokens shared by input, thinking and output; 65,536 synchronous/batch output, up to the remaining window with Long Decode; implicit caching only. high thinking by default, with xhigh available. Sync uses Interactions; batch uses generateContent.' },
  { path: 'translation.gemini.api_key_env', menu: 'Translation', section: 'Gemini — Model & Connection', label: 'API Key Variable', kind: 'text',
    description: 'Environment variable holding the Gemini API key (GOOGLE_API_KEY is the fallback).' },
  { path: 'translation.gemini.http_timeout_seconds', menu: 'Translation', section: 'Gemini — Model & Connection', label: 'Request Timeout', kind: 'integer', min: 1,
    description: 'Per-request HTTP timeout in seconds.' },
  { path: 'translation.gemini.master_prompt', menu: 'Translation', section: 'Gemini — Model & Connection', label: 'Primary Translation Prompt', kind: 'text',
    description: 'XML system-instruction template following Google’s Gemini 3 prompt design guide.' },
  { path: 'translation.gemini.service_tier', menu: 'Translation', section: 'Gemini — Model & Connection', label: 'Service Tier', kind: 'enum', choices: GEMINI_TIER_CHOICES,
    description: 'standard; flex bills at the Batch rate with relaxed latency; priority bills ~1.8× Standard (exactly 1.8× on every Gemini 4 Argon column).' },
  { path: 'translation.gemini.generation.max_output_tokens', menu: 'Translation', section: 'Gemini — Generation', label: 'Maximum Output Tokens', kind: 'integer', min: 1024, max: 65536,
    description: 'Hard cutoff covering thinking AND output; clamped to 65,536 for foreground requests. Neon batch supports 65,536; Argon/Carbon batch is capped at 32,768. Use Long Decode for larger responses.' },
  { path: 'translation.gemini.thinking.level', menu: 'Translation', section: 'Gemini — Thinking', label: 'Thinking Level', kind: 'enum', choices: GEMINI_THINKING_LEVEL_CHOICES,
    description: 'Neon accepts low | medium | high (default) | xhigh. Argon/Carbon and 3.8 Flash/3.1 Pro accept low | medium | high. Only 3.6 Flash accepts minimal. Unsupported combinations are rejected at startup.' },
  { path: 'translation.gemini.thinking.summaries', menu: 'Translation', section: 'Gemini — Thinking', label: 'Thought Summaries', kind: 'enum', choices: GEMINI_SUMMARY_CHOICES,
    description: 'auto returns thought summaries for THINKING/*.md; none suppresses them (billing is unchanged).' },
  { path: 'translation.gemini.streaming.enabled', menu: 'Translation', section: 'Gemini — Streaming', label: 'Status', kind: 'boolean',
    description: 'Stream for connection liveness, then read the stored interaction back losslessly.' },
  { path: 'translation.gemini.conversation.enabled', menu: 'Translation', section: 'Gemini — Conversation', label: 'Status', kind: 'boolean',
    description: 'Chain chapters server-side with previous_interaction_id, backed by a local ledger for rebases.' },
  { path: 'translation.gemini.conversation.recent_verbatim_chapters', menu: 'Translation', section: 'Gemini — Conversation', label: 'Recent Verbatim Chapters', kind: 'integer', min: 1,
    description: 'Chapters kept verbatim when the ledger compacts (and replayed on a rebase or in batch).' },
  { path: 'translation.gemini.conversation.compact_ratio', menu: 'Translation', section: 'Gemini — Conversation', label: 'Compaction Threshold', kind: 'float', min: 0, max: 1,
    description: 'Context-window fraction at which older chapters fold into a summary and the chain rebases.' },
  // Gemini 4 sections. Visibility is gated per provider, not per model, so
  // each description says outright that it is inert elsewhere.
  { path: 'translation.gemini.long_context.enabled', menu: 'Translation', section: 'Gemini — Long Context (4 Neon / 4 Argon / 4 Carbon)', label: 'Status', kind: 'boolean',
    description: 'Budget the ledger against one window SHARED by input, thinking and output (window minus the output reservation). Inert on every model except gemini-4-neon, gemini-4-argon and gemini-4-carbon.' },
  { path: 'translation.gemini.long_context.context_window', menu: 'Translation', section: 'Gemini — Long Context (4 Neon / 4 Argon / 4 Carbon)', label: 'Context Window', kind: 'integer', min: 1, max: 1048576,
    description: 'Shared window in tokens; Neon, Argon and Carbon use 1,048,576. Overrides the conversation context window on these models.' },
  { path: 'translation.gemini.long_decode.enabled', menu: 'Translation', section: 'Gemini — Long Decode (4 Neon / 4 Argon / 4 Carbon)', label: 'Status', kind: 'boolean',
    description: 'Send background interactions whose server-managed continuation hops may exceed 65,536 tokens. Inert on every model except gemini-4-neon, gemini-4-argon and gemini-4-carbon.' },
  { path: 'translation.gemini.long_decode.max_output_tokens', menu: 'Translation', section: 'Gemini — Long Decode (4 Neon / 4 Argon / 4 Carbon)', label: 'Maximum Output Tokens', kind: 'integer', min: 65537, max: 1048576,
    description: 'Must exceed 65,536 or Long Decode stays off; clamped per request to the window minus input. Every token bills at the output rate and the model ignores length targets — keep it well short of the 1,048,576 ceiling.' },
  { path: 'translation.gemini.long_decode.poll_seconds', menu: 'Translation', section: 'Gemini — Long Decode (4 Neon / 4 Argon / 4 Carbon)', label: 'Poll Interval (seconds)', kind: 'integer', min: 1,
    description: 'Interval between interactions.get polls of a background decode.' },
  { path: 'translation.gemini.long_decode.max_wait_hours', menu: 'Translation', section: 'Gemini — Long Decode (4 Neon / 4 Argon / 4 Carbon)', label: 'Maximum Wait (hours)', kind: 'float', min: 0,
    description: 'Give up on a background decode after this long (config.yaml notes background interactions run up to 24h).' },
  { path: 'translation.gemini.long_decode.max_consecutive_poll_failures', menu: 'Translation', section: 'Gemini — Long Decode (4 Neon / 4 Argon / 4 Carbon)', label: 'Maximum Poll Failures', kind: 'integer', min: 1,
    description: 'Consecutive failed polls tolerated before the decode is abandoned.' },
  { path: 'translation.gemini.caching.enabled', menu: 'Translation', section: 'Gemini — Explicit Caching (Batch)', label: 'Status', kind: 'boolean',
    description: 'Put each batch wave’s shared prefix in one CachedContent when it pays. Sync uses implicit caching. Inert on Neon, Argon and Carbon: explicit caching is unsupported. Neon caches implicitly from 4,096 tokens; the conservative Argon/Carbon floor is 6,144 tokens.' },
  { path: 'translation.gemini.caching.mode', menu: 'Translation', section: 'Gemini — Explicit Caching (Batch)', label: 'Cache Mode', kind: 'enum', choices: GEMINI_CACHE_MODE_CHOICES,
    description: 'auto creates a cache only when estimated saving beats hourly storage cost by the break-even margin.' },
  { path: 'translation.gemini.caching.ttl_seconds', menu: 'Translation', section: 'Gemini — Explicit Caching (Batch)', label: 'Cache TTL (seconds)', kind: 'integer', min: 300,
    description: 'Initial TTL; extended while the job runs and deleted when the wave lands.' },
  { path: 'translation.gemini.batch.enabled', menu: 'Translation', section: 'Gemini — Batch', label: 'Status', kind: 'boolean',
    description: 'Translate through the generateContent Batch API in waves at 50% of Standard.' },
  { path: 'translation.gemini.batch.wave_size', menu: 'Translation', section: 'Gemini — Batch', label: 'Wave Size (chapters)', kind: 'integer', min: 1,
    description: '1 gives full sequential continuity at batch prices; larger trades continuity for throughput.' },
  { path: 'translation.gemini.batch.completion_window', menu: 'Translation', section: 'Gemini — Batch', label: 'Completion Window', kind: 'text',
    description: 'Poll ceiling. Google expires jobs at 48h (JOB_STATE_EXPIRED).' },
  { path: 'translation.gemini.continuation.retry_lower_thinking_on_empty', menu: 'Translation', section: 'Gemini — Continuation', label: 'Retry Lower Thinking On Empty', kind: 'boolean',
    description: 'If thinking consumes the whole output budget, retry once at the next lower thinking level.' },
  { path: 'translation.gemini.continuation.max_continuations', menu: 'Translation', section: 'Gemini — Continuation', label: 'Maximum Continuations', kind: 'integer', min: 0,
    description: 'Follow-up interactions chained onto an incomplete chapter.' },
  { path: 'translation.gemini.telemetry.enabled', menu: 'Translation', section: 'Gemini — Telemetry', label: 'Status', kind: 'boolean',
    description: 'Per-call token/cost rows (thinking billed as output; cache storage logged separately).' },
  { path: 'translation.anthropic.optimizations.voice_block', menu: 'Translation', section: 'Anthropic — Optimizations', label: 'Voice Block', kind: 'boolean',
    description: 'Inject only active-character voice fingerprints into the current translation turn.' },

// ─── Retry Model ────────────────────────────────────────────────────────────────
  { path: 'translation.retry_model.provider', menu: 'Retry Model', section: 'Retry Model', label: 'Provider', kind: 'enum', choices: ['deepseek'], choiceLabels: ['DeepSeek'],
    description: 'Dedicated provider for Workflows → Retry Refused Chapters; independent of the normal translation provider.' },
  { path: 'translation.retry_model.model', menu: 'Retry Model', section: 'Retry Model', label: 'Model', kind: 'enum', choices: MODEL_CHOICES, choiceLabels: MODEL_LABELS,
    description: 'DeepSeek model used only for explicit refused-chapter retries.' },
  { path: 'translation.retry_model.thinking.enabled', menu: 'Retry Model', section: 'Retry Model', label: 'Thinking', kind: 'boolean',
    description: 'Enable reasoning for the dedicated retry model.' },
  { path: 'translation.retry_model.thinking.effort', menu: 'Retry Model', section: 'Retry Model', label: 'Thinking Effort', kind: 'enum', choices: EFFORT_CHOICES,
    description: 'Reasoning effort for refused-chapter retries, independent of the main DeepSeek effort.' },

// ─── Builder ─────────────────────────────────────────────────────────────────────
  { path: 'builder.device_profile', menu: 'Builder', section: 'Device Profile', label: 'Target Device', kind: 'enum',
    choices: DEVICE_PROFILE_CHOICES, choiceLabels: DEVICE_PROFILE_LABELS,
    description: 'Default build target; overridable per run from the Build form. The XTEINK profiles fit art to the panel, convert it to grayscale and force baseline JPEG (progressive does not decode on those devices), and ship a stylesheet limited to the nine CSS properties the firmware implements.' },

  { path: 'builder.refused_chapter_policy', menu: 'Builder', section: 'Refused Chapters', label: 'Refused Chapter Policy', kind: 'enum',
    choices: ['skip', 'placeholder'], choiceLabels: ['Skip — leave it out of the book and TOC', 'Placeholder — keep its place with a "not translated" page'],
    description: 'What the build does with a chapter the model refused in prose. The refusal text is never packaged and the builder never falls back to the JP source. Retry from Workflows → Retry Refused Chapters.' },

  { path: 'builder.fonts.enabled', menu: 'Builder', section: 'Fonts', label: 'Status', kind: 'boolean', description: 'Nominally embeds CJK-coverage fonts. Currently inert: the font list in src/builder/config.py names four files that are not in this repository, and nothing calls the embedder.' },
  { path: 'builder.images.max_width_px', menu: 'Builder', section: 'Images', label: 'Maximum Width (px)', kind: 'integer', min: 1, description: 'Width ceiling for cover/kuchie/illustration art. Read by the Standard profile only — the XTEINK profiles derive their box from the panel instead.' },
  { path: 'builder.images.max_height_px', menu: 'Builder', section: 'Images', label: 'Maximum Height (px)', kind: 'integer', min: 1, description: 'Height ceiling for cover/kuchie/illustration art. Standard profile only.' },
  { path: 'builder.images.jpeg_quality', menu: 'Builder', section: 'Images', label: 'JPEG Quality', kind: 'integer', min: 1, max: 100, description: 'JPEG re-encode quality (1-100) for the Standard profile. The XTEINK profiles use 72, tuned for a panel that dithers to one bit anyway.' },

  { path: 'builder.xtc.enabled', menu: 'Builder', section: 'XTC Export', label: 'Status', kind: 'boolean',
    description: 'Opt-in CrossPoint-native export. Pages are pre-rendered bitmaps: roughly 10× the EPUB size and the reader permanently loses font and text-size control. Never runs unless requested, and a failed render never fails the build.' },
  { path: 'builder.xtc.format', menu: 'Builder', section: 'XTC Export', label: 'Container Format', kind: 'enum',
    choices: XTC_FORMAT_CHOICES, choiceLabels: XTC_FORMAT_LABELS,
    description: 'XTC is 1-bit and fast. XTCH carries 4 grey levels but doubles the file and costs 3× the refresh time on-device, since grayscale is a multi-pass trick on 1-bit hardware.' },
  { path: 'builder.xtc.converter_path', menu: 'Builder', section: 'XTC Export', label: 'Converter Path', kind: 'text',
    description: 'Checkout of github.com/bigbag/epub-to-xtc-converter, with npm install already run in its cli/ directory. Not vendored here — XTC pages must be typeset and rasterized, which is a job for CREngine, not for us.' },
  { path: 'builder.xtc.font_path', menu: 'Builder', section: 'XTC Export', label: 'Font Path', kind: 'text',
    description: 'Required TTF/OTF — rendering rasterizes text and this repository ships no fonts. Use a hinted face (Roboto, Tahoma, Verdana); hinting is what stays legible once the page is dithered to one bit.' },
  { path: 'builder.xtc.node_bin', menu: 'Builder', section: 'XTC Export', label: 'Node Binary', kind: 'text',
    description: "Blank finds 'node' on PATH. The converter needs Node 18 or newer." },
  { path: 'builder.xtc.timeout_seconds', menu: 'Builder', section: 'XTC Export', label: 'Timeout (seconds)', kind: 'integer', min: 60,
    description: 'Ceiling for one conversion. Rendering every page of a volume to a bitmap is minutes of work, not seconds.' },

// ─── Logging ─────────────────────────────────────────────────────────────────────
  { path: 'logging.level', menu: 'Logging', section: 'Logging', label: 'Log Level', kind: 'enum', choices: ['DEBUG', 'INFO', 'WARNING', 'ERROR'], description: 'Log verbosity for the whole pipeline.' },
  { path: 'logging.file', menu: 'Logging', section: 'Logging', label: 'Log File', kind: 'text', description: "Path to the pipeline's log file." },
  { path: 'logging.cost_tracking', menu: 'Logging', section: 'Logging', label: 'Cost Tracking', kind: 'boolean', description: 'Log per-chapter API cost (input/output/cache tokens → USD) alongside normal logging.' },

// ─── MCP ─────────────────────────────────────────────────────────────────────────
  { path: 'mcp_harness.persona.file', menu: 'MCP', section: 'Persona', label: 'Persona File', kind: 'text', description: 'Persona file prepended to every LLM system instruction the MCP server builds.' },
  { path: 'mcp_harness.persona.enabled', menu: 'MCP', section: 'Persona', label: 'Status', kind: 'boolean', description: 'Whether the persona file is actually prepended — the one knob here meant to be casually toggled.' },
  { path: 'mcp_harness.subagents.prep.enabled', menu: 'MCP', section: 'Subagents — Prep', label: 'Status', kind: 'boolean', description: "Whether the MCP harness's prep subagent is active." },
  { path: 'mcp_harness.subagents.prep.model', menu: 'MCP', section: 'Subagents — Prep', label: 'Model', kind: 'enum', choices: MODEL_CHOICES, choiceLabels: MODEL_LABELS, description: "Model used by the MCP harness's prep subagent." },
  { path: 'mcp_harness.subagents.prep.effort', menu: 'MCP', section: 'Subagents — Prep', label: 'Effort', kind: 'enum', choices: EFFORT_CHOICES, description: "Effort level for the MCP harness's prep subagent." },
  { path: 'mcp_harness.subagents.prep.max_output_tokens', menu: 'MCP', section: 'Subagents — Prep', label: 'Maximum Output Tokens', kind: 'integer', min: 1, description: "Output ceiling for the MCP harness's prep subagent." },
  { path: 'mcp_harness.subagents.translator.harness_managed', menu: 'MCP', section: 'Subagents — Translator', label: 'Harness Managed', kind: 'boolean',
    description: 'Off = DeepSeekClient owns translation.deepseek directly (current default). On = the harness would own it instead.' },
  { path: 'mcp_harness.subagents.qc.enabled', menu: 'MCP', section: 'Subagents — QC', label: 'Status', kind: 'boolean', description: "Whether the MCP harness's QC subagent is active. Filesystem-only — no LLM call regardless." },

// ─── Bible ───────────────────────────────────────────────────────────────────────
  { path: 'mcp_harness.subagents.bible_writer.enabled', menu: 'Bible', section: 'Writer', label: 'Status', kind: 'boolean', description: "Whether the MCP harness's bible-writer subagent is active. Filesystem-only — no LLM call regardless." },
];

export function unquoteYamlScalar(raw: string): string {
  if (raw.length >= 2 && raw.startsWith('"') && raw.endsWith('"')) return raw.slice(1, -1).replace(/\\"/g, '"').replace(/\\\\/g, '\\');
  if (raw.length >= 2 && raw.startsWith("'") && raw.endsWith("'")) return raw.slice(1, -1).replace(/''/g, "'");
  return raw;
}

function quoteYamlTextIfNeeded(value: string): string {
  const needsQuoting = value === '' || /^\s|\s$/.test(value) || /[:#{}[\],&*!|>'"%@`]/.test(value) || /^(true|false|null|~|yes|no)$/i.test(value) || /^-?\d+(\.\d+)?$/.test(value);
  if (!needsQuoting) return value;
  return `"${value.replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`;
}

export type ConfigInputResult = { ok: true; raw: string } | { ok: false; error: string };

// Only integer/float/text route through here — boolean/enum are toggled/
// cycled directly by the UI without ever entering a typed-edit mode.
export function validateConfigInput(spec: ConfigFieldSpec, text: string): ConfigInputResult {
  const trimmed = text.trim();
  if (spec.kind === 'integer') {
    if (!/^-?\d+$/.test(trimmed)) return { ok: false, error: 'Enter a whole number.' };
    const value = Number.parseInt(trimmed, 10);
    if (spec.min !== undefined && value < spec.min) return { ok: false, error: `Must be at least ${spec.min}.` };
    if (spec.max !== undefined && value > spec.max) return { ok: false, error: `Must be at most ${spec.max}.` };
    return { ok: true, raw: String(value) };
  }
  if (spec.kind === 'float') {
    if (!/^-?\d*\.?\d+$/.test(trimmed)) return { ok: false, error: 'Enter a number.' };
    const value = Number.parseFloat(trimmed);
    if (spec.min !== undefined && value < spec.min) return { ok: false, error: `Must be at least ${spec.min}.` };
    if (spec.max !== undefined && value > spec.max) return { ok: false, error: `Must be at most ${spec.max}.` };
    return { ok: true, raw: trimmed };
  }
  return { ok: true, raw: quoteYamlTextIfNeeded(text) };
}

export function formatConfigValue(spec: ConfigFieldSpec, rawValue: string): string {
  if (!rawValue) return '—';
  if (spec.kind === 'boolean') return rawValue === 'true' ? 'Enabled' : 'Disabled';
  if (spec.kind === 'enum' && spec.choiceLabels) { const index = (spec.choices ?? []).indexOf(rawValue); return spec.choiceLabels[index] ?? rawValue; }
  if (spec.kind === 'text') return unquoteYamlScalar(rawValue);
  return rawValue;
}

export type ConfigRenderLine =
  | { kind: 'menu'; label: string }
  | { kind: 'section'; label: string }
  | { kind: 'gap' }
  | { kind: 'field'; fieldIndex: number };

// Each field carries a top-level `menu` (Project, Prep, Translation, MCP, …)
// and a detail `section`. Menus render as submenu headers; sections and fields
// nest beneath the active menu. The Translation menu is gated by the Provider
// selector — the field list only ever contains the selected provider's
// settings, so only its sections render.
export function buildConfigRenderLines(fields: readonly { menu: string; section: string }[]): ConfigRenderLine[] {
  const lines: ConfigRenderLine[] = [];
  let lastMenu: string | null = null;
  let lastSection: string | null = null;
  fields.forEach((field, fieldIndex) => {
    if (field.menu !== lastMenu) {
      if (lastMenu !== null) lines.push({ kind: 'gap' });
      lines.push({ kind: 'menu', label: field.menu });
      lastMenu = field.menu;
      lastSection = null;
    }
    // A section that merely repeats its menu name (Project, Logging) is a
    // redundant sub-header — render those fields straight under the menu.
    if (field.section !== lastSection && field.section !== field.menu) {
      lines.push({ kind: 'section', label: field.section });
      lastSection = field.section;
    }
    lines.push({ kind: 'field', fieldIndex });
  });
  return lines;
}

// Reads the live translation.provider value from the loaded config fields.
export function activeProvider(fields: readonly { path: string; rawValue?: string }[]): string {
  const providerField = fields.find((field) => field.path === 'translation.provider');
  return (providerField?.rawValue ?? '').trim().toLowerCase();
}

// Reads the live prep.provider value from the loaded config fields.
export function activePrepProvider(fields: readonly { path: string; rawValue?: string }[]): string {
  const providerField = fields.find((field) => field.path === 'prep.provider');
  return (providerField?.rawValue ?? '').trim().toLowerCase();
}

const DEEPSEEK_PREP_PATHS = new Set([
  'prep.model',
  'prep.endpoint',
  'prep.api_key_env',
  'prep.prompt',
  'prep.max_output_tokens',
  'prep.http_timeout_seconds',
]);

// Keeps only the selected provider's settings; non-provider fields always stay.
// When `prepProvider` is passed, Prep provider-specific blocks swap dynamically
// between DeepSeek, OpenAI, and Google Gemini just like Translation does.
export function filterFieldsForProvider<T extends { path: string }>(
  fields: readonly T[],
  provider: string,
  prepProvider?: string,
): T[] {
  const selected = provider.trim().toLowerCase();
  const selectedPrep = prepProvider === undefined ? null : prepProvider.trim().toLowerCase();
  return fields.filter((field) => {
    if (field.path.startsWith('translation.deepseek.')) return selected === 'deepseek';
    if (field.path.startsWith('translation.qwen.')) return selected === 'qwen';
    if (field.path.startsWith('translation.openai.')) return selected === 'openai';
    if (field.path.startsWith('translation.anthropic.')) return selected === 'anthropic';
    if (field.path.startsWith('translation.gemini.')) return selected === 'gemini';
    if (selectedPrep !== null) {
      if (field.path.startsWith('prep.openai.')) return selectedPrep === 'openai';
      if (field.path.startsWith('prep.gemini.')) return selectedPrep === 'gemini';
      if (
        DEEPSEEK_PREP_PATHS.has(field.path)
        || field.path.startsWith('prep.parallel.')
        || field.path.startsWith('prep.multi_turn.')
      ) {
        return selectedPrep === 'deepseek';
      }
    }
    return true;
  });
}
