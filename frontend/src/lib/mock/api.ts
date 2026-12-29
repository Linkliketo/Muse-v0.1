import { ApiError } from '../api/errors';
import type {
  AccountPassGrant,
  AccountSummary,
  AdminModel,
  AdminModelPatch,
  AdminPassGenerationResponse,
  AdminPassListQuery,
  AuthResponse,
  AuthUser,
  CreatePersonaInput,
  CreateSessionRequest,
  EmailCodePurpose,
  EmailCodeRequest,
  EmailCodeSentResponse,
  EntitlementSummary,
  LoginRequest,
  ModelVersion,
  PassApplicableModel,
  PassApplication,
  PassApplicationAdmin,
  PassApplicationApproveRequest,
  PassApplicationCreateRequest,
  PassApplicationRejectRequest,
  PassApplicationStatus,
  PassBatch,
  PassBatchCreateRequest,
  PassGrant,
  PassListItem,
  PassListResponse,
  PassPreview,
  PasswordResetConfirmRequest,
  PasswordResetRequest,
  PasswordResetResult,
  PersonaProfile,
  RedeemResult,
  RegisterRequest,
  RequiredAction,
  SeriesSubscribeResponse,
  SessionResource,
  TokenPair,
  TurnMp4Result,
  VoiceConsentChallenge,
  VoiceConsentVerifyResult,
} from '../api/types';
import { loadStoredSession } from '../auth/session';
import { SERIES, SERIES_SLUGS, isSeriesSlug } from '../constants/series';
import { createMockReplyWavBlob } from '../media/pcm';
import { generatePassPlain, maskPassCode } from '../pass';
import {
  MOCK_PASSES,
  MOCK_STORAGE_KEY,
  createInitialState,
  type MockPassDefinition,
  type MockPersonaRecord,
  type MockState,
  type MockUserRecord,
} from './data';

/* ------------------------------- persistence ------------------------------ */

function loadState(): MockState {
  if (typeof window === 'undefined') return createInitialState();
  try {
    const raw = window.localStorage.getItem(MOCK_STORAGE_KEY);
    if (!raw) return createInitialState();
    const parsed = JSON.parse(raw) as Partial<MockState>;
    if (!parsed || !Array.isArray(parsed.users) || !Array.isArray(parsed.models) || !Array.isArray(parsed.personas)) {
      return createInitialState();
    }
    const base = createInitialState();
    return {
      ...base,
      ...parsed,
      entitlementOwners: parsed.entitlementOwners ?? base.entitlementOwners,
      redemptions: parsed.redemptions ?? {},
      idempotency: parsed.idempotency ?? {},
      passBatches: parsed.passBatches ?? base.passBatches,
      passes: parsed.passes ?? base.passes,
      passPlains: parsed.passPlains ?? base.passPlains,
      passApplications: parsed.passApplications ?? base.passApplications,
      passGrants: parsed.passGrants ?? base.passGrants,
      emailCodes: parsed.emailCodes ?? {},
      sessions: parsed.sessions ?? [],
      subscriptions: parsed.subscriptions ?? [],
    };
  } catch {
    return createInitialState();
  }
}

function saveState(state: MockState): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(MOCK_STORAGE_KEY, JSON.stringify(state));
  } catch {
    /* storage quota exceeded: keep in-memory state for this page */
  }
}

/** Clear local mock data (used by tests / reset helpers). */
export function resetMockState(): MockState {
  const initial = createInitialState();
  saveState(initial);
  return initial;
}

/* --------------------------------- helpers -------------------------------- */

function currentLocale(): 'zh-CN' | 'en-US' {
  if (typeof window === 'undefined') return 'zh-CN';
  try {
    return window.localStorage.getItem('sentiluna.locale') === 'en-US' ? 'en-US' : 'zh-CN';
  } catch {
    return 'zh-CN';
  }
}

function isZh(): boolean {
  return currentLocale() === 'zh-CN';
}

function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException('Aborted', 'AbortError'));
      return;
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      clearTimeout(timer);
      signal?.removeEventListener('abort', onAbort);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

/** UUID v4 (crypto.randomUUID when available). */
function uid(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (char) => {
    const random = (Math.random() * 16) | 0;
    const value = char === 'x' ? random : (random & 0x3) | 0x8;
    return value.toString(16);
  });
}

function toAuthUser(record: MockUserRecord): AuthUser {
  return {
    id: record.id,
    email: record.email,
    nickname: record.nickname,
    role: record.role,
    status: record.status,
    preferred_locale: record.preferred_locale,
    preferred_theme: record.preferred_theme,
    created_at: record.created_at,
  };
}

function requireUser(state: MockState): { user: MockUserRecord; state: MockState } {
  const session = loadStoredSession();
  if (!session) throw new ApiError(401, 'AUTH_REQUIRED', isZh() ? '请先登录。' : 'Please log in first.');
  const user = state.users.find((item) => item.id === session.user.id);
  if (!user) throw new ApiError(401, 'AUTH_TOKEN_INVALID', isZh() ? '登录已失效，请重新登录。' : 'Session expired. Please log in again.');
  if (user.status === 'banned') throw new ApiError(403, 'AUTH_FORBIDDEN', isZh() ? '账号已被禁用。' : 'This account is banned.');
  return { user, state };
}

function requireAdmin(state: MockState): MockUserRecord {
  const { user } = requireUser(state);
  if (user.role !== 'admin') throw new ApiError(403, 'AUTH_FORBIDDEN', isZh() ? '需要管理员权限。' : 'Administrator access required.');
  return user;
}

function tokenPairFor(user: MockUserRecord): TokenPair {
  return {
    access_token: `mock.${user.id}.${Date.now().toString(36)}`,
    refresh_token: `mock-refresh.${user.id}`,
    token_type: 'bearer',
    access_token_expires_in_seconds: 7200,
    refresh_token_expires_in_seconds: 604800,
  };
}

function tokenFor(user: MockUserRecord): AuthResponse {
  return { ...tokenPairFor(user), user: toAuthUser(user) };
}

async function issueEmailCode(purpose: EmailCodePurpose, rawEmail: string): Promise<EmailCodeSentResponse> {
  await delay(240);
  const state = loadState();
  const email = rawEmail.trim().toLowerCase();
  assertEmailFormat(email);
  if (purpose !== 'register' && purpose !== 'password_reset') {
    validationError(isZh() ? '验证码用途不合法。' : 'Invalid verification code purpose.');
  }
  const key = emailCodeKey(purpose, email);
  const now = Date.now();
  const existing = state.emailCodes[key];
  if (existing && now - existing.last_sent_at < 60_000) {
    throw new ApiError(429, 'AUTH_RATE_LIMITED', isZh() ? '验证码发送过于频繁，请稍后再试。' : 'Too many code requests. Please try again later.');
  }
  // Anti-enumeration: password reset always returns the same response; only existing accounts get a stored code.
  if (purpose === 'password_reset' && !state.users.some((user) => user.email.toLowerCase() === email)) {
    return { is_sent: true, expires_in_seconds: 600 };
  }
  state.emailCodes[key] = {
    code: '1234',
    purpose,
    expires_at: now + 600_000,
    attempts: 0,
    last_sent_at: now,
  };
  saveState(state);
  return { is_sent: true, expires_in_seconds: 600 };
}

