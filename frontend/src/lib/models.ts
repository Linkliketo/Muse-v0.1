import type { ModelVersion } from './api/types';
import type { SeriesSlug } from './constants/series';

const PUBLIC_STATUSES = new Set(['trial', 'released', 'canary', 'maintenance']);

export function isPublicModel(model: ModelVersion): boolean {
  return PUBLIC_STATUSES.has(model.status);
}

export function publicModels(models: ModelVersion[]): ModelVersion[] {
  return models.filter(isPublicModel);
}

export function modelsForSeries(models: ModelVersion[], slug: SeriesSlug): ModelVersion[] {
  return publicModels(models)
    .filter((model) => model.series_slug === slug)
    .sort((a, b) => a.model_key.localeCompare(b.model_key));
}

export function pickFeaturedModel(models: ModelVersion[]): ModelVersion | undefined {
  return models[0];
}

/** Contract ModelSummary uses display_name_zh / display_name_en. */
export function localizedModelName(model: ModelVersion, locale: 'zh-CN' | 'en-US'): string {
  if (locale === 'zh-CN') return model.display_name_zh || model.display_name_en || model.model_key;
  return model.display_name_en || model.display_name_zh || model.model_key;
}

export function localizedModelDescription(model: ModelVersion, locale: 'zh-CN' | 'en-US'): string {
  if (locale === 'zh-CN') return model.description_zh || model.description_en || '';
  return model.description_en || model.description_zh || '';
}
