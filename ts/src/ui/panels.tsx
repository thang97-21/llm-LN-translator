import { Box, Text } from 'ink';
import { memo, useMemo } from 'react';
import type { CapabilitySpec, Preflight, VolumeSummary } from '../core/types.js';
import { fuzzyMatch, loadVolumeDetail } from '../core/mtls.js';
import { Badge, PhaseStrip, ProgressBar, riskColor, toneColor } from './components.js';
import { layoutForColumns } from './layout.js';
import { NAV } from './workspaceMachine.js';

// Narrowed to the two primitive fields actually read (activeVolume, navIndex)
// and wrapped in memo: `workspace` itself gets a new object identity on
// nearly every dispatch (search keystrokes, console log chunks, form edits),
// so passing it whole would re-render Header/Navigation on all of that too.
export const Header = memo(function Header({
  activeVolume,
  activeBibleLabel,
  activeBibleConfirmed,
  activePrequelEnChapters,
  preflight,
  columns,
  compact,
}: {
  activeVolume: string | null;
  activeBibleLabel: string | null;
  activeBibleConfirmed: boolean;
  activePrequelEnChapters: number;
  preflight: Preflight;
  columns: number;
  compact?: boolean;
}) {
  const active = activeVolume ?? 'none';
  const status = <Text wrap="truncate-end">volume: <Text color={toneColor(activeVolume ? 'good' : 'warn')}>{active}</Text> · python <Badge label={preflight.pythonStatus} color={toneColor(preflight.pythonStatus === 'ready' ? 'good' : 'bad')} /> · MCP <Badge label={preflight.mcpStatus} color={toneColor(preflight.mcpStatus === 'ready' ? 'good' : preflight.mcpStatus === 'checking' ? 'warn' : 'bad')} /> · API key <Badge label={preflight.apiKeyPresent ? 'present' : 'missing'} color={toneColor(preflight.apiKeyPresent ? 'good' : 'warn')} /></Text>;
  const bibleLine = activeBibleConfirmed && activeBibleLabel
    ? <Text wrap="truncate-end">prep bible: <Text color="green">Confirmed loaded — {activeBibleLabel}</Text></Text>
    : activeBibleLabel
      ? <Text wrap="truncate-end">prep bible: <Text color="cyan">Matched in bibles/ — {activeBibleLabel}</Text><Text color="gray"> (run Prep to load)</Text></Text>
      : activePrequelEnChapters > 0
        ? <Text wrap="truncate-end">prep bible: <Text color="yellow">Not created yet · prequel on disk ({activePrequelEnChapters} EN ch.)</Text><Text color="gray"> · press b to create &amp; prep</Text></Text>
        : <Text wrap="truncate-end">prep bible: <Text color="gray">{activeVolume ? 'None loaded (standalone / Vol. 1)' : 'no active volume'}</Text></Text>;
  // The Console screen only ever shows the console — chrome rows saved
  // here give more lines of scrollback visible without touching ConsolePanel.
  if (compact) return status;
  return <Box flexDirection="column" borderStyle="round" borderColor="cyan" paddingX={1}>
    <Box justifyContent="space-between"><Text bold color="cyan">LLM Translator · Operator Console</Text><Text color="gray">{layoutForColumns(columns)}</Text></Box>
    {status}
    {bibleLine}
  </Box>;
});

export const Navigation = memo(function Navigation({ navIndex }: { navIndex: number }) { return <Box flexDirection="column" borderStyle="round" borderColor="gray" paddingX={1} width={22}>{NAV.map((item, index) => <Text key={item.id} inverse={navIndex === index} color={toneColor(navIndex === index ? 'active' : 'plain')}>{' '}{item.label}{' '}</Text>)}</Box>; });

export function CapabilityList({ items, index, query }: { items: readonly CapabilitySpec[]; index: number; query: string }) {
  const visible = items.filter((item) => fuzzyMatch(query, `${item.group} ${item.label} ${item.detail}`));
  return <Box flexDirection="column"><Text bold>{visible.length === 1 ? '1 capability' : `${visible.length} capabilities`}{query ? <Text color={toneColor('active')}> · search: {query}</Text> : null}</Text>{visible.length ? visible.map((item, position) => <Box key={item.id} flexDirection="column"><Text inverse={position === index} color={position === index ? toneColor('active') : item.available === false ? toneColor('neutral') : toneColor('plain')}>{' '}{item.label} <Text color={riskColor(item.risk)}>[{item.risk}]</Text>{' '}</Text>{position === index && <Text color="gray" wrap="truncate-end">  {item.group}: {item.detail}{item.unavailableReason ? ` — ${item.unavailableReason}` : ''}</Text>}</Box>) : <Text color={toneColor('warn')}>Nothing matches.</Text>}</Box>;
}

export function Inspector({ volume }: { volume: VolumeSummary | null }) {
  // Keyed on id+updatedAt, not the volume object itself: refresh() rebuilds
  // the whole volumes array (new object identity) on every directory-watcher
  // poll tick regardless of whether this volume actually changed, so identity
  // would defeat the memo. updatedAt is the manifest's mtime, so EN chapter
  // counts here can lag a running translation until the manifest itself
  // updates — an accepted tradeoff for not re-reading every chapter file off
  // disk on every console line and keystroke while this panel is visible.
  const detail = useMemo(() => (volume ? loadVolumeDetail(volume.id) : null), [volume?.id, volume?.updatedAt]);
  if (!volume || !detail) return <Box borderStyle="round" borderColor="gray" paddingX={1}><Text color="gray">Select a volume to inspect it.</Text></Box>;
  const prepCompleted = volume.phases.some((phase) => phase.key === 'prep' && phase.status === 'completed');
  return <Box flexDirection="column" borderStyle="round" borderColor="gray" paddingX={1}><Text bold wrap="truncate-end">{volume.title}</Text><Text color="gray" wrap="truncate-end">{volume.author} · {volume.publisher}</Text><Text color="gray" wrap="truncate-end">{volume.series}</Text><ProgressBar value={volume.translatedCount} total={volume.chapterCount} /><PhaseStrip phases={volume.phases} />{volume.bible?.confirmedLoaded ? <Box flexDirection="column"><Text color="green" bold>Bible ✓ Confirmed loaded</Text><Text color="green" wrap="wrap">{volume.bible.label}</Text></Box> : prepCompleted ? <Text color="gray">Bible: none loaded</Text> : null}<Text color="gray">JP {detail.jpChapters} · EN {detail.enChapters} · QC {detail.qcReports}</Text>{volume.manifestError ? <Text color="yellow" wrap="truncate-end">! {volume.manifestError}</Text> : null}{detail.lastError ? <Text color="red" wrap="truncate-end">{detail.lastError}</Text> : null}</Box>;
}
