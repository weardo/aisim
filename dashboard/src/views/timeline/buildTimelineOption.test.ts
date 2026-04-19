import { describe, it, expect } from 'vitest';
import type { Event } from '@/api/types';
import { buildTimelineOption } from './buildTimelineOption';

describe('buildTimelineOption', () => {
  it('places cursor at currentTick', () => {
    const opt = buildTimelineOption({ events: [], currentTick: 42, totalTicks: 100 });
    const cursor = (opt.series as any[]).find(s => s.name === 'cursor');
    expect(cursor.data[0][0]).toBe(42);
    expect(cursor.data[1][0]).toBe(42);
  });

  it('maps each event to a scatter point with value, name, event_id, and enriched fields', () => {
    const events: Event[] = [
      { tick: 5, event_id: 'a', event_type: 'x', payload: { severity: 'high' },
        source_eid: 1, target_eid: 2, source_name: 'USA', target_name: 'China', origin: 'scenario' },
      { tick: 10, event_id: 'b', event_type: 'y', payload: {} },
    ];
    const opt = buildTimelineOption({
      events,
      currentTick: 0, totalTicks: 20,
    });
    const future = (opt.series as any[]).find(s => s.name === 'future');
    expect(future.data).toHaveLength(2);
    // data entries are now full event spreads
    expect(future.data[0].value[0]).toBe(5);
    expect(future.data[0].value[1]).toBe(0.5);
    expect(future.data[0].event_type).toBe('x');
    expect(future.data[0].event_id).toBe('a');
    expect(future.data[0].source_name).toBe('USA');
    expect(future.data[0].target_name).toBe('China');
    expect(future.data[0].origin).toBe('scenario');
    expect(future.data[1].value[0]).toBe(10);
    expect(future.data[1].event_id).toBe('b');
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

  it('splits events into past/present/future series by current tick', () => {
    const events: Event[] = [
      { tick: 0, event_id: 'a', event_type: 't', payload: {} },
      { tick: 5, event_id: 'b', event_type: 't', payload: {} },
      { tick: 10, event_id: 'c', event_type: 't', payload: {} },
    ];
    const opt = buildTimelineOption({ events, currentTick: 5, totalTicks: 20 });
    const series = opt.series as any[];
    const past = series.find(s => s.name === 'past');
    const present = series.find(s => s.name === 'present');
    const future = series.find(s => s.name === 'future');
    expect(past.data).toHaveLength(1);
    expect(past.data[0].event_id).toBe('a');
    expect(present.data).toHaveLength(1);
    expect(present.data[0].event_id).toBe('b');
    expect(future.data).toHaveLength(1);
    expect(future.data[0].event_id).toBe('c');
  });

  it('promotes the selected event to its own series', () => {
    const events: Event[] = [
      { tick: 0, event_id: 'a', event_type: 't', payload: {} },
      { tick: 5, event_id: 'b', event_type: 't', payload: {} },
    ];
    const opt = buildTimelineOption({ events, currentTick: 0, totalTicks: 20, selectedEventId: 'b' });
    const selected = ((opt.series as any[]).find(s => s.name === 'selected'));
    expect(selected.data).toHaveLength(1);
    expect(selected.data[0].event_id).toBe('b');
    // a is at currentTick, b is selected, so a should be in present series
    const present = ((opt.series as any[]).find(s => s.name === 'present'));
    expect(present.data).toHaveLength(1);
    expect(present.data[0].event_id).toBe('a');
  });
});
