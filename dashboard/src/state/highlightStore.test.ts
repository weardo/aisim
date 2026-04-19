import { describe, it, expect, beforeEach, vi, afterEach } from 'vitest';
import { useHighlightStore } from './highlightStore';

describe('highlightStore', () => {
  beforeEach(() => useHighlightStore.getState().clear());
  afterEach(() => vi.useRealTimers());

  it('starts with no highlights', () => {
    expect(useHighlightStore.getState().highlighted).toEqual({});
  });

  it('highlight adds entries with a future expiry', () => {
    const before = Date.now();
    useHighlightStore.getState().highlight(['42', '7']);
    const { highlighted } = useHighlightStore.getState();
    expect(highlighted['42']).toBeDefined();
    expect(highlighted['7']).toBeDefined();
    expect(highlighted['42'].until).toBeGreaterThan(before);
    expect(highlighted['7'].until).toBeGreaterThan(before);
  });

  it('isActive returns true for a freshly highlighted eid', () => {
    useHighlightStore.getState().highlight(['99']);
    expect(useHighlightStore.getState().isActive('99')).toBe(true);
  });

  it('isActive returns false for unknown eid', () => {
    expect(useHighlightStore.getState().isActive('unknown')).toBe(false);
  });

  it('clear removes all highlights', () => {
    useHighlightStore.getState().highlight(['1', '2', '3']);
    useHighlightStore.getState().clear();
    expect(useHighlightStore.getState().highlighted).toEqual({});
  });

  it('highlight merges new eids with existing ones', () => {
    useHighlightStore.getState().highlight(['a']);
    useHighlightStore.getState().highlight(['b']);
    const { highlighted } = useHighlightStore.getState();
    expect(highlighted['a']).toBeDefined();
    expect(highlighted['b']).toBeDefined();
  });

  it('respects custom durationMs', () => {
    const now = Date.now();
    useHighlightStore.getState().highlight(['x'], 500);
    const { highlighted } = useHighlightStore.getState();
    expect(highlighted['x'].until).toBeLessThan(now + 600);
    expect(highlighted['x'].until).toBeGreaterThan(now + 400);
  });

  it('expired entries are pruned by setTimeout callback', () => {
    vi.useFakeTimers();
    useHighlightStore.getState().highlight(['z'], 100);
    expect(useHighlightStore.getState().isActive('z')).toBe(true);
    vi.advanceTimersByTime(300);
    expect(useHighlightStore.getState().highlighted['z']).toBeUndefined();
  });
});
