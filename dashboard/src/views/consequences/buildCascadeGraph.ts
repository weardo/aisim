import Graph from 'graphology';
import type { Cascade } from '@/api/types';
import { tokens } from '@/app/theme';

export function buildCascadeGraph(cascade: Cascade): Graph {
  const g = new Graph({ type: 'directed', allowSelfLoops: false });
  for (const n of cascade.nodes) {
    // Prefer entity_name when present (from A3 enrichment); fall back to event_type
    const entityName = (n as unknown as { entity_name?: string; field?: string }).entity_name;
    const field = (n as unknown as { field?: string }).field;
    const displayLabel = entityName
      ? (field ? `${entityName}.${field}` : entityName)
      : `${n.event_type}@t${n.tick}`;
    g.addNode(n.event_id, {
      label: displayLabel,
      size: Math.max(4, Math.min(14, Math.abs(n.impact) * 1e8 + 4)),
      color: tokens.domain[n.domain as keyof typeof tokens.domain] ?? tokens.text.accent,
      x: 0, y: 0,
      // Preserve the full record for tooltip rendering
      cascadeNode: n,
    });
  }
  for (const e of cascade.edges) {
    if (!g.hasNode(e.from) || !g.hasNode(e.to)) continue;
    g.addEdgeWithKey(`${e.from}__${e.to}`, e.from, e.to, {
      size: Math.max(0.6, Math.abs(e.weight) * 1e8 + 0.6),
      color: tokens.border.strong,
      rule: e.rule,
      weight: e.weight,
    });
  }
  return g;
}
