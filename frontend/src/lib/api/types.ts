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

/** contracts/openapi.yaml#/components/schemas/User (v0.1.0) */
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

/** POST /auth/login */
export interface LoginRequest {
  email: string;
  password: string;
}

/** POST /auth/register */
export interface RegisterRequest {
  email: string;
  password: string;
  nickname?: string | null;
}

/** POST /auth/refresh */
export interface RefreshRequest {
  refresh_token: string;
}

/* --------------------------------- Models -------------------------------- */

/** contracts/openapi.yaml#/components/schemas/QuotaConfig */
export interface QuotaConfig {
  daily_turns?: number;
  daily_video_seconds?: number;
  max_concurrency?: number;
  [key: string]: unknown;
}

export type Modality = 'text' | 'audio' | 'video';
export type RequiredAction = 'none' | 'login' | 'redeem_pass' | 'maintenance' | 'coming_soon';

/**
 * contracts/openapi.yaml#/components/schemas/ModelSummary (v0.1.0 FROZEN).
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
}

export interface ModelListResponse {
  items: ModelVersion[];
}

/* -------------------------------- Personas ------------------------------- */

/** Contract §5.1: multipart fields name, portrait_file, ref_audio_file. */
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

/** contracts/openapi.yaml#/components/schemas/SessionCreateRequest */
export interface CreateSessionRequest {
  persona_profile_id: string;
  interaction_mode: InteractionMode;
  delivery_type: DeliveryType;
  locale?: 'zh-CN' | 'en-US';
}

/** contracts/openapi.yaml#/components/schemas/SessionCreated */
export interface SessionResource {
  id: string;
  persona_profile_id: string;
  interaction_mode: InteractionMode;
  delivery_type: DeliveryType;
  status: 'created' | 'active' | 'closed' | 'failed';
  worker_session_id: string | null;
  ws_path: string | null;
  locale: 'zh-CN' | 'en-US';
  created_at: string;
}

/** contracts/openapi.yaml#/components/schemas/TurnMp4Response */
export interface TurnMp4Result {
  turn_id: string;
  reply_text: string;
  audio_url: string;
  video_mp4_url: string;
  duration_ms: number;
}

/* ---------------------------------- Pass --------------------------------- */

export type TicketType = 'tide_pass' | 'swell_pass';
export type PassScopeType = 'restricted' | 'unrestricted';

/**
 * PENDING CONTRACT EXTENSION (PRD §8 / §16.2 only; not in openapi v0.1.0):
 * POST /passes/preview, POST /passes/redeem, GET /account/summary,
 * POST /series/{slug}/subscribe. Shapes below follow PRD naming until the
 * frozen contract adds these paths.
 */
export interface PassPreview {
  ticket_type: TicketType;
  scope_type: PassScopeType;
  allowed_targets: string[];
  duration_hours: number;
  is_unlimited_quota: boolean;
  max_concurrency: number;
  quota_config: QuotaConfig;
}

export interface PassRedeemResult {
  entitlement_id: string;
  ticket_type: TicketType;
  starts_at: string;
  expires_at: string;
  is_unlimited_quota: boolean;
  allowed_targets: string[];
  scope_type: PassScopeType;
}

export interface Entitlement {
  id: string;
  ticket_type: TicketType;
  scope_type: PassScopeType;
  allowed_targets: string[];
  is_unlimited_quota: boolean;
  max_concurrency: number;
  quota_config: QuotaConfig;
  starts_at: string;
  expires_at: string;
  status: 'active' | 'revoked';
  source_mask?: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  model_name: string;
  updated_at: string;
  turns: number;
}

export interface AccountSummary {
  user: AuthUser;
  entitlements: Entitlement[];
  today_turns_used: number;
  today_turns_limit?: number | null;
  today_video_seconds_used: number;
  today_video_seconds_limit?: number | null;
  conversations: ConversationSummary[];
}

/* --------------------------------- Admin --------------------------------- */

/** contracts/openapi.yaml#/components/schemas/AdminModel */
export interface RequestTimeoutMs {
  asr_ms?: number;
  text_ms?: number;
  video_ms?: number;
}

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
}
