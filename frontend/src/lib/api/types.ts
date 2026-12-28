import type {
  AccessType,
  DeliveryType,
  InteractionMode,
  ModelStatus,
} from '../constants/series';

/**
 * Unified response envelope (contracts/openapi.yaml EnvelopeBase).
 * The API client unwraps `data` and accepts bare payloads for resilience.
 */
export interface ApiEnvelope<T> {
  code: string;
  message?: string;
  data: T;
  trace_id?: string;
}

export interface ApiErrorPayload {
  code?: string;
  message?: string;
  trace_id?: string;
  data?: unknown;
}

/* ---------------------------------- Auth --------------------------------- */

export type UserRole = 'admin' | 'user';

/** contracts/openapi.yaml#/components/schemas/User */
export interface AuthUser {
  id: string;
  email: string;
  nickname: string | null;
  role: UserRole;
  status: 'active' | 'banned';
  preferred_locale: 'zh-CN' | 'en-US';
  preferred_theme: 'light' | 'dark';
  created_at: string;
}

/** contracts/openapi.yaml#/components/schemas/TokenPair */
export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: 'bearer';
  access_token_expires_in_seconds: number;
  refresh_token_expires_in_seconds: number;
}

/** contracts/openapi.yaml#/components/schemas/AuthResponse */
export interface AuthResponse extends TokenPair {
  user: AuthUser;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest {
  email: string;
  password: string;
  /** 4-digit code sent by POST /auth/email-code (purpose=register). Contract v0.3.0. */
  email_code: string;
  nickname?: string | null;
}

export type EmailCodePurpose = 'register' | 'password_reset';

/** POST /auth/email-code body (v0.3.0). */
export interface EmailCodeRequest {
  email: string;
  purpose: EmailCodePurpose;
}

/** Unified response for /auth/email-code and /auth/password-reset/request. */
export interface EmailCodeSentResponse {
  is_sent: boolean;
  expires_in_seconds: number;
}

/** POST /auth/password-reset/request body (v0.3.0). */
export interface PasswordResetRequest {
  email: string;
}

/** POST /auth/password-reset/confirm body (v0.3.0). */
export interface PasswordResetConfirmRequest {
  email: string;
  code: string;
  new_password: string;
}

export interface PasswordResetResult {
  is_reset: boolean;
}

export interface RefreshRequest {
  refresh_token: string;
}

/* --------------------------------- Models -------------------------------- */

/**
 * contracts/openapi.yaml#/components/schemas/QuotaConfig.
 * All three keys are required when a non-null quota_config is supplied.
 */
export interface QuotaConfig {
  daily_turns: number;
  daily_video_seconds: number;
  max_concurrency: number;
  [key: string]: unknown;
}

export type Modality = 'text' | 'audio' | 'video';
export type RequiredAction = 'none' | 'login' | 'redeem_pass' | 'maintenance' | 'coming_soon';

/**
 * contracts/openapi.yaml#/components/schemas/ModelSummary (v0.2.0).
 * GET /api/v1/models returns `{ data: { items: ModelSummary[] } }`.
 */
export interface ModelVersion {
  id: string;
  model_key: string;
  version_tag: string;
  series_slug: string;
  display_name_zh: string;
  display_name_en: string;
  description_zh?: string | null;
  description_en?: string | null;
  status: ModelStatus;
  access_type: AccessType;
  is_guest_allowed: boolean;
  is_download_allowed: boolean;
  is_mock: boolean;
  free_guest_quota?: QuotaConfig | null;
  free_user_quota?: QuotaConfig | null;
  default_quota_config?: QuotaConfig | null;
  interaction_mode: InteractionMode;
  delivery_types: DeliveryType[];
  input_modalities: Modality[];
  output_modalities: Modality[];
  output_video_mode?: '2d_video' | null;
  is_zh_supported?: boolean;
  provider_type?: 'in_house' | 'external_open_source';
  adapter_type?: 'video_mp4' | 'mock';
  render_mode?: 'video_mp4';
  can_use_now: boolean;
  required_action: RequiredAction;
  is_ai_generated: boolean;
  non_commercial_notice: string;
}

export interface ModelListResponse {
  items: ModelVersion[];
}

/* -------------------------------- Personas ------------------------------- */

export interface CreatePersonaInput {
  name: string;
  portrait_file: File;
  ref_audio_file: File;
}

/** contracts/openapi.yaml#/components/schemas/PersonaProfile */
export interface PersonaProfile {
  id: string;
  user_id: string;
  name: string;
  portrait_file_key: string;
  ref_audio_file_key: string;
  portrait_url: string;
  ref_audio_url: string;
  is_voice_consent_verified: boolean;
  voice_consent_at: string | null;
  created_at: string;
  updated_at: string;
}

/** contracts/openapi.yaml#/components/schemas/VoiceConsentStartResponse */
export interface VoiceConsentChallenge {
  challenge_id: string;
  challenge_text: string;
  expires_at: string;
}

/** contracts/openapi.yaml#/components/schemas/VoiceConsentVerifyResponse */
export interface VoiceConsentVerifyResult {
  is_voice_consent_verified: boolean;
  voice_consent_at: string;
  match_score: number;
}

/* -------------------------------- Sessions ------------------------------- */

export interface CreateSessionRequest {
  persona_profile_id: string;
  /** Contract v0.4.0: target model version; omitted/null defaults to Muse voice_direct. */
  model_version_id?: string | null;
  interaction_mode: InteractionMode;
  delivery_type: DeliveryType;
  locale?: 'zh-CN' | 'en-US';
}

/** contracts/openapi.yaml#/components/schemas/SessionCreated */
export interface SessionResource {
  id: string;
  persona_profile_id: string;
  model_version_id: string;
  interaction_mode: InteractionMode;
  delivery_type: DeliveryType;
  status: 'created' | 'active' | 'closed' | 'failed';
  worker_session_id: string | null;
  ws_path: string | null;
  locale: 'zh-CN' | 'en-US';
  created_at: string;
  is_ai_generated: boolean;
  non_commercial_notice: string;
}

/** contracts/openapi.yaml#/components/schemas/TurnMp4Response */
export interface TurnMp4Result {
  turn_id: string;
  reply_text: string;
  audio_url: string;
  video_mp4_url: string;
  duration_ms: number;
  is_ai_generated: boolean;
  non_commercial_notice: string;
}

/* ------------------------------ Passes (v0.2) ----------------------------- */

export type TicketType = 'tide_pass' | 'swell_pass';
export type PassScopeType = 'restricted' | 'unrestricted';
export type PassStatus = 'unused' | 'partial' | 'used' | 'revoked' | 'expired';
export type EntitlementStatus = 'active' | 'expired' | 'revoked';

/** POST /passes/preview and /passes/redeem body. */
export interface PassPlainRequest {
  pass_plain: string;
}

export interface PassApplicableModel {
  target: string;
  series_slug: string | null;
  model_key: string | null;
  name_zh: string;
  name_en: string;
}

/** contracts/openapi.yaml#/components/schemas/PassPreview */
export interface PassPreview {
  ticket_type: TicketType;
  duration_hours: number;
  is_unlimited_quota: boolean;
  max_concurrency: number;
  quota_config: QuotaConfig | null;
  scope_type: PassScopeType;
  allowed_targets: string[];
  applicable_models: PassApplicableModel[];
}

/** contracts/openapi.yaml#/components/schemas/EntitlementSummary */
export interface EntitlementSummary {
  id: string;
  ticket_type: TicketType;
  status: EntitlementStatus;
  scope_type: PassScopeType;
  allowed_targets: string[];
  is_unlimited_quota: boolean;
  max_concurrency: number;
  quota_config: QuotaConfig | null;
  starts_at: string;
  expires_at: string;
  source_masked_pass: string | null;
}

/** contracts/openapi.yaml#/components/schemas/RedeemResult */
export interface RedeemResult {
  entitlement: EntitlementSummary;
  is_replayed: boolean;
}

/** contracts/openapi.yaml#/components/schemas/UsageToday */
export interface UsageToday {
  usage_date: string;
  turns_used: number;
  video_seconds_used: number;
}

/** contracts/openapi.yaml#/components/schemas/AccountSummary */
export interface AccountSummary {
  user: AuthUser;
  role: UserRole;
  entitlements: EntitlementSummary[];
  usage_today: UsageToday;
  models: ModelVersion[];
  /** Contract v0.3.0: same data as GET /account/pass-grants. */
  granted_passes: AccountPassGrant[];
}

/* ------------------------- Pass applications (v0.3) ----------------------- */

export type PassApplicationIdentityType = 'student' | 'teacher' | 'researcher' | 'other';
export type PassApplicationStatus = 'pending' | 'approved' | 'rejected';
export type DeliveryMode = 'email' | 'account';
export type PassGrantStatus = 'unclaimed' | 'claimed' | 'expired' | 'revoked';

/** POST /pass-applications body (v0.3.0). */
export interface PassApplicationCreateRequest {
  contact_email: string;
  real_name: string;
  organization: string;
  department: string;
  identity_type: PassApplicationIdentityType;
  education_info: string;
  reason: string;
  requested_series?: string[];
}

/** contracts/openapi.yaml#/components/schemas/PassApplication */
export interface PassApplication {
  id: string;
  user_id: string;
  contact_email: string;
  real_name: string;
  organization: string;
  department: string;
  identity_type: PassApplicationIdentityType;
  education_info: string;
  reason: string;
  requested_series: string[];
  status: PassApplicationStatus;
  review_note: string | null;
  delivery_mode: DeliveryMode | null;
  reviewed_at: string | null;
  created_at: string;
  updated_at: string;
}

/** Admin list adds the applicant's account email + nickname. */
export interface PassApplicationAdmin extends PassApplication {
  user_email: string;
  user_nickname: string | null;
}

export interface PassApplicationList {
  items: PassApplication[];
}

export interface AdminPassApplicationList {
  items: PassApplicationAdmin[];
}

/** POST /admin/pass-applications/{id}/approve body (v0.3.0). */
export interface PassApplicationApproveRequest {
  pass_id: string;
  delivery_mode: DeliveryMode;
  note?: string | null;
}

/** POST /admin/pass-applications/{id}/reject body (v0.3.0). */
export interface PassApplicationRejectRequest {
  reason: string;
}

/** contracts/openapi.yaml#/components/schemas/PassGrant (never contains plaintext). */
export interface PassGrant {
  id: string;
  application_id: string;
  pass_id: string;
  user_id: string;
  contact_email: string;
  delivery_mode: DeliveryMode;
  masked_pass: string;
  status: PassGrantStatus;
  emailed_at: string | null;
  claimed_at: string | null;
  created_at: string;
}

/** contracts/openapi.yaml#/components/schemas/AccountPassGrant */
export interface AccountPassGrant extends PassGrant {
  /** Non-null only when delivery_mode=account and status=unclaimed. */
  pass_plain: string | null;
}

export interface PassGrantList {
  items: AccountPassGrant[];
}

/** contracts/openapi.yaml#/components/schemas/SeriesSubscribeRequest */
export interface SeriesSubscribeRequest {
  email: string;
  locale?: 'zh-CN' | 'en-US';
}

/** contracts/openapi.yaml#/components/schemas/SeriesSubscribeResponse */
export interface SeriesSubscribeResponse {
  series_slug: string;
  email: string;
  locale: 'zh-CN' | 'en-US';
  is_subscribed: boolean;
}

/* --------------------------------- Admin --------------------------------- */

export interface RequestTimeoutMs {
  asr_ms?: number;
  text_ms?: number;
  video_ms?: number;
}

/** contracts/openapi.yaml#/components/schemas/AdminModel */
export interface AdminModel extends ModelVersion {
  engine_config: Record<string, unknown> | null;
  request_timeout_ms: RequestTimeoutMs | null;
  created_at: string;
  updated_at: string;
}

/** contracts/openapi.yaml#/components/schemas/AdminModelPatchRequest */
export interface AdminModelPatch {
  status?: ModelStatus;
  access_type?: AccessType;
  is_guest_allowed?: boolean;
  is_download_allowed?: boolean;
  is_mock?: boolean;
  engine_config?: Record<string, unknown> | null;
  free_guest_quota?: QuotaConfig | null;
  free_user_quota?: QuotaConfig | null;
  default_quota_config?: QuotaConfig | null;
  reason?: string;
}

/** contracts/openapi.yaml#/components/schemas/PassBatchCreateRequest */
export interface PassBatchCreateRequest {
  batch_name: string;
  note?: string | null;
  ticket_type: TicketType;
  scope_type: PassScopeType;
  allowed_targets: string[];
  quantity: number;
  max_activations?: number;
  duration_hours?: number | null;
  redeem_deadline_at?: string | null;
  is_unlimited_quota?: boolean | null;
  max_concurrency?: number | null;
  quota_config?: QuotaConfig | null;
  is_canary_allowed?: boolean;
}

/** contracts/openapi.yaml#/components/schemas/PassBatch */
export interface PassBatch {
  id: string;
  batch_name: string;
  note: string | null;
  ticket_type: TicketType;
  scope_type: PassScopeType;
  allowed_targets: string[];
  duration_hours: number;
  is_unlimited_quota: boolean;
  max_concurrency: number;
  quota_config: QuotaConfig | null;
  is_canary_allowed: boolean;
  quantity: number;
  activated_count: number;
  redeem_deadline_at: string | null;
  created_by: string;
  created_at: string;
}

/** contracts/openapi.yaml#/components/schemas/PassCreated */
export interface PassCreated {
  id: string;
  pass_plain: string;
  masked_pass: string;
  invite_url: string;
  status: PassStatus;
}

/** contracts/openapi.yaml#/components/schemas/AdminPassGenerationResponse */
export interface AdminPassGenerationResponse {
  batch: PassBatch;
  passes: PassCreated[];
}

/** contracts/openapi.yaml#/components/schemas/PassListItem */
export interface PassListItem {
  id: string;
  batch_id: string;
  masked_pass: string;
  ticket_type: TicketType;
  status: PassStatus;
  max_activations: number;
  activated_count: number;
  duration_hours: number;
  scope_type: PassScopeType;
  allowed_targets: string[];
  is_unlimited_quota: boolean;
  max_concurrency: number;
  redeem_deadline_at: string | null;
  created_at: string;
}

/** contracts/openapi.yaml#/components/schemas/PassListResponse */
export interface PassListResponse {
  items: PassListItem[];
  total: number;
}

/** contracts/openapi.yaml#/components/schemas/PassBatchListResponse */
export interface PassBatchListResponse {
  items: PassBatch[];
}

/** Query parameters accepted by GET /admin/passes. */
export interface AdminPassListQuery {
  batch_id?: string;
  ticket_type?: TicketType;
  status?: PassStatus;
  limit?: number;
  offset?: number;
}
