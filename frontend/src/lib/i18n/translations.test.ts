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
