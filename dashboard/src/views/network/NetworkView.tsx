import { useEffect, useRef } from 'react';
import { useParams, useSearchParams } from 'react-router';
import Sigma from 'sigma';
import forceAtlas2 from 'graphology-layout-forceatlas2';
import { useTickSnapshot } from '@/api/queries/useTickSnapshot';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { useSelectionStore } from '@/state/selectionStore';
import { buildGraph } from './buildGraph';

interface ViewProps { params: Record<string, unknown>; }

export function NetworkView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedEntity = searchParams.get('entity');
  const dragTick = useWorkspaceStore(s => s.dragTick);
  const displayTick = dragTick ?? Number(tick ?? 0);
  const { data: snapshot, isLoading } = useTickSnapshot(sessionId, displayTick);
  const setHover = useSelectionStore(s => s.setHoverEntity);
  const containerRef = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);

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
    sigmaRef.current = new Sigma(graph, containerRef.current, { labelDensity: 0.07 });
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
  }, [snapshot, selectedEntity, setHover, setSearchParams]);

  if (isLoading) {
    return <div style={{ padding: 16, color: 'var(--text-muted)' }}>Laying out graph…</div>;
  }
  return <div ref={containerRef} style={{ height: '100%', width: '100%' }} />;
}
