import { useEffect, useRef, useState } from 'react';
import { useParams, useSearchParams } from 'react-router';
import Sigma from 'sigma';
import forceAtlas2 from 'graphology-layout-forceatlas2';
import { useTickSnapshot } from '@/api/queries/useTickSnapshot';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { useSelectionStore } from '@/state/selectionStore';
import { useHighlightStore } from '@/state/highlightStore';
import { buildGraph } from './buildGraph';
import { tokens } from '@/app/theme';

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

export function NetworkView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedEntity = searchParams.get('entity');
  const dragTick = useWorkspaceStore(s => s.dragTick);
  const displayTick = dragTick ?? Number(tick ?? 0);
  const { data: snapshot, isLoading } = useTickSnapshot(sessionId, displayTick);
  const setHover = useSelectionStore(s => s.setHoverEntity);
  const hoverEntity = useSelectionStore(s => s.hoverEntity);
  const highlighted = useHighlightStore(s => s.highlighted);

  const containerRef = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);
  const [, forceRefresh] = useState(0);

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

  useEffect(() => {
    if (!snapshot || !containerRef.current) return;

    const graph = buildGraph(snapshot);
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
        const hstate = useHighlightStore.getState();
        const touched = hstate.isActive(src) || hstate.isActive(tgt);
        const egoFocus = hoverEntity !== null && (src === hoverEntity || tgt === hoverEntity);
        const selectedFocus = selectedEntity !== null && (src === selectedEntity || tgt === selectedEntity);

        const baseColor: string = (attrs.color as string | undefined) ?? tokens.border.strong;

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

    return () => { sigmaRef.current?.kill(); sigmaRef.current = null; };
  }, [snapshot, selectedEntity, hoverEntity, setHover, setSearchParams]);

  if (isLoading) {
    return <div style={{ padding: 16, color: 'var(--text-muted)' }}>Laying out graph…</div>;
  }
  return <div ref={containerRef} style={{ height: '100%', width: '100%' }} />;
}