const fileUrlMap = new Map<string, string>();

function retainUrl(key: string, file: Blob): string | undefined {
  if (typeof URL === 'undefined' || typeof URL.createObjectURL !== 'function') return undefined;
  const url = URL.createObjectURL(file);
  fileUrlMap.set(key, url);
  return url;
}

function releaseUrl(key: string): void {
  const url = fileUrlMap.get(key);
  if (url && typeof URL.revokeObjectURL === 'function') URL.revokeObjectURL(url);
  fileUrlMap.delete(key);
}

function toPersonaProfile(record: MockPersonaRecord): PersonaProfile {
  return {
    id: record.id,
    user_id: record.user_id,
    name: record.name,
    portrait_file_key: record.portrait_file_key,
    ref_audio_file_key: record.ref_audio_file_key,
    portrait_url: fileUrlMap.get(record.portrait_file_key) ?? record.portrait_url ?? '',
    ref_audio_url: fileUrlMap.get(record.ref_audio_file_key) ?? record.ref_audio_url ?? '',
    is_voice_consent_verified: record.is_voice_consent_verified,
    voice_consent_at: record.voice_consent_at,
    created_at: record.created_at,
    updated_at: record.updated_at,
  };
}

function extFor(file: File, fallback: string): string {
  const fromName = file.name.includes('.') ? file.name.split('.').pop() : '';
  if (fromName && /^[a-z0-9]{2,5}$/i.test(fromName)) return fromName.toLowerCase();
  const fromType = file.type.split('/').pop();
  return (fromType || fallback).replace(/[^a-z0-9]/gi, '').toLowerCase();
}

const consentChallenges = new Map<string, { personaId: string; ownerId: string }>();
let lastMockConsentDurationMs: number | null = null;

/** Mock-only seam so consent verification can apply a duration rule without inventing API fields. */
export function setMockConsentDuration(durationMs: number | null): void {
  lastMockConsentDurationMs = durationMs;
}

function normalizePass(passPlain: string): string {
  return passPlain.trim().toUpperCase();
}

function resolvePass(state: MockState, passPlain: string): MockPassDefinition | undefined {
  const normalized = normalizePass(passPlain);
  const known = MOCK_PASSES.find((item) => item.pass_plain.toUpperCase() === normalized);
  if (known) return known;
  const entry = Object.entries(state.passPlains).find(([, plain]) => normalizePass(plain) === normalized);
  if (!entry) return undefined;
  const [passId, plain] = entry;
  const item = state.passes.find((pass) => pass.id === passId);
  if (!item) return undefined;
  const batch = state.passBatches.find((candidate) => candidate.id === item.batch_id);
  return {
    pass_plain: plain,
    ticket_type: item.ticket_type,
    scope_type: item.scope_type,
    allowed_targets: [...item.allowed_targets],
    duration_hours: item.duration_hours,
    is_unlimited_quota: item.is_unlimited_quota,
    max_concurrency: item.max_concurrency,
    quota_config: batch?.quota_config
      ? { ...batch.quota_config }
      : item.is_unlimited_quota
        ? null
        : { daily_turns: 20, daily_video_seconds: 120, max_concurrency: item.max_concurrency },
  };
}

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const APPLICATION_IDENTITY_TYPES = ['student', 'teacher', 'researcher', 'other'] as const;
const APPLICATION_STATUSES: PassApplicationStatus[] = ['pending', 'approved', 'rejected'];

function validationError(message: string): never {
  throw new ApiError(422, 'VALIDATION_ERROR', message);
}

function assertEmailFormat(email: string): void {
  if (!EMAIL_PATTERN.test(email) || email.length > 254) {
    validationError(isZh() ? '请输入有效的邮箱地址。' : 'Please enter a valid email address.');
  }
}

function emailCodeKey(purpose: EmailCodePurpose, email: string): string {
  return `${purpose}:${email.trim().toLowerCase()}`;
}

function assertEmailCode(state: MockState, purpose: EmailCodePurpose, email: string, code: string): void {
  const key = emailCodeKey(purpose, email);
  const record = state.emailCodes[key];
  if (!record) {
    throw new ApiError(400, 'AUTH_CODE_INVALID', isZh() ? '验证码不正确，请重新输入。' : 'The verification code is incorrect.');
  }
  if (record.expires_at <= Date.now()) {
    delete state.emailCodes[key];
    saveState(state);
    throw new ApiError(400, 'AUTH_CODE_EXPIRED', isZh() ? '验证码已过期，请重新发送。' : 'The verification code has expired.');
  }
  if (record.attempts >= 5 || record.code !== code.trim()) {
    record.attempts += 1;
    saveState(state);
    throw new ApiError(400, 'AUTH_CODE_INVALID', isZh() ? '验证码不正确，请重新输入。' : 'The verification code is incorrect.');
  }
}

function toPassApplication(record: PassApplicationAdmin): PassApplication {
  return {
    id: record.id,
    user_id: record.user_id,
    contact_email: record.contact_email,
    real_name: record.real_name,
    organization: record.organization,
    department: record.department,
    identity_type: record.identity_type,
    education_info: record.education_info,
    reason: record.reason,
    requested_series: [...record.requested_series],
    status: record.status,
    review_note: record.review_note,
    delivery_mode: record.delivery_mode,
    reviewed_at: record.reviewed_at,
    created_at: record.created_at,
    updated_at: record.updated_at,
  };
}

function toAccountGrant(state: MockState, grant: MockState['passGrants'][number]): AccountPassGrant {
  const passPlain =
    grant.delivery_mode === 'account' && grant.status === 'unclaimed'
      ? state.passPlains[grant.pass_id] ?? null
      : null;
  return { ...grant, pass_plain: passPlain };
}

function assertPassUsable(state: MockState, userId: string, def: MockPassDefinition): void {
  if (def.forced_status === 'revoked') {
    throw new ApiError(410, 'PASS_REVOKED', isZh() ? '该通行票已失效。' : 'This Pass has been revoked.');
  }
  if (def.forced_status === 'expired') {
    throw new ApiError(410, 'PASS_EXPIRED', isZh() ? '该通行票已超过兑换期限。' : 'This Pass is past its redemption deadline.');
  }
  const existing = state.redemptions[userId]?.[def.pass_plain];
  if (existing) {
    throw new ApiError(409, 'PASS_ALREADY_REDEEMED', isZh() ? '你已经激活过这张通行票。' : 'You have already activated this Pass.');
  }
}

function publicStatusVisible(model: ModelVersion): boolean {
  return model.status === 'trial' || model.status === 'released' || model.status === 'canary' || model.status === 'maintenance';
}

