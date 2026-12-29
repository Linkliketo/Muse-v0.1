/**
 * Five official Sentiluna model series.
 * Taglines and orb colours are frozen by PRD v2.3 §2.2 — do not rewrite.
 */
export const SERIES_SLUGS = ['mirror', 'muse', 'mind', 'sense', 'world'] as const;
export type SeriesSlug = (typeof SERIES_SLUGS)[number];

export interface SeriesDefinition {
  slug: SeriesSlug;
  name: string;
  taglineEn: string;
  taglineZh: string;
  positionZh: string;
  positionEn: string;
  colorStart: string;
  colorEnd: string;
  /** Short visual note used on the portal card. */
  visualZh: string;
  visualEn: string;
}

export const SERIES: Record<SeriesSlug, SeriesDefinition> = {
  mirror: {
    slug: 'mirror',
    name: 'Mirror',
    taglineEn: 'Your expressions, mirrored in real time.',
    taglineZh: '你的表情，被实时映照。',
    positionZh: '表情模仿系列',
    positionEn: 'Expression mirroring',
    colorStart: '#9DBBF7',
    colorEnd: '#E4EEFF',
    visualZh: '数字虚拟人：视频到 BlendShape 再到角色驱动，模仿你。',
    visualEn: 'Digital avatar: video to BlendShape weights to avatar driving, mirroring you.',
  },
  muse: {
    slug: 'muse',
    name: 'Muse',
    taglineEn: 'A living presence, in 2D or 3D.',
    taglineZh: '一个鲜活的交流存在，无论 2D 还是 3D。',
    positionZh: '情感交流系列',
    positionEn: 'Emotional companionship',
    colorStart: '#F2AFCB',
    colorEnd: '#FCE5EF',
    visualZh: '2D 肖像与授权参考录音语音直通，让角色鲜活地回应你。',
    visualEn: 'A 2D portrait speaking directly with you from an authorised reference recording.',
  },
  mind: {
    slug: 'mind',
    name: 'Mind',
    taglineEn: 'One multimodal mind for vision, voice, and language.',
    taglineZh: '统一视觉、声音与语言的多模态心智。',
    positionZh: '多模态大模型系列',
    positionEn: 'Multimodal foundation',
    colorStart: '#B39DEE',
    colorEnd: '#ECE5FD',
    visualZh: '统一理解视觉、声音与语言的多模态心智底座。',
    visualEn: 'A multimodal mind grounding vision, voice and language together.',
  },
  sense: {
    slug: 'sense',
    name: 'Sense',
    taglineEn: 'The emotional state behind every signal.',
    taglineZh: '读懂每一段信号背后的情绪状态。',
    positionZh: '情感感知系列',
    positionEn: 'Emotion perception',
    colorStart: '#85D8C1',
    colorEnd: '#E0F8F0',
    visualZh: '从语音与文字信号中侦测当下的情绪状态。',
    visualEn: 'Detecting the emotional state behind voice and text signals.',
  },
  world: {
    slug: 'world',
    name: 'World',
    taglineEn: 'Simulating how feelings and interactions unfold.',
    taglineZh: '推演情绪与交互接下来如何展开。',
    positionZh: '世界模型系列',
    positionEn: 'World simulation',
    colorStart: '#F3C58F',
    colorEnd: '#FDF0DC',
    visualZh: '推演情绪与互动接下来如何一步步展开。',
    visualEn: 'Simulating how feelings and interactions unfold over time.',
  },
};

export const SERIES_LIST: SeriesDefinition[] = SERIES_SLUGS.map((slug) => SERIES[slug]);

export function isSeriesSlug(value: string | undefined): value is SeriesSlug {
  return !!value && (SERIES_SLUGS as readonly string[]).includes(value);
}

export type ModelTier = 'rivus' | 'flumen' | 'lacus' | 'oceanus';

export const TIER_ORDER: ModelTier[] = ['rivus', 'flumen', 'lacus', 'oceanus'];

export const TIER_LABEL: Record<ModelTier, { zh: string; en: string }> = {
  rivus: { zh: 'Rivus · 轻量极速', en: 'Rivus · Tiny' },
  flumen: { zh: 'Flumen · 标准主力', en: 'Flumen · Standard' },
  lacus: { zh: 'Lacus · 深度精细', en: 'Lacus · Deep' },
  oceanus: { zh: 'Oceanus · 旗舰全量', en: 'Oceanus · Flagship' },
};

/** Model lifecycle status (PRD §9.4 / contract §5.1). */
export type ModelStatus =
  | 'draft'
  | 'internal'
  | 'canary'
  | 'trial'
  | 'released'
  | 'maintenance'
  | 'archived';

export const MODEL_STATUSES: ModelStatus[] = [
  'draft',
  'internal',
  'canary',
  'trial',
  'released',
  'maintenance',
  'archived',
];

export type AccessType = 'free' | 'pass_required';

export type DeliveryType = 'realtime_stream' | 'turn_mp4';
export type InteractionMode = 'voice_direct' | 'cascade';
