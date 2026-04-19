import { describe, it, expect } from 'vitest';
import { edgeKey } from './useEdgeDiff';
import type { SnapshotRelationship } from '@/api/types';

describe('edgeKey', () => {
  it('returns a symmetric key', () => {
    const r1: SnapshotRelationship = { source: 'a', target: 'b', type: 'T', strength: 1 };
    const r2: SnapshotRelationship = { source: 'b', target: 'a', type: 'T', strength: 1 };
    expect(edgeKey(r1)).toBe(edgeKey(r2));
  });

  it('separates by type', () => {
    const r1: SnapshotRelationship = { source: 'a', target: 'b', type: 'TRADES_WITH', strength: 1 };
    const r2: SnapshotRelationship = { source: 'a', target: 'b', type: 'ALLIED_WITH', strength: 1 };
    expect(edgeKey(r1)).not.toBe(edgeKey(r2));
  });

  it('canonical key uses sorted endpoints', () => {
    const r: SnapshotRelationship = { source: 'z', target: 'a', type: 'X', strength: 0.5 };
    expect(edgeKey(r)).toBe('a__z__X');
  });

  it('same endpoints same type → same key regardless of strength', () => {
    const r1: SnapshotRelationship = { source: 'x', target: 'y', type: 'RIVALS', strength: 0.1 };
    const r2: SnapshotRelationship = { source: 'x', target: 'y', type: 'RIVALS', strength: 0.9 };
    expect(edgeKey(r1)).toBe(edgeKey(r2));
  });
});
