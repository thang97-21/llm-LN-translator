import { readFileSync } from 'node:fs';
import path from 'node:path';
import { pipelineRoot } from './mtls.js';

type PricingPeriod = 'peak' | 'off_peak';
type Rates = Readonly<{ cache_hit: number; cache_miss: number; output: number }>;
type PricingDocument = Readonly<{
  source: string;
  peak_utc_windows: readonly (readonly [number, number])[];
  // ISO weekdays (Mon=1 … Sun=7). Absent means every day, the old flat-window shape.
  peak_iso_weekdays?: readonly number[];
  peak_note?: string;
  model_aliases?: Readonly<Record<string, string>>;
  model_display_names: Readonly<Record<string, string>>;
  models: Readonly<Record<string, Readonly<Record<PricingPeriod, Rates>>>>;
}>;

export type DeepSeekPricingStatus = Readonly<{
  period: PricingPeriod;
  label: 'Peak' | 'Off-peak';
  localTime: string;
  utcTime: string;
  modelDisplayNames: Readonly<Record<string, string>>;
  ratesByModel: Readonly<Record<string, Rates>>;
  source: string;
}>;

export type DeepSeekModelRates = Readonly<{
  model: string;
  displayName: string;
  period: PricingPeriod;
  label: 'Peak' | 'Off-peak';
  rates: Rates;
  source: string;
  note: string;
}>;

// Same file token_telemetry.py reads, so the console estimate and the cost
// ledger cannot disagree about what a token costs.
const pricingPath = path.join(pipelineRoot, 'src', 'Deepseek', 'common', 'deepseek_pricing.json');

function loadPricingDocument(): PricingDocument {
  const parsed: unknown = JSON.parse(readFileSync(pricingPath, 'utf8'));
  if (!parsed || typeof parsed !== 'object') throw new Error('DeepSeek pricing data is not an object.');
  const value = parsed as { source?: unknown; peak_utc_windows?: unknown; model_display_names?: unknown; models?: unknown };
  if (typeof value.source !== 'string' || !Array.isArray(value.peak_utc_windows) || !value.model_display_names || typeof value.model_display_names !== 'object' || !value.models || typeof value.models !== 'object') {
    throw new Error('DeepSeek pricing data is incomplete.');
  }
  return value as PricingDocument;
}

const pricing = loadPricingDocument();
const peakWeekdays = new Set(pricing.peak_iso_weekdays ?? [1, 2, 3, 4, 5, 6, 7]);

function localTime(clock: Date): string {
  return new Intl.DateTimeFormat(undefined, {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
  }).format(clock);
}

function utcTime(clock: Date): string {
  return new Intl.DateTimeFormat(undefined, {
    year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC', timeZoneName: 'short',
  }).format(clock);
}

function periodAt(clock: Date): PricingPeriod {
  const hour = clock.getUTCHours();
  const isoWeekday = clock.getUTCDay() || 7;
  const inWindow = pricing.peak_utc_windows.some(([start, end]) => start <= hour && hour < end);
  return inWindow && peakWeekdays.has(isoWeekday) ? 'peak' : 'off_peak';
}

/** Resolve a configured wire name (current, retired alias, or dated) to its tariff row, or null. */
export function deepseekPricingModel(model: string): string | null {
  const name = model.trim().toLowerCase();
  if (!name.startsWith('deepseek')) return null;
  const resolved = pricing.model_aliases?.[name] ?? name;
  if (resolved in pricing.models) return resolved;
  return name.includes('flash') ? 'deepseek-flash' : 'deepseek-v4-pro';
}

export function deepseekPricingStatusAt(clock: Date = new Date()): DeepSeekPricingStatus {
  const period = periodAt(clock);
  const ratesByModel = Object.fromEntries(Object.entries(pricing.models).map(([model, periods]) => [model, periods[period]]));
  return {
    period,
    label: period === 'peak' ? 'Peak' : 'Off-peak',
    localTime: localTime(clock),
    utcTime: utcTime(clock),
    modelDisplayNames: pricing.model_display_names,
    ratesByModel,
    source: pricing.source,
  };
}

export function deepseekRatesAt(model: string, clock: Date = new Date()): DeepSeekModelRates | null {
  const resolved = deepseekPricingModel(model);
  const periods = resolved ? pricing.models[resolved] : undefined;
  if (!resolved || !periods) return null;
  const period = periodAt(clock);
  return {
    model: resolved,
    displayName: pricing.model_display_names[resolved] ?? resolved,
    period,
    label: period === 'peak' ? 'Peak' : 'Off-peak',
    rates: periods[period],
    source: pricing.source,
    note: `Peak ${pricing.peak_utc_windows.map(([s, e]) => `${String(s).padStart(2, '0')}:00-${String(e).padStart(2, '0')}:00`).join(' & ')} UTC bills 2x off-peak. ${pricing.peak_note ?? ''}`.trim(),
  };
}

export function usdPerMillion(value: number): string {
  return `$${value.toFixed(3).replace(/0+$/, '').replace(/\.$/, '')}`;
}
