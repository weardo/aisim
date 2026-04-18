import { describe, it, expect } from 'vitest';
import { buildHeatmapOption } from './buildHeatmapOption';

describe('buildHeatmapOption', () => {
  it('produces data with one row per signature', () => {
    const opt = buildHeatmapOption([
      { path_signature: 'a:b:c', confirmed: 10, missed: 2, accuracy: 0.83 },
      { path_signature: 'd:e:f', confirmed: 8, missed: 2, accuracy: 0.8 },
    ]);
    const series = (opt.series as any[])[0];
    expect(series.data).toHaveLength(2);
    expect(series.data[0]).toEqual(['b', 'c', 0.83]);
  });
});
