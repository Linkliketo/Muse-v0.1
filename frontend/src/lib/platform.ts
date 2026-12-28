/** Platform-level Studio routing helpers (M6: Sentiluna multi-series studio). */
export function studioPath(seriesSlug: string): string {
  return `/studio/${encodeURIComponent(seriesSlug)}`;
}

export function studioLoginPath(seriesSlug: string): string {
  return `/login?redirect=${encodeURIComponent(studioPath(seriesSlug))}`;
}

/**
 * A series studio is pending when the series has no model version yet, or when
 * its model is only a mock/placeholder (non-Muse series placeholders). Such a
 * series must show a "model pending" placeholder and never run another series.
 */
export function isStudioSeriesPending(model?: { is_mock?: boolean; adapter_type?: string | null } | null): boolean {
  if (!model) return true;
  return !!model.is_mock || model.adapter_type === 'mock';
}
