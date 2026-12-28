import { describe, expect, it } from 'vitest';
import { isStudioSeriesPending, studioLoginPath, studioPath } from './platform';

describe('platform studio routing helpers', () => {
  it('builds /studio/:series paths for every series', () => {
    expect(studioPath('muse')).toBe('/studio/muse');
    expect(studioPath('mirror')).toBe('/studio/mirror');
    expect(studioPath('world')).toBe('/studio/world');
    expect(studioLoginPath('sense')).toBe('/login?redirect=%2Fstudio%2Fsense');
  });

  it('treats missing or mock/adapter-mock models as pending placeholders', () => {
    expect(isStudioSeriesPending(null)).toBe(true);
    expect(isStudioSeriesPending(undefined)).toBe(true);
    expect(isStudioSeriesPending({ is_mock: true, adapter_type: 'video_mp4' })).toBe(true);
    expect(isStudioSeriesPending({ is_mock: false, adapter_type: 'mock' })).toBe(true);
    expect(isStudioSeriesPending({ is_mock: false, adapter_type: 'video_mp4' })).toBe(false);
  });
});
