import { createHash } from 'node:crypto';
import { closeSync, existsSync, openSync, readFileSync, readSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { resolveVolumeIdentity } from './volumeIdentity.js';
import { asVolumeId } from './types.js';
import type { PrequelCandidate, PrepBiblePreflight, VolumeBibleStatus } from './types.js';

const CONTEXT_HEAD_BYTES = 16_384;
const OPF_HEAD_BYTES = 16_384;
const CONTAINER_HEAD_BYTES = 8_192;

const EDITION_TAG_RE = /[【［\[][^】］\]]*(?:特典|特別版|電子|限定)[^】］\]]*[】］\]]/g;
const LABEL_TAG_RE = /[(（][^)）]*文庫[^)）]*[)）]/g;
const VOLUME_MARKER_RE = /^(.+?)[\s\u3000]*(?:第?([0-9０-９]{1,2})巻?|([①-⑳]|[Ⅰ-Ⅻ]))(?:[\s\u3000～〜~].*)?$/;
const VOL_DIR_SUFFIX_RE = /_[0-9]{8}_[0-9a-fA-F]{4,10}$/;
const LEADING_DATE_PREFIX_RE = /^\d{1,2}\s*-\s*_?\d{1,2}(?:[_\s]+|(?=[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]))/u;
const MD_TABLE_EN_TITLE_RE = /\|\s*\*\*Title\s*\(EN[^)]*\)\*\*\s*\|\s*([^|\r\n]+?)\s*\|/i;
const MD_HEADING_EN_TITLE_RE = /^#\s+Series Bible\s+[—–-]\s+.+?\(([^)\r\n]+)\)\s*$/m;

const CIRCLED_NUMBERS: Readonly<Record<string, number>> = {
  '①': 1, '②': 2, '③': 3, '④': 4, '⑤': 5, '⑥': 6, '⑦': 7, '⑧': 8, '⑨': 9, '⑩': 10,
  '⑪': 11, '⑫': 12, '⑬': 13, '⑭': 14, '⑮': 15, '⑯': 16, '⑰': 17, '⑱': 18, '⑲': 19, '⑳': 20,
  'Ⅰ': 1, 'Ⅱ': 2, 'Ⅲ': 3, 'Ⅳ': 4, 'Ⅴ': 5, 'Ⅵ': 6, 'Ⅶ': 7, 'Ⅷ': 8, 'Ⅸ': 9, 'Ⅹ': 10, 'Ⅺ': 11, 'Ⅻ': 12,
};

function readHead(file: string, limit: number): string {
  let handle: number | null = null;
  try {
    handle = openSync(file, 'r');
    const buffer = Buffer.alloc(limit);
    const read = readSync(handle, buffer, 0, limit, 0);
    return buffer.subarray(0, read).toString('utf8');
  } catch {
    return '';
  } finally {
    if (handle !== null) {
      try { closeSync(handle); } catch { /* closed */ }
    }
  }
}

export function bibleHashOf(seriesId: string): string {
  const cleaned = seriesId.trim();
  return cleaned.startsWith('series_') && cleaned.length > 'series_'.length
    ? cleaned.slice('series_'.length)
    : cleaned;
}

export function formatBibleLabel(titleEn: string, seriesIdOrHash: string): string {
  const hash = bibleHashOf(seriesIdOrHash);
  const cleanTitle = titleEn.trim();
  if (!cleanTitle || cleanTitle === hash || cleanTitle === seriesIdOrHash.trim()) return hash;
  return `${cleanTitle} - ${hash}`;
}

function bareTitleJp(titleJp: string): string {
  return titleJp
    .replace(LEADING_DATE_PREFIX_RE, '')
    .replace(EDITION_TAG_RE, '')
    .replace(LABEL_TAG_RE, '')
    .trim();
}

export function deriveSeriesTitleJp(titleJp: string): string {
  const bare = bareTitleJp(titleJp);
  const match = VOLUME_MARKER_RE.exec(bare);
  return match?.[1]?.trim() || bare;
}

