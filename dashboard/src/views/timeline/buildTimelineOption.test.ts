import { describe, it, expect } from 'vitest';
import { buildTimelineOption } from './buildTimelineOption';

describe('buildTimelineOption', () => {
  it('places cursor at currentTick', () => {
    const opt = buildTimelineOption({ events: [], currentTick: 42, totalTicks: 100 });
    const cursor = (opt.series as any[]).find(s => s.name === 'cursor');
    expect(cursor.data[0][0]).toBe(42);
    expect(cursor.data[1][0]).toBe(42);
  });

  it('maps each event to a scatter point', () => {
    const opt = buildTimelineOption({
      events: [
        { tick: 5, event_id: 'a', event_type: 'x', payload: {} },
        { tick: 10, event_id: 'b', event_type: 'y', payload: {} },
      ],
      currentTick: 0, totalTicks: 20,
    });
    const scatter = (opt.series as any[]).find(s => s.name === 'events');
    expect(scatter.data).toHaveLength(2);
    expect(scatter.data[0][0]).toBe(5);
  });
});
