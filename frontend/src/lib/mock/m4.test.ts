import { afterAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { mockApi, resetMockRuntime } from './api';
import { MOCK_ADMIN_USER, MOCK_DEMO_USER } from './data';
import { saveAuthResponse } from '../auth/session';
import { ApiError } from '../api/errors';
import type { PassBatchCreateRequest } from '../api/types';

const storage = new Map<string, string>();
const fakeWindow = {
  localStorage: {
    getItem: (key: string) => storage.get(key) ?? null,
    setItem: (key: string, value: string) => {
      storage.set(key, String(value));
    },
    removeItem: (key: string) => {
      storage.delete(key);
    },
  },
  location: { origin: 'http://localhost:5173', protocol: 'http:', host: 'localhost:5173' },
  dispatchEvent: () => true,
  addEventListener: () => undefined,
  removeEventListener: () => undefined,
};

async function loginAs(role: 'user' | 'admin'): Promise<void> {
  const account = role === 'admin' ? MOCK_ADMIN_USER : MOCK_DEMO_USER;
  const auth = await mockApi.auth.login({ email: account.email, password: account.password });
  saveAuthResponse(auth);
}

const validTideBatch: PassBatchCreateRequest = {
  batch_name: '测试潮汐批次',
  note: null,
  ticket_type: 'tide_pass',
  scope_type: 'restricted',
  allowed_targets: ['series:muse'],
  quantity: 2,
  max_activations: 1,
  duration_hours: 168,
  redeem_deadline_at: null,
  is_unlimited_quota: true,
  max_concurrency: 3,
  quota_config: null,
  is_canary_allowed: false,
};

describe('mock M4 contract v0.2.0 flows', () => {
  beforeEach(() => {
    storage.clear();
    vi.stubGlobal('window', fakeWindow);
    resetMockRuntime();
  });

  afterAll(() => {
    vi.unstubAllGlobals();
  });

  it('passes preview -> redeem -> idempotent replay -> already redeemed', async () => {
    await loginAs('user');
    const preview = await mockApi.passes.preview('sl-muse-7k9p-2xq8-m4rn');
    expect(preview.ticket_type).toBe('tide_pass');
    expect(preview.duration_hours).toBe(168);
    expect(preview.is_unlimited_quota).toBe(true);
    expect(preview.applicable_models.length).toBeGreaterThan(0);
    expect(preview.applicable_models[0]).toHaveProperty('name_zh');
    expect(preview).not.toHaveProperty('batch_name');

    const first = await mockApi.passes.redeem('SL-MUSE-7K9P-2XQ8-M4RN', 'idem-1');
    expect(first.is_replayed).toBe(false);
    expect(first.entitlement.ticket_type).toBe('tide_pass');
    expect(first.entitlement.status).toBe('active');
    expect(first.entitlement.source_masked_pass).toMatch(/^SL-MUSE-\*\*\*\*-\*\*\*\*-/);
    expect(new Date(first.entitlement.expires_at).getTime()).toBeGreaterThan(
      new Date(first.entitlement.starts_at).getTime(),
    );

    const replay = await mockApi.passes.redeem('SL-MUSE-7K9P-2XQ8-M4RN', 'idem-1');
    expect(replay.is_replayed).toBe(true);
    expect(replay.entitlement.id).toBe(first.entitlement.id);

    await expect(mockApi.passes.redeem('SL-MUSE-7K9P-2XQ8-M4RN', 'idem-2')).rejects.toMatchObject({
      code: 'PASS_ALREADY_REDEEMED',
    });

    const summary = await mockApi.account.summary();
    expect(summary.role).toBe('user');
    expect(summary.entitlements.some((item) => item.id === first.entitlement.id)).toBe(true);
    expect(summary.usage_today).toHaveProperty('turns_used');
    expect(summary.models.length).toBeGreaterThan(0);
  });

  it('maps invalid/revoked/expired passes to contract error codes', async () => {
    await loginAs('user');
    await expect(mockApi.passes.preview('SL-MUSE-NOPE-2XQ8-M4RN')).rejects.toMatchObject({ code: 'PASS_NOT_FOUND' });
    await expect(mockApi.passes.preview('SL-MUSE-EXPD-2XQ8-M4RN')).rejects.toMatchObject({ code: 'PASS_EXPIRED' });
    await expect(mockApi.passes.preview('SL-MUSE-REVK-2XQ8-M4RN')).rejects.toMatchObject({ code: 'PASS_REVOKED' });
    await expect(mockApi.passes.preview('SL-MUSE-USED-2XQ8-M4RN')).rejects.toMatchObject({
      code: 'PASS_ALREADY_REDEEMED',
    });
  });

  it('blocks non-admin users from admin model/pass APIs', async () => {
    await loginAs('user');
    await expect(mockApi.admin.listModels()).rejects.toMatchObject({ code: 'AUTH_FORBIDDEN', status: 403 });
    await expect(mockApi.admin.patchModel('00000000-0000-4000-8000-000000000301', { access_type: 'free' })).rejects.toMatchObject({
      code: 'AUTH_FORBIDDEN',
    });
    await expect(mockApi.admin.listPasses()).rejects.toBeInstanceOf(ApiError);
    await expect(mockApi.admin.createPassBatch(validTideBatch)).rejects.toMatchObject({ code: 'AUTH_FORBIDDEN' });
  });

  it('admin can update model lifecycle/access/download and refresh reflects it', async () => {
    await loginAs('admin');
    const models = await mockApi.admin.listModels();
    const muse = models.find((model) => model.series_slug === 'muse');
    expect(muse?.is_ai_generated).toBe(true);
    expect(typeof muse?.non_commercial_notice).toBe('string');
    expect(muse?.is_download_allowed).toBe(false);

    const updated = await mockApi.admin.patchModel(muse!.id, { is_download_allowed: true, reason: 'unit test' });
    expect(updated.is_download_allowed).toBe(true);
    const refreshed = await mockApi.admin.getModel(muse!.id);
    expect(refreshed.is_download_allowed).toBe(true);
  });

  it('validates admin pass batch rules and returns one-time plaintext + masked list', async () => {
    await loginAs('admin');
    const before = await mockApi.admin.listPasses();

    // tide pass without duration is rejected
    await expect(
      mockApi.admin.createPassBatch({ ...validTideBatch, duration_hours: null }),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });
    // restricted with empty targets
    await expect(
      mockApi.admin.createPassBatch({ ...validTideBatch, allowed_targets: [] }),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });
    // unrestricted must have empty targets
    await expect(
      mockApi.admin.createPassBatch({ ...validTideBatch, scope_type: 'unrestricted' }),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });
    // max activations upper bound is 100
    await expect(
      mockApi.admin.createPassBatch({ ...validTideBatch, max_activations: 101 }),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });

    const generated = await mockApi.admin.createPassBatch(validTideBatch);
    expect(generated.batch.ticket_type).toBe('tide_pass');
    expect(generated.batch.quantity).toBe(2);
    expect(generated.batch.is_unlimited_quota).toBe(true);
    expect(generated.batch.max_concurrency).toBe(3);
    expect(generated.passes).toHaveLength(2);
    for (const pass of generated.passes) {
      expect(pass.pass_plain).toMatch(/^SL-MUSE-/);
      expect(pass.masked_pass).toMatch(/\*\*\*\*-\*\*\*\*/);
      expect(pass.invite_url).toContain(`/redeem?pass=${pass.pass_plain}`);
    }

    const after = await mockApi.admin.listPasses();
    expect(after.total).toBe(before.total + 2);
    const newest = after.items[0];
    expect(newest).not.toHaveProperty('pass_plain');
    expect(newest.masked_pass).toMatch(/\*\*\*\*-\*\*\*\*/);
    expect(newest.batch_id).toBe(generated.batch.id);
    expect(newest.status).toBe('unused');
    expect(generated.passes.every((pass) => pass.status === 'unused')).toBe(true);

    const filtered = await mockApi.admin.listPasses({ batch_id: generated.batch.id });
    expect(filtered.total).toBe(2);
    const unusedOnly = await mockApi.admin.listPasses({ status: 'unused' });
    expect(unusedOnly.items.every((item) => item.status === 'unused')).toBe(true);
    expect(unusedOnly.total).toBeGreaterThanOrEqual(2);
    const batchList = await mockApi.admin.listPassBatches();
    expect(batchList.some((batch) => batch.id === generated.batch.id)).toBe(true);

    // non-null quota_config must contain all three keys (daily_turns / daily_video_seconds / max_concurrency)
    await expect(
      mockApi.admin.createPassBatch({
        batch_name: '缺并发键',
        ticket_type: 'swell_pass',
        scope_type: 'restricted',
        allowed_targets: ['series:muse'],
        quantity: 1,
        is_unlimited_quota: false,
        max_concurrency: 1,
        quota_config: { daily_turns: 5, daily_video_seconds: 30 } as never,
      }),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });

    // swell defaults: duration 168, limited quota, concurrency 1
    const swell = await mockApi.admin.createPassBatch({
      batch_name: '测试涌浪批次',
      ticket_type: 'swell_pass',
      scope_type: 'unrestricted',
      allowed_targets: [],
      quantity: 1,
      quota_config: { daily_turns: 20, daily_video_seconds: 120, max_concurrency: 1 },
    });
    expect(swell.batch.duration_hours).toBe(168);
    expect(swell.batch.is_unlimited_quota).toBe(false);
    expect(swell.batch.max_concurrency).toBe(1);
    const swellItems = await mockApi.admin.listPasses({ batch_id: swell.batch.id });
    expect(swellItems.items[0]?.max_activations).toBe(1);
    expect(swellItems.items[0]?.status).toBe('unused');
    expect(swell.batch.quota_config).toEqual({ daily_turns: 20, daily_video_seconds: 120, max_concurrency: 1 });
  });
});
