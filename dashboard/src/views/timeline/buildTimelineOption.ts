import type { Event } from '@/api/types';
import { tokens } from '@/app/theme';

export interface TimelineInput {
  events: Event[];
  currentTick: number;
  totalTicks: number;
}

export function buildTimelineOption(input: TimelineInput): Record<string, unknown> {
  const { events, currentTick, totalTicks } = input;
  return {
    backgroundColor: 'transparent',
    grid: { top: 20, right: 20, bottom: 60, left: 40 },
    xAxis: { type: 'value', min: 0, max: totalTicks, axisLine: { lineStyle: { color: tokens.border.subtle } } },
    yAxis: { type: 'value', show: false, min: 0, max: 1 },
    series: [
      {
        type: 'scatter',
        name: 'events',
        data: events.map(e => [e.tick, 0.5]),
        symbolSize: 8,
        itemStyle: { color: tokens.text.accent },
      },
      {
        type: 'line',
        name: 'cursor',
        data: [[currentTick, 0], [currentTick, 1]],
        showSymbol: false,
        lineStyle: { color: tokens.text.warn, width: 2 },
      },
    ],
    dataZoom: [{ type: 'slider', xAxisIndex: 0, bottom: 10, height: 20 }],
    tooltip: { trigger: 'axis' },
  };
}
