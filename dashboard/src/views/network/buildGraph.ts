import Graph from 'graphology';
import type { Snapshot } from '@/api/types';
import { tokens } from '@/app/theme';

export function buildGraph(snapshot: Snapshot): Graph {
  const g = new Graph({ type: 'undirected', multi: false });
  for (const e of snapshot.entities) {
    g.addNode(e.id, {
      label: e.name,
      size: Math.log((e.components.Economy?.gdp as number ?? 1000) + 1) * 2,
      color: tokens.domain[e.domain as keyof typeof tokens.domain] ?? tokens.text.muted,
      x: Math.random(), y: Math.random(),
    });
  }
  for (const r of snapshot.relationships) {
    if (!g.hasNode(r.source) || !g.hasNode(r.target)) continue;
    const key = `${r.source}__${r.target}__${r.type}`;
    if (!g.hasEdge(key)) {
      g.addEdgeWithKey(key, r.source, r.target, {
        size: Math.max(0.5, r.strength * 2),
        color: edgeColor(r.type),
        type: r.type,
      });
    }
  }
  return g;
}

function edgeColor(type: string): string {
  switch (type) {
    case 'alliance': return tokens.text.accent;
    case 'trade': return tokens.text.success;
    case 'conflict': return tokens.text.error;
    default: return tokens.border.strong;
  }
}