function computeAccess(model: AdminModel, state: MockState): { can_use_now: boolean; required_action: RequiredAction } {
  const session = loadStoredSession();
  const user = session ? state.users.find((item) => item.id === session.user.id) : undefined;

  if (model.status === 'maintenance') return { can_use_now: false, required_action: 'maintenance' };
  if (model.status === 'draft' || model.status === 'internal' || model.status === 'archived') {
    return { can_use_now: user?.role === 'admin', required_action: 'coming_soon' };
  }
  if (user?.role === 'admin') return { can_use_now: true, required_action: 'none' };
  if (model.access_type === 'free') {
    if (!user && !model.is_guest_allowed) return { can_use_now: false, required_action: 'login' };
    return { can_use_now: true, required_action: 'none' };
  }
  const hasCoveringEntitlement = user
    ? state.entitlements.some((item) => {
        if (state.entitlementOwners[item.id] !== user.id) return false;
        if (item.status !== 'active') return false;
        if (new Date(item.expires_at).getTime() <= Date.now()) return false;
        if (item.scope_type === 'unrestricted') return true;
        return item.allowed_targets.includes(`series:${model.series_slug}`) || item.allowed_targets.includes(`model:${model.model_key}`);
      })
    : false;
  return hasCoveringEntitlement ? { can_use_now: true, required_action: 'none' } : { can_use_now: false, required_action: user ? 'redeem_pass' : 'login' };
}

/** Project AdminModel down to the frozen ModelSummary schema (no admin-only fields). */
function toModelSummary(model: AdminModel, state: MockState): ModelVersion {
  const access = computeAccess(model, state);
  return {
    id: model.id,
    model_key: model.model_key,
    version_tag: model.version_tag,
    series_slug: model.series_slug,
    display_name_zh: model.display_name_zh,
    display_name_en: model.display_name_en,
    description_zh: model.description_zh ?? null,
    description_en: model.description_en ?? null,
    status: model.status,
    access_type: model.access_type,
    is_guest_allowed: model.is_guest_allowed,
    is_download_allowed: model.is_download_allowed,
    is_mock: model.is_mock,
    free_guest_quota: model.free_guest_quota ?? null,
    free_user_quota: model.free_user_quota ?? null,
    default_quota_config: model.default_quota_config ?? null,
    interaction_mode: model.interaction_mode,
    delivery_types: model.delivery_types,
    input_modalities: model.input_modalities,
    output_modalities: model.output_modalities,
    output_video_mode: model.output_video_mode ?? null,
    is_zh_supported: model.is_zh_supported,
    provider_type: model.provider_type,
    adapter_type: model.adapter_type,
    render_mode: model.render_mode,
    is_ai_generated: model.is_ai_generated,
    non_commercial_notice: model.non_commercial_notice,
    ...access,
  };
}

function toAdminModel(model: AdminModel, state: MockState): AdminModel {
  return { ...model, ...computeAccess(model, state) };
}

function sortModels<T extends ModelVersion>(models: T[]): T[] {
  const seriesIndex = (slug: string) => {
    const index = (SERIES_SLUGS as readonly string[]).indexOf(slug);
    return index === -1 ? 99 : index;
  };
  return [...models].sort((a, b) => {
    const bySeries = seriesIndex(a.series_slug) - seriesIndex(b.series_slug);
    if (bySeries !== 0) return bySeries;
    return a.model_key.localeCompare(b.model_key);
  });
}

/* ---------------------------------- API ---------------------------------- */

