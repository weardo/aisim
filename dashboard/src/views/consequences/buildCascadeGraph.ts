import Graph from 'graphology';
import type { Cascade } from '@/api/types';
import { tokens } from '@/app/theme';

export function buildCascadeGraph(cascade: Cascade): Graph {
  const g = new Graph({ type: 'directed', allowSelfLoops: false });
  for (const n of cascade.nodes) {
    g.addNode(n.event_id, {
      label: `${n.event_type}@${n.tick}`,
      size: Math.max(3, n.impact * 12),
      color: tokens.domain[n.domain as keyof typeof tokens.domain] ?? tokens.text.muted,
      x: 0, y: 0,
    });
  }
  for (const e of cascade.edges) {
    if (!g.hasNode(e.from) || !g.hasNode(e.to)) continue;
    g.addEdgeWithKey(`${e.from}__${e.to}`, e.from, e.to, {
      size: Math.max(0.5, e.weight * 2), color: tokens.border.strong, type: 'arrow',
    });
  }
  return g;
}
