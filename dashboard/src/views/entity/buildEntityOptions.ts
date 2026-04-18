import type { EntityHistoryPoint } from '@/api/queries/useEntityHistory';
import { tokens } from '@/app/theme';

export function buildEntityMetricChart(
  history: EntityHistoryPoint[],
  componentKey: string,
  fieldKey: string,
  currentTick: number,
): Record<string, unknown> {
  const points = history.map(p => [p.tick, p.components[componentKey]?.[fieldKey] ?? null]);
  return {
    backgroundColor: 'transparent',
    grid: { top: 24, right: 8, bottom: 24, left: 40 },
    title: { text: `${componentKey}.${fieldKey}`, textStyle: { color: tokens.text.secondary, fontSize: 11 }, top: 4 },
    xAxis: { type: 'value' },
    yAxis: { type: 'value', scale: true },
    series: [
      { type: 'line', data: points, showSymbol: false, lineStyle: { color: tokens.text.accent, width: 1.5 } },
      { type: 'line', data: [[currentTick, 0], [currentTick, 1e9]],
        showSymbol: false, lineStyle: { color: tokens.text.warn, width: 1, type: 'dashed' },
        tooltip: { show: false } },
    ],
    tooltip: { trigger: 'axis' },
  };
}

export function pickMetrics(history: EntityHistoryPoint[]): Array<[string, string]> {
  if (history.length === 0) return [];
  const sample = history[0].components;
  const out: Array<[string, string]> = [];
  for (const [comp, fields] of Object.entries(sample)) {
    for (const field of Object.keys(fields)) {
      if (typeof fields[field] === 'number') out.push([comp, field]);
    }
  }
  return out.slice(0, 8);
}
