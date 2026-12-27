import { describe, expect, it } from 'vitest';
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

  it('creates unique idempotency keys', () => {
    const a = createIdempotencyKey();
    const b = createIdempotencyKey();
    expect(a).not.toBe(b);
    expect(a.length).toBeGreaterThan(8);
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
        invite_url: 'https://muse.linkling.cn/redeem?pass=SL-MUSE-7K9P-2XQ8-M4RN',
        status: 'active',
      },
      {
        id: 'p2',
        pass_plain: 'SL-MUSE-ABCD-EFGH-JKMN',
        masked_pass: 'SL-MUSE-****-****-JKMN',
        invite_url: 'https://muse.linkling.cn/redeem?pass=SL-MUSE-ABCD-EFGH-JKMN',
        status: 'active',
      },
    ];
    const csv = buildPassCsv(batch, passes);
    expect(csv.startsWith('\uFEFFpass_plain,masked_pass,invite_url,status,ticket_type')).toBe(true);
    expect(csv).toContain('SL-MUSE-7K9P-2XQ8-M4RN');
    expect(csv).toContain('https://muse.linkling.cn/redeem?pass=SL-MUSE-ABCD-EFGH-JKMN');
    expect(csv).toContain('"Batch, ""A"""');
    expect(csv.split('\r\n').filter(Boolean)).toHaveLength(3);
  });
});