export const mockApi = {
  auth: {
    async login(input: LoginRequest): Promise<AuthResponse> {
      await delay(260);
      const state = loadState();
      const email = input.email.trim().toLowerCase();
      const record = state.users.find((item) => item.email.toLowerCase() === email);
      if (!record || record.password !== input.password) {
        throw new ApiError(401, 'AUTH_INVALID_CREDENTIALS', isZh() ? '邮箱或密码不正确。' : 'Incorrect email or password.');
      }
      if (record.status === 'banned') throw new ApiError(403, 'AUTH_FORBIDDEN', isZh() ? '账号已被禁用。' : 'This account is banned.');
      return tokenFor(record);
    },

    async sendEmailCode(input: EmailCodeRequest): Promise<EmailCodeSentResponse> {
      return issueEmailCode(input.purpose, input.email);
    },

    async register(input: RegisterRequest): Promise<AuthResponse> {
      await delay(320);
      const state = loadState();
      const email = input.email.trim().toLowerCase();
      assertEmailFormat(email);
      if (!/^\d{4}$/.test(input.email_code ?? '')) {
        throw new ApiError(400, 'AUTH_CODE_INVALID', isZh() ? '验证码不正确，请重新输入。' : 'The verification code is incorrect.');
      }
      assertEmailCode(state, 'register', email, input.email_code);
      if (state.users.some((item) => item.email.toLowerCase() === email)) {
        throw new ApiError(409, 'AUTH_EMAIL_TAKEN', isZh() ? '该邮箱已注册。' : 'This email is already registered.');
      }
      const nickname = input.nickname?.trim();
      const record: MockUserRecord = {
        id: uid(),
        email,
        nickname: nickname ? nickname : null,
        role: 'user',
        status: 'active',
        preferred_locale: currentLocale(),
        preferred_theme: 'light',
        created_at: new Date().toISOString(),
        password: input.password,
      };
      state.users.push(record);
      delete state.emailCodes[emailCodeKey('register', email)];
      saveState(state);
      return tokenFor(record);
    },

    async requestPasswordReset(input: PasswordResetRequest): Promise<EmailCodeSentResponse> {
      return issueEmailCode('password_reset', input.email);
    },

    async confirmPasswordReset(input: PasswordResetConfirmRequest): Promise<PasswordResetResult> {
      await delay(320);
      const state = loadState();
      const email = input.email.trim().toLowerCase();
      assertEmailFormat(email);
      if (!/^\d{4}$/.test(input.code ?? '')) {
        throw new ApiError(400, 'AUTH_CODE_INVALID', isZh() ? '验证码不正确，请重新输入。' : 'The verification code is incorrect.');
      }
      const user = state.users.find((item) => item.email.toLowerCase() === email);
      if (!user) {
        throw new ApiError(400, 'AUTH_CODE_INVALID', isZh() ? '验证码不正确，请重新输入。' : 'The verification code is incorrect.');
      }
      assertEmailCode(state, 'password_reset', email, input.code);
      user.password = input.new_password;
      delete state.emailCodes[emailCodeKey('password_reset', email)];
      saveState(state);
      return { is_reset: true };
    },

    async me(): Promise<AuthUser> {
      const state = loadState();
      const { user } = requireUser(state);
      return toAuthUser(user);
    },

    async refresh(refreshToken: string): Promise<TokenPair> {
      await delay(180);
      const state = loadState();
      const prefix = 'mock-refresh.';
      if (!refreshToken.startsWith(prefix)) {
        throw new ApiError(401, 'AUTH_TOKEN_INVALID', isZh() ? '刷新令牌无效。' : 'Invalid refresh token.');
      }
      const userId = refreshToken.slice(prefix.length);
      const user = state.users.find((item) => item.id === userId);
      if (!user || user.status === 'banned') {
        throw new ApiError(401, 'AUTH_TOKEN_INVALID', isZh() ? '刷新令牌无效。' : 'Invalid refresh token.');
      }
      return tokenPairFor(user);
    },
  },

  models: {
    async list(): Promise<ModelVersion[]> {
      await delay(180);
      const state = loadState();
      const visible = state.models.filter(publicStatusVisible).map((model) => toModelSummary(model, state));
      return sortModels(visible);
    },
  },

  series: {
    async subscribe(slug: string, email: string, locale?: 'zh-CN' | 'en-US'): Promise<SeriesSubscribeResponse> {
      await delay(260);
      const state = loadState();
      if (!isSeriesSlug(slug)) {
        throw new ApiError(404, 'RESOURCE_NOT_FOUND', isZh() ? '系列不存在。' : 'Series not found.');
      }
      const resolvedLocale = locale ?? currentLocale();
      const existing = state.subscriptions.find((item) => item.series_slug === slug && item.email === email);
      if (!existing) {
        state.subscriptions.push({ series_slug: slug, email, created_at: new Date().toISOString() });
        saveState(state);
      }
      return { series_slug: slug, email, locale: resolvedLocale, is_subscribed: true };
    },
  },

  personas: {
    async list(): Promise<PersonaProfile[]> {
      await delay(200);
      const state = loadState();
      const { user } = requireUser(state);
      return state.personas
        .filter((item) => item.user_id === user.id)
        .sort((a, b) => b.created_at.localeCompare(a.created_at))
        .map(toPersonaProfile);
    },

    async create(input: CreatePersonaInput): Promise<PersonaProfile> {
      await delay(360);
      const state = loadState();
      const { user } = requireUser(state);
      const name = input.name.trim();
      if (!name) throw new ApiError(422, 'VALIDATION_ERROR', isZh() ? '请填写角色名称。' : 'Please enter a persona name.');
      if (!input.portrait_file) throw new ApiError(422, 'VALIDATION_ERROR', isZh() ? '请选择参考肖像。' : 'Please choose a portrait.');
      if (!input.ref_audio_file) throw new ApiError(422, 'VALIDATION_ERROR', isZh() ? '请上传参考录音。' : 'Please upload a recording.');

      const id = uid();
      const portraitKey = `mock/portraits/${id}.${extFor(input.portrait_file, 'png')}`;
      const audioKey = `mock/audio/${id}.${extFor(input.ref_audio_file, 'webm')}`;
      retainUrl(portraitKey, input.portrait_file);
      retainUrl(audioKey, input.ref_audio_file);
      const now = new Date().toISOString();

      const record: MockPersonaRecord = {
        id,
        user_id: user.id,
        name,
        portrait_file_key: portraitKey,
        ref_audio_file_key: audioKey,
        is_voice_consent_verified: false,
        voice_consent_at: null,
        created_at: now,
        updated_at: now,
      };
      state.personas.push(record);
      saveState(state);
      return toPersonaProfile(record);
    },

    async get(id: string): Promise<PersonaProfile> {
      await delay(160);
      const state = loadState();
      const { user } = requireUser(state);
      const record = state.personas.find((item) => item.id === id && item.user_id === user.id);
      if (!record) throw new ApiError(404, 'RESOURCE_NOT_FOUND', isZh() ? '角色底档不存在。' : 'Persona not found.');
      return toPersonaProfile(record);
    },

    async remove(id: string): Promise<{ deleted: boolean }> {
      await delay(220);
      const state = loadState();
      const { user } = requireUser(state);
      const index = state.personas.findIndex((item) => item.id === id && item.user_id === user.id);
      if (index === -1) throw new ApiError(404, 'RESOURCE_NOT_FOUND', isZh() ? '角色底档不存在。' : 'Persona not found.');
      const [removed] = state.personas.splice(index, 1);
      releaseUrl(removed.portrait_file_key);
      releaseUrl(removed.ref_audio_file_key);
      state.sessions = state.sessions.filter((session) => session.persona_profile_id !== id);
      saveState(state);
      return { deleted: true };
    },

    async consentStart(id: string): Promise<VoiceConsentChallenge> {
      await delay(280);
      const state = loadState();
      const { user } = requireUser(state);
      const record = state.personas.find((item) => item.id === id && item.user_id === user.id);
      if (!record) throw new ApiError(404, 'RESOURCE_NOT_FOUND', isZh() ? '角色底档不存在。' : 'Persona not found.');

      const digits = String(Math.floor(Math.random() * 10000)).padStart(4, '0');
      const challengeId = uid();
      consentChallenges.set(challengeId, { personaId: id, ownerId: user.id });
      const challengeText = isZh()
        ? `我确认授权 Sentiluna 使用我的参考录音进行授权核验与多模态理解，本次随机校验数字为 ${digits}。授权仅用于本人账号下的角色底档与非商业科研预览。`
        : `I confirm that I authorise Sentiluna to use my reference recording for consent verification and multimodal understanding. My random verification code is ${digits}. This consent is limited to my own persona and non-commercial research preview.`;
      return {
        challenge_id: challengeId,
        challenge_text: challengeText,
        expires_at: new Date(Date.now() + 10 * 60 * 1000).toISOString(),
      };
    },

    async consentVerify(id: string, formData: FormData): Promise<VoiceConsentVerifyResult> {
      await delay(900);
      const state = loadState();
      const { user } = requireUser(state);
      const record = state.personas.find((item) => item.id === id && item.user_id === user.id);
      if (!record) throw new ApiError(404, 'RESOURCE_NOT_FOUND', isZh() ? '角色底档不存在。' : 'Persona not found.');

      const challengeId = String(formData.get('challenge_id') ?? '');
      const audio = formData.get('audio_file');
      const challenge = consentChallenges.get(challengeId);
      if (!challengeId || !challenge || challenge.personaId !== id || challenge.ownerId !== user.id) {
        throw new ApiError(
          400,
          'CONSENT_CHALLENGE_INVALID',
          isZh() ? '授权挑战已失效，请重新生成授权句。' : 'The consent challenge is invalid. Please regenerate it.',
        );
      }
      if (!(audio instanceof Blob) || audio.size === 0) {
        throw new ApiError(
          422,
          'CONSENT_VERIFICATION_FAILED',
          isZh() ? '没有识别到清晰人声，请检查麦克风并靠近一些再试。' : 'No clear speech detected. Check your microphone and move closer.',
        );
      }

      // Duration heuristic for local demos: explicit timing seam if available, otherwise file size.
      const durationMs = lastMockConsentDurationMs;
      const tooShort = durationMs !== null ? durationMs < 3000 : audio.size < 24000;
      if (tooShort) {
        throw new ApiError(
          422,
          'CONSENT_VERIFICATION_FAILED',
          isZh()
            ? '录音太短，请完整朗读整句授权句（建议 3 秒以上）。'
            : 'Recording is too short. Please read the whole sentence (at least 3 seconds).',
        );
      }

      const now = new Date().toISOString();
      record.is_voice_consent_verified = true;
      record.voice_consent_at = now;
      record.updated_at = now;
      saveState(state);
      consentChallenges.delete(challengeId);
      lastMockConsentDurationMs = null;
      return { is_voice_consent_verified: true, voice_consent_at: now, match_score: 0.93 };
    },
  },

  sessions: {
    async create(input: CreateSessionRequest): Promise<SessionResource> {
      await delay(320);
      const state = loadState();
      const { user } = requireUser(state);
      const persona = state.personas.find(
        (item) => item.id === input.persona_profile_id && item.user_id === user.id,
      );
      if (!persona) {
        throw new ApiError(404, 'RESOURCE_NOT_FOUND', isZh() ? '角色底档不存在。' : 'Persona not found.');
      }
      if (input.interaction_mode !== 'voice_direct') {
        throw new ApiError(400, 'MODEL_UNSUPPORTED_MODE', isZh() ? 'Sentiluna 仅支持 voice_direct。' : 'Sentiluna supports voice_direct only.');
      }
      const targetModel = input.model_version_id
        ? state.models.find((item) => item.id === input.model_version_id)
        : state.models.find((item) => item.series_slug === 'muse' && !item.is_mock);
      if (!targetModel) {
        throw new ApiError(404, 'MODEL_NOT_FOUND', isZh() ? '模型版本不存在。' : 'Model version not found.');
      }
      if (targetModel.is_mock || targetModel.adapter_type === 'mock') {
        throw new ApiError(503, 'MODEL_UNAVAILABLE', isZh() ? '该系列模型服务待接入。' : 'This series model service is pending.');
      }
      if (!persona.is_voice_consent_verified) {
        throw new ApiError(
          403,
          'CONSENT_NOT_VERIFIED',
          isZh() ? '该角色底档尚未完成音色授权朗读核验。' : 'This persona has not passed voice consent verification.',
        );
      }
      const id = uid();
      const locale = input.locale ?? 'zh-CN';
      const createdAt = new Date().toISOString();
      state.sessions.push({
        id,
        owner_id: user.id,
        persona_profile_id: persona.id,
        interaction_mode: input.interaction_mode,
        delivery_type: input.delivery_type,
        locale,
        created_at: createdAt,
      });
      saveState(state);
      return {
        id,
        persona_profile_id: persona.id,
        model_version_id: targetModel.id,
        interaction_mode: input.interaction_mode,
        delivery_type: input.delivery_type,
        status: 'created',
        worker_session_id: null,
        ws_path: input.delivery_type === 'realtime_stream' ? `/ws/v1/sessions/${id}` : null,
        locale,
        created_at: createdAt,
        is_ai_generated: true,
        non_commercial_notice: isZh()
          ? '非商业科研预览（Non-commercial research preview）'
          : 'Non-commercial research preview (非商业科研预览)',
      };
    },

    async turnMp4(sessionId: string, audioFile: File, signal?: AbortSignal): Promise<TurnMp4Result> {
      const state = loadState();
      const { user } = requireUser(state);
      const session = state.sessions.find((item) => item.id === sessionId && item.owner_id === user.id);
      if (!session) throw new ApiError(404, 'RESOURCE_NOT_FOUND', isZh() ? '会话不存在。' : 'Session not found.');
      if (session.delivery_type !== 'turn_mp4') {
        throw new ApiError(400, 'MODEL_UNSUPPORTED_MODE', isZh() ? '该会话不是按轮生成模式。' : 'This session is not turn_mp4.');
      }
      if (!audioFile || audioFile.size === 0) {
        throw new ApiError(422, 'VALIDATION_ERROR', isZh() ? '请选择聊天音频。' : 'Please choose chat audio.');
      }
      await delay(1800, signal);

      const key = `mock/audio/turn-${sessionId}-${Date.now()}.wav`;
      const wav = createMockReplyWavBlob(1200);
      const url = retainUrl(key, wav) ?? '';
      const replies = isZh()
        ? [
            '我在听。你今天的声音里，好像藏着一点疲惫，愿意和我说说吗？',
            '谢谢你愿意分享这些。我们可以慢慢来，从最想说的那一件事开始。',
          ]
        : [
            'I am listening. There seems to be a little tiredness in your voice today — would you like to tell me about it?',
            'Thank you for sharing that. We can take it slowly, starting from the one thing you want to say most.',
          ];
      return {
        turn_id: uid(),
        reply_text: replies[Math.floor(Math.random() * replies.length)],
        audio_url: url,
        video_mp4_url: 'mock://muse-stage',
        duration_ms: 4200,
        is_ai_generated: true,
        non_commercial_notice: isZh()
          ? '非商业科研预览（Non-commercial research preview）'
          : 'Non-commercial research preview (非商业科研预览)',
      };
    },
  },

  passes: {
    async preview(passPlain: string): Promise<PassPreview> {
      await delay(280);
      const state = loadState();
      const { user } = requireUser(state);
      const def = resolvePass(state, passPlain);
      if (!def) throw new ApiError(404, 'PASS_NOT_FOUND', isZh() ? '通行票无效。' : 'Invalid Pass.');
      assertPassUsable(state, user.id, def);
      return {
        ticket_type: def.ticket_type,
        duration_hours: def.duration_hours,
        is_unlimited_quota: def.is_unlimited_quota,
        max_concurrency: def.max_concurrency,
        quota_config: def.quota_config ? { ...def.quota_config } : null,
        scope_type: def.scope_type,
        allowed_targets: [...def.allowed_targets],
        applicable_models: buildApplicableModels(state, def.scope_type, def.allowed_targets),
      };
    },

    async redeem(passPlain: string, idempotencyKey: string): Promise<RedeemResult> {
      await delay(480);
      const state = loadState();
      const { user } = requireUser(state);
      const idemKey = `${user.id}:${idempotencyKey}`;
      const existingResult = state.idempotency[idemKey]?.result as RedeemResult | undefined;
      if (existingResult) return { ...existingResult, is_replayed: true };

      const def = resolvePass(state, passPlain);
      if (!def) throw new ApiError(404, 'PASS_NOT_FOUND', isZh() ? '通行票无效。' : 'Invalid Pass.');
      assertPassUsable(state, user.id, def);

      const now = new Date();
      const entitlement: EntitlementSummary = {
        id: uid(),
        ticket_type: def.ticket_type,
        status: 'active',
        scope_type: def.scope_type,
        allowed_targets: [...def.allowed_targets],
        is_unlimited_quota: def.is_unlimited_quota,
        max_concurrency: def.max_concurrency,
        quota_config: def.quota_config ? { ...def.quota_config } : null,
        starts_at: now.toISOString(),
        expires_at: new Date(now.getTime() + def.duration_hours * 3600 * 1000).toISOString(),
        source_masked_pass: maskPassCode(def.pass_plain),
      };
      state.entitlements.push(entitlement);
      state.entitlementOwners[entitlement.id] = user.id;
      state.redemptions[user.id] = state.redemptions[user.id] ?? {};
      state.redemptions[user.id][def.pass_plain] = {
        entitlement_id: entitlement.id,
        redeemed_at: now.toISOString(),
      };
      // If this plaintext belongs to a tracked pass/grant, mark them claimed/used.
      const normalized = normalizePass(def.pass_plain);
      const passEntry = Object.entries(state.passPlains).find(([, plain]) => normalizePass(plain) === normalized);
      if (passEntry) {
        const [passId] = passEntry;
        const passItem = state.passes.find((item) => item.id === passId);
        if (passItem) {
          passItem.status = 'used';
          passItem.activated_count = Math.min(passItem.max_activations, passItem.activated_count + 1);
        }
        const grant = state.passGrants.find((item) => item.pass_id === passId && item.status === 'unclaimed');
        if (grant) {
          grant.status = 'claimed';
          grant.claimed_at = now.toISOString();
        }
      }
      const result: RedeemResult = { entitlement, is_replayed: false };
      state.idempotency[idemKey] = { result };
      saveState(state);
      return result;
    },
  },

  passApplications: {
    async create(input: PassApplicationCreateRequest): Promise<PassApplication> {
      await delay(320);
      const state = loadState();
      const { user } = requireUser(state);
      const contactEmail = (input.contact_email ?? '').trim().toLowerCase();
      assertEmailFormat(contactEmail);
      const realName = (input.real_name ?? '').trim();
      const organization = (input.organization ?? '').trim();
      const department = (input.department ?? '').trim();
      const educationInfo = (input.education_info ?? '').trim();
      const reason = (input.reason ?? '').trim();
      if (!realName || realName.length > 64) validationError(isZh() ? '请填写姓名（1–64 字）。' : 'Enter your full name (1-64 characters).');
      if (!organization || organization.length > 128) validationError(isZh() ? '请填写学校或单位（1–128 字）。' : 'Enter your school or organization (1-128 characters).');
      if (!department || department.length > 128) validationError(isZh() ? '请填写院系或部门（1–128 字）。' : 'Enter your department (1-128 characters).');
      if (!APPLICATION_IDENTITY_TYPES.includes(input.identity_type)) validationError(isZh() ? '身份类型不合法。' : 'Invalid identity type.');
      if (!educationInfo || educationInfo.length > 1000) validationError(isZh() ? '请填写教育资格说明（1–1000 字）。' : 'Enter your education qualification (1-1000 characters).');
      if (!reason || reason.length > 1000) validationError(isZh() ? '请填写申请说明（1–1000 字）。' : 'Enter the reason for applying (1-1000 characters).');
      const requested = input.requested_series ?? [];
      if (!Array.isArray(requested) || requested.length > 5 || requested.some((slug) => typeof slug !== 'string' || !isSeriesSlug(slug))) {
        validationError(isZh() ? '意向系列不合法。' : 'Invalid requested series.');
      }
      if (state.passApplications.some((item) => item.user_id === user.id && item.status === 'pending')) {
        throw new ApiError(409, 'PASS_APPLICATION_PENDING', isZh() ? '你已有一条审核中的申请，请等待审核结果。' : 'You already have a pending application.');
      }
      const now = new Date().toISOString();
      const record: PassApplicationAdmin = {
        id: uid(),
        user_id: user.id,
        user_email: user.email,
        user_nickname: user.nickname,
        contact_email: contactEmail,
        real_name: realName,
        organization,
        department,
        identity_type: input.identity_type,
        education_info: educationInfo,
        reason,
        requested_series: [...new Set(requested)],
        status: 'pending',
        review_note: null,
        delivery_mode: null,
        reviewed_at: null,
        created_at: now,
        updated_at: now,
      };
      state.passApplications.push(record);
      saveState(state);
      return toPassApplication(record);
    },

    async mine(): Promise<PassApplication[]> {
      await delay(200);
      const state = loadState();
      const { user } = requireUser(state);
      return state.passApplications
        .filter((item) => item.user_id === user.id)
        .sort((a, b) => b.created_at.localeCompare(a.created_at))
        .map(toPassApplication);
    },
  },

  account: {
    async summary(): Promise<AccountSummary> {
      await delay(220);
      const state = loadState();
      const { user } = requireUser(state);
      const now = Date.now();
      const entitlements: EntitlementSummary[] = state.entitlements
        .filter((item) => state.entitlementOwners[item.id] === user.id)
        .map((item) => ({
          ...item,
          status:
            item.status === 'active' && new Date(item.expires_at).getTime() <= now ? 'expired' : item.status,
        }));
      const hasUnlimited = entitlements.some(
        (item) => item.status === 'active' && item.is_unlimited_quota && new Date(item.expires_at).getTime() > now,
      );
      const models = sortModels(
        state.models
          .filter(publicStatusVisible)
          .map((model) => toModelSummary(model, state)),
      );
      const granted_passes = state.passGrants
        .filter((item) => item.user_id === user.id)
        .sort((a, b) => b.created_at.localeCompare(a.created_at))
        .map((item) => toAccountGrant(state, item));
      return {
        user: toAuthUser(user),
        role: user.role,
        entitlements,
        usage_today: {
          usage_date: new Date().toISOString().slice(0, 10),
          turns_used: entitlements.length > 0 ? 3 : 0,
          video_seconds_used: hasUnlimited ? 42 : entitlements.length > 0 ? 42 : 0,
        },
        models,
        granted_passes,
      };
    },

    async passGrants(): Promise<AccountPassGrant[]> {
      await delay(200);
      const state = loadState();
      const { user } = requireUser(state);
      return state.passGrants
        .filter((item) => item.user_id === user.id)
        .sort((a, b) => b.created_at.localeCompare(a.created_at))
        .map((item) => toAccountGrant(state, item));
    },
  },

  admin: {
    async listModels(): Promise<AdminModel[]> {
      await delay(220);
      const state = loadState();
      requireAdmin(state);
      return sortModels(state.models.map((model) => toAdminModel(model, state)));
    },

    async getModel(id: string): Promise<AdminModel> {
      await delay(160);
      const state = loadState();
      requireAdmin(state);
      const model = state.models.find((item) => item.id === id);
      if (!model) throw new ApiError(404, 'MODEL_NOT_FOUND', isZh() ? '模型不存在。' : 'Model not found.');
      return toAdminModel(model, state);
    },

    async patchModel(id: string, patch: AdminModelPatch): Promise<AdminModel> {
      await delay(320);
      const state = loadState();
      requireAdmin(state);
      const model = state.models.find((item) => item.id === id);
      if (!model) throw new ApiError(404, 'MODEL_NOT_FOUND', isZh() ? '模型不存在。' : 'Model not found.');
      if (patch.status !== undefined) model.status = patch.status;
      if (patch.access_type !== undefined) model.access_type = patch.access_type;
      if (patch.is_guest_allowed !== undefined) model.is_guest_allowed = patch.is_guest_allowed;
      if (patch.is_download_allowed !== undefined) model.is_download_allowed = patch.is_download_allowed;
      if (patch.is_mock !== undefined) model.is_mock = patch.is_mock;
      if (patch.engine_config !== undefined) model.engine_config = patch.engine_config;
      if (patch.free_guest_quota !== undefined) model.free_guest_quota = patch.free_guest_quota;
      if (patch.free_user_quota !== undefined) model.free_user_quota = patch.free_user_quota;
      if (patch.default_quota_config !== undefined) model.default_quota_config = patch.default_quota_config;
      model.updated_at = new Date().toISOString();
      saveState(state);
      return toAdminModel(model, state);
    },

    // Contract v0.2.0: GET/POST /admin/passes, GET /admin/passes/batches.
    async listPasses(query: AdminPassListQuery = {}): Promise<PassListResponse> {
      await delay(200);
      const state = loadState();
      requireAdmin(state);
      let items = [...state.passes].sort((a, b) => b.created_at.localeCompare(a.created_at));
      if (query.batch_id) items = items.filter((item) => item.batch_id === query.batch_id);
      if (query.ticket_type) items = items.filter((item) => item.ticket_type === query.ticket_type);
      if (query.status) items = items.filter((item) => item.status === query.status);
      const total = items.length;
      const offset = Math.max(0, query.offset ?? 0);
      const limit = Math.min(200, Math.max(1, query.limit ?? 50));
      return { items: items.slice(offset, offset + limit), total };
    },

    async listPassBatches(): Promise<PassBatch[]> {
      await delay(200);
      const state = loadState();
      requireAdmin(state);
      return [...state.passBatches].sort((a, b) => b.created_at.localeCompare(a.created_at));
    },

    async createPassBatch(input: PassBatchCreateRequest): Promise<AdminPassGenerationResponse> {
      await delay(380);
      const state = loadState();
      const admin = requireAdmin(state);
      const normalized = validatePassBatchInput(input);

      const batchId = uid();
      const now = new Date().toISOString();
      const origin = typeof window !== 'undefined' && window.location ? window.location.origin : '';
      const batch: PassBatch = {
        id: batchId,
        batch_name: normalized.batch_name,
        note: normalized.note,
        ticket_type: normalized.ticket_type,
        scope_type: normalized.scope_type,
        allowed_targets: normalized.allowed_targets,
        duration_hours: normalized.duration_hours,
        is_unlimited_quota: normalized.is_unlimited_quota,
        max_concurrency: normalized.max_concurrency,
        quota_config: normalized.quota_config,
        is_canary_allowed: normalized.is_canary_allowed,
        quantity: normalized.quantity,
        activated_count: 0,
        redeem_deadline_at: normalized.redeem_deadline_at,
        created_by: admin.id,
        created_at: now,
      };

      const generated: AdminPassGenerationResponse['passes'] = [];
      const listItems: PassListItem[] = [];
      for (let index = 0; index < normalized.quantity; index += 1) {
        const plain = generatePassPlain();
        const id = uid();
        const masked = maskPassCode(plain);
        state.passPlains[id] = plain;
        generated.push({
          id,
          pass_plain: plain,
          masked_pass: masked,
          invite_url: `${origin}/redeem?pass=${plain}`,
          status: 'unused',
        });
        listItems.push({
          id,
          batch_id: batchId,
          masked_pass: masked,
          ticket_type: normalized.ticket_type,
          status: 'unused',
          max_activations: normalized.max_activations,
          activated_count: 0,
          duration_hours: normalized.duration_hours,
          scope_type: normalized.scope_type,
          allowed_targets: normalized.allowed_targets,
          is_unlimited_quota: normalized.is_unlimited_quota,
          max_concurrency: normalized.max_concurrency,
          redeem_deadline_at: normalized.redeem_deadline_at,
          created_at: now,
        });
      }
      state.passBatches.push(batch);
      state.passes.push(...listItems);
      saveState(state);
      return { batch, passes: generated };
    },

    async listPassApplications(status?: PassApplicationStatus): Promise<PassApplicationAdmin[]> {
      await delay(220);
      const state = loadState();
      requireAdmin(state);
      if (status !== undefined && !APPLICATION_STATUSES.includes(status)) {
        validationError(isZh() ? '申请状态不合法。' : 'Invalid application status.');
      }
      return state.passApplications
        .filter((item) => !status || item.status === status)
        .sort((a, b) => b.created_at.localeCompare(a.created_at))
        .map((item) => ({ ...item, requested_series: [...item.requested_series] }));
    },

    async approvePassApplication(id: string, input: PassApplicationApproveRequest): Promise<PassGrant> {
      await delay(340);
      const state = loadState();
      requireAdmin(state);
      const application = state.passApplications.find((item) => item.id === id);
      if (!application) throw new ApiError(404, 'RESOURCE_NOT_FOUND', isZh() ? '申请不存在。' : 'Application not found.');
      if (application.status !== 'pending') {
        throw new ApiError(409, 'PASS_APPLICATION_NOT_PENDING', isZh() ? '该申请已不在待审核状态。' : 'This application is no longer pending.');
      }
      const pass = state.passes.find((item) => item.id === input.pass_id);
      if (!pass) throw new ApiError(404, 'PASS_NOT_FOUND', isZh() ? '通行票不存在。' : 'Pass not found.');
      const deadlinePassed = pass.redeem_deadline_at ? new Date(pass.redeem_deadline_at).getTime() <= Date.now() : false;
      const alreadyGranted = state.passGrants.some((item) => item.pass_id === pass.id);
      if (pass.status !== 'unused' || deadlinePassed || alreadyGranted) {
        throw new ApiError(409, 'PASS_GRANT_UNAVAILABLE', isZh() ? '所选通行票不可用或已被发放。' : 'The selected Pass is unavailable or already granted.');
      }
      if (input.delivery_mode !== 'email' && input.delivery_mode !== 'account') {
        validationError(isZh() ? '发放方式不合法。' : 'Invalid delivery mode.');
      }
      const note = input.note ? input.note.trim() : null;
      if (note && note.length > 500) {
        validationError(isZh() ? '审核备注不能超过 500 字。' : 'Review note must be at most 500 characters.');
      }
      if (!state.passPlains[pass.id]) {
        const plain = generatePassPlain();
        state.passPlains[pass.id] = plain;
        pass.masked_pass = maskPassCode(plain);
      }
      const now = new Date().toISOString();
      const grant: MockState['passGrants'][number] = {
        id: uid(),
        application_id: application.id,
        pass_id: pass.id,
        user_id: application.user_id,
        contact_email: application.contact_email,
        delivery_mode: input.delivery_mode,
        masked_pass: pass.masked_pass,
        status: 'unclaimed',
        emailed_at: input.delivery_mode === 'email' ? now : null,
        claimed_at: null,
        created_at: now,
      };
      state.passGrants.push(grant);
      application.status = 'approved';
      application.review_note = note;
      application.delivery_mode = input.delivery_mode;
      application.reviewed_at = now;
      application.updated_at = now;
      saveState(state);
      return { ...grant };
    },

    async rejectPassApplication(id: string, input: PassApplicationRejectRequest): Promise<PassApplication> {
      await delay(300);
      const state = loadState();
      requireAdmin(state);
      const application = state.passApplications.find((item) => item.id === id);
      if (!application) throw new ApiError(404, 'RESOURCE_NOT_FOUND', isZh() ? '申请不存在。' : 'Application not found.');
      if (application.status !== 'pending') {
        throw new ApiError(409, 'PASS_APPLICATION_NOT_PENDING', isZh() ? '该申请已不在待审核状态。' : 'This application is no longer pending.');
      }
      const reason = (input.reason ?? '').trim();
      if (!reason || reason.length > 1000) {
        validationError(isZh() ? '请填写拒绝原因（1–1000 字）。' : 'Enter a rejection reason (1-1000 characters).');
      }
      const now = new Date().toISOString();
      application.status = 'rejected';
      application.review_note = reason;
      application.delivery_mode = null;
      application.reviewed_at = now;
      application.updated_at = now;
      saveState(state);
      return toPassApplication(application);
    },
  },
};

