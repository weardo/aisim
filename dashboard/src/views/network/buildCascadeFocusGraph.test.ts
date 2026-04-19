import { describe, it, expect } from 'vitest';
import { buildCascadeFocusGraph } from './buildCascadeFocusGraph';
import type { Cascade } from '@/api/types';
import { tokens } from '@/app/theme';

const simpleCascade: Cascade = {
  nodes: [
    { event_id: 'e0', event_type: 'shock', tick: 0, impact: 0, domain: 'economy', confidence: 1.0 },
    { event_id: 'e1', event_type: 'gdp_drop', tick: 1, impact: -0.05, domain: 'economy', confidence: 0.9 },
    { event_id: 'e2', event_type: 'trade_fall', tick: 1, impact: -0.02, domain: 'economy', confidence: 0.8 },
    { event_id: 'e3', event_type: 'secondary', tick: 2, impact: 0.01, domain: 'military', confidence: 0.7 },
  ],
  edges: [
    { from: 'e0', to: 'e1', weight: -0.05, rule: 'r1' },
    { from: 'e0', to: 'e2', weight: -0.02, rule: 'r2' },
    { from: 'e1', to: 'e3', weight: 0.01, rule: 'r3' },
  ],
};

// Attach hop_depth as backend enrichment would
const enrichedCascade: Cascade = {
  nodes: [
    { ...simpleCascade.nodes[0], ...({ hop_depth: 0 } as unknown as object) } as typeof simpleCascade.nodes[0],
    { ...simpleCascade.nodes[1], ...({ hop_depth: 1, entity_name: 'USA' } as unknown as object) } as typeof simpleCascade.nodes[1],
    { ...simpleCascade.nodes[2], ...({ hop_depth: 1, entity_name: 'EU', field: 'trade_balance' } as unknown as object) } as typeof simpleCascade.nodes[2],
    { ...simpleCascade.nodes[3], ...({ hop_depth: 2, entity_name: 'China' } as unknown as object) } as typeof simpleCascade.nodes[3],
  ],
  edges: simpleCascade.edges,
};

describe('buildCascadeFocusGraph', () => {
  it('creates a node per cascade node', () => {
    const g = buildCascadeFocusGraph(simpleCascade, null);
    expect(g.order).toBe(4);
  });

  it('creates an edge per cascade edge (skipping missing endpoints)', () => {
    const g = buildCascadeFocusGraph(simpleCascade, null);
    expect(g.size).toBe(3);
  });

  it('skips edges whose endpoints are not in the graph', () => {
    const cascade: Cascade = {
      nodes: [{ event_id: 'e0', event_type: 'shock', tick: 0, impact: 0, domain: 'economy', confidence: 1.0 }],
      edges: [{ from: 'e0', to: 'missing', weight: 0.1, rule: 'r' }],
    };
    const g = buildCascadeFocusGraph(cascade, null);
    expect(g.size).toBe(0);
  });

  it('assigns hop=0 from hop_depth enrichment', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getNodeAttribute('e0', 'hop')).toBe(0);
    expect(g.getNodeAttribute('e1', 'hop')).toBe(1);
    expect(g.getNodeAttribute('e3', 'hop')).toBe(2);
  });

  it('defaults hop to 0 when hop_depth is absent', () => {
    const g = buildCascadeFocusGraph(simpleCascade, null);
    // All nodes lack hop_depth — all default to 0
    for (const nodeId of g.nodes()) {
      expect(g.getNodeAttribute(nodeId, 'hop')).toBe(0);
    }
  });

  it('uses entity_name.field as label when both present', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getNodeAttribute('e2', 'label')).toBe('EU.trade_balance');
  });

  it('uses entity_name alone as label when field is absent', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getNodeAttribute('e1', 'label')).toBe('USA');
  });

  it('falls back to event_type as label when entity_name absent', () => {
    const g = buildCascadeFocusGraph(simpleCascade, null);
    expect(g.getNodeAttribute('e0', 'label')).toBe('shock');
  });

  it('colors hop=0 node with tokens.text.warn', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getNodeAttribute('e0', 'color')).toBe(tokens.text.warn);
  });

  it('colors negative-impact nodes with tokens.text.error', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getNodeAttribute('e1', 'color')).toBe(tokens.text.error);
  });

  it('colors positive-impact nodes with tokens.text.success', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getNodeAttribute('e3', 'color')).toBe(tokens.text.success);
  });

  it('places hop=0 source node at (0, 0)', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getNodeAttribute('e0', 'x')).toBe(0);
    expect(g.getNodeAttribute('e0', 'y')).toBe(0);
  });

  it('positions hop>0 nodes at non-zero radius', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    // e1 is hop=1 so its position should not be (0,0)
    const x = g.getNodeAttribute('e1', 'x') as number;
    const y = g.getNodeAttribute('e1', 'y') as number;
    expect(Math.sqrt(x * x + y * y)).toBeGreaterThan(0);
  });

  it('stores revealAtHop on edges equal to the target node hop', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    // e0->e1: target hop=1, so revealAtHop=1
    expect(g.getEdgeAttribute('e0__e1', 'revealAtHop')).toBe(1);
    // e1->e3: target hop=2, so revealAtHop=2
    expect(g.getEdgeAttribute('e1__e3', 'revealAtHop')).toBe(2);
  });

  it('colors negative-weight edges with tokens.text.error', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getEdgeAttribute('e0__e1', 'color')).toBe(tokens.text.error);
  });

  it('colors positive-weight edges with tokens.text.success', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getEdgeAttribute('e1__e3', 'color')).toBe(tokens.text.success);
  });

  it('makes hop=0 source node largest (size 14)', () => {
    const g = buildCascadeFocusGraph(enrichedCascade, null);
    expect(g.getNodeAttribute('e0', 'size')).toBe(14);
  });

  it('graph is directed', () => {
    const g = buildCascadeFocusGraph(simpleCascade, null);
    expect(g.type).toBe('directed');
  });
});