export function numberInTitleJp(titleJp: string): number | null {
  const match = VOLUME_MARKER_RE.exec(bareTitleJp(titleJp));
  if (!match) return null;
  if (match[2]) {
    const normalized = match[2].normalize('NFKC');
    const parsed = Number.parseInt(normalized, 10);
    return Number.isFinite(parsed) ? parsed : null;
  }
  if (match[3]) return CIRCLED_NUMBERS[match[3]] ?? null;
  return null;
}

export function titleKeyJp(title: string): string {
  const stripped = title.replace(/[【［][^】］]*[】］]/g, '');
  return stripped.normalize('NFKC').replace(/[^\p{L}\p{N}]+/gu, '').toLowerCase();
}

function stripVolOneSuffix(titleEn: string): string {
  return titleEn.replace(/(?:,\s*|\s+)(?:Vol(?:ume)?\.?\s*1|1)\s*$/i, '').trim() || titleEn.trim();
}

function extractMarkdownBibleTitleEn(bibleFolder: string): string {
  const mdPath = path.join(bibleFolder, 'SERIES_BIBLE.md');
  if (!existsSync(mdPath)) return '';
  const head = readHead(mdPath, 4096);
  const tableMatch = MD_TABLE_EN_TITLE_RE.exec(head);
  if (tableMatch?.[1]?.trim()) return tableMatch[1].trim();
  const headingMatch = MD_HEADING_EN_TITLE_RE.exec(head);
  if (headingMatch?.[1]?.trim()) return headingMatch[1].trim();
  return '';
}

export function readBibleDisplay(seriesId: string, biblesDir: string): VolumeBibleStatus | null {
  const cleaned = seriesId.trim();
  if (!cleaned) return null;
  const folder = path.join(biblesDir, cleaned);
  const packPath = path.join(folder, 'series_pack.json');
  if (!existsSync(packPath)) return null;
  let pack: Record<string, unknown> = {};
  try {
    const parsed: unknown = JSON.parse(readFileSync(packPath, 'utf8'));
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) pack = parsed as Record<string, unknown>;
  } catch {
    return null;
  }

  let titleEn = typeof pack.series_title_en === 'string' ? pack.series_title_en.trim() : '';
  if (!titleEn && pack.volume_titles_en && typeof pack.volume_titles_en === 'object' && !Array.isArray(pack.volume_titles_en)) {
    const volTitles = pack.volume_titles_en as Record<string, unknown>;
    const orderedKeys = Object.keys(volTitles).sort((a, b) => {
      const na = /^\d+$/.test(a) ? Number.parseInt(a, 10) : Number.MAX_SAFE_INTEGER;
      const nb = /^\d+$/.test(b) ? Number.parseInt(b, 10) : Number.MAX_SAFE_INTEGER;
      return na - nb || a.localeCompare(b);
    });
    const firstKey = orderedKeys[0];
    const firstVal = firstKey ? volTitles[firstKey] : undefined;
    if (typeof firstVal === 'string' && firstVal.trim()) titleEn = stripVolOneSuffix(firstVal);
  }
  if (!titleEn) titleEn = extractMarkdownBibleTitleEn(folder);
  if (!titleEn && typeof pack.series_title_jp === 'string') titleEn = pack.series_title_jp.trim();

  const bibleHash = bibleHashOf(cleaned);
  const resolvedTitle = titleEn || cleaned;
  return {
    confirmedLoaded: true,
    bibleId: cleaned,
    bibleHash,
    titleEn: resolvedTitle,
    label: formatBibleLabel(resolvedTitle, cleaned),
  };
}

