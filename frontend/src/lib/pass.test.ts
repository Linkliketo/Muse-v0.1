import { describe, expect, it, vi } from 'vitest';
import {
  PASS_CHARSET,
  buildPassCsv,
  createIdempotencyKey,
  generatePassPlain,
  maskPassCode,
  normalizePassCode,
} from './pass';
import type { PassBatch, PassCreated } from './api/types';

describe('pass helpers', () => {
  it('normalizes pass numbers (case, spaces, hyphenless 18-char form)', () => {
    expect(normalizePassCode(' sl-muse-7k9p-2xq8-m4rn ')).toBe('SL-MUSE-7K9P-2XQ8-M4RN');
    expect(normalizePassCode('slmuse7k9p2xq8m4rn')).toBe('SL-MUSE-7K9P-2XQ8-M4RN');
    expect(normalizePassCode('SL-MUSE-7K9P/2XQ8 M4RN')).toBe('SL-MUSE-7K9P2XQ8M4RN');
  });

  it('creates unique UUID v4 idempotency keys including the getRandomValues fallback', () => {
    const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
    const a = createIdempotencyKey();
    const b = createIdempotencyKey();
    expect(a).not.toBe(b);
    expect(a).toMatch(uuidPattern);
    expect(b).toMatch(uuidPattern);

    // Simulate a non-secure context where crypto.randomUUID is unavailable.
    let seed = 0;
    vi.stubGlobal('crypto', {
      getRandomValues: (array: Uint8Array) => {
        for (let i = 0; i < array.length; i += 1) array[i] = (seed + i * 17) % 256;
        seed += 1;
        return array;
      },
    });
    const fallback = createIdempotencyKey();
    expect(fallback).toMatch(uuidPattern);
    vi.unstubAllGlobals();
  });

  it('generates plaintext with PRD format and charset without ambiguous characters', () => {
    const plain = generatePassPlain();
    expect(plain).toMatch(/^SL-MUSE-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}$/);
    const randomPart = plain.replace('SL-MUSE-', '').replace(/-/g, '');
    for (const ch of randomPart) {
      expect(PASS_CHARSET).toContain(ch);
    }
    expect(randomPart).not.toMatch(/[01OIL]/);
    expect(maskPassCode(plain)).toBe(`${plain.slice(0, 8)}****-****-${plain.slice(-4)}`);
  });

  it('builds CSV with plaintext, invite link, header and BOM/escaping', () => {
    const batch: PassBatch = {
      id: '00000000-0000-4000-8000-000000000601',
      batch_name: 'Batch, "A"',
      note: null,
      ticket_type: 'tide_pass',
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      duration_hours: 168,
      is_unlimited_quota: true,
      max_concurrency: 3,
      quota_config: null,
      is_canary_allowed: false,
      quantity: 2,
      activated_count: 0,
      redeem_deadline_at: null,
      created_by: '00000000-0000-4000-8000-000000000002',
      created_at: '2026-12-27T00:00:00Z',
    };
    const passes: PassCreated[] = [
      {
        id: 'p1',
        pass_plain: 'SL-MUSE-7K9P-2XQ8-M4RN',
        masked_pass: 'SL-MUSE-****-****-M4RN',
        invite_url: 'https://sentiluna.linkling.cn/redeem?pass=SL-MUSE-7K9P-2XQ8-M4RN',
        status: 'unused',
      },
      {
        id: 'p2',
        pass_plain: 'SL-MUSE-ABCD-EFGH-JKMN',
        masked_pass: 'SL-MUSE-****-****-JKMN',
        invite_url: 'https://sentiluna.linkling.cn/redeem?pass=SL-MUSE-ABCD-EFGH-JKMN',
        status: 'unused',
      },
    ];
    const csv = buildPassCsv(batch, passes);
    expect(csv.startsWith('\uFEFFpass_plain,masked_pass,invite_url,status,ticket_type')).toBe(true);
    expect(csv).toContain('SL-MUSE-7K9P-2XQ8-M4RN');
    expect(csv).toContain('https://sentiluna.linkling.cn/redeem?pass=SL-MUSE-ABCD-EFGH-JKMN');
    expect(csv).toContain('"Batch, ""A"""');
    expect(csv.split('\r\n').filter(Boolean)).toHaveLength(3);
  });

  it('guards CSV cells against spreadsheet formula injection and masks non-MUSE prefixes', () => {
    const batch: PassBatch = {
      id: 'b1',
      batch_name: '=cmd|"/c calc"!A0',
      note: null,
      ticket_type: 'swell_pass',
      scope_type: 'unrestricted',
      allowed_targets: [],
      duration_hours: 24,
      is_unlimited_quota: false,
      max_concurrency: 1,
      quota_config: { daily_turns: 5, daily_video_seconds: 30, max_concurrency: 1 },
      is_canary_allowed: false,
      quantity: 1,
      activated_count: 0,
      redeem_deadline_at: null,
      created_by: 'a1',
      created_at: '2026-12-27T00:00:00Z',
    };
    const passes: PassCreated[] = [
      {
        id: 'p1',
        pass_plain: 'SL-OTHER-ABCD-EFGH-JKMN',
        masked_pass: maskPassCode('SL-OTHER-ABCD-EFGH-JKMN'),
        invite_url: 'https://sentiluna.linkling.cn/redeem?pass=SL-OTHER-ABCD-EFGH-JKMN',
        status: 'unused',
      },
    ];
    const csv = buildPassCsv(batch, passes);
    expect(maskPassCode('SL-OTHER-ABCD-EFGH-JKMN')).toBe('SL-OTHER-****-****-JKMN');
    expect(csv).toContain("'=cmd");
    expect(csv).not.toContain(',=cmd');
  });
});
