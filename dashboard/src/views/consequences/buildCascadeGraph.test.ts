import { describe, it, expect } from 'vitest';
import { buildCascadeGraph } from './buildCascadeGraph';
import type { Cascade } from '@/api/types';

const c: Cascade = {
  nodes: [
    { event_id: 'a', event_type: 'T', tick: 0, impact: 0.5, domain: 'economy', confidence: 1 },
    { event_id: 'b', event_type: 'T', tick: 1, impact: 0.3, domain: 'military', confidence: 1 },
  ],
  edges: [{ from: 'a', to: 'b', weight: 0.5, rule: 'r' }],
};

describe('buildCascadeGraph', () => {
  it('builds directed graph', () => {
    const g = buildCascadeGraph(c);
    expect(g.type).toBe('directed');
    expect(g.order).toBe(2);
    expect(g.size).toBe(1);
  });
});