export function findMatchingBible(titleJp: string, biblesDir: string): VolumeBibleStatus | null {
  if (!titleJp.trim() || !existsSync(biblesDir)) return null;
  const volumeKey = titleKeyJp(titleJp);
  const seriesKey = titleKeyJp(deriveSeriesTitleJp(titleJp));
  if (!seriesKey) return null;

  let entries;
  try {
    entries = readdirSync(biblesDir, { withFileTypes: true });
  } catch {
    return null;
  }

  const folders = entries
    .filter((entry) => entry.isDirectory() && !entry.name.startsWith('_'))
    .map((entry) => entry.name)
    .sort((a, b) => a.localeCompare(b));

  for (const folderName of folders) {
    const packPath = path.join(biblesDir, folderName, 'series_pack.json');
    if (!existsSync(packPath)) continue;
    try {
      const pack = JSON.parse(readFileSync(packPath, 'utf8')) as Record<string, unknown>;
      const packTitleJp = typeof pack.series_title_jp === 'string' ? pack.series_title_jp : '';
      const packKey = titleKeyJp(packTitleJp);
      if (packKey && (volumeKey.includes(packKey) || packKey.startsWith(seriesKey))) {
        return readBibleDisplay(folderName, biblesDir);
      }
    } catch {
      continue;
    }
  }
  return null;
}

export type PrepManifestBibleFields = {
  status?: string | undefined;
  bible_loaded?: boolean | undefined;
  bible_id?: string | undefined;
  bible_hash?: string | undefined;
  bible_title_en?: string | undefined;
  bible_label?: string | undefined;
  bible_created?: boolean | undefined;
};

function readContextRootAttrs(volumeDir: string): { seriesId: string; bibleLoaded: string; bibleLabel: string } {
  const contextPath = path.join(volumeDir, 'context.xml');
  if (!existsSync(contextPath)) return { seriesId: '', bibleLoaded: '', bibleLabel: '' };
  const head = readHead(contextPath, 2048);
  const rootTag = /<mtls_project_context\b([^>]*)>/.exec(head)?.[1] ?? '';
  if (!rootTag) return { seriesId: '', bibleLoaded: '', bibleLabel: '' };
  const attr = (name: string): string => new RegExp(`\\b${name}\\s*=\\s*"([^"]*)"`).exec(rootTag)?.[1]?.trim() ?? '';
  return {
    seriesId: attr('series_id'),
    bibleLoaded: attr('bible_loaded'),
    bibleLabel: attr('bible_label'),
  };
}

export function resolveVolumeBibleStatus(
  volumeDir: string,
  prepState: PrepManifestBibleFields | undefined,
  biblesDir: string,
): VolumeBibleStatus | null {
  if (prepState?.bible_loaded === true) {
    const bibleId = (prepState.bible_id ?? '').trim();
    const fromDisk = bibleId ? readBibleDisplay(bibleId, biblesDir) : null;
    const bibleHash = fromDisk?.bibleHash || (prepState.bible_hash ?? '').trim() || bibleHashOf(bibleId);
    const titleEn = fromDisk?.titleEn || (prepState.bible_title_en ?? '').trim() || bibleId || bibleHash;
    const label = titleEn && bibleHash && titleEn !== bibleHash
      ? `${titleEn} - ${bibleHash}`
      : (prepState.bible_label ?? '').trim() || fromDisk?.label || bibleHash;
    return {
      confirmedLoaded: true,
      bibleId: bibleId || bibleHash,
      bibleHash,
      titleEn,
      label,
      ...(prepState.bible_created ? { createdDuringPrep: true } : {}),
    };
  }

  if (prepState?.bible_loaded === false) return null;

  // Backwards-compatible resolution for volumes prepped before bible_loaded was
  // written into manifest.json: prep only stamps series_id onto context.xml's
  // root element when a bible was matched (or explicitly supplied via --series-id).
  const rootAttrs = readContextRootAttrs(volumeDir);
  if (rootAttrs.bibleLoaded === 'false') return null;
  if (rootAttrs.seriesId) {
    const fromDisk = readBibleDisplay(rootAttrs.seriesId, biblesDir);
    if (fromDisk) return fromDisk;
    if (rootAttrs.bibleLoaded === 'true' || rootAttrs.bibleLabel) {
      const bibleHash = bibleHashOf(rootAttrs.seriesId);
      const label = rootAttrs.bibleLabel || bibleHash;
      return {
        confirmedLoaded: true,
        bibleId: rootAttrs.seriesId,
        bibleHash,
        titleEn: label.replace(new RegExp(`\\s*-\\s*${bibleHash}$`), '') || rootAttrs.seriesId,
        label,
      };
    }
  }
  return null;
}

