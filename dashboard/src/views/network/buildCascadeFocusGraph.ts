import Graph from 'graphology';
import type { Cascade } from '@/api/types';
import { tokens } from '@/app/theme';

export function buildCascadeFocusGraph(cascade: Cascade, _sourceName: string | null): Graph {
  const g = new Graph({ type: 'directed', multi: true });

  // Add nodes — the cascade's nodes[] include both the source event and affected entities.
  // hop_depth and entity_name are optional enrichments the backend may attach.
  const hopLayers = new Map<number, string[]>(); // hop -> [nodeIds]
  for (const n of cascade.nodes) {
    const hop = (n as unknown as { hop_depth?: number }).hop_depth ?? 0;
    const entityName = (n as unknown as { entity_name?: string }).entity_name ?? n.event_type;
    const field = (n as unknown as { field?: string }).field;
    const label = field ? `${entityName}.${field}` : entityName;
    g.addNode(n.event_id, {
      label,
      size: hop === 0 ? 14 : Math.max(4, 10 - hop),
      color: hop === 0 ? tokens.text.warn : colorForImpact(n.impact),
      x: 0,
      y: 0,
      hop,
      impact: n.impact,
      entity_name: entityName,
    });
    if (!hopLayers.has(hop)) hopLayers.set(hop, []);
    hopLayers.get(hop)!.push(n.event_id);
  }

  // Concentric layout — source at center, hop=1 ring, hop=2 ring, etc.
  for (const [hop, nodes] of hopLayers.entries()) {
    const radius = hop === 0 ? 0 : 10 + hop * 15;
    const count = nodes.length;
    nodes.forEach((nodeId, i) => {
      const theta = count === 1 ? 0 : (2 * Math.PI * i) / count;
      g.setNodeAttribute(nodeId, 'x', Math.cos(theta) * radius);
      g.setNodeAttribute(nodeId, 'y', Math.sin(theta) * radius);
    });
  }

  // Add edges with hop metadata for staggered reveal.
  for (const e of cascade.edges) {
    if (!g.hasNode(e.from) || !g.hasNode(e.to)) continue;
    const targetHop = g.getNodeAttribute(e.to, 'hop') as number;
    g.addEdgeWithKey(`${e.from}__${e.to}`, e.from, e.to, {
      size: Math.max(0.8, Math.log10(Math.abs(e.weight) * 1e10 + 1) / 2),
      color: colorForImpact(e.weight),
      rule: e.rule,
      weight: e.weight,
      revealAtHop: targetHop, // used for staggered fade-in
    });
  }
  return g;
}

function colorForImpact(impact: number): string {
  // Negative = red, positive = green, near-zero = muted
  if (Math.abs(impact) < 1e-15) return tokens.border.strong;
  return impact < 0 ? tokens.text.error : tokens.text.success;
}
