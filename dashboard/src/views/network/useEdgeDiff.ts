import { useRef, useEffect, useState } from 'react';
import type { Snapshot, SnapshotRelationship } from '@/api/types';

export type EdgeDiffState = 'new' | 'removed' | 'increased' | 'decreased' | 'unchanged';

export interface EdgeDiff {
  prevStrength: number;
  currStrength: number;
  state: EdgeDiffState;
  expiresAt: number;
}

export function edgeKey(r: SnapshotRelationship): string {
  const [a, b] = [r.source, r.target].sort();
  return `${a}__${b}__${r.type}`;
}

/**
 * Tracks the previous snapshot and returns a diff keyed by edgeKey.
 * Changes expire after `ttlMs` so the animation fades out naturally.
 */
export function useEdgeDiff(snapshot: Snapshot | undefined, ttlMs = 1500): Record<string, EdgeDiff> {
  const prevRef = useRef<Record<string, number>>({});
  const [diffs, setDiffs] = useState<Record<string, EdgeDiff>>({});

  useEffect(() => {
    if (!snapshot) return;
    const currMap: Record<string, number> = {};
    for (const r of snapshot.relationships) {
      currMap[edgeKey(r)] = r.strength;
    }
    const now = Date.now();
    const newDiffs: Record<string, EdgeDiff> = {};

    // Find new and increased/decreased
    for (const [k, currS] of Object.entries(currMap)) {
      const prevS = prevRef.current[k];
      if (prevS === undefined) {
        newDiffs[k] = { prevStrength: 0, currStrength: currS, state: 'new', expiresAt: now + ttlMs };
      } else if (Math.abs(prevS - currS) > 1e-6) {
        newDiffs[k] = {
          prevStrength: prevS,
          currStrength: currS,
          state: currS > prevS ? 'increased' : 'decreased',
          expiresAt: now + ttlMs,
        };
      }
    }

    // Find removed
    for (const [k, prevS] of Object.entries(prevRef.current)) {
      if (!(k in currMap)) {
        newDiffs[k] = { prevStrength: prevS, currStrength: 0, state: 'removed', expiresAt: now + ttlMs };
      }
    }

    prevRef.current = currMap;
    if (Object.keys(newDiffs).length > 0) {
      setDiffs(prev => ({ ...prev, ...newDiffs }));
    }
  }, [snapshot, ttlMs]);

  // Sweep expired entries every 150 ms
  useEffect(() => {
    if (Object.keys(diffs).length === 0) return;
    const iv = setInterval(() => {
      const now = Date.now();
      setDiffs(prev => {
        const filtered = Object.fromEntries(
          Object.entries(prev).filter(([, d]) => d.expiresAt > now),
        );
        return Object.keys(filtered).length === Object.keys(prev).length ? prev : filtered;
      });
    }, 150);
    return () => clearInterval(iv);
  }, [diffs]);

  return diffs;
}