function locateOpfTitleJp(volumeDir: string): string {
  const extracted = path.join(volumeDir, '_epub_extracted');
  if (!existsSync(extracted)) return '';
  let opfPath: string | null = null;
  const container = path.join(extracted, 'META-INF', 'container.xml');
  if (existsSync(container)) {
    const declared = /<rootfile\b[^>]*\bfull-path\s*=\s*"([^"]+)"/.exec(readHead(container, CONTAINER_HEAD_BYTES))?.[1];
    if (declared) {
      const base = path.resolve(extracted);
      const resolved = path.resolve(base, declared);
      if ((resolved === base || resolved.startsWith(base + path.sep)) && existsSync(resolved)) opfPath = resolved;
    }
  }
  if (!opfPath) {
    try {
      for (const entry of readdirSync(extracted, { withFileTypes: true })) {
        if (entry.isFile() && entry.name.toLowerCase().endsWith('.opf')) { opfPath = path.join(extracted, entry.name); break; }
        if (entry.isDirectory() && entry.name !== 'META-INF') {
          const sub = path.join(extracted, entry.name);
          const found = readdirSync(sub, { withFileTypes: true }).find((item) => item.isFile() && item.name.toLowerCase().endsWith('.opf'));
          if (found) { opfPath = path.join(sub, found.name); break; }
        }
      }
    } catch { /* unreadable */ }
  }
  if (!opfPath) return '';
  const head = readHead(opfPath, OPF_HEAD_BYTES);
  const scope = /<metadata(?:\s[^>]*)?>([\s\S]*?)<\/metadata>/.exec(head)?.[1] ?? head;
  const match = /<(?:dc:)?title(?:\s[^>]*)?>([\s\S]*?)<\/(?:dc:)?title>/.exec(scope);
  return match?.[1]?.trim() ?? '';
}

