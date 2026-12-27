import { describe, expect, it } from 'vitest';
import { canAccessAdmin } from './permissions';

describe('admin permissions', () => {
  it('only allows the admin role into the admin area', () => {
    expect(canAccessAdmin('admin')).toBe(true);
    expect(canAccessAdmin('user')).toBe(false);
    expect(canAccessAdmin(null)).toBe(false);
    expect(canAccessAdmin(undefined)).toBe(false);
  });
});
