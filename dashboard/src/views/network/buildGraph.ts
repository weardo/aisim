import Graph from 'graphology';
import type { Snapshot } from '@/api/types';
import { tokens } from '@/app/theme';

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

export function buildGraph(snapshot: Snapshot): Graph {
  const g = new Graph({ type: 'undirected', multi: true });
  // Spread nodes around a circle so FA2 has something to work with
  const n = snapshot.entities.length || 1;
  for (let i = 0; i < snapshot.entities.length; i++) {
    const e = snapshot.entities[i];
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
    if (!g.hasNode(r.source) || !g.hasNode(r.target)) continue;
    const [a, b] = [r.source, r.target].sort();
    const key = `${a}__${b}__${r.type}`;
    if (seen.has(key)) continue;
    seen.add(key);
    g.addEdgeWithKey(key, r.source, r.target, {
      size: Math.max(0.5, r.strength * 2),
      color: edgeColor(r.type),
      // Sigma's `type` must name a rendering program; keep business type separate.
      relationshipType: r.type,
    });
  }
  return g;
}

function edgeColor(type: string): string {
  const t = type.toLowerCase();
  if (t.includes('ally') || t.includes('allied')) return tokens.text.accent;
  if (t.includes('trade')) return tokens.text.success;
  if (t.includes('conflict') || t.includes('sanction')) return tokens.text.error;
  return tokens.border.strong;
}