function extractVolumeJpTitleAndNumber(volumeDir: string): { titleJp: string; volumeNumber: number | null; metadata: Record<string, unknown> | undefined; metadataEn: Record<string, unknown> | undefined; refusedStems: ReadonlySet<string> } {
  let titleJp = '';
  let volumeNumber: number | null = null;
  let metadata: Record<string, unknown> | undefined;
  let metadataEn: Record<string, unknown> | undefined;
  const refused = new Set<string>();

  const contextPath = path.join(volumeDir, 'context.xml');
  if (existsSync(contextPath)) {
    const head = readHead(contextPath, CONTEXT_HEAD_BYTES);
    const titleTag = /<volume_identity(?:\s[^>]*)?>[\s\S]*?<title_jp>([\s\S]*?)<\/title_jp>/.exec(head)?.[1]?.trim() ?? '';
    if (titleTag) titleJp = titleTag;
    if (!titleJp) {
      const opfBlock = /<opf_metadata(?:\s[^>]*)?>([\s\S]*?)<\/opf_metadata>/.exec(head)?.[1]?.trim() ?? '';
      if (opfBlock) {
        try {
          const opfJson = JSON.parse(opfBlock) as Record<string, unknown>;
          const opfTitle = opfJson.dc_title_jp ?? opfJson.title ?? opfJson['dc:title'];
          if (typeof opfTitle === 'string' && opfTitle.trim()) titleJp = opfTitle.trim();
        } catch { /* ignore */ }
      }
    }
    const volNumTag = /<volume_identity(?:\s[^>]*)?>[\s\S]*?<volume_number>([\s\S]*?)<\/volume_number>/.exec(head)?.[1]?.trim() ?? '';
    if (/^\d+(?:\.0+)?$/.test(volNumTag)) volumeNumber = Math.trunc(Number(volNumTag));
  }

  const manifestPath = path.join(volumeDir, 'manifest.json');
  if (existsSync(manifestPath)) {
    try {
      const manifest = JSON.parse(readFileSync(manifestPath, 'utf8')) as Record<string, unknown>;
      if (manifest.metadata && typeof manifest.metadata === 'object' && !Array.isArray(manifest.metadata)) {
        metadata = manifest.metadata as Record<string, unknown>;
        if (!titleJp) {
          const mTitle = metadata.title_jp ?? metadata.title;
          if (typeof mTitle === 'string' && mTitle.trim()) titleJp = mTitle.trim();
        }
        if (volumeNumber === null) {
          const idx = String(metadata.series_index ?? '').trim();
          if (/^\d+(?:\.0+)?$/.test(idx)) volumeNumber = Math.trunc(Number(idx));
        }
      }
      if (manifest.metadata_en && typeof manifest.metadata_en === 'object' && !Array.isArray(manifest.metadata_en)) {
        metadataEn = manifest.metadata_en as Record<string, unknown>;
      }
      if (Array.isArray(manifest.chapters)) {
        for (const ch of manifest.chapters) {
          if (ch && typeof ch === 'object') {
            const rec = ch as Record<string, unknown>;
            if (rec.translation_status === 'refused') {
              if (typeof rec.source_file === 'string') refused.add(path.basename(rec.source_file, '.md'));
              if (typeof rec.translated_file === 'string') refused.add(path.basename(rec.translated_file, '.md'));
              if (typeof rec.id === 'string') refused.add(rec.id.toUpperCase());
            }
          }
        }
      }
    } catch { /* ignore */ }
  }

  if (!titleJp) titleJp = locateOpfTitleJp(volumeDir);
  if (!titleJp) {
    titleJp = path.basename(volumeDir)
      .replace(VOL_DIR_SUFFIX_RE, '')
      .replace(LEADING_DATE_PREFIX_RE, '')
      .replace(/_/g, ' ')
      .trim();
  }
  if (volumeNumber === null && titleJp) volumeNumber = numberInTitleJp(titleJp);

  return { titleJp, volumeNumber, metadata, metadataEn, refusedStems: refused };
}

function countMarkdownChapters(dir: string, refusedStems?: ReadonlySet<string>): number {
  if (!existsSync(dir)) return 0;
  try {
    return readdirSync(dir, { withFileTypes: true }).filter((entry) => {
      if (!entry.isFile() || !entry.name.toLowerCase().endsWith('.md')) return false;
      const stem = path.basename(entry.name, '.md');
      const bareStem = stem.replace(/_EN$/i, '');
      if (refusedStems && (refusedStems.has(stem) || refusedStems.has(bareStem))) return false;
      try { return statSync(path.join(dir, entry.name)).size > 0; } catch { return false; }
    }).length;
  } catch {
    return 0;
  }
}

function seriesKeysMatch(targetTitleJp: string, targetSeriesKey: string, candTitleJp: string, candSeriesKey: string): boolean {
  if (!targetSeriesKey || !candSeriesKey) return false;
  if (candSeriesKey === targetSeriesKey) return true;
  if (Math.min(targetSeriesKey.length, candSeriesKey.length) < 4) return false;
  const targetFull = titleKeyJp(targetTitleJp);
  const candFull = titleKeyJp(candTitleJp);
  return (
    candSeriesKey.startsWith(targetSeriesKey)
    || targetSeriesKey.startsWith(candSeriesKey)
    || targetFull.includes(candSeriesKey)
    || candFull.includes(targetSeriesKey)
  );
}

