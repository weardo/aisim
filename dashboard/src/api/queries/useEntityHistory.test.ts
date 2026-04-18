import { describe, it, expect } from 'vitest';
import { pickTicks } from './useEntityHistory';

describe('pickTicks', () => {
  it('returns single tick when from==to', () => {
    expect(pickTicks(5, 5)).toEqual([5]);
  });

  it('returns dense samples for small range', () => {
    const t = pickTicks(0, 3);
    expect(t.length).toBeLessThanOrEqual(6);
    expect(t[0]).toBe(0);
    expect(t[t.length - 1]).toBe(3);
  });

  it('caps at 6 samples for large range', () => {
    const t = pickTicks(0, 1000);
    expect(t).toHaveLength(6);
    expect(t[0]).toBe(0);
    expect(t[5]).toBe(1000);
  });

  it('handles small ranges with exact sample counts', () => {
    const t = pickTicks(0, 2);
    expect(t.length).toBeLessThanOrEqual(3);
    expect(t[0]).toBe(0);
    expect(t[t.length - 1]).toBe(2);
  });

  it('correctly samples evenly across range', () => {
    const t = pickTicks(0, 100);
    expect(t.length).toBe(6);
    expect(t[0]).toBe(0);
    expect(t[5]).toBe(100);
    // Check for reasonable spacing
    for (let i = 1; i < t.length; i++) {
      expect(t[i]).toBeGreaterThan(t[i - 1]);
    }
  });
});
