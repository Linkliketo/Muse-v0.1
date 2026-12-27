import { describe, expect, it } from 'vitest';
import { enUS, zhCN } from './translations';

function placeholders(value: string): string {
  return Array.from(value.matchAll(/\{(\w+)\}/g))
    .map((match) => match[1])
    .sort()
    .join(',');
}

describe('i18n dictionaries', () => {
  it('contains exactly the same keys in zh-CN and en-US', () => {
    expect(Object.keys(enUS).sort()).toEqual(Object.keys(zhCN).sort());
  });

  it('uses the same interpolation placeholders in both locales', () => {
    const mismatches = (Object.keys(zhCN) as Array<keyof typeof zhCN>).filter(
      (key) => placeholders(zhCN[key]) !== placeholders(enUS[key]),
    );
    expect(mismatches).toEqual([]);
  });

  it('has no unexpected empty translations', () => {
    // zh-CN hero ends with the serif keyword, so the suffix is intentionally empty.
    const allowedEmptyKeys = new Set(['home.heroAfter']);
    const empty = [
      ...Object.entries(zhCN).map(([key, value]) => [`zh:${key}`, value]),
      ...Object.entries(enUS).map(([key, value]) => [`en:${key}`, value]),
    ].filter(([key, value]) => value.trim() === '' && !allowedEmptyKeys.has(key.replace(/^(zh|en):/, '')));
    expect(empty).toEqual([]);
  });
});

describe('M4 UX copy rules', () => {
  it('uses pass wording without the character 码 in redeem/admin pass UI copy', () => {
    const passKeys = (Object.keys(zhCN) as Array<keyof typeof zhCN>).filter(
      (key) => key.startsWith('redeem.') || key.startsWith('adminPasses.'),
    );
    const offenders = passKeys.filter((key) => zhCN[key].includes('码'));
    expect(offenders).toEqual([]);
    expect(zhCN['redeem.title']).toContain('通行票');
    expect(zhCN['redeem.passTypeTide']).toContain('潮汐票');
    expect(zhCN['redeem.passTypeSwell']).toContain('涌浪票');
    expect(enUS['redeem.title']).toContain('Pass');
    expect(enUS['redeem.passTypeTide']).toContain('Tide Pass');
    expect(enUS['redeem.passTypeSwell']).toContain('Swell Pass');
    expect(zhCN['adminPasses.status.unused']).toBe('未使用');
    expect(enUS['adminPasses.status.unused']).toBe('Unused');
    expect('adminPasses.status.active' in zhCN).toBe(false);
    expect(JSON.stringify(zhCN)).not.toContain('体验码');
  });

  it('carries the exact research-group attribution in both locales', () => {
    expect(zhCN['home.footerAttribution']).toBe('CUG刘袁缘课题组');
    expect(enUS['home.footerAttribution']).toBe('CUG Liu Yuanyuan Research Group');
  });

  it('avoids the "不是…是/而是" AI-tone contrast pattern', () => {
    expect(zhCN['home.demoTitle']).toBe('声音直达，表情随声而生');
    expect(enUS['home.demoTitle']).toBe('Voice straight through, expression follows');
    const zhBad = (Object.entries(zhCN) as Array<[string, string]>).filter(([, value]) =>
      /不是[^。！？]*[，,](而是|是)/.test(value),
    );
    expect(zhBad).toEqual([]);
    const enBad = (Object.entries(enUS) as Array<[string, string]>).filter(([, value]) =>
      /\bNot (?:a|an|the)\b[^.]*[—–-]\s/i.test(value),
    );
    expect(enBad).toEqual([]);
    expect(zhCN['admin.forbiddenDesc']).not.toContain('不是 admin');
  });
});