function discoverPrequelsForTitle(
  targetTitleJp: string,
  targetVolumeNumber: number | null,
  excludeVolumeId: string,
  explicitSeriesId: string,
  explicitPrequelIds: readonly string[],
  targetSeriesEnHint: string,
  workDir: string,
  biblesDir: string,
): PrepBiblePreflight {
  const empty: PrepBiblePreflight = {
    matchedBible: null,
    prequels: [],
    totalPrequelEnChapters: 0,
    previewNewBibleLabel: null,
  };
  const cleanSeries = explicitSeriesId.trim();
  const matchedBible = cleanSeries
    ? readBibleDisplay(cleanSeries, biblesDir)
    : findMatchingBible(targetTitleJp, biblesDir);

  if (matchedBible) {
    return {
      matchedBible,
      prequels: [],
      totalPrequelEnChapters: 0,
      previewNewBibleLabel: null,
    };
  }

  if (!existsSync(workDir)) return empty;
  const targetSeriesJp = deriveSeriesTitleJp(targetTitleJp);
  const targetSeriesKey = titleKeyJp(targetSeriesJp);

  type RankedCandidate = PrequelCandidate & { mtime: number; seriesEn: string };
  const orderedRanked: RankedCandidate[] = [];

  if (explicitPrequelIds.length > 0) {
    for (const [idx, pid] of explicitPrequelIds.entries()) {
      const candDir = path.join(workDir, pid);
      if (!existsSync(candDir)) continue;
      const candInfo = extractVolumeJpTitleAndNumber(candDir);
      const enCount = countMarkdownChapters(path.join(candDir, 'EN'), candInfo.refusedStems);
      if (enCount <= 0) continue;
      const jpCount = countMarkdownChapters(path.join(candDir, 'JP'));
      const identity = resolveVolumeIdentity(candDir, candInfo.metadata, candInfo.metadataEn);
      orderedRanked.push({
        volumeId: asVolumeId(pid),
        title: identity.title || candInfo.titleJp || pid,
        volumeNumber: candInfo.volumeNumber ?? (idx + 1),
        enChapterCount: enCount,
        jpChapterCount: jpCount,
        mtime: 0,
        seriesEn: identity.series,
      });
    }
  } else if (targetSeriesKey) {
    let entries;
    try {
      entries = readdirSync(workDir, { withFileTypes: true });
    } catch {
      return empty;
    }

    const byVol = new Map<number, RankedCandidate>();
    const unnumbered: RankedCandidate[] = [];

    for (const entry of entries) {
      if (!entry.isDirectory() || entry.name === excludeVolumeId) continue;
      const candDir = path.join(workDir, entry.name);
      const candInfo = extractVolumeJpTitleAndNumber(candDir);
      const enCount = countMarkdownChapters(path.join(candDir, 'EN'), candInfo.refusedStems);
      if (enCount <= 0) continue;

      const candSeriesJp = deriveSeriesTitleJp(candInfo.titleJp);
      const candSeriesKey = titleKeyJp(candSeriesJp);
      if (!seriesKeysMatch(targetTitleJp, targetSeriesKey, candInfo.titleJp, candSeriesKey)) continue;

      let effVol = candInfo.volumeNumber;
      if (effVol === null && targetVolumeNumber !== null && targetVolumeNumber >= 2) {
        effVol = 1;
      }
      if (targetVolumeNumber !== null && effVol !== null && effVol >= targetVolumeNumber) {
        continue;
      }

      const jpCount = countMarkdownChapters(path.join(candDir, 'JP'));
      const identity = resolveVolumeIdentity(candDir, candInfo.metadata, candInfo.metadataEn);
      let mtime = 0;
      try {
        const mPath = path.join(candDir, 'manifest.json');
        mtime = existsSync(mPath) ? statSync(mPath).mtimeMs : statSync(candDir).mtimeMs;
      } catch { /* ignore */ }

      const candidate: RankedCandidate = {
        volumeId: asVolumeId(entry.name),
        title: identity.title || candInfo.titleJp || entry.name,
        volumeNumber: effVol,
        enChapterCount: enCount,
        jpChapterCount: jpCount,
        mtime,
        seriesEn: identity.series,
      };

      if (effVol !== null) {
        const existing = byVol.get(effVol);
        if (!existing || candidate.enChapterCount > existing.enChapterCount || (candidate.enChapterCount === existing.enChapterCount && candidate.mtime > existing.mtime)) {
          byVol.set(effVol, candidate);
        }
      } else {
        unnumbered.push(candidate);
      }
    }

    orderedRanked.push(
      ...[...byVol.entries()].sort((a, b) => a[0] - b[0]).map((pair) => pair[1]),
      ...unnumbered.sort((a, b) => a.mtime - b.mtime),
    );
  }

  if (!orderedRanked.length) return empty;

  const prequels: PrequelCandidate[] = orderedRanked.map(({ volumeId: vid, title, volumeNumber, enChapterCount, jpChapterCount }) => ({
    volumeId: vid,
    title,
    volumeNumber,
    enChapterCount,
    jpChapterCount,
  }));
  const totalPrequelEnChapters = prequels.reduce((sum, item) => sum + item.enChapterCount, 0);
  const hashSeed = targetSeriesJp || orderedRanked[0]?.title || cleanSeries || 'series';
  const previewHash = cleanSeries
    ? bibleHashOf(cleanSeries)
    : createHash('sha256').update(hashSeed, 'utf8').digest('hex').slice(0, 10);
  const previewTitle = targetSeriesEnHint || orderedRanked[0]?.seriesEn || targetSeriesJp || orderedRanked[0]?.title || previewHash;
  const previewNewBibleLabel = formatBibleLabel(previewTitle, previewHash);

  return {
    matchedBible: null,
    prequels,
    totalPrequelEnChapters,
    previewNewBibleLabel,
  };
}

