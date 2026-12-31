import { Box, Text } from 'ink';
import type { Preflight, PrepBiblePreflight, VolumeSummary } from '../core/types.js';
import { asVolumeId } from '../core/types.js';
import { effectiveRisk, previewCapability } from '../core/capabilities.js';
import { listChapters } from '../core/mtls.js';
import { riskColor } from './components.js';
import type { FormState } from './workspaceMachine.js';

function basename(value: string): string { return value.split(/[\\/]/).pop() ?? value; }

export function FormPanel({ form, activeVolume, preflight, epubs, recentVolumes, biblePreflight, selectedVolume }: { form: FormState; activeVolume: string | null; preflight: Preflight; epubs: readonly string[]; recentVolumes: readonly VolumeSummary[]; biblePreflight: PrepBiblePreflight | null; selectedVolume: VolumeSummary | null }) {
  const risk = effectiveRisk(form.spec, form.values); let preview = '(complete required fields to preview)'; try { preview = previewCapability(form.spec, form.values, preflight.python); } catch { /* validation gives the useful error */ }
  const chapters = activeVolume ? listChapters(asVolumeId(activeVolume)) : [];
  const isPrepForm = form.spec.id === 'prep' || form.spec.id === 'prep_volume' || form.spec.id === 'run';
  const createBibleEnabled = form.values.create_bible === true || form.values.create_bible_if_missing === true;
  const chosenTarget = form.spec.id === 'run'
    ? String(form.values.epub_path ?? '').trim()
    : String(form.values.volume_id ?? '').trim();
  const translatedVolumes = recentVolumes.filter((item) => item.translatedCount > 0);
  return <Box flexDirection="column" borderStyle="round" borderColor={risk === 'overwrite' ? 'red' : 'cyan'} paddingX={1}>
    <Text bold>{form.spec.label} <Text color={riskColor(risk)}>[{risk}]</Text></Text>
    <Text color="gray" wrap="truncate-end">{form.spec.detail}</Text>
    {form.spec.fields.map((field, index) => <Box key={field.key} flexDirection="column"><Text inverse={form.cursor === index && !form.biblePrompt} color={form.cursor === index && !form.biblePrompt ? 'cyan' : 'white'}>{' '}{field.label}: <Text color="yellow">{field.kind === 'epub' && form.values[field.key] ? basename(String(form.values[field.key])) : String(form.values[field.key] ?? '') || '—'}</Text>{field.required ? ' *' : ''}</Text>{form.cursor === index && !form.biblePrompt && field.kind === 'chapter-list' && chapters.length > 0 ? <Text color="gray">  JP: {chapters.join(', ')} · press a for all, or type comma-separated IDs</Text> : null}{form.cursor === index && !form.biblePrompt && field.kind === 'epub' ? <Text color="gray">  raw/: {epubs.length ? epubs.map(basename).join(', ') : '(empty — drop an EPUB in raw/)'} · Space/Enter cycles, or type a path</Text> : null}{form.cursor === index && !form.biblePrompt && field.kind === 'volume' ? <Text color="gray">  recent: {recentVolumes.length ? recentVolumes.map((volume) => volume.id).join(', ') : '(none yet — run extract first)'} · Space/Enter cycles the 10 latest, or type any volume ID</Text> : null}{form.cursor === index && !form.biblePrompt && field.key === 'prequel_volumes' ? <Text color="gray" wrap="truncate-end">  translated in work/: {translatedVolumes.length ? translatedVolumes.slice(0, 4).map((v) => v.id).join(', ') : '(none)'} · leave blank to auto-detect matching prequel(s)</Text> : null}</Box>)}
    {isPrepForm && chosenTarget ? <Box flexDirection="column" marginTop={1} borderStyle="single" borderColor={biblePreflight?.matchedBible || selectedVolume?.bible?.confirmedLoaded ? 'green' : biblePreflight && biblePreflight.prequels.length > 0 ? 'yellow' : 'gray'} paddingX={1}>
      <Text bold>Prep Series Bible Status</Text>
      {form.spec.id !== 'run' && selectedVolume?.bible?.confirmedLoaded ? <Text color="green" wrap="wrap">  Loaded on book:   Confirmed — {selectedVolume.bible.label}</Text> : null}
      {biblePreflight?.matchedBible ? <Text color="green" wrap="wrap">  Target for prep:  Confirmed match — {biblePreflight.matchedBible.label}</Text> : biblePreflight && biblePreflight.prequels.length > 0 ? <Box flexDirection="column">
        <Text color="yellow" wrap="wrap">  Target for prep:  Not found in bibles/ · prequel on disk: {biblePreflight.prequels.map((item) => `${item.volumeNumber !== null ? `Vol.${item.volumeNumber} ` : ''}${item.title} (${item.enChapterCount} EN ch.)`).join(', ')}</Text>
        {createBibleEnabled ? <Text color="cyan" wrap="wrap">  Bible generator:  Will create {biblePreflight.previewNewBibleLabel ?? 'new bible'} by binding {biblePreflight.totalPrequelEnChapters} translated prequel chapter(s)</Text> : <Text color="gray" wrap="wrap">  Bible generator:  Optional — toggle &quot;Create new bible&quot; above, or confirm when prompted on launch</Text>}
      </Box> : <Text color="gray" wrap="wrap">  Target for prep:  None found in bibles/ (standalone / Vol. 1 — or enter Prequel volume ID override above to bind a prequel)</Text>}
    </Box> : null}
    <Text color="gray" wrap="truncate-end">review: {preview}</Text>
    {form.issues.map((issue) => <Text key={issue} color="red">! {issue}</Text>)}
    {form.biblePrompt && biblePreflight ? <Box flexDirection="column" borderStyle="single" borderColor="yellow" paddingX={1} marginTop={1}>
      <Text bold color="yellow">No series bible exists for this book — create one from on-disk prequel?</Text>
      {biblePreflight.prequels.map((item) => <Text key={item.volumeId} color="white" wrap="truncate-end">  • {item.volumeNumber !== null ? `Vol.${item.volumeNumber}: ` : ''}{item.title} ({item.enChapterCount} translated EN chapters)</Text>)}
      {biblePreflight.previewNewBibleLabel ? <Text color="cyan" wrap="truncate-end">  Target bible key: {biblePreflight.previewNewBibleLabel}</Text> : null}
      <Text inverse={form.biblePrompt === 'create'} color={form.biblePrompt === 'create' ? 'green' : 'white'}>{' '}{form.biblePrompt === 'create' ? '▸' : ' '} [y] Create new bible (bind {biblePreflight.totalPrequelEnChapters} prequel EN chapters) &amp; run Prep{' '}</Text>
      <Text inverse={form.biblePrompt === 'skip'} color={form.biblePrompt === 'skip' ? 'yellow' : 'white'}>{' '}{form.biblePrompt === 'skip' ? '▸' : ' '} [n] Skip bible creation — run Prep without a series bible{' '}</Text>
      <Text color="gray">Up/Down or Space selects · Enter confirms · y create · n skip · Esc back to form</Text>
    </Box> : <>
      <Text inverse={form.cursor === form.spec.fields.length} color={risk === 'overwrite' ? 'red' : 'green'}>{' '}▶ {form.confirmation === 0 ? 'Review and confirm' : form.confirmation === 1 ? risk === 'overwrite' ? 'Press Enter for overwrite warning' : 'Press Enter to launch' : 'Press Enter to acknowledge overwrite'}{' '}</Text>
      <Text color="gray">Up/Down fields · type to edit · Space toggles booleans · Enter advances · Esc closes</Text>
    </>}
  </Box>;
}
