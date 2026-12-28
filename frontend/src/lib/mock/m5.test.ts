import { afterAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { mockApi, resetMockRuntime } from './api';
import { MOCK_ADMIN_USER, MOCK_DEMO_USER } from './data';
import { saveAuthResponse } from '../auth/session';
import { ApiError } from '../api/errors';
import { errorText } from '../api/errorText';
import { zhCN } from '../i18n/translations';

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

async function loginStudent(): Promise<void> {
  const auth = await mockApi.auth.login({ email: 'student@example.com', password: 'StudentDemo123' });
  saveAuthResponse(auth);
}

const validApplication = {
  contact_email: 'new.applicant@example.com',
  real_name: '李同学',
  organization: '中国地质大学',
  department: '地球物理与空间信息学院',
  identity_type: 'student' as const,
  education_info: '学号 20261234；研究方向：语音情感计算。',
  reason: '希望申请通行票用于课程实验与毕业设计。',
  requested_series: ['muse', 'mind'],
};

function makeT() {
  return (key: keyof typeof zhCN, params?: Record<string, string | number>) => {
    let value: string = zhCN[key];
    if (params) {
      for (const [name, replacement] of Object.entries(params)) {
        value = value.replace(`{${name}}`, String(replacement));
      }
    }
    return value;
  };
}

describe('mock M5 contract v0.3.0 flows', () => {
  beforeEach(() => {
    storage.clear();
    vi.stubGlobal('window', fakeWindow);
    resetMockRuntime();
  });

  afterAll(() => {
    vi.unstubAllGlobals();
  });

  it('email code registration: send -> wrong code -> valid code -> logged in', async () => {
    const sent = await mockApi.auth.sendEmailCode({ email: 'new@example.com', purpose: 'register' });
    expect(sent).toEqual({ is_sent: true, expires_in_seconds: 600 });

    await expect(
      mockApi.auth.register({ email: 'new@example.com', password: 'MuseDemo123', email_code: '9999', nickname: 'New' }),
    ).rejects.toMatchObject({ code: 'AUTH_CODE_INVALID' });
    const auth = await mockApi.auth.register({
      email: 'new@example.com',
      password: 'MuseDemo123',
      email_code: '1234',
      nickname: 'New',
    });
    expect(auth.user.email).toBe('new@example.com');
    expect(auth.user.role).toBe('user');
    // Code is single-use.
    await expect(
      mockApi.auth.register({ email: 'new@example.com', password: 'MuseDemo123', email_code: '1234', nickname: 'New' }),
    ).rejects.toMatchObject({ code: 'AUTH_CODE_INVALID' });
  });

  it('password reset: unified request, wrong code, valid reset and new password login', async () => {
    const unknown = await mockApi.auth.requestPasswordReset({ email: 'nobody@example.com' });
    expect(unknown.is_sent).toBe(true);
    const requested = await mockApi.auth.requestPasswordReset({ email: MOCK_DEMO_USER.email });
    expect(requested).toEqual({ is_sent: true, expires_in_seconds: 600 });
    // Immediate repeat is rate limited in mock as well.
    await expect(mockApi.auth.requestPasswordReset({ email: MOCK_DEMO_USER.email })).rejects.toMatchObject({
      code: 'AUTH_RATE_LIMITED',
    });
    await expect(
      mockApi.auth.confirmPasswordReset({ email: MOCK_DEMO_USER.email, code: '0000', new_password: 'NewDemo123' }),
    ).rejects.toMatchObject({ code: 'AUTH_CODE_INVALID' });
    const result = await mockApi.auth.confirmPasswordReset({
      email: MOCK_DEMO_USER.email,
      code: '1234',
      new_password: 'NewDemo123',
    });
    expect(result).toEqual({ is_reset: true });
    await expect(
      mockApi.auth.login({ email: MOCK_DEMO_USER.email, password: MOCK_DEMO_USER.password }),
    ).rejects.toMatchObject({ code: 'AUTH_INVALID_CREDENTIALS' });
    const loggedIn = await mockApi.auth.login({ email: MOCK_DEMO_USER.email, password: 'NewDemo123' });
    expect(loggedIn.user.email).toBe(MOCK_DEMO_USER.email);
  });

  it('pass application form: validation, pending duplicate, own list, admin list auth', async () => {
    await loginAs('user');
    await expect(
      mockApi.passApplications.create({ ...validApplication, contact_email: 'bad-email' }),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });
    await expect(
      mockApi.passApplications.create({ ...validApplication, requested_series: ['unknown'] }),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR' });

    const created = await mockApi.passApplications.create(validApplication);
    expect(created.status).toBe('pending');
    expect(created.review_note).toBeNull();
    expect(created.requested_series).toEqual(['muse', 'mind']);
    expect(created.contact_email).toBe('new.applicant@example.com');

    await expect(mockApi.passApplications.create(validApplication)).rejects.toMatchObject({
      code: 'PASS_APPLICATION_PENDING',
    });
    const mine = await mockApi.passApplications.mine();
    expect(mine.length).toBe(4);
    expect(mine[0].id).toBe(created.id);
    expect(mine.some((item) => item.status === 'rejected' && !!item.review_note)).toBe(true);

    await expect(mockApi.admin.listPassApplications('pending')).rejects.toMatchObject({ code: 'AUTH_FORBIDDEN' });
  });

  it('admin approve account mode: grant plaintext visible until activation, then claimed', async () => {
    await loginAs('user');
    const created = await mockApi.passApplications.create(validApplication);
    await loginAs('admin');
    const pending = await mockApi.admin.listPassApplications('pending');
    expect(pending.some((item) => item.id === created.id)).toBe(true);
    expect(pending[0]).toHaveProperty('user_email');

    const unused = await mockApi.admin.listPasses({ status: 'unused' });
    const pass = unused.items.find((item) => item.masked_pass.endsWith('A7K2'));
    expect(pass).toBeTruthy();
    const grant = await mockApi.admin.approvePassApplication(created.id, {
      pass_id: pass!.id,
      delivery_mode: 'account',
      note: '欢迎使用',
    });
    expect(grant.delivery_mode).toBe('account');
    expect(grant.status).toBe('unclaimed');
    expect(grant.masked_pass).toBe(pass!.masked_pass);
    expect(grant).not.toHaveProperty('pass_plain');

    // Same unused pass cannot be granted to another pending application.
    const pendingOther = (await mockApi.admin.listPassApplications('pending')).find((item) => item.id !== created.id);
    expect(pendingOther).toBeTruthy();
    await expect(
      mockApi.admin.approvePassApplication(pendingOther!.id, { pass_id: pass!.id, delivery_mode: 'email' }),
    ).rejects.toMatchObject({ code: 'PASS_GRANT_UNAVAILABLE' });

    await loginAs('user');
    const mine = await mockApi.passApplications.mine();
    expect(mine.find((item) => item.id === created.id)?.status).toBe('approved');
    expect(mine.find((item) => item.id === created.id)?.review_note).toBe('欢迎使用');
    const grants = await mockApi.account.passGrants();
    const accountGrant = grants.find((item) => item.id === grant.id);
    expect(accountGrant?.pass_plain).toBe('SL-MUSE-A7K2-2XQ8-A7K2');
    const summary = await mockApi.account.summary();
    expect(summary.granted_passes.some((item) => item.id === grant.id && item.pass_plain === 'SL-MUSE-A7K2-2XQ8-A7K2')).toBe(true);

    const redeemed = await mockApi.passes.redeem(accountGrant!.pass_plain!, 'idem-grant-1');
    expect(redeemed.entitlement.status).toBe('active');
    expect(redeemed.entitlement.source_masked_pass).toBe(pass!.masked_pass);
    const after = await mockApi.account.passGrants();
    const claimed = after.find((item) => item.id === grant.id);
    expect(claimed?.status).toBe('claimed');
    expect(claimed?.pass_plain).toBeNull();
    expect(claimed?.claimed_at).toBeTruthy();
  });

  it('admin approve email mode + reject flow + pending state guards', async () => {
    await loginStudent();
    const studentApplication = (await mockApi.passApplications.mine())[0];
    expect(studentApplication.status).toBe('pending');
    await loginAs('admin');
    const unused = await mockApi.admin.listPasses({ status: 'unused' });
    const pass = unused.items.find((item) => item.masked_pass.endsWith('B3X6'));
    expect(pass).toBeTruthy();
    const grant = await mockApi.admin.approvePassApplication(studentApplication.id, {
      pass_id: pass!.id,
      delivery_mode: 'email',
    });
    expect(grant.delivery_mode).toBe('email');
    expect(grant.emailed_at).toBeTruthy();
    expect(grant).not.toHaveProperty('pass_plain');
    await loginStudent();
    const grants = await mockApi.account.passGrants();
    const emailGrant = grants.find((item) => item.id === grant.id);
    expect(emailGrant?.delivery_mode).toBe('email');
    expect(emailGrant?.pass_plain).toBeNull();
    expect(emailGrant?.contact_email).toBe('student@example.com');

    // Demo applies and admin rejects with a required reason.
    await loginAs('user');
    const created = await mockApi.passApplications.create(validApplication);
    await loginAs('admin');
    await expect(mockApi.admin.rejectPassApplication(created.id, { reason: '   ' })).rejects.toMatchObject({
      code: 'VALIDATION_ERROR',
    });
    const rejected = await mockApi.admin.rejectPassApplication(created.id, { reason: '请补充在读证明。' });
    expect(rejected.status).toBe('rejected');
    expect(rejected.review_note).toBe('请补充在读证明。');
    expect(rejected.delivery_mode).toBeNull();
    await expect(
      mockApi.admin.rejectPassApplication(created.id, { reason: '重复拒绝' }),
    ).rejects.toMatchObject({ code: 'PASS_APPLICATION_NOT_PENDING' });
    await expect(
      mockApi.admin.approvePassApplication(created.id, { pass_id: pass!.id, delivery_mode: 'account' }),
    ).rejects.toMatchObject({ code: 'PASS_APPLICATION_NOT_PENDING' });
  });

  it('maps M5 error codes to localized copy', () => {
    const t = makeT();
    expect(errorText(new ApiError(400, 'AUTH_CODE_INVALID'), t)).toBe(zhCN['auth.codeInvalid']);
    expect(errorText(new ApiError(400, 'AUTH_CODE_EXPIRED'), t)).toBe(zhCN['auth.codeExpired']);
    expect(errorText(new ApiError(503, 'EMAIL_SEND_FAILED'), t)).toBe(zhCN['auth.emailSendFailed']);
    expect(errorText(new ApiError(409, 'PASS_APPLICATION_PENDING'), t)).toBe(zhCN['errors.passApplicationPending']);
    expect(errorText(new ApiError(409, 'PASS_APPLICATION_NOT_PENDING'), t)).toBe(zhCN['errors.passApplicationNotPending']);
    expect(errorText(new ApiError(409, 'PASS_GRANT_UNAVAILABLE'), t)).toBe(zhCN['errors.passGrantUnavailable']);
  });
});
