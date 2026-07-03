import { useEffect, useRef, useState, useMemo } from 'react';
import { useParams, useSearchParams } from 'react-router';
import Sigma from 'sigma';
import forceAtlas2 from 'graphology-layout-forceatlas2';
import { useTickSnapshot } from '@/api/queries/useTickSnapshot';
import { useCascade } from '@/api/queries/useCascade';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { useSelectionStore } from '@/state/selectionStore';
import { useHighlightStore } from '@/state/highlightStore';
import { useNetworkFiltersStore } from '@/state/networkFiltersStore';
import { useEntityFiltersStore } from '@/state/entityFiltersStore';
import { RELATIONSHIP_COLORS, buildGraph } from './buildGraph';
import { buildCascadeFocusGraph } from './buildCascadeFocusGraph';
import { tokens } from '@/app/theme';
import { useEdgeDiff } from './useEdgeDiff';

interface ViewProps { params: Record<string, unknown>; }

const DEFAULT_EDGE_ALPHA = 0.15;
const HOVER_EDGE_ALPHA = 0.7;
const HIGHLIGHT_EDGE_ALPHA = 0.95;

/** Convert a hex colour string to rgba(r,g,b,a). Handles #rrggbb and #rgb. */
function withAlpha(hex: string, alpha: number): string {
  const h = hex.replace('#', '');
  const full = h.length === 3
    ? h.split('').map(c => c + c).join('')
    : h;
  const r = parseInt(full.slice(0, 2), 16);
  const g = parseInt(full.slice(2, 4), 16);
  const b = parseInt(full.slice(4, 6), 16);
  if (isNaN(r) || isNaN(g) || isNaN(b)) return hex; // fallback if not a hex colour
  return `rgba(${r},${g},${b},${alpha})`;
}

/**
 * Custom Sigma label renderer that strokes a dark outline behind the light text —
 * labels stay readable against bright edges and the dark background alike.
 */
function drawNodeLabelWithOutline(
  context: CanvasRenderingContext2D,
  data: { label?: string | null; x: number; y: number; size: number; color?: string },
  settings: {
    labelSize: number;
    labelFont: string;
    labelColor: { color?: string; attribute?: string };
  },
) {
  if (!data.label) return;
  const size = settings.labelSize;
  context.font = `500 ${size}px ${settings.labelFont}`;
  context.textAlign = 'left';
  context.textBaseline = 'middle';
  const x = data.x + data.size + 4;
  const y = data.y;
  context.lineWidth = 3;
  context.lineJoin = 'round';
  context.strokeStyle = 'rgba(11, 13, 18, 0.92)';  // bg-app at ~90% alpha
  context.strokeText(data.label, x, y);
  context.fillStyle = settings.labelColor.color ?? tokens.text.primary;
  context.fillText(data.label, x, y);
}

