import Graph from 'graphology';
import type { Snapshot } from '@/api/types';
import { tokens } from '@/app/theme';

export const RELATIONSHIP_COLORS: Record<string, string> = {
  TRADES_WITH:   '#57c389',  // green — economic
  ALLIED_WITH:   '#7aa9ff',  // blue — treaty
  RIVALS:        '#e06b6b',  // red — adversarial
  SANCTIONS:     '#f09868',  // orange — punitive
  SUPPLIES:      '#8ed3b3',  // teal — dependency
  CULTURAL_TIES: '#c7a7e0',  // purple — heritage
  INFLUENCES:    '#e0b050',  // amber — soft-power
  BORDERS:       '#5c6374',  // muted — geographic
};

export const RELATIONSHIP_DEFAULT_VISIBLE: Record<string, boolean> = {
  TRADES_WITH:   true,
  ALLIED_WITH:   true,
  RIVALS:        true,
  SANCTIONS:     true,
  SUPPLIES:      false,
  CULTURAL_TIES: false,
  INFLUENCES:    false,
  BORDERS:       false,
};

// Map backend entity_type / domain value → our domain color palette.
const TYPE_TO_DOMAIN: Record<string, keyof typeof tokens.domain> = {
  nation: 'geopolitics',
  corporation: 'corporate',
  state: 'geopolitics',
  organization: 'social',
  alliance: 'geopolitics',
  ngo: 'social',
  lobby: 'corporate',
};

function resolveNodeColor(entityDomain: string, entityType: string): string {
  // Try direct token key match first (for future-proofing)
  if (entityDomain in tokens.domain) {
    return tokens.domain[entityDomain as keyof typeof tokens.domain];
  }
  const mapped = TYPE_TO_DOMAIN[entityDomain] ?? TYPE_TO_DOMAIN[entityType];
  if (mapped) return tokens.domain[mapped];
  return tokens.text.secondary;
}

export function buildGraph(
  snapshot: Snapshot,
  visibleRelationshipTypes?: Record<string, boolean>,
  visibleEntityTypes?: Record<string, boolean>,
): Graph {
  const g = new Graph({ type: 'undirected', multi: true });
  // Spread nodes around a circle so FA2 has something to work with
  const n = snapshot.entities.length || 1;
  const visibleEntityIds = new Set<string>();
  for (let i = 0; i < snapshot.entities.length; i++) {
    const e = snapshot.entities[i];
    // Skip entities whose type is filtered off
    if (visibleEntityTypes && visibleEntityTypes[e.type] === false) continue;
    visibleEntityIds.add(e.id);
    const gdp = e.components.Economy?.gdp as number | undefined;
    const theta = (2 * Math.PI * i) / n;
    g.addNode(e.id, {
      label: e.name,
      size: gdp && gdp > 0 ? Math.max(3, Math.min(15, Math.log10(gdp) - 6)) : 4,
      color: resolveNodeColor(e.domain, e.type),
      x: Math.cos(theta) * 10,
      y: Math.sin(theta) * 10,
    });
  }
  // Dedupe via canonical key (undirected): min(src,tgt)__max(src,tgt)__type.
  const seen = new Set<string>();
  for (const r of snapshot.relationships) {
    if (!visibleEntityIds.has(r.source) || !visibleEntityIds.has(r.target)) continue;
    if (visibleRelationshipTypes && visibleRelationshipTypes[r.type] === false) continue;
    const [a, b] = [r.source, r.target].sort();
    const key = `${a}__${b}__${r.type}`;
    if (seen.has(key)) continue;
    seen.add(key);
    g.addEdgeWithKey(key, r.source, r.target, {
      size: Math.max(0.5, r.strength * 2),
      color: RELATIONSHIP_COLORS[r.type] ?? tokens.border.strong,
      // Sigma's `type` must name a rendering program; keep business type separate.
      relationshipType: r.type,
    });
  }
  return g;
}
