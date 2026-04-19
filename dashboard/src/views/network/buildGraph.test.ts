import { describe, it, expect, beforeEach } from 'vitest';
import { buildGraph, RELATIONSHIP_COLORS, RELATIONSHIP_DEFAULT_VISIBLE } from './buildGraph';
import { useNetworkFiltersStore } from '@/state/networkFiltersStore';
import type { Snapshot } from '@/api/types';

const sample: Snapshot = {
  session_id: 'x', branch_id: 'y', tick: 0,
  entities: [
    { id: 'a', name: 'A', type: 'nation', domain: 'economy', components: { Economy: { gdp: 1000 } } },
    { id: 'b', name: 'B', type: 'nation', domain: 'military', components: {} },
  ],
  relationships: [
    { source: 'a', target: 'b', type: 'ALLIED_WITH', strength: 0.5 },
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
  it('colors edges by type using RELATIONSHIP_COLORS palette', () => {
    const g = buildGraph(sample);
    const [edge] = g.edges();
    expect(g.getEdgeAttribute(edge, 'relationshipType')).toBe('ALLIED_WITH');
    expect(g.getEdgeAttribute(edge, 'color')).toBe(RELATIONSHIP_COLORS['ALLIED_WITH']);
  });
  it('ignores relationships with missing endpoints', () => {
    const badSnapshot = { ...sample, relationships: [{ source: 'a', target: 'missing', type: 'TRADES_WITH', strength: 0.1 }] };
    const g = buildGraph(badSnapshot);
    expect(g.size).toBe(0);
  });
  it('filters out edges when visibleTypes[type] is false', () => {
    const g = buildGraph(sample, { ALLIED_WITH: false });
    expect(g.size).toBe(0);
  });
  it('includes edges when visibleTypes[type] is true', () => {
    const g = buildGraph(sample, { ALLIED_WITH: true });
    expect(g.size).toBe(1);
  });
  it('includes edges for types not mentioned in visibleTypes', () => {
    const g = buildGraph(sample, { TRADES_WITH: false });
    // ALLIED_WITH not in the filter map → not filtered
    expect(g.size).toBe(1);
  });
  it('exports RELATIONSHIP_COLORS for all 8 types', () => {
    const types = ['TRADES_WITH', 'ALLIED_WITH', 'RIVALS', 'SANCTIONS', 'SUPPLIES', 'CULTURAL_TIES', 'INFLUENCES', 'BORDERS'];
    for (const t of types) {
      expect(RELATIONSHIP_COLORS).toHaveProperty(t);
    }
  });
  it('RELATIONSHIP_DEFAULT_VISIBLE has expected defaults', () => {
    expect(RELATIONSHIP_DEFAULT_VISIBLE.TRADES_WITH).toBe(true);
    expect(RELATIONSHIP_DEFAULT_VISIBLE.SUPPLIES).toBe(false);
    expect(RELATIONSHIP_DEFAULT_VISIBLE.BORDERS).toBe(false);
  });
});

describe('useNetworkFiltersStore', () => {
  beforeEach(() => {
    useNetworkFiltersStore.getState().reset();
  });

  it('toggles a type to false', () => {
    useNetworkFiltersStore.getState().setVisible('TRADES_WITH', false);
    expect(useNetworkFiltersStore.getState().visibleTypes.TRADES_WITH).toBe(false);
  });

  it('toggles a type back to true', () => {
    useNetworkFiltersStore.getState().setVisible('TRADES_WITH', false);
    useNetworkFiltersStore.getState().setVisible('TRADES_WITH', true);
    expect(useNetworkFiltersStore.getState().visibleTypes.TRADES_WITH).toBe(true);
  });

  it('enableAll sets all types to true', () => {
    useNetworkFiltersStore.getState().disableAll();
    useNetworkFiltersStore.getState().enableAll();
    const { visibleTypes } = useNetworkFiltersStore.getState();
    expect(Object.values(visibleTypes).every(v => v === true)).toBe(true);
  });

  it('disableAll sets all types to false', () => {
    useNetworkFiltersStore.getState().disableAll();
    const { visibleTypes } = useNetworkFiltersStore.getState();
    expect(Object.values(visibleTypes).every(v => v === false)).toBe(true);
  });

  it('reset restores defaults', () => {
    useNetworkFiltersStore.getState().disableAll();
    useNetworkFiltersStore.getState().reset();
    const { visibleTypes } = useNetworkFiltersStore.getState();
    expect(visibleTypes.TRADES_WITH).toBe(RELATIONSHIP_DEFAULT_VISIBLE.TRADES_WITH);
    expect(visibleTypes.BORDERS).toBe(RELATIONSHIP_DEFAULT_VISIBLE.BORDERS);
  });
});
