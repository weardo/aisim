import type { SignatureRow } from '@/api/types';
import { tokens } from '@/app/theme';

export function buildHeatmapOption(rows: SignatureRow[]): Record<string, unknown> {
  const xKeys = new Set<string>();
  const yKeys = new Set<string>();
  const data: [string, string, number][] = [];
  for (const r of rows) {
    const parts = r.path_signature.split(':');
    const x = parts[parts.length - 2] ?? parts[0];
    const y = parts[parts.length - 1] ?? parts[0];
    xKeys.add(x); yKeys.add(y);
    data.push([x, y, r.accuracy]);
  }
  return {
    backgroundColor: 'transparent',
    grid: { top: 40, left: 100, right: 20, bottom: 60 },
    xAxis: { type: 'category', data: [...xKeys], splitArea: { show: true }, axisLabel: { color: tokens.text.secondary } },
    yAxis: { type: 'category', data: [...yKeys], splitArea: { show: true }, axisLabel: { color: tokens.text.secondary } },
    visualMap: {
      min: 0, max: 1, orient: 'horizontal', left: 'center', bottom: 10,
      inRange: { color: [tokens.text.error, tokens.text.warn, tokens.text.success] },
      textStyle: { color: tokens.text.secondary },
    },
    series: [{ type: 'heatmap', data, emphasis: { itemStyle: { borderColor: tokens.text.accent, borderWidth: 2 } } }],
    tooltip: { position: 'top' },
  };
}