export function NetworkView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedEntity = searchParams.get('entity');
  const cascadeEventId = searchParams.get('event');
  const dragTick = useWorkspaceStore(s => s.dragTick);
  const displayTick = dragTick ?? Number(tick ?? 0);
  const { data: snapshot, isLoading } = useTickSnapshot(sessionId, displayTick);

  // Toggle to allow user to view full graph even while an event is selected
  const [forceFullView, setForceFullView] = useState(false);
  const cascadeEnabled = !!cascadeEventId && !forceFullView;

  const { data: cascade } = useCascade(sessionId, cascadeEventId, Number(tick ?? 0));

  // Track the mount time for the cascade animation stagger
  const cascadeMountTimeRef = useRef<number>(Date.now());
  useEffect(() => {
    if (cascadeEnabled && cascade) cascadeMountTimeRef.current = Date.now();
  }, [cascadeEventId, cascadeEnabled, cascade]);

  const setHover = useSelectionStore(s => s.setHoverEntity);
  const hoverEntity = useSelectionStore(s => s.hoverEntity);
  const highlighted = useHighlightStore(s => s.highlighted);

  const visibleTypes = useNetworkFiltersStore(s => s.visibleTypes);
  const setVisible = useNetworkFiltersStore(s => s.setVisible);

  const visibleEntityTypes = useEntityFiltersStore(s => s.visibleTypes);
  const setEntityVisible = useEntityFiltersStore(s => s.setVisible);

  const containerRef = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);
  const [, forceRefresh] = useState(0);
  const [edgeTooltip, setEdgeTooltip] = useState<{ x: number; y: number; html: string } | null>(null);

  // Count edges per type from the raw snapshot (before filtering)
  const edgeCountsByType = useMemo(() => {
    const counts: Record<string, number> = {};
    if (snapshot) {
      for (const r of snapshot.relationships) {
        counts[r.type] = (counts[r.type] ?? 0) + 1;
      }
    }
    return counts;
  }, [snapshot]);

  // Count entities per type from the raw snapshot (before filtering)
  const entityCountsByType = useMemo(() => {
    const counts: Record<string, number> = {};
    if (snapshot) {
      for (const e of snapshot.entities) {
        counts[e.type] = (counts[e.type] ?? 0) + 1;
      }
    }
    return counts;
  }, [snapshot]);

  // Repaint Sigma whenever hover / selection / highlight changes
  useEffect(() => {
    sigmaRef.current?.refresh();
  }, [hoverEntity, selectedEntity, highlighted]);

  // While there are active highlight entries, poll every 200 ms so the fade
  // out is reflected as expiry timestamps pass.
  useEffect(() => {
    if (Object.keys(highlighted).length === 0) return;
    const iv = setInterval(() => forceRefresh(v => v + 1), 200);
    const timeout = setTimeout(() => clearInterval(iv), 5000);
    return () => { clearInterval(iv); clearTimeout(timeout); };
  }, [highlighted]);

  // Track edge-strength deltas between ticks
  const edgeDiffs = useEdgeDiff(snapshot);

  // While diffs are live, drive Sigma redraws at ~12 fps so the animated
  // colour/size transitions are visible without reconstructing the graph.
  useEffect(() => {
    const active = Object.keys(edgeDiffs).length;
    if (active === 0) return;
    const iv = setInterval(() => sigmaRef.current?.refresh(), 80);
    const stop = setTimeout(() => clearInterval(iv), 2000);
    return () => { clearInterval(iv); clearTimeout(stop); };
  }, [edgeDiffs]);

  useEffect(() => {
    if (!snapshot || !containerRef.current) return;

    // ---- CASCADE FOCUS MODE ----
    if (cascadeEnabled && cascade) {
      const sourceName = cascade.nodes.find(
        n => !(n as unknown as { entity_name?: string }).entity_name,
      )?.event_type ?? null;
      const graph = buildCascadeFocusGraph(cascade, sourceName);

      sigmaRef.current?.kill();
      sigmaRef.current = new Sigma(graph, containerRef.current, {
        labelDensity: 1,
        labelGridCellSize: 80,
        renderLabels: true,
        labelColor: { color: tokens.text.primary },
        labelSize: 11,
        defaultDrawNodeLabel: drawNodeLabelWithOutline,
        defaultDrawNodeHover: drawNodeLabelWithOutline,
        defaultEdgeType: 'arrow',
        edgeReducer: (edge, attrs) => {
          const revealAtHop = graph.getEdgeAttribute(edge, 'revealAtHop') as number;
          // Compute alpha based on elapsed time since cascade mount
          const elapsed = Date.now() - cascadeMountTimeRef.current;
          const revealAt = 200 + revealAtHop * 400; // hop 1 at 200ms, hop 2 at 600ms, etc.
          const alpha =
            elapsed > revealAt + 600
              ? 1.0
              : elapsed > revealAt
                ? (elapsed - revealAt) / 600
                : 0;
          const base = attrs.color as string;
          return { ...attrs, color: withAlpha(base, alpha) };
        },
        nodeReducer: (node, attrs) => {
          const hop = graph.getNodeAttribute(node, 'hop') as number;
          if (hop === 0) {
            return { ...attrs, zIndex: 2, color: tokens.text.warn };
          }
          return attrs;
        },
      });

      sigmaRef.current.on('enterNode', ({ node }: { node: string }) => setHover(node));
      sigmaRef.current.on('leaveNode', () => setHover(null));

      // Force periodic refreshes for the first 3.5 seconds so the staggered reveal animates
      const iv = setInterval(() => sigmaRef.current?.refresh(), 100);
      const stopIv = setTimeout(() => clearInterval(iv), 3500);

      return () => {
        clearInterval(iv);
        clearTimeout(stopIv);
        sigmaRef.current?.kill();
        sigmaRef.current = null;
      };
    }

    // ---- FULL GRAPH MODE ----
    const graph = buildGraph(snapshot, visibleTypes, visibleEntityTypes);
    const fa2Settings = {
      ...forceAtlas2.inferSettings(graph),
      gravity: 1,
      scalingRatio: 50,
      strongGravityMode: true,
      slowDown: 5,
    };
    forceAtlas2.assign(graph, { iterations: 300, settings: fa2Settings });
    if (selectedEntity && graph.hasNode(selectedEntity)) {
      graph.setNodeAttribute(selectedEntity, 'highlighted', true);
    }

    sigmaRef.current?.kill();
    sigmaRef.current = new Sigma(graph, containerRef.current, {
      labelDensity: 0.07,
      renderLabels: true,
      labelColor: { color: tokens.text.primary },
      labelSize: 11,
      labelFont: 'system-ui, -apple-system, sans-serif',
      defaultDrawNodeLabel: drawNodeLabelWithOutline,
      defaultDrawNodeHover: drawNodeLabelWithOutline,

      nodeReducer: (node, attrs) => {
        const isHighlighted = useHighlightStore.getState().isActive(node);
        const isSelected = node === selectedEntity;
        const isHovered = node === hoverEntity;
        if (isHighlighted) {
          return {
            ...attrs,
            color: tokens.text.accent,
            size: (attrs.size ?? 5) * 1.4,
            zIndex: 2,
            highlighted: true,
          };
        }
        if (isSelected || isHovered) {
          return { ...attrs, zIndex: 1, size: (attrs.size ?? 5) * 1.15 };
        }
        return attrs;
      },

      edgeReducer: (edge, attrs) => {
        const g = sigmaRef.current?.getGraph();
        if (!g) return attrs;
        const [src, tgt] = g.extremities(edge);
        const edgeType = g.getEdgeAttribute(edge, 'relationshipType') as string;

        // Look up any active diff for this edge
        const [a, b] = [src, tgt].sort();
        const diffKey = `${a}__${b}__${edgeType}`;
        const diff = edgeDiffs[diffKey];

        const hstate = useHighlightStore.getState();
        const touched = hstate.isActive(src) || hstate.isActive(tgt);
        const egoFocus = hoverEntity !== null && (src === hoverEntity || tgt === hoverEntity);
        const selectedFocus = selectedEntity !== null && (src === selectedEntity || tgt === selectedEntity);

        const baseColor: string = (attrs.color as string | undefined) ?? tokens.border.strong;

        // Diff-based animation takes priority over hover/highlight states
        if (diff) {
          const now = Date.now();
          const remainingMs = Math.max(0, diff.expiresAt - now);
          const progress = 1 - remainingMs / 1500; // 0 at change moment, 1 at expiry

          if (diff.state === 'new') {
            // Bright green flash fading to normal
            const flash = 1 - progress * 0.7; // 1.0 → 0.3
            return {
              ...attrs,
              color: withAlpha(tokens.text.success, Math.max(0.3, flash)),
              size: (attrs.size ?? 1) * (1 + 2 * flash),
            };
          }
          if (diff.state === 'increased') {
            // Pulse toward success colour then settle
            const flash = 1 - progress;
            return {
              ...attrs,
              color: withAlpha(tokens.text.success, HOVER_EDGE_ALPHA + flash * 0.3),
              size: (attrs.size ?? 1) * (1 + flash),
            };
          }
          if (diff.state === 'decreased') {
            // Fade toward warn, thin out
            const flash = 1 - progress;
            return {
              ...attrs,
              color: withAlpha(tokens.text.warn, 0.4 + flash * 0.4),
              size: (attrs.size ?? 1) * (1 - 0.5 * flash),
            };
          }
          if (diff.state === 'removed') {
            // Fade out in error colour
            return { ...attrs, color: withAlpha(tokens.text.error, 0.5 - progress * 0.5) };
          }
        }

        // Existing hover / highlight paths
        if (touched) {
          return {
            ...attrs,
            color: withAlpha(tokens.text.accent, HIGHLIGHT_EDGE_ALPHA),
            size: (attrs.size ?? 1) * 2,
          };
        }
        if (egoFocus || selectedFocus) {
          return { ...attrs, color: withAlpha(baseColor, HOVER_EDGE_ALPHA) };
        }
        // Default: dim
        return { ...attrs, color: withAlpha(baseColor, DEFAULT_EDGE_ALPHA) };
      },
    });

    sigmaRef.current.on('clickNode', ({ node }: { node: string }) => {
      setSearchParams(prev => {
        const next = new URLSearchParams(prev);
        next.set('entity', node);
        return next;
      }, { replace: true });
    });
    sigmaRef.current.on('enterNode', ({ node }: { node: string }) => setHover(node));
    sigmaRef.current.on('leaveNode', () => setHover(null));

    sigmaRef.current.on('enterEdge', ({ edge, event }) => {
      const g = sigmaRef.current?.getGraph();
      if (!g) return;
      const [src, tgt] = g.extremities(edge);
      const srcName = g.getNodeAttribute(src, 'label') as string;
      const tgtName = g.getNodeAttribute(tgt, 'label') as string;
      const type = g.getEdgeAttribute(edge, 'relationshipType') as string;
      const size = g.getEdgeAttribute(edge, 'size') as number | undefined;
      const strength = typeof size === 'number' ? (size - 0.5) / 2 : '?';
      setEdgeTooltip({
        x: (event?.x ?? 0) + 12,
        y: (event?.y ?? 0) + 12,
        html: `${srcName} ↔ ${tgtName}: ${type} (${typeof strength === 'number' ? strength.toFixed(2) : strength})`,
      });
    });
    sigmaRef.current.on('leaveEdge', () => setEdgeTooltip(null));

    return () => { sigmaRef.current?.kill(); sigmaRef.current = null; };
  }, [snapshot, cascade, cascadeEnabled, selectedEntity, hoverEntity, setHover, setSearchParams, visibleTypes, visibleEntityTypes]);

  if (isLoading) {
    return <div style={{ padding: 16, color: 'var(--text-muted)' }}>Laying out graph…</div>;
  }

  return (
    <div style={{ height: '100%', width: '100%', display: 'flex', flexDirection: 'column' }}>
      {/* Legend / filter strip */}
      <div style={{
        display: 'flex', gap: 8, padding: '4px 8px',
        fontSize: 11, color: 'var(--text-secondary)', flexWrap: 'wrap',
        borderBottom: '1px solid var(--border-subtle)',
        background: 'var(--bg-panel)',
        alignItems: 'center',
      }}>
        {/* View toggle — only visible when an event is selected */}
        {cascadeEventId && (
          <button
            type="button"
            onClick={() => setForceFullView(v => !v)}
            style={{
              padding: '2px 8px',
              background: forceFullView ? 'transparent' : 'var(--text-accent)',
              color: forceFullView ? 'var(--text-secondary)' : 'var(--bg-app)',
              border: '1px solid var(--border-subtle)',
              borderRadius: 3,
              fontSize: 10,
              cursor: 'pointer',
              fontFamily: 'var(--font-sans)',
            }}
            title={forceFullView ? 'Show cascade-only view' : 'Show full trade graph'}
          >
            {forceFullView ? '\u2b24 Full graph' : '\u2726 Cascade only'}
          </button>
        )}
        {/* Entity-type filter chips — hidden in cascade mode */}
        {!cascadeEnabled && (
          <div style={{
            display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center',
            width: '100%',
            paddingBottom: 4,
            borderBottom: '1px solid var(--border-subtle)',
          }}>
            <span style={{ fontSize: 10, color: 'var(--text-muted)', padding: '2px 4px', textTransform: 'uppercase' }}>Entities:</span>
            {Object.keys(entityCountsByType).sort().map(type => {
              const visible = visibleEntityTypes[type] ?? true;
              const count = entityCountsByType[type] ?? 0;
              return (
                <button
                  type="button"
                  key={type}
                  onClick={() => setEntityVisible(type, !visible)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: 4,
                    padding: '2px 6px',
                    background: visible ? 'var(--bg-hover)' : 'transparent',
                    border: '1px solid var(--border-subtle)',
                    borderRadius: 3,
                    cursor: 'pointer',
                    opacity: visible ? 1 : 0.4,
                    color: 'var(--text-secondary)',
                    fontSize: 10,
                    fontFamily: 'var(--font-sans)',
                  }}
                >
                  <span>{type}</span>
                  <span style={{ color: 'var(--text-muted)' }}>{count}</span>
                </button>
              );
            })}
          </div>
        )}
        {/* Relationship filter chips — hidden in cascade mode since they don't apply */}
        {!cascadeEnabled && Object.entries(RELATIONSHIP_COLORS).map(([type, color]) => {
          const visible = visibleTypes[type] ?? true;
          const count = edgeCountsByType[type] ?? 0;
          return (
            <button
              type="button"
              key={type}
              onClick={() => setVisible(type, !visible)}
              style={{
                display: 'flex', alignItems: 'center', gap: 4,
                padding: '2px 6px',
                background: visible ? 'var(--bg-hover)' : 'transparent',
                border: '1px solid var(--border-subtle)',
                borderRadius: 3,
                cursor: 'pointer',
                opacity: visible ? 1 : 0.4,
                color: 'var(--text-secondary)',
                fontSize: 10,
                fontFamily: 'var(--font-sans)',
              }}
            >
              <span style={{ width: 8, height: 8, borderRadius: '50%', background: color, flexShrink: 0 }} />
              <span>{type}</span>
              <span style={{ color: 'var(--text-muted)' }}>{count}</span>
            </button>
          );
        })}
        {/* Tick-change badge — fades away with the diffs */}
        {Object.keys(edgeDiffs).length > 0 && (
          <span style={{
            padding: '2px 8px',
            background: 'var(--text-accent)',
            color: 'var(--bg-app)',
            borderRadius: 3,
            fontSize: 10,
            fontWeight: 600,
            fontFamily: 'var(--font-mono)',
            marginLeft: 'auto',
          }}>
            {Object.keys(edgeDiffs).length} edge{Object.keys(edgeDiffs).length > 1 ? 's' : ''} changed
          </span>
        )}
      </div>

      {/* Graph container */}
      <div style={{ flex: 1, position: 'relative' }}>
        <div ref={containerRef} style={{ height: '100%', width: '100%' }} />
        {edgeTooltip && (
          <div
            style={{
              position: 'absolute',
              left: edgeTooltip.x, top: edgeTooltip.y,
              background: 'var(--bg-panel)',
              border: '1px solid var(--border-strong)',
              padding: '4px 8px', borderRadius: 3,
              fontSize: 11, pointerEvents: 'none',
              zIndex: 100,
            }}
          >{edgeTooltip.html}</div>
        )}
      </div>
    </div>
  );
}
