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

  it('falls back to event_type@tick label when entity_name absent', () => {
    const g = buildCascadeGraph(c);
    const attrs = g.getNodeAttributes('a');
    expect(attrs.label).toBe('T@t0');
  });

  it('uses entity_name as label when present', () => {
    const enriched: Cascade = {
      nodes: [
        {
          event_id: 'x',
          event_type: 'shock',
          tick: 2,
          impact: 0.1,
          domain: 'finance',
          confidence: 0.9,
          // extra enrichment fields
          ...({ entity_name: 'USA', field: 'gdp' } as object),
        } as Cascade['nodes'][number],
      ],
      edges: [],
    };
    const g = buildCascadeGraph(enriched);
    expect(g.getNodeAttributes('x').label).toBe('USA.gdp');
  });

  it('uses entity_name without field when field absent', () => {
    const enriched: Cascade = {
      nodes: [
        {
          event_id: 'y',
          event_type: 'shock',
          tick: 3,
          impact: 0.1,
          domain: 'climate',
          confidence: 0.8,
          ...({ entity_name: 'China' } as object),
        } as Cascade['nodes'][number],
      ],
      edges: [],
    };
    const g = buildCascadeGraph(enriched);
    expect(g.getNodeAttributes('y').label).toBe('China');
  });

  it('stores cascadeNode attribute on each node', () => {
    const g = buildCascadeGraph(c);
    const attrs = g.getNodeAttributes('a') as Record<string, unknown>;
    expect(attrs.cascadeNode).toBeDefined();
    expect((attrs.cascadeNode as { event_id: string }).event_id).toBe('a');
  });

  it('edge carries rule and weight attributes', () => {
    const g = buildCascadeGraph(c);
    const eAttrs = g.getEdgeAttributes('a__b');
    expect(eAttrs.rule).toBe('r');
    expect(eAttrs.weight).toBe(0.5);
  });
});
