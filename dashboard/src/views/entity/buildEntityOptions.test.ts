import { describe, it, expect } from 'vitest';
import { buildEntityMetricChart, pickMetrics } from './buildEntityOptions';

const history = [
  { tick: 0, components: { Economy: { gdp: 100 }, Military: { readiness: 0.5 } } },
  { tick: 5, components: { Economy: { gdp: 110 }, Military: { readiness: 0.55 } } },
];

describe('buildEntityOptions', () => {
  it('picks metrics from components', () => {
    const m = pickMetrics(history);
    expect(m).toEqual(expect.arrayContaining([['Economy', 'gdp'], ['Military', 'readiness']]));
  });
  it('builds a chart with points per history entry', () => {
    const opt = buildEntityMetricChart(history, 'Economy', 'gdp', 2);
    const series = (opt.series as any[])[0];
    expect(series.data).toEqual([[0, 100], [5, 110]]);
  });
});
