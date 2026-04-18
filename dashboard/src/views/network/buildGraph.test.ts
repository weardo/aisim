import { describe, it, expect } from 'vitest';
import { buildGraph } from './buildGraph';
import type { Snapshot } from '@/api/types';

const sample: Snapshot = {
  session_id: 'x', branch_id: 'y', tick: 0,
  entities: [
    { id: 'a', name: 'A', type: 'nation', domain: 'economy', components: { Economy: { gdp: 1000 } } },
    { id: 'b', name: 'B', type: 'nation', domain: 'military', components: {} },
  ],
  relationships: [
    { source: 'a', target: 'b', type: 'alliance', strength: 0.5 },
  ],
};

describe('buildGraph', () => {
  it('creates a node per entity', () => {
    const g = buildGraph(sample);
    expect(g.order).toBe(2);
  });
  it('creates an edge per relationship', () => {
    const g = buildGraph(sample);
    expect(g.size).toBe(1);
  });
  it('colors edges by type', () => {
    const g = buildGraph(sample);
    const [edge] = g.edges();
    expect(g.getEdgeAttribute(edge, 'relationshipType')).toBe('alliance');
  });
  it('ignores relationships with missing endpoints', () => {
    const badSnapshot = { ...sample, relationships: [{ source: 'a', target: 'missing', type: 'trade', strength: 0.1 }] };
    const g = buildGraph(badSnapshot);
    expect(g.size).toBe(0);
  });
});