export function inspectPrepBible(
  volumeId: string,
  explicitSeriesId: string,
  workDir: string,
  biblesDir: string,
  explicitPrequelVolumes = '',
): PrepBiblePreflight {
  const cleanVol = volumeId.trim();
  if (!cleanVol) {
    return { matchedBible: null, prequels: [], totalPrequelEnChapters: 0, previewNewBibleLabel: null };
  }
  const targetDir = path.join(workDir, cleanVol);
  if (!existsSync(targetDir)) {
    return { matchedBible: null, prequels: [], totalPrequelEnChapters: 0, previewNewBibleLabel: null };
  }
  const targetInfo = extractVolumeJpTitleAndNumber(targetDir);
  const targetIdentity = resolveVolumeIdentity(targetDir, targetInfo.metadata, targetInfo.metadataEn);
  const explicitPrequels = explicitPrequelVolumes.split(',').map((item) => item.trim()).filter(Boolean);
  return discoverPrequelsForTitle(
    targetInfo.titleJp,
    targetInfo.volumeNumber,
    cleanVol,
    explicitSeriesId,
    explicitPrequels,
    targetIdentity.series,
    workDir,
    biblesDir,
  );
}

export function inspectEpubPrepBible(
  epubPath: string,
  explicitSeriesId: string,
  workDir: string,
  biblesDir: string,
): PrepBiblePreflight {
  const cleanPath = epubPath.trim();
  if (!cleanPath) {
    return { matchedBible: null, prequels: [], totalPrequelEnChapters: 0, previewNewBibleLabel: null };
  }
  const stem = path.basename(cleanPath).replace(/\.epub$/i, '').replace(LEADING_DATE_PREFIX_RE, '').trim();
  return discoverPrequelsForTitle(
    stem,
    numberInTitleJp(stem),
    '',
    explicitSeriesId,
    [],
    '',
    workDir,
    biblesDir,
  );
}
