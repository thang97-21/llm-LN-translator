export type PhaseStatusValue = 'pending' | 'running' | 'completed' | 'reviewed' | 'built' | 'failed' | 'unknown';

// Branded identifiers. A VolumeId is not interchangeable with a ChapterRef
// or a PhaseName, even though all three are strings at runtime — the brand
// makes a transposed argument a compile error, not a silent "volume not
// found" at render time. Construction goes through the `as*` casts at the
// IO boundary (filesystem reads, form input); everywhere else, the brand
// is carried, never re-asserted.
declare const volumeIdBrand: unique symbol;
export type VolumeId = string & { readonly [volumeIdBrand]: 'VolumeId' };
declare const chapterRefBrand: unique symbol;
export type ChapterRef = string & { readonly [chapterRefBrand]: 'ChapterRef' };

export const asVolumeId = (value: string): VolumeId => value as VolumeId;
export const asChapterRef = (value: string): ChapterRef => value as ChapterRef;

export type PhaseStatus = { key: string; label: string; status: PhaseStatusValue };

export type VolumeBibleStatus = {
  confirmedLoaded: boolean;
  bibleId: string;
  bibleHash: string;
  titleEn: string;
  label: string;
  createdDuringPrep?: boolean;
};

export type PrequelCandidate = {
  volumeId: VolumeId;
  title: string;
  volumeNumber: number | null;
  enChapterCount: number;
  jpChapterCount: number;
};

export type PrepBiblePreflight = {
  matchedBible: VolumeBibleStatus | null;
  prequels: readonly PrequelCandidate[];
  totalPrequelEnChapters: number;
  previewNewBibleLabel: string | null;
};

export type VolumeSummary = {
  id: VolumeId;
  title: string;
  author: string;
  publisher: string;
  series: string;
  hasEnTitle: boolean;
  updatedAt: number;
  chapterCount: number;
  translatedCount: number;
  phases: PhaseStatus[];
  bible: VolumeBibleStatus | null;
  // Present when manifest.json is missing entirely OR failed boundary
  // validation — either way the entry is degraded (zeros everywhere) and
  // this carries the reason (missing-file notice, or the parse failure).
  manifestError?: string;
};

export type ChapterLog = {
  chapterId: ChapterRef;
  inputTokens: number;
  outputTokens: number;
  success: boolean;
  error: string | null;
  passed: boolean | null;
  aiIsmCount: number | null;
};

export type VolumeDetail = {
  id: VolumeId;
  loaded: boolean;
  jpChapters: number;
  enChapters: number;
  enWords: number;
  qcReports: number;
  totalInputTokens: number;
  totalOutputTokens: number;
  successCount: number;
  failCount: number;
  aiIsmTotal: number;
  lastError: string | null;
  logChapters: ChapterLog[];
};

export type ConfigLine =
  | { kind: 'gap' }
  | { kind: 'group'; depth: number; label: string }
  | { kind: 'value'; depth: number; label: string; value: string; boolState: 'on' | 'off' | null };

export type SortMode = 'recent' | 'series' | 'progress';
export type CapabilityRisk = 'read' | 'write' | 'paid' | 'overwrite';
export type FieldKind =
  | 'volume'
  | 'epub'
  | 'chapter-list'
  | 'project-path'
  | 'text'
  | 'multiline'
  | 'integer'
  | 'boolean'
  | 'enum'
  | 'string-list'
  | 'json-object'
  | 'json-array';

export type FieldSpec = {
  key: string;
  label: string;
  kind: FieldKind;
  required?: boolean;
  description?: string;
  defaultValue?: string | boolean;
  choices?: readonly string[];
  cliFlag?: string;
  positional?: boolean;
  min?: number;
  projectScoped?: boolean;
};

export type CliRoute = { transport: 'cli'; command: string };
export type McpRoute = { transport: 'mcp'; tool: string };
export type LocalRoute = { transport: 'local'; view: 'dashboard' | 'volumes' | 'diagnostics' };
export type CapabilityRoute = CliRoute | McpRoute | LocalRoute;

export type CapabilitySpec = {
  id: string;
  label: string;
  detail: string;
  group: string;
  route: CapabilityRoute;
  fields: readonly FieldSpec[];
  risk: CapabilityRisk;
  available?: boolean;
  unavailableReason?: string;
};

export type FormValues = Record<string, string | boolean>;
export type ValidationIssue = { field?: string; message: string };

export type ConsoleSeverity = 'info' | 'warning' | 'error' | 'success';
export type ConsoleSource = 'cli' | 'mcp' | 'system';
export type ConsoleEntry = {
  id: number;
  timestamp: number;
  source: ConsoleSource;
  severity: ConsoleSeverity;
  stage: string;
  text: string;
};
export type ConsoleMode = 'follow' | 'browse' | 'input';
export type ConsoleState = { entries: readonly ConsoleEntry[]; mode: ConsoleMode; offset: number; unseen: number };

export type RunStatus = 'running' | 'done' | 'failed' | 'cancelled';
export type RunState = {
  capability: CapabilitySpec;
  preview: string;
  status: RunStatus;
  exitCode: number | null;
  console: ConsoleState;
};

export type RunHandle = { cancel: () => void; write: (data: string) => void };
export type PreflightStatus = 'ready' | 'missing' | 'checking';
export type Preflight = {
  python: string;
  pythonStatus: PreflightStatus;
  importsStatus: PreflightStatus;
  mcpStatus: PreflightStatus;
  apiKeyPresent: boolean;
  repairCommand: string;
  detail: string;
};