interface NormalizedPassBatchInput {
  batch_name: string;
  note: string | null;
  ticket_type: 'tide_pass' | 'swell_pass';
  scope_type: 'restricted' | 'unrestricted';
  allowed_targets: string[];
  quantity: number;
  max_activations: number;
  duration_hours: number;
  redeem_deadline_at: string | null;
  is_unlimited_quota: boolean;
  max_concurrency: number;
  quota_config: PassBatch['quota_config'];
  is_canary_allowed: boolean;
}

function validatePassBatchInput(input: PassBatchCreateRequest): NormalizedPassBatchInput {
  const fail = (message: string): never => {
    throw new ApiError(422, 'VALIDATION_ERROR', message);
  };
  const batchName = (input.batch_name ?? '').trim();
  if (!batchName || batchName.length > 100) {
    fail(isZh() ? '请填写批次名称（1–100 字）。' : 'Enter a batch name (1–100 characters).');
  }
  const note = input.note ? input.note.trim() : null;
  if (note && note.length > 500) fail(isZh() ? '内部备注不能超过 500 字。' : 'Internal note must be at most 500 characters.');
  if (input.ticket_type !== 'tide_pass' && input.ticket_type !== 'swell_pass') {
    fail(isZh() ? '票种不合法。' : 'Invalid ticket type.');
  }
  const isTide = input.ticket_type === 'tide_pass';
  if (!Number.isInteger(input.quantity) || input.quantity < 1 || input.quantity > 5000) {
    fail(isZh() ? '生成数量需为 1–5000 的整数。' : 'Quantity must be an integer between 1 and 5000.');
  }
  const maxActivations = input.max_activations ?? 1;
  if (!Number.isInteger(maxActivations) || maxActivations < 1 || maxActivations > 100) {
    fail(isZh() ? '每张可激活人数需为 1–100 的整数。' : 'Max activations must be an integer between 1 and 100.');
  }
  const duration = input.duration_hours ?? (isTide ? null : 168);
  if (duration === null || !Number.isInteger(duration) || duration < 1 || duration > 8760) {
    fail(isZh() ? '有效时长必填，范围 1–8760 小时，不允许永久。' : 'Duration is required: 1–8760 hours, no permanent option.');
  }
  let deadline: string | null = null;
  if (input.redeem_deadline_at) {
    const parsed = new Date(input.redeem_deadline_at);
    if (Number.isNaN(parsed.getTime()) || parsed.getTime() <= Date.now()) {
      fail(isZh() ? '兑换截止时间必须晚于当前时间。' : 'The redemption deadline must be in the future.');
    }
    deadline = parsed.toISOString();
  }
  if (input.scope_type !== 'restricted' && input.scope_type !== 'unrestricted') {
    fail(isZh() ? '授权范围不合法。' : 'Invalid scope type.');
  }
  const rawTargets = input.allowed_targets ?? [];
  if (input.scope_type === 'restricted') {
    if (rawTargets.length === 0) {
      fail(isZh() ? '有模型限制时至少选择一个授权目标。' : 'Select at least one target when scope is restricted.');
    }
  } else if (rawTargets.length > 0) {
    fail(isZh() ? '无模型限制时授权目标必须为空。' : 'Unrestricted scope requires empty allowed targets.');
  }
  for (const target of rawTargets) {
    if (!/^(series|model):[a-z0-9][a-z0-9._-]*$/.test(target)) {
      fail(isZh() ? '授权目标格式不合法。' : 'Invalid allowed target.');
    }
  }
  const maxConcurrency = input.max_concurrency ?? (isTide ? 3 : 1);
  if (!Number.isInteger(maxConcurrency) || maxConcurrency < 1 || maxConcurrency > 10) {
    fail(isZh() ? '并发上限需为 1–10 的整数。' : 'Max concurrency must be an integer between 1 and 10.');
  }
  const isUnlimited = input.is_unlimited_quota ?? isTide;
  const quotaConfig = input.quota_config ?? null;
  if (quotaConfig) {
    // Contract QuotaConfig: all three keys are required when non-null.
    for (const key of ['daily_turns', 'daily_video_seconds', 'max_concurrency'] as const) {
      const value = (quotaConfig as Record<string, unknown>)[key];
      if (typeof value !== 'number' || !Number.isInteger(value)) {
        fail(
          isZh()
            ? `quota_config.${key} 必填且为整数。`
            : `quota_config.${key} is required and must be an integer.`,
        );
      }
    }
    if (quotaConfig.daily_turns < 0 || quotaConfig.daily_video_seconds < 0) {
      fail(isZh() ? '每日额度不能为负数。' : 'Daily quota values must be non-negative.');
    }
    if (quotaConfig.max_concurrency < 1 || quotaConfig.max_concurrency > 10) {
      fail(isZh() ? 'quota_config.max_concurrency 需为 1–10。' : 'quota_config.max_concurrency must be 1–10.');
    }
  }
  return {
    batch_name: batchName,
    note,
    ticket_type: input.ticket_type,
    scope_type: input.scope_type,
    allowed_targets: input.scope_type === 'restricted' ? [...rawTargets] : [],
    quantity: input.quantity,
    max_activations: maxActivations,
    duration_hours: duration as number,
    redeem_deadline_at: deadline,
    is_unlimited_quota: isUnlimited,
    max_concurrency: maxConcurrency,
    quota_config: quotaConfig,
    is_canary_allowed: input.is_canary_allowed ?? false,
  };
}

