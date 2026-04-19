import type { Event } from '@/api/types';
import { tokens } from '@/app/theme';

export interface TimelineInput {
  events: Event[];
  currentTick: number;
  totalTicks: number;
}

export function buildTimelineOption(input: TimelineInput): Record<string, unknown> {
  const { events, currentTick, totalTicks } = input;
  // Each datapoint carries structured info for the tooltip
  const scatterData = events.map(e => ({
    value: [e.tick, 0.5],
    name: e.event_type,
    event_id: e.event_id,
  }));
  return {
    backgroundColor: 'transparent',
    grid: { top: 20, right: 20, bottom: 60, left: 40 },
    xAxis: {
      type: 'value', min: 0, max: totalTicks,
      name: 'tick', nameGap: 30, nameLocation: 'middle',
      axisLine: { lineStyle: { color: tokens.border.subtle } },
      axisLabel: { color: tokens.text.secondary },
    },
    yAxis: { type: 'value', show: false, min: 0, max: 1 },
    tooltip: {
      trigger: 'item',
      backgroundColor: tokens.bg.panel,
      borderColor: tokens.border.strong,
      textStyle: { color: tokens.text.primary, fontSize: 12 },
      formatter: (p: { data?: { event_id?: string }; name?: string; value?: [number, number] }) => {
        const tick = p.value?.[0];
        const type = p.name;
        const id = p.data?.event_id;
        if (id == null) return '';
        return `<b>${type}</b><br/>tick ${tick}<br/><span style="color:${tokens.text.muted};font-family:var(--font-mono);font-size:10px;">event_id ${id}</span>`;
      },
    },
    series: [
      {
        type: 'scatter', name: 'events',
        data: scatterData,
        symbolSize: 10,
        itemStyle: { color: tokens.text.accent, borderColor: tokens.bg.app, borderWidth: 1 },
        emphasis: { scale: 1.5, itemStyle: { color: tokens.text.warn } },
      },
      {
        type: 'line', name: 'cursor',
        data: [[currentTick, 0], [currentTick, 1]],
        showSymbol: false,
        lineStyle: { color: tokens.text.warn, width: 2, type: 'dashed' },
        tooltip: { show: false }, silent: true,
      },
    ],
    dataZoom: [{ type: 'slider', xAxisIndex: 0, bottom: 10, height: 20 }],
  };
}
