import type {
  AccountSummary,
  AdminModel,
  AuthUser,
  Entitlement,
  QuotaConfig,
} from '../api/types';
import type { AccessType, DeliveryType, ModelStatus } from '../constants/series';

/** Bumped to v2 for the frozen contract v0.1.0 field alignment. */
export const MOCK_STORAGE_KEY = 'sentiluna.mock.v2';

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
  quota_config: QuotaConfig;
  /** Pre-set lifecycle for demo error paths. */
  forced_status?: 'expired' | 'revoked';
}

export interface MockState {
  users: MockUserRecord[];
  personas: MockPersonaRecord[];
  entitlements: Entitlement[];
  entitlementOwners: Record<string, string>;
  models: AdminModel[];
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
    quota_config: {},
  },
  {
    pass_plain: 'SL-MUSE-SWLG-2XQ8-M4RN',
    ticket_type: 'swell_pass',
    scope_type: 'restricted',
    allowed_targets: ['series:muse'],
    duration_hours: 72,
    is_unlimited_quota: false,
    max_concurrency: 1,
    quota_config: { daily_turns: 50, daily_video_seconds: 300 },
  },
  {
    pass_plain: 'SL-MUSE-EXPD-2XQ8-M4RN',
    ticket_type: 'swell_pass',
    scope_type: 'unrestricted',
    allowed_targets: [],
    duration_hours: 48,
    is_unlimited_quota: false,
    max_concurrency: 1,
    quota_config: { daily_turns: 20, daily_video_seconds: 120 },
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
    quota_config: { daily_turns: 80, daily_video_seconds: 600 },
  },
  {
    pass_plain: 'SL-MUSE-REVK-2XQ8-M4RN',
    ticket_type: 'tide_pass',
    scope_type: 'unrestricted',
    allowed_targets: [],
    duration_hours: 168,
    is_unlimited_quota: true,
    max_concurrency: 3,
    quota_config: {},
    forced_status: 'revoked',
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

  interface ModelSeed {
    id: string;
    series_slug: string;
    model_key: string;
    display_name_zh: string;
    display_name_en: string;
    description_zh: string;
    description_en: string;
    version_tag: string;
    status: ModelStatus;
    access_type: AccessType;
    is_guest_allowed: boolean;
    input_modalities: Array<'text' | 'audio' | 'video'>;
    output_modalities: Array<'text' | 'audio' | 'video'>;
  }

  const seeds: ModelSeed[] = [
    {
      id: '00000000-0000-4000-8000-000000000301',
      series_slug: 'muse',
      model_key: 'muse-voice-direct',
      display_name_zh: 'Muse 语音直通数字人对话',
      display_name_en: 'Muse Voice-Direct Digital Human',
      description_zh: '2D 肖像 + 克隆音色语音直通对话（Research Preview）',
      description_en: '2D portrait + cloned-voice voice-direct conversation (Research Preview)',
      version_tag: '0.1.0',
      status: 'trial',
      access_type: 'free',
      is_guest_allowed: true,
      input_modalities: ['audio'],
      output_modalities: ['audio', 'video'],
    },
    {
      id: '00000000-0000-4000-8000-000000000302',
      series_slug: 'mirror',
      model_key: 'mirror-expression',
      display_name_zh: 'Mirror 表情模仿',
      display_name_en: 'Mirror Expression',
      description_zh: '数字虚拟人表情模仿（内部测试中）',
      description_en: 'Digital avatar expression mirroring (internal testing)',
      version_tag: '0.1.0',
      status: 'internal',
      access_type: 'pass_required',
      is_guest_allowed: false,
      input_modalities: ['video'],
      output_modalities: ['video'],
    },
    {
      id: '00000000-0000-4000-8000-000000000303',
      series_slug: 'mind',
      model_key: 'mind-multimodal',
      display_name_zh: 'Mind 多模态心智',
      display_name_en: 'Mind Multimodal',
      description_zh: '统一视觉、声音与语言的多模态底座（草稿）',
      description_en: 'A multimodal foundation for vision, voice and language (draft)',
      version_tag: '0.1.0',
      status: 'draft',
      access_type: 'free',
      is_guest_allowed: true,
      input_modalities: ['text', 'audio', 'video'],
      output_modalities: ['text'],
    },
    {
      id: '00000000-0000-4000-8000-000000000304',
      series_slug: 'sense',
      model_key: 'sense-emotion',
      display_name_zh: 'Sense 情感感知',
      display_name_en: 'Sense Emotion',
      description_zh: '侦测语音与文字信号背后的情绪状态（草稿）',
      description_en: 'Detecting emotional state behind voice and text signals (draft)',
      version_tag: '0.1.0',
      status: 'draft',
      access_type: 'free',
      is_guest_allowed: true,
      input_modalities: ['text', 'audio'],
      output_modalities: ['text'],
    },
    {
      id: '00000000-0000-4000-8000-000000000305',
      series_slug: 'world',
      model_key: 'world-simulation',
      display_name_zh: 'World 世界模拟',
      display_name_en: 'World Simulation',
      description_zh: '推演情绪与交互如何展开（草稿）',
      description_en: 'Simulating how feelings and interactions unfold (draft)',
      version_tag: '0.1.0',
      status: 'draft',
      access_type: 'pass_required',
      is_guest_allowed: false,
      input_modalities: ['text', 'audio', 'video'],
      output_modalities: ['text', 'video'],
    },
  ];

  return seeds.map<AdminModel>((seed) => ({
    ...seed,
    is_download_allowed: false,
    is_mock: true,
    free_guest_quota: seed.access_type === 'free' ? { daily_turns: 5, daily_video_seconds: 30 } : null,
    free_user_quota: seed.access_type === 'free' ? { daily_turns: 20, daily_video_seconds: 300 } : null,
    default_quota_config: seed.series_slug === 'muse' ? { daily_turns: 50, daily_video_seconds: 300, max_concurrency: 1 } : null,
    interaction_mode: 'voice_direct',
    delivery_types: seed.series_slug === 'muse' ? ['realtime_stream', 'turn_mp4'] : ['turn_mp4'],
    output_video_mode: seed.output_modalities.includes('video') ? '2d_video' : null,
    is_zh_supported: true,
    provider_type: seed.series_slug === 'muse' ? 'in_house' : 'in_house',
    adapter_type: 'mock',
    render_mode: 'video_mp4',
    can_use_now: seed.access_type === 'free',
    required_action: seed.access_type === 'free' ? 'none' : 'login',
    engine_config: null,
    request_timeout_ms: { asr_ms: 30000, text_ms: 60000, video_ms: 120000 },
    created_at: now,
    updated_at: now,
  }));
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
  ];

  const personas: MockPersonaRecord[] = [
    {
      id: '00000000-0000-4000-8000-000000000101',
      user_id: '00000000-0000-4000-8000-000000000001',
      name: '望月',
      portrait_file_key: 'mock/portraits/wangyue.svg',
      ref_audio_file_key: 'mock/audio/wangyue.wav',
      portrait_url: createPlaceholderPortrait('月', '#F2AFCB', '#FCE5EF'),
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
      portrait_url: createPlaceholderPortrait('待', '#B39DEE', '#ECE5FD'),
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
      portrait_url: createPlaceholderPortrait('星', '#9DBBF7', '#E4EEFF'),
      ref_audio_url: '',
      is_voice_consent_verified: true,
      voice_consent_at: createdAt,
      created_at: createdAt,
      updated_at: createdAt,
    },
  ];

  // Seed one already-redeemed entitlement so PASS_ALREADY_REDEEMED can be demoed.
  const entitlements: Entitlement[] = [
    {
      id: '00000000-0000-4000-8000-000000000201',
      ticket_type: 'swell_pass',
      scope_type: 'restricted',
      allowed_targets: ['series:muse'],
      is_unlimited_quota: false,
      max_concurrency: 2,
      quota_config: { daily_turns: 80, daily_video_seconds: 600 },
      starts_at: createdAt,
      expires_at: usedEntitlementExpiry,
      status: 'active',
      source_mask: 'SL-MUSE-****-****-M4RN',
    },
  ];

  return {
    users,
    personas,
    entitlements,
    entitlementOwners: { '00000000-0000-4000-8000-000000000201': '00000000-0000-4000-8000-000000000001' },
    models: createInitialModels(),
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

export function ownerOfEntitlement(summary: AccountSummary, id: string): boolean {
  return summary.entitlements.some((item) => item.id === id);
}