function buildApplicableModels(
  state: MockState,
  scopeType: 'restricted' | 'unrestricted',
  targets: string[],
): PassApplicableModel[] {
  const publicModels = state.models.filter(publicStatusVisible);
  if (scopeType === 'unrestricted') {
    return publicModels.map((model) => ({
      target: `model:${model.model_key}`,
      series_slug: model.series_slug,
      model_key: model.model_key,
      name_zh: model.display_name_zh,
      name_en: model.display_name_en,
    }));
  }
  const result: PassApplicableModel[] = [];
  for (const target of targets) {
    if (target.startsWith('model:')) {
      const key = target.slice('model:'.length);
      const model = publicModels.find((item) => item.model_key === key);
      if (model) {
        result.push({
          target,
          series_slug: model.series_slug,
          model_key: model.model_key,
          name_zh: model.display_name_zh,
          name_en: model.display_name_en,
        });
      } else {
        result.push({ target, series_slug: null, model_key: key, name_zh: key, name_en: key });
      }
    } else if (target.startsWith('series:')) {
      const slug = target.slice('series:'.length);
      const model = publicModels.find((item) => item.series_slug === slug);
      const seriesName = isSeriesSlug(slug) ? SERIES[slug].name : slug;
      result.push({
        target,
        series_slug: slug,
        model_key: model?.model_key ?? null,
        name_zh: model ? model.display_name_zh : `${seriesName} 系列`,
        name_en: model ? model.display_name_en : `${seriesName} series`,
      });
    }
  }
  return result;
}

/** Test helper: reset the mock store and transient maps. */
export function resetMockRuntime(): void {
  for (const key of fileUrlMap.keys()) releaseUrl(key);
  consentChallenges.clear();
  lastMockConsentDurationMs = null;
  resetMockState();
}
