import { describe, it, expect } from 'vitest';
import { buildTimelineOption } from './buildTimelineOption';

describe('buildTimelineOption', () => {
  it('places cursor at currentTick', () => {
    const opt = buildTimelineOption({ events: [], currentTick: 42, totalTicks: 100 });
    const cursor = (opt.series as any[]).find(s => s.name === 'cursor');
    expect(cursor.data[0][0]).toBe(42);
    expect(cursor.data[1][0]).toBe(42);
  });

  it('maps each event to a scatter point with value, name, event_id, and enriched fields', () => {
    const opt = buildTimelineOption({
      events: [
        { tick: 5, event_id: 'a', event_type: 'x', payload: { severity: 'high' },
          source_eid: 1, target_eid: 2, source_name: 'USA', target_name: 'China', origin: 'scenario' },
        { tick: 10, event_id: 'b', event_type: 'y', payload: {} },
      ],
      currentTick: 0, totalTicks: 20,
    });
    const scatter = (opt.series as any[]).find(s => s.name === 'events');
    expect(scatter.data).toHaveLength(2);
    // data entries are now full event spreads
    expect(scatter.data[0].value[0]).toBe(5);
    expect(scatter.data[0].value[1]).toBe(0.5);
    expect(scatter.data[0].event_type).toBe('x');
    expect(scatter.data[0].event_id).toBe('a');
    expect(scatter.data[0].source_name).toBe('USA');
    expect(scatter.data[0].target_name).toBe('China');
    expect(scatter.data[0].origin).toBe('scenario');
    expect(scatter.data[1].value[0]).toBe(10);
    expect(scatter.data[1].event_id).toBe('b');
  });

  it('xAxis carries a tick label and nameLocation', () => {
    const opt = buildTimelineOption({ events: [], currentTick: 0, totalTicks: 50 });
    const xAxis = opt.xAxis as any;
    expect(xAxis.name).toBe('tick');
    expect(xAxis.nameLocation).toBe('middle');
  });

  it('tooltip trigger is item (not axis)', () => {
    const opt = buildTimelineOption({ events: [], currentTick: 0, totalTicks: 50 });
    expect((opt.tooltip as any).trigger).toBe('item');
  });
});
