import type { PassBatch, PassCreated, PassScopeType } from './api/types';
import { SERIES, isSeriesSlug } from './constants/series';

/**
 * Pass number formatting follows PRD §8.4 (example `SL-MUSE-7K9P-2XQ8-M4RN`,
 * ambiguous characters 0/O/1/I/L excluded).
 */
export function normalizePassCode(raw: string): string {
  const cleaned = raw.toUpperCase().replace(/[^A-Z0-9-]/g, '');
  if (!cleaned.includes('-')) {
    const compact = cleaned.replace(/[^A-Z0-9]/g, '');
    if (compact.length === 18 && compact.startsWith('SLMUSE')) {
      return `SL-MUSE-${compact.slice(6, 10)}-${compact.slice(10, 14)}-${compact.slice(14, 18)}`;
    }
  }
  return cleaned;
}

export function createIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

export const PASS_CHARSET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ';

function randomGroup(length: number): string {
  const chars: string[] = [];
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    const values = new Uint32Array(length);
    crypto.getRandomValues(values);
    for (let i = 0; i < length; i += 1) chars.push(PASS_CHARSET[values[i] % PASS_CHARSET.length]);
  } else {
    for (let i = 0; i < length; i += 1) chars.push(PASS_CHARSET[Math.floor(Math.random() * PASS_CHARSET.length)]);
  }
  return chars.join('');
}

/** Generate a Mock pass plaintext with the PRD format `SL-MUSE-XXXX-XXXX-XXXX`. */
export function generatePassPlain(): string {
  return `SL-MUSE-${randomGroup(4)}-${randomGroup(4)}-${randomGroup(4)}`;
}

export function maskPassCode(plain: string): string {
  return `${plain.slice(0, 8)}****-****-${plain.slice(-4)}`;
}

export function describePassScope(scopeType: PassScopeType, allowedTargets: string[]): string {
  if (scopeType === 'unrestricted' || allowedTargets.length === 0) return 'unrestricted';
  return allowedTargets
    .map((target) => {
      if (target.startsWith('series:')) {
        const slug = target.slice('series:'.length);
        return isSeriesSlug(slug) ? SERIES[slug].name : slug;
      }
      if (target.startsWith('model:')) return target.slice('model:'.length);
      return target;
    })
    .join(', ');
}

function csvField(value: unknown): string {
  const text = value === null || value === undefined ? '' : String(value);
  if (/[",\r\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`;
  return text;
}

/**
 * CSV export for generated passes (PRD §8.6): contains full plaintext
 * `pass_plain` and invite link; UTF-8 BOM for Excel compatibility.
 * Contract v0.2.0: AdminPassGenerationResponse { batch, passes: PassCreated[] }.
 */
export function buildPassCsv(batch: PassBatch, passes: PassCreated[]): string {
  const header = [
    'pass_plain',
    'masked_pass',
    'invite_url',
    'status',
    'ticket_type',
    'scope_type',
    'allowed_targets',
    'duration_hours',
    'is_unlimited_quota',
    'max_concurrency',
    'batch_name',
  ];
  const rows = passes.map((pass) =>
    [
      pass.pass_plain,
      pass.masked_pass,
      pass.invite_url,
      pass.status,
      batch.ticket_type,
      batch.scope_type,
      batch.allowed_targets.join('|'),
      batch.duration_hours,
      batch.is_unlimited_quota,
      batch.max_concurrency,
      batch.batch_name,
    ]
      .map(csvField)
      .join(','),
  );
  return `\uFEFF${header.join(',')}\r\n${rows.join('\r\n')}\r\n`;
}

export function downloadTextFile(filename: string, content: string, mimeType = 'text/csv;charset=utf-8'): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
