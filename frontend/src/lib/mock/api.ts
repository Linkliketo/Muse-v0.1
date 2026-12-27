import { ApiError } from '../api/errors';
import type {
  AccountSummary,
  AdminModel,
  AdminModelPatch,
  AuthResponse,
  AuthUser,
  CreatePersonaInput,
  CreateSessionRequest,
  Entitlement,
  LoginRequest,
  ModelVersion,
  PassPreview,
  PassRedeemResult,
  PersonaProfile,
  RegisterRequest,
  RequiredAction,
  TokenPair,
  SessionResource,
  TurnMp4Result,
  VoiceConsentChallenge,
  VoiceConsentVerifyResult,
} from '../api/types';
import { loadStoredSession } from '../auth/session';
import { SERIES_SLUGS } from '../constants/series';
import { createMockReplyWavBlob } from '../media/pcm';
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

function findPass(passPlain: string): MockPassDefinition | undefined {
  const normalized = normalizePass(passPlain);
  return MOCK_PASSES.find((item) => item.pass_plain.toUpperCase() === normalized);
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

    async register(input: RegisterRequest): Promise<AuthResponse> {
      await delay(320);
      const state = loadState();
      const email = input.email.trim().toLowerCase();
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
      saveState(state);
      return tokenFor(record);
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
    async subscribe(slug: string, email: string): Promise<{ subscribed: boolean }> {
      await delay(260);
      const state = loadState();
      if (!state.subscriptions.some((item) => item.series_slug === slug && item.email === email)) {
        state.subscriptions.push({ series_slug: slug, email, created_at: new Date().toISOString() });
        saveState(state);
      }
      return { subscribed: true };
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
        ? `我确认授权 Sentiluna 使用我的声音进行音色克隆，本次随机校验数字为 ${digits}。授权仅用于本人账号下的角色底档与非商业科研预览。`
        : `I confirm that I authorise Sentiluna to clone my voice. My random verification code is ${digits}. This consent is limited to my own persona and non-commercial research preview.`;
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
        throw new ApiError(400, 'MODEL_UNSUPPORTED_MODE', isZh() ? 'Muse-v0.1 仅支持 voice_direct。' : 'Muse-v0.1 supports voice_direct only.');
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
        interaction_mode: input.interaction_mode,
        delivery_type: input.delivery_type,
        status: 'created',
        worker_session_id: null,
        ws_path: input.delivery_type === 'realtime_stream' ? `/ws/v1/sessions/${id}` : null,
        locale,
        created_at: createdAt,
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
      };
    },
  },

  passes: {
    async preview(passPlain: string): Promise<PassPreview> {
      await delay(280);
      const state = loadState();
      const { user } = requireUser(state);
      const def = findPass(passPlain);
      if (!def) throw new ApiError(404, 'PASS_NOT_FOUND', isZh() ? '通行票无效。' : 'Invalid Pass.');
      assertPassUsable(state, user.id, def);
      return {
        ticket_type: def.ticket_type,
        scope_type: def.scope_type,
        allowed_targets: [...def.allowed_targets],
        duration_hours: def.duration_hours,
        is_unlimited_quota: def.is_unlimited_quota,
        max_concurrency: def.max_concurrency,
        quota_config: { ...def.quota_config },
      };
    },

    async redeem(passPlain: string, idempotencyKey: string): Promise<PassRedeemResult> {
      await delay(480);
      const state = loadState();
      const { user } = requireUser(state);
      const idemKey = `${user.id}:${idempotencyKey}`;
      const existingResult = state.idempotency[idemKey]?.result as PassRedeemResult | undefined;
      if (existingResult) return existingResult;

      const def = findPass(passPlain);
      if (!def) throw new ApiError(404, 'PASS_NOT_FOUND', isZh() ? '通行票无效。' : 'Invalid Pass.');
      assertPassUsable(state, user.id, def);

      const now = new Date();
      const entitlement: Entitlement = {
        id: uid(),
        ticket_type: def.ticket_type,
        scope_type: def.scope_type,
        allowed_targets: [...def.allowed_targets],
        is_unlimited_quota: def.is_unlimited_quota,
        max_concurrency: def.max_concurrency,
        quota_config: { ...def.quota_config },
        starts_at: now.toISOString(),
        expires_at: new Date(now.getTime() + def.duration_hours * 3600 * 1000).toISOString(),
        status: 'active',
        source_mask: `${def.pass_plain.slice(0, 8)}****-****-${def.pass_plain.slice(-4)}`,
      };
      state.entitlements.push(entitlement);
      state.entitlementOwners[entitlement.id] = user.id;
      state.redemptions[user.id] = state.redemptions[user.id] ?? {};
      state.redemptions[user.id][def.pass_plain] = {
        entitlement_id: entitlement.id,
        redeemed_at: now.toISOString(),
      };
      const result: PassRedeemResult = {
        entitlement_id: entitlement.id,
        ticket_type: entitlement.ticket_type,
        starts_at: entitlement.starts_at,
        expires_at: entitlement.expires_at,
        is_unlimited_quota: entitlement.is_unlimited_quota,
        allowed_targets: entitlement.allowed_targets,
        scope_type: entitlement.scope_type,
      };
      state.idempotency[idemKey] = { result };
      saveState(state);
      return result;
    },
  },

  account: {
    async summary(): Promise<AccountSummary> {
      await delay(220);
      const state = loadState();
      const { user } = requireUser(state);
      const entitlements = state.entitlements.filter(
        (item) => state.entitlementOwners[item.id] === user.id,
      );
      const hasUnlimited = entitlements.some(
        (item) =>
          item.status === 'active' &&
          item.is_unlimited_quota &&
          new Date(item.expires_at).getTime() > Date.now(),
      );
      const zh = isZh();
      const now = Date.now();
      return {
        user: toAuthUser(user),
        entitlements,
        today_turns_used: entitlements.length > 0 ? 3 : 0,
        today_turns_limit: hasUnlimited ? null : 20,
        today_video_seconds_used: entitlements.length > 0 ? 42 : 0,
        today_video_seconds_limit: hasUnlimited ? null : 300,
        conversations: [
          {
            id: '00000000-0000-4000-8000-000000000401',
            title: zh ? '第一次和「望月」聊天' : 'First chat with "Wangyue"',
            model_name: 'Muse Voice-Direct',
            updated_at: new Date(now - 36 * 3600 * 1000).toISOString(),
            turns: 6,
          },
          {
            id: '00000000-0000-4000-8000-000000000402',
            title: zh ? '关于今天的心情' : 'About how I feel today',
            model_name: 'Muse Voice-Direct',
            updated_at: new Date(now - 3 * 24 * 3600 * 1000).toISOString(),
            turns: 4,
          },
        ],
      };
    },
  },

  admin: {
    async listModels(): Promise<AdminModel[]> {
      await delay(220);
      const state = loadState();
      requireAdmin(state);
      return sortModels(state.models.map((model) => toAdminModel(model, state)));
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
  },
};

/** Test helper: reset the mock store and transient maps. */
export function resetMockRuntime(): void {
  for (const key of fileUrlMap.keys()) releaseUrl(key);
  consentChallenges.clear();
  lastMockConsentDurationMs = null;
  resetMockState();
}
