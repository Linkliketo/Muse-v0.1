import type {
  AdminModel,
  AuthUser,
  EntitlementSummary,
  PassApplicationAdmin,
  PassBatch,
  PassListItem,
  QuotaConfig,
} from '../api/types';
import type { DeliveryType } from '../constants/series';

/** Bumped to v3 for M5 (email codes, pass applications/grants) mock seed. */
export const MOCK_STORAGE_KEY = 'sentiluna.mock.v3';

export interface MockUserRecord extends AuthUser {
  password: string;
}

export interface MockPersonaRecord {
  id: string;
  user_id: string;
  name: string;
  portrait_file_key: string;
  ref_audio_file_key: string;
  /** Small SVG data URLs are persisted; uploaded blobs use in-memory object URLs. */
  portrait_url?: string;
  ref_audio_url?: string;
  is_voice_consent_verified: boolean;
  voice_consent_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MockSessionRecord {
  id: string;
  owner_id: string;
  persona_profile_id: string;
  interaction_mode: 'voice_direct' | 'cascade';
  delivery_type: DeliveryType;
  locale: 'zh-CN' | 'en-US';
  created_at: string;
}

export interface MockPassDefinition {
  pass_plain: string;
  ticket_type: 'tide_pass' | 'swell_pass';
  scope_type: 'restricted' | 'unrestricted';
  allowed_targets: string[];
  duration_hours: number;
  is_unlimited_quota: boolean;
  max_concurrency: number;
  quota_config: QuotaConfig | null;
  /** Pre-set lifecycle for demo error paths. */
  forced_status?: 'expired' | 'revoked';
}

export interface MockEmailCodeRecord {
  code: string;
  purpose: 'register' | 'password_reset';
  expires_at: number;
  attempts: number;
  last_sent_at: number;
}

/** Stored grant without the derived plaintext field (plaintext lives in passPlains). */
export interface MockPassGrantRecord {
  id: string;
  application_id: string;
  pass_id: string;
  user_id: string;
  contact_email: string;
  delivery_mode: 'email' | 'account';
  masked_pass: string;
  status: 'unclaimed' | 'claimed' | 'expired' | 'revoked';
  emailed_at: string | null;
  claimed_at: string | null;
  created_at: string;
}

export interface MockState {
  users: MockUserRecord[];
  personas: MockPersonaRecord[];
  entitlements: EntitlementSummary[];
  entitlementOwners: Record<string, string>;
  models: AdminModel[];
  passBatches: PassBatch[];
  passes: PassListItem[];
  /** pass_id -> plaintext, used for account-mode reveal + redemption of grants. */
  passPlains: Record<string, string>;
  passApplications: PassApplicationAdmin[];
  passGrants: MockPassGrantRecord[];
  emailCodes: Record<string, MockEmailCodeRecord>;
  sessions: MockSessionRecord[];
  redemptions: Record<string, Record<string, { entitlement_id: string; redeemed_at: string }>>;
  idempotency: Record<string, { result: unknown }>;
  subscriptions: Array<{ series_slug: string; email: string; created_at: string }>;
}

export const MOCK_DEMO_USER = {
  email: 'demo@sentiluna.dev',
  password: 'MuseDemo123',
};

export const MOCK_ADMIN_USER = {
  email: 'admin@sentiluna.dev',
  password: 'AdminMuse123',
};

export const MOCK_PASSES: MockPassDefinition[] = [
  {
    pass_plain: 'SL-MUSE-7K9P-2XQ8-M4RN',
    ticket_type: 'tide_pass',
    scope_type: 'restricted',
    allowed_targets: ['series:muse'],
    duration_hours: 168,
    is_unlimited_quota: true,
    max_concurrency: 3,
    quota_config: null,
  },
  {
    pass_plain: 'SL-MUSE-SWLG-2XQ8-M4RN',
    ticket_type: 'swell_pass',
    scope_type: 'restricted',
    allowed_targets: ['series:muse'],
    duration_hours: 72,
    is_unlimited_quota: false,
    max_concurrency: 1,
    quota_config: { daily_turns: 50, daily_video_seconds: 300, max_concurrency: 1 },
  },
  {
    pass_plain: 'SL-MUSE-EXPD-2XQ8-M4RN',
    ticket_type: 'swell_pass',
    scope_type: 'unrestricted',
    allowed_targets: [],
    duration_hours: 48,
    is_unlimited_quota: false,
    max_concurrency: 1,
    quota_config: { daily_turns: 20, daily_video_seconds: 120, max_concurrency: 1 },
    forced_status: 'expired',
  },
  {
    pass_plain: 'SL-MUSE-USED-2XQ8-M4RN',
    ticket_type: 'swell_pass',
    scope_type: 'restricted',
    allowed_targets: ['series:muse'],
    duration_hours: 120,
    is_unlimited_quota: false,
    max_concurrency: 2,
    quota_config: { daily_turns: 80, daily_video_seconds: 600, max_concurrency: 2 },
  },
  {
    pass_plain: 'SL-MUSE-REVK-2XQ8-M4RN',
    ticket_type: 'tide_pass',
    scope_type: 'unrestricted',
    allowed_targets: [],
    duration_hours: 168,
    is_unlimited_quota: true,
    max_concurrency: 3,
    quota_config: null,
    forced_status: 'revoked',
  },
  {
    pass_plain: 'SL-MUSE-GRNT-2XQ8-GRN7',
    ticket_type: 'tide_pass',
    scope_type: 'restricted',
    allowed_targets: ['series:muse'],
    duration_hours: 168,
    is_unlimited_quota: true,
    max_concurrency: 3,
    quota_config: null,
  },
  {
    pass_plain: 'SL-MUSE-E9M4-2XQ8-E9M4',
    ticket_type: 'swell_pass',
    scope_type: 'restricted',
    allowed_targets: ['series:muse'],
    duration_hours: 72,
    is_unlimited_quota: false,
    max_concurrency: 1,
    quota_config: { daily_turns: 50, daily_video_seconds: 300, max_concurrency: 1 },
  },
];

function svgDataUrl(svg: string): string {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}

export function createPlaceholderPortrait(initial: string, colorA: string, colorB: string): string {
  return svgDataUrl(
    `<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">` +
      `<defs><radialGradient id="g" cx="35%" cy="28%" r="85%">` +
      `<stop offset="0%" stop-color="#ffffff"/><stop offset="45%" stop-color="${colorB}"/><stop offset="100%" stop-color="${colorA}"/>` +
      `</radialGradient></defs>` +
      `<rect width="512" height="512" fill="url(#g)"/>` +
      `<circle cx="256" cy="212" r="86" fill="rgba(255,255,255,0.62)"/>` +
      `<path d="M96 512c10-104 76-162 160-162s150 58 160 162z" fill="rgba(255,255,255,0.5)"/>` +
      `<text x="256" y="486" text-anchor="middle" font-family="Georgia, serif" font-size="42" fill="rgba(20,24,38,0.45)">${initial}</text>` +
      `</svg>`,
  );
}

export function createInitialModels(): AdminModel[] {
  const now = new Date().toISOString();
  const seriesMeta: Array<{
    id: string;
    slug: string;
    descriptionZh: string;
    descriptionEn: string;
    isMock: boolean;
  }> = [
    {
      id: '00000000-0000-4000-8000-000000000302',
      slug: 'mirror',
      descriptionZh: 'Mirror 系列体验项（模型引擎待接入，当前为 Mock 占位）。',
      descriptionEn: 'Mirror series preview entry (engine pending; mock placeholder for now).',
      isMock: true,
    },
    {
      id: '00000000-0000-4000-8000-000000000301',
      slug: 'muse',
      descriptionZh: '语音直通 2D 数字人体验（MiniCPM-o 4.5 + SoulX-FlashHead Lite）。',
      descriptionEn: 'Voice-direct 2D digital human experience (MiniCPM-o 4.5 + SoulX-FlashHead Lite).',
      isMock: false,
    },
    {
      id: '00000000-0000-4000-8000-000000000303',
      slug: 'mind',
      descriptionZh: 'Mind 系列体验项（模型引擎待接入，当前为 Mock 占位）。',
      descriptionEn: 'Mind series preview entry (engine pending; mock placeholder for now).',
      isMock: true,
    },
    {
      id: '00000000-0000-4000-8000-000000000304',
      slug: 'sense',
      descriptionZh: 'Sense 系列体验项（模型引擎待接入，当前为 Mock 占位）。',
      descriptionEn: 'Sense series preview entry (engine pending; mock placeholder for now).',
      isMock: true,
    },
    {
      id: '00000000-0000-4000-8000-000000000305',
      slug: 'world',
      descriptionZh: 'World 系列体验项（模型引擎待接入，当前为 Mock 占位）。',
      descriptionEn: 'World series preview entry (engine pending; mock placeholder for now).',
      isMock: true,
    },
  ];

  return seriesMeta.map<AdminModel>((meta) => {
    const displayName = `${meta.slug.charAt(0).toUpperCase()}${meta.slug.slice(1)} · Rivus`;
    return {
      id: meta.id,
      series_slug: meta.slug,
      model_key: `${meta.slug}-rivus`,
      display_name_zh: displayName,
      display_name_en: displayName,
      description_zh: meta.descriptionZh,
      description_en: meta.descriptionEn,
      version_tag: '0.1.0',
      status: 'released',
      access_type: 'free',
      is_guest_allowed: true,
      is_download_allowed: false,
      is_mock: meta.isMock,
      free_guest_quota: { daily_turns: 5, max_concurrency: 1, daily_video_seconds: 30 },
      free_user_quota: { daily_turns: 20, max_concurrency: 1, daily_video_seconds: 120 },
      default_quota_config: { daily_turns: 20, max_concurrency: 1, daily_video_seconds: 120 },
      interaction_mode: 'voice_direct',
      delivery_types: ['realtime_stream', 'turn_mp4'],
      input_modalities: ['audio'],
      output_modalities: ['text', 'audio', 'video'],
      output_video_mode: '2d_video',
      is_zh_supported: true,
      provider_type: 'in_house',
      adapter_type: meta.slug === 'muse' ? 'video_mp4' : 'mock',
      render_mode: 'video_mp4',
      can_use_now: true,
      required_action: 'none',
      is_ai_generated: true,
      non_commercial_notice: '非商业科研预览（Non-commercial research preview）',
      engine_config: null,
      request_timeout_ms: { asr_ms: 30000, text_ms: 60000, video_ms: 120000 },
      created_at: now,
      updated_at: now,
    };
  });
}

export function createInitialState(): MockState {
  const now = new Date();
  const createdAt = now.toISOString();
  const usedEntitlementExpiry = new Date(now.getTime() + 5 * 24 * 3600 * 1000).toISOString();
  const users: MockUserRecord[] = [
    {
      id: '00000000-0000-4000-8000-000000000001',
      email: MOCK_DEMO_USER.email,
      nickname: 'Luna',
      role: 'user',
      status: 'active',
      preferred_locale: 'zh-CN',
      preferred_theme: 'light',
      created_at: createdAt,
      password: MOCK_DEMO_USER.password,
    },
    {
      id: '00000000-0000-4000-8000-000000000002',
      email: MOCK_ADMIN_USER.email,
      nickname: 'Sentiluna Admin',
      role: 'admin',
      status: 'active',
      preferred_locale: 'zh-CN',
      preferred_theme: 'light',
      created_at: createdAt,
      password: MOCK_ADMIN_USER.password,
    },
    {
      id: '00000000-0000-4000-8000-000000000003',
      email: 'student@example.com',
      nickname: 'Applicant',
      role: 'user',
      status: 'active',
      preferred_locale: 'zh-CN',
      preferred_theme: 'light',
      created_at: createdAt,
      password: 'StudentDemo123',
    },
  ];

  const personas: MockPersonaRecord[] = [
    {
      id: '00000000-0000-4000-8000-000000000101',
      user_id: '00000000-0000-4000-8000-000000000001',
      name: '望月',
      portrait_file_key: 'mock/portraits/wangyue.svg',
      ref_audio_file_key: 'mock/audio/wangyue.wav',
      portrait_url: createPlaceholderPortrait('月', '#C9D2E3', '#EEF1F8'),
      ref_audio_url: '',
      is_voice_consent_verified: true,
      voice_consent_at: createdAt,
      created_at: createdAt,
      updated_at: createdAt,
    },
    {
      id: '00000000-0000-4000-8000-000000000102',
      user_id: '00000000-0000-4000-8000-000000000001',
      name: '待授权示例',
      portrait_file_key: 'mock/portraits/pending.svg',
      ref_audio_file_key: 'mock/audio/pending.wav',
      portrait_url: createPlaceholderPortrait('待', '#C9D2E3', '#EEF1F8'),
      ref_audio_url: '',
      is_voice_consent_verified: false,
      voice_consent_at: null,
      created_at: createdAt,
      updated_at: createdAt,
    },
    {
      id: '00000000-0000-4000-8000-000000000103',
      user_id: '00000000-0000-4000-8000-000000000002',
      name: '星野',
      portrait_file_key: 'mock/portraits/xingye.svg',
      ref_audio_file_key: 'mock/audio/xingye.wav',
      portrait_url: createPlaceholderPortrait('星', '#C9D2E3', '#EEF1F8'),
      ref_audio_url: '',
      is_voice_consent_verified: true,
      voice_consent_at: createdAt,
      created_at: createdAt,
      updated_at: createdAt,
    },
  ];

  const seedBatches: PassBatch[] = [
    {
      id: '00000000-0000-4000-8000-000000000601',
      batch_name: '演示潮汐批次',
      note: null,
      ticket_type: 'tide_pass',
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      duration_hours: 168,
      is_unlimited_quota: true,
      max_concurrency: 3,
      quota_config: null,
      is_canary_allowed: false,
      quantity: 1,
      activated_count: 1,
      redeem_deadline_at: null,
      created_by: '00000000-0000-4000-8000-000000000002',
      created_at: createdAt,
    },
    {
      id: '00000000-0000-4000-8000-000000000602',
      batch_name: '演示涌浪批次',
      note: null,
      ticket_type: 'swell_pass',
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      duration_hours: 72,
      is_unlimited_quota: false,
      max_concurrency: 1,
      quota_config: { daily_turns: 50, daily_video_seconds: 300, max_concurrency: 1 },
      is_canary_allowed: false,
      quantity: 6,
      activated_count: 1,
      redeem_deadline_at: null,
      created_by: '00000000-0000-4000-8000-000000000002',
      created_at: new Date(now.getTime() - 86400000).toISOString(),
    },
    {
      id: '00000000-0000-4000-8000-000000000603',
      batch_name: '演示发放批次',
      note: null,
      ticket_type: 'tide_pass',
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      duration_hours: 168,
      is_unlimited_quota: true,
      max_concurrency: 3,
      quota_config: null,
      is_canary_allowed: false,
      quantity: 4,
      activated_count: 0,
      redeem_deadline_at: null,
      created_by: '00000000-0000-4000-8000-000000000002',
      created_at: createdAt,
    },
  ];

  const seedPassList: PassListItem[] = [
    {
      id: '00000000-0000-4000-8000-000000000501',
      batch_id: '00000000-0000-4000-8000-000000000601',
      masked_pass: 'SL-MUSE-****-****-M4RN',
      ticket_type: 'tide_pass',
      status: 'used',
      max_activations: 1,
      activated_count: 1,
      duration_hours: 168,
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      is_unlimited_quota: true,
      max_concurrency: 3,
      redeem_deadline_at: null,
      created_at: createdAt,
    },
    {
      id: '00000000-0000-4000-8000-000000000502',
      batch_id: '00000000-0000-4000-8000-000000000602',
      masked_pass: 'SL-MUSE-****-****-Q8X2',
      ticket_type: 'swell_pass',
      status: 'partial',
      max_activations: 50,
      activated_count: 1,
      duration_hours: 72,
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      is_unlimited_quota: false,
      max_concurrency: 1,
      redeem_deadline_at: null,
      created_at: new Date(now.getTime() - 86400000).toISOString(),
    },
    {
      id: '00000000-0000-4000-8000-000000000503',
      batch_id: '00000000-0000-4000-8000-000000000603',
      masked_pass: 'SL-MUSE-****-****-GRN7',
      ticket_type: 'tide_pass',
      status: 'unused',
      max_activations: 1,
      activated_count: 0,
      duration_hours: 168,
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      is_unlimited_quota: true,
      max_concurrency: 3,
      redeem_deadline_at: null,
      created_at: createdAt,
    },
    {
      id: '00000000-0000-4000-8000-000000000504',
      batch_id: '00000000-0000-4000-8000-000000000603',
      masked_pass: 'SL-MUSE-****-****-A7K2',
      ticket_type: 'tide_pass',
      status: 'unused',
      max_activations: 1,
      activated_count: 0,
      duration_hours: 168,
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      is_unlimited_quota: true,
      max_concurrency: 3,
      redeem_deadline_at: null,
      created_at: createdAt,
    },
    {
      id: '00000000-0000-4000-8000-000000000505',
      batch_id: '00000000-0000-4000-8000-000000000602',
      masked_pass: 'SL-MUSE-****-****-E9M4',
      ticket_type: 'swell_pass',
      status: 'unused',
      max_activations: 1,
      activated_count: 0,
      duration_hours: 72,
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      is_unlimited_quota: false,
      max_concurrency: 1,
      redeem_deadline_at: null,
      created_at: createdAt,
    },
    {
      id: '00000000-0000-4000-8000-000000000506',
      batch_id: '00000000-0000-4000-8000-000000000603',
      masked_pass: 'SL-MUSE-****-****-B3X6',
      ticket_type: 'tide_pass',
      status: 'unused',
      max_activations: 1,
      activated_count: 0,
      duration_hours: 168,
      scope_type: 'restricted',
      allowed_targets: ['series:mind'],
      is_unlimited_quota: true,
      max_concurrency: 2,
      redeem_deadline_at: null,
      created_at: createdAt,
    },
  ];

  const passPlains: Record<string, string> = {
    '00000000-0000-4000-8000-000000000503': 'SL-MUSE-GRNT-2XQ8-GRN7',
    '00000000-0000-4000-8000-000000000504': 'SL-MUSE-A7K2-2XQ8-A7K2',
    '00000000-0000-4000-8000-000000000505': 'SL-MUSE-E9M4-2XQ8-E9M4',
    '00000000-0000-4000-8000-000000000506': 'SL-MUSE-B3X6-2XQ8-B3X6',
  };

  const passApplications: PassApplicationAdmin[] = [
    {
      id: '00000000-0000-4000-8000-000000000801',
      user_id: '00000000-0000-4000-8000-000000000003',
      user_email: 'student@example.com',
      user_nickname: 'Applicant',
      contact_email: 'student@example.com',
      real_name: '张同学',
      organization: '中国地质大学',
      department: '计算机学院',
      identity_type: 'student',
      education_info: '学号 20260001；研究方向：情感计算与多模态交互。',
      reason: '希望体验 Muse 语音直通与 Mind 多模态能力，用于课程研究与毕业设计测试。',
      requested_series: ['muse', 'mind'],
      status: 'pending',
      review_note: null,
      delivery_mode: null,
      reviewed_at: null,
      created_at: new Date(now.getTime() - 2 * 3600 * 1000).toISOString(),
      updated_at: new Date(now.getTime() - 2 * 3600 * 1000).toISOString(),
    },
    {
      id: '00000000-0000-4000-8000-000000000802',
      user_id: '00000000-0000-4000-8000-000000000001',
      user_email: MOCK_DEMO_USER.email,
      user_nickname: 'Luna',
      contact_email: MOCK_DEMO_USER.email,
      real_name: 'Luna',
      organization: '中国地质大学（CUG）',
      department: '自动化学院',
      identity_type: 'student',
      education_info: '学号 20250042；研究方向：语音情感识别。',
      reason: '希望体验 Muse 语音直通数字人对话与通行票流程。',
      requested_series: ['muse'],
      status: 'rejected',
      review_note: '请补充当前在读证明或更新学号信息后重新提交。',
      delivery_mode: null,
      reviewed_at: new Date(now.getTime() - 86400000).toISOString(),
      created_at: new Date(now.getTime() - 2 * 86400000).toISOString(),
      updated_at: new Date(now.getTime() - 86400000).toISOString(),
    },
    {
      id: '00000000-0000-4000-8000-000000000803',
      user_id: '00000000-0000-4000-8000-000000000001',
      user_email: MOCK_DEMO_USER.email,
      user_nickname: 'Luna',
      contact_email: MOCK_DEMO_USER.email,
      real_name: 'Luna',
      organization: '中国地质大学（CUG）',
      department: '自动化学院',
      identity_type: 'student',
      education_info: '学号 20250042；研究方向：语音情感识别。',
      reason: '希望体验 Muse 语音直通数字人对话。',
      requested_series: ['muse'],
      status: 'approved',
      review_note: '已通过，通行票已发放至个人中心。',
      delivery_mode: 'account',
      reviewed_at: new Date(now.getTime() - 3600 * 1000).toISOString(),
      created_at: new Date(now.getTime() - 86400000).toISOString(),
      updated_at: new Date(now.getTime() - 3600 * 1000).toISOString(),
    },
    {
      id: '00000000-0000-4000-8000-000000000804',
      user_id: '00000000-0000-4000-8000-000000000001',
      user_email: MOCK_DEMO_USER.email,
      user_nickname: 'Luna',
      contact_email: MOCK_DEMO_USER.email,
      real_name: 'Luna',
      organization: '中国地质大学（CUG）',
      department: '自动化学院',
      identity_type: 'student',
      education_info: '学号 20250042；研究方向：语音情感识别。',
      reason: '希望体验 Muse 与 Sense 系列能力。',
      requested_series: ['muse', 'sense'],
      status: 'approved',
      review_note: '已通过，通行票已发送至联系邮箱。',
      delivery_mode: 'email',
      reviewed_at: new Date(now.getTime() - 2 * 3600 * 1000).toISOString(),
      created_at: new Date(now.getTime() - 86400000).toISOString(),
      updated_at: new Date(now.getTime() - 2 * 3600 * 1000).toISOString(),
    },
  ];

  const passGrants: MockState['passGrants'] = [
    {
      id: '00000000-0000-4000-8000-000000000701',
      application_id: '00000000-0000-4000-8000-000000000803',
      pass_id: '00000000-0000-4000-8000-000000000503',
      user_id: '00000000-0000-4000-8000-000000000001',
      contact_email: MOCK_DEMO_USER.email,
      delivery_mode: 'account',
      masked_pass: 'SL-MUSE-****-****-GRN7',
      status: 'unclaimed',
      emailed_at: null,
      claimed_at: null,
      created_at: new Date(now.getTime() - 3600 * 1000).toISOString(),
    },
    {
      id: '00000000-0000-4000-8000-000000000702',
      application_id: '00000000-0000-4000-8000-000000000804',
      pass_id: '00000000-0000-4000-8000-000000000505',
      user_id: '00000000-0000-4000-8000-000000000001',
      contact_email: MOCK_DEMO_USER.email,
      delivery_mode: 'email',
      masked_pass: 'SL-MUSE-****-****-E9M4',
      status: 'unclaimed',
      emailed_at: new Date(now.getTime() - 2 * 3600 * 1000).toISOString(),
      claimed_at: null,
      created_at: new Date(now.getTime() - 2 * 3600 * 1000).toISOString(),
    },
  ];

  // Seed one already-redeemed entitlement so PASS_ALREADY_REDEEMED can be demoed.
  const entitlements: EntitlementSummary[] = [
    {
      id: '00000000-0000-4000-8000-000000000201',
      ticket_type: 'swell_pass',
      status: 'active',
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      is_unlimited_quota: false,
      max_concurrency: 2,
      quota_config: { daily_turns: 80, daily_video_seconds: 600, max_concurrency: 2 },
      starts_at: createdAt,
      expires_at: usedEntitlementExpiry,
      source_masked_pass: 'SL-MUSE-****-****-M4RN',
    },
  ];

  return {
    users,
    personas,
    entitlements,
    entitlementOwners: { '00000000-0000-4000-8000-000000000201': '00000000-0000-4000-8000-000000000001' },
    models: createInitialModels(),
    passBatches: seedBatches,
    passes: seedPassList,
    passPlains,
    passApplications,
    passGrants,
    emailCodes: {},
    sessions: [],
    redemptions: {
      '00000000-0000-4000-8000-000000000001': {
        'SL-MUSE-USED-2XQ8-M4RN': {
          entitlement_id: '00000000-0000-4000-8000-000000000201',
          redeemed_at: createdAt,
        },
      },
    },
    idempotency: {},
    subscriptions: [],
  };
}

