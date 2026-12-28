import { API_BASE, buildWsUrl, request } from './client';
import type {
  AccountPassGrant,
  AccountSummary,
  AdminModel,
  AdminModelPatch,
  AdminPassApplicationList,
  AdminPassGenerationResponse,
  AdminPassListQuery,
  AuthResponse,
  AuthUser,
  CreatePersonaInput,
  CreateSessionRequest,
  EmailCodeRequest,
  EmailCodeSentResponse,
  LoginRequest,
  ModelListResponse,
  ModelVersion,
  PassApplication,
  PassApplicationAdmin,
  PassApplicationApproveRequest,
  PassApplicationCreateRequest,
  PassApplicationList,
  PassApplicationRejectRequest,
  PassApplicationStatus,
  PassBatch,
  PassBatchCreateRequest,
  PassBatchListResponse,
  PassGrant,
  PassGrantList,
  PassListResponse,
  PassPreview,
  PasswordResetConfirmRequest,
  PasswordResetRequest,
  PasswordResetResult,
  PersonaProfile,
  RedeemResult,
  RegisterRequest,
  SeriesSubscribeResponse,
  SessionResource,
  TokenPair,
  TurnMp4Result,
  VoiceConsentChallenge,
  VoiceConsentVerifyResult,
} from './types';
import { mockApi } from '../mock/api';

/**
 * Production/local default is the real FastAPI backend (`false`).
 * Opt into Mock only explicitly: `npm run dev:mock` (vite --mode mock) or VITE_USE_MOCK=true.
 */
export const USE_MOCK = (import.meta.env.VITE_USE_MOCK ?? 'false') === 'true';

/**
 * Typed API surface. Every endpoint path and payload matches contract §5 /
 * PRD §16.2; fields that are still pending contracts/openapi.yaml are marked.
 */
