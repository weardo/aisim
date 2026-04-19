import type { Event } from '@/api/types';
import { tokens } from '@/app/theme';

export interface TimelineInput {
  events: Event[];
  currentTick: number;
  totalTicks: number;
  selectedEventId?: string | null;
}

export function buildTimelineOption(input: TimelineInput): Record<string, unknown> {
  const { events, currentTick, totalTicks, selectedEventId } = input;

  const past: any[] = [];
  const present: any[] = [];
  const future: any[] = [];
  const selected: any[] = [];

  for (const e of events) {
    const entry = { value: [e.tick, 0.5] as [number, number], ...e };
    if (selectedEventId && e.event_id === selectedEventId) {
      selected.push(entry);
    } else if (e.tick < currentTick) {
      past.push(entry);
    } else if (e.tick === currentTick) {
      present.push(entry);
    } else {
      future.push(entry);
    }
  }

  const makeScatter = (name: string, data: any[], color: string, size: number, symbol = 'circle') => ({
    type: 'scatter',
    name,
    data,
    symbolSize: size,
    symbol,
    itemStyle: { color, borderColor: tokens.bg.app, borderWidth: 1 },
    emphasis: { scale: 1.4, itemStyle: { color: tokens.text.warn } },
  });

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
      formatter: (p: { data?: Event & { value?: [number, number] }; name?: string; value?: [number, number] }) => {
        const ev = p.data as (Event & { value?: [number, number] }) | undefined;
        if (!ev?.event_id) return '';
        const src = ev.source_name ?? (ev.source_eid ? `#${ev.source_eid}` : null);
        const tgt = ev.target_name ?? (ev.target_eid ? `#${ev.target_eid}` : null);
        const route = src && tgt ? `${src} → ${tgt}` : src ? `by ${src}` : tgt ? `on ${tgt}` : '';
        let sev = '';
        if (ev.payload && typeof ev.payload === 'object') {
          const s = (ev.payload as Record<string, unknown>).severity;
          if (s) sev = ` · ${s}`;
        }
        return `<b>${ev.event_type}</b>${sev}<br/>tick ${ev.tick}${route ? '<br/>' + route : ''}`;
      },
    },
    series: [
      makeScatter('past', past, `${tokens.text.success}B0`, 7),
      makeScatter('future', future, tokens.text.muted, 6),
      makeScatter('present', present, tokens.text.warn, 11),
      makeScatter('selected', selected, tokens.text.accent, 13, 'diamond'),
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
