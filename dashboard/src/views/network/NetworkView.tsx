import { useEffect, useRef } from 'react';
import { useParams } from 'react-router';
import Sigma from 'sigma';
import forceAtlas2 from 'graphology-layout-forceatlas2';
import { useTickSnapshot } from '@/api/queries/useTickSnapshot';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { buildGraph } from './buildGraph';

interface ViewProps { params: Record<string, unknown>; }

export function NetworkView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const dragTick = useWorkspaceStore(s => s.dragTick);
  const displayTick = dragTick ?? Number(tick ?? 0);
  const { data: snapshot, isLoading } = useTickSnapshot(sessionId, displayTick);
  const containerRef = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);

  useEffect(() => {
    if (!snapshot || !containerRef.current) return;
    const graph = buildGraph(snapshot);
    forceAtlas2.assign(graph, { iterations: 80, settings: forceAtlas2.inferSettings(graph) });
    sigmaRef.current?.kill();
    sigmaRef.current = new Sigma(graph, containerRef.current, { labelDensity: 0.07 });
    return () => { sigmaRef.current?.kill(); sigmaRef.current = null; };
  }, [snapshot]);

  if (isLoading) {
    return <div style={{ padding: 16, color: 'var(--text-muted)' }}>Laying out graph…</div>;
  }
  return <div ref={containerRef} style={{ height: '100%', width: '100%' }} />;
}