export const api = {
  auth: {
    login(input: LoginRequest): Promise<AuthResponse> {
      if (USE_MOCK) return mockApi.auth.login(input);
      return request<AuthResponse>('/auth/login', { method: 'POST', json: input, auth: false });
    },
    sendEmailCode(input: EmailCodeRequest): Promise<EmailCodeSentResponse> {
      if (USE_MOCK) return mockApi.auth.sendEmailCode(input);
      return request<EmailCodeSentResponse>('/auth/email-code', { method: 'POST', json: input, auth: false });
    },
    register(input: RegisterRequest): Promise<AuthResponse> {
      if (USE_MOCK) return mockApi.auth.register(input);
      return request<AuthResponse>('/auth/register', { method: 'POST', json: input, auth: false });
    },
    requestPasswordReset(input: PasswordResetRequest): Promise<EmailCodeSentResponse> {
      if (USE_MOCK) return mockApi.auth.requestPasswordReset(input);
      return request<EmailCodeSentResponse>('/auth/password-reset/request', {
        method: 'POST',
        json: input,
        auth: false,
      });
    },
    confirmPasswordReset(input: PasswordResetConfirmRequest): Promise<PasswordResetResult> {
      if (USE_MOCK) return mockApi.auth.confirmPasswordReset(input);
      return request<PasswordResetResult>('/auth/password-reset/confirm', {
        method: 'POST',
        json: input,
        auth: false,
      });
    },
    me(): Promise<AuthUser> {
      if (USE_MOCK) return mockApi.auth.me();
      return request<AuthUser>('/me');
    },
    refresh(refreshToken: string): Promise<TokenPair> {
      if (USE_MOCK) return mockApi.auth.refresh(refreshToken);
      return request<TokenPair>('/auth/refresh', {
        method: 'POST',
        json: { refresh_token: refreshToken },
        auth: false,
      });
    },
  },

  models: {
    list(): Promise<ModelVersion[]> {
      if (USE_MOCK) return mockApi.models.list();
      // Contract v0.1.0: GET /models -> { data: { items: ModelSummary[] } }
      return request<ModelListResponse>('/models').then((res) => res.items);
    },
  },

  series: {
    subscribe(slug: string, email: string, locale: 'zh-CN' | 'en-US'): Promise<SeriesSubscribeResponse> {
      if (USE_MOCK) return mockApi.series.subscribe(slug, email, locale);
      return request<SeriesSubscribeResponse>(`/series/${encodeURIComponent(slug)}/subscribe`, {
        method: 'POST',
        json: { email, locale },
        auth: false,
      });
    },
  },

  personas: {
    list(): Promise<PersonaProfile[]> {
      if (USE_MOCK) return mockApi.personas.list();
      // Contract v0.1.0: GET /persona-profiles -> { data: { items: PersonaProfile[] } }
      return request<{ items: PersonaProfile[] }>('/persona-profiles').then((res) => res.items);
    },
    create(input: CreatePersonaInput): Promise<PersonaProfile> {
      if (USE_MOCK) return mockApi.personas.create(input);
      const formData = new FormData();
      formData.append('name', input.name);
      formData.append('portrait_file', input.portrait_file);
      formData.append('ref_audio_file', input.ref_audio_file);
      return request<PersonaProfile>('/persona-profiles', { method: 'POST', formData });
    },
    get(id: string): Promise<PersonaProfile> {
      if (USE_MOCK) return mockApi.personas.get(id);
      return request<PersonaProfile>(`/persona-profiles/${encodeURIComponent(id)}`);
    },
    remove(id: string): Promise<{ deleted: boolean }> {
      if (USE_MOCK) return mockApi.personas.remove(id);
      return request<{ deleted: boolean }>(`/persona-profiles/${encodeURIComponent(id)}`, { method: 'DELETE' });
    },
    consentStart(id: string): Promise<VoiceConsentChallenge> {
      if (USE_MOCK) return mockApi.personas.consentStart(id);
      return request<VoiceConsentChallenge>(
        `/persona-profiles/${encodeURIComponent(id)}/voice-consent/start`,
        { method: 'POST' },
      );
    },
    consentVerify(id: string, formData: FormData): Promise<VoiceConsentVerifyResult> {
      if (USE_MOCK) return mockApi.personas.consentVerify(id, formData);
      return request<VoiceConsentVerifyResult>(
        `/persona-profiles/${encodeURIComponent(id)}/voice-consent/verify`,
        { method: 'POST', formData },
      );
    },
  },

  sessions: {
    create(input: CreateSessionRequest): Promise<SessionResource> {
      if (USE_MOCK) return mockApi.sessions.create(input);
      return request<SessionResource>('/sessions', { method: 'POST', json: input });
    },
    turnMp4(sessionId: string, audioFile: File, signal?: AbortSignal): Promise<TurnMp4Result> {
      if (USE_MOCK) return mockApi.sessions.turnMp4(sessionId, audioFile, signal);
      const formData = new FormData();
      formData.append('audio_file', audioFile);
      return request<TurnMp4Result>(`/sessions/${encodeURIComponent(sessionId)}/turn-mp4`, {
        method: 'POST',
        formData,
        signal,
      });
    },
  },

  passes: {
    // Contract v0.2.0: request body PassPlainRequest { pass_plain }.
    preview(passPlain: string): Promise<PassPreview> {
      if (USE_MOCK) return mockApi.passes.preview(passPlain);
      return request<PassPreview>('/passes/preview', {
        method: 'POST',
        json: { pass_plain: passPlain },
      });
    },
    redeem(passPlain: string, idempotencyKey: string): Promise<RedeemResult> {
      if (USE_MOCK) return mockApi.passes.redeem(passPlain, idempotencyKey);
      return request<RedeemResult>('/passes/redeem', {
        method: 'POST',
        json: { pass_plain: passPlain },
        idempotencyKey,
      });
    },
  },

  passApplications: {
    create(input: PassApplicationCreateRequest): Promise<PassApplication> {
      if (USE_MOCK) return mockApi.passApplications.create(input);
      return request<PassApplication>('/pass-applications', { method: 'POST', json: input });
    },
    mine(): Promise<PassApplication[]> {
      if (USE_MOCK) return mockApi.passApplications.mine();
      return request<PassApplicationList>('/pass-applications/me').then((res) => res.items);
    },
  },

  account: {
    summary(): Promise<AccountSummary> {
      if (USE_MOCK) return mockApi.account.summary();
      return request<AccountSummary>('/account/summary');
    },
    passGrants(): Promise<AccountPassGrant[]> {
      if (USE_MOCK) return mockApi.account.passGrants();
      return request<PassGrantList>('/account/pass-grants').then((res) => res.items);
    },
  },

  admin: {
    listModels(): Promise<AdminModel[]> {
      if (USE_MOCK) return mockApi.admin.listModels();
      // Contract v0.1.0: GET /admin/models -> { data: { items: AdminModel[] } }
      return request<{ items: AdminModel[] }>('/admin/models').then((res) => res.items);
    },
    patchModel(id: string, patch: AdminModelPatch): Promise<AdminModel> {
      if (USE_MOCK) return mockApi.admin.patchModel(id, patch);
      return request<AdminModel>(`/admin/models/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        json: patch,
      });
    },
    getModel(id: string): Promise<AdminModel> {
      if (USE_MOCK) return mockApi.admin.getModel(id);
      return request<AdminModel>(`/admin/models/${encodeURIComponent(id)}`);
    },
    // Contract v0.2.0: GET /admin/passes (masked only), GET /admin/passes/batches, POST /admin/passes.
    listPasses(query: AdminPassListQuery = {}): Promise<PassListResponse> {
      if (USE_MOCK) return mockApi.admin.listPasses(query);
      return request<PassListResponse>('/admin/passes', { query: { ...query } });
    },
    listPassBatches(): Promise<PassBatch[]> {
      if (USE_MOCK) return mockApi.admin.listPassBatches();
      return request<PassBatchListResponse>('/admin/passes/batches').then((res) => res.items);
    },
    createPassBatch(input: PassBatchCreateRequest): Promise<AdminPassGenerationResponse> {
      if (USE_MOCK) return mockApi.admin.createPassBatch(input);
      return request<AdminPassGenerationResponse>('/admin/passes', {
        method: 'POST',
        json: input,
      });
    },
    listPassApplications(status?: PassApplicationStatus): Promise<PassApplicationAdmin[]> {
      if (USE_MOCK) return mockApi.admin.listPassApplications(status);
      return request<AdminPassApplicationList>('/admin/pass-applications', {
        query: status ? { status } : {},
      }).then((res) => res.items);
    },
    approvePassApplication(id: string, input: PassApplicationApproveRequest): Promise<PassGrant> {
      if (USE_MOCK) return mockApi.admin.approvePassApplication(id, input);
      return request<PassGrant>(`/admin/pass-applications/${encodeURIComponent(id)}/approve`, {
        method: 'POST',
        json: input,
      });
    },
    rejectPassApplication(id: string, input: PassApplicationRejectRequest): Promise<PassApplication> {
      if (USE_MOCK) return mockApi.admin.rejectPassApplication(id, input);
      return request<PassApplication>(`/admin/pass-applications/${encodeURIComponent(id)}/reject`, {
        method: 'POST',
        json: input,
      });
    },
  },
};

export { API_BASE, buildWsUrl };
