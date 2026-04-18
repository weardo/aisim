import { useEffect, useRef, useState } from 'react';
import { useParams, useSearchParams } from 'react-router';
import Sigma from 'sigma';
import { useCascade } from '@/api/queries/useCascade';
import { buildCascadeGraph } from './buildCascadeGraph';
import { layoutWithElk } from './elkLayout';

interface ViewProps { params: Record<string, unknown>; }

export function ConsequencesView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const [searchParams] = useSearchParams();
  const eventId = searchParams.get('event');
  const t = Number(tick ?? 0);
  const { data: cascade, isLoading, error } = useCascade(sessionId, eventId, t);
  const ref = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);
  const [layoutErr, setLayoutErr] = useState<string | null>(null);

  useEffect(() => {
    if (!cascade || !ref.current) return;
    let cancelled = false;
    (async () => {
      const graph = buildCascadeGraph(cascade);
      try { await layoutWithElk(graph); }
      catch (e) {
        if (!cancelled) setLayoutErr((e as Error).message);
        return;
      }
      if (cancelled) return;
      sigmaRef.current?.kill();
      sigmaRef.current = new Sigma(graph, ref.current!, {
        renderEdgeLabels: false,
        defaultEdgeType: 'arrow',
      });
    })();
    return () => { cancelled = true; sigmaRef.current?.kill(); sigmaRef.current = null; };
  }, [cascade]);

  if (!eventId) {
    return <div style={{ padding: 16, color: 'var(--text-muted)' }}>
      Seek to an event to view its cascade. Click a dot in the Timeline panel.
    </div>;
  }
  if (error) return <div style={{ padding: 16, color: 'var(--text-error)' }}>Failed: {String(error)}</div>;
  if (isLoading) return <div style={{ padding: 16 }}>Loading cascade…</div>;
  if (layoutErr) return <div style={{ padding: 16, color: 'var(--text-warn)' }}>Layout error: {layoutErr}</div>;
  return <div ref={ref} style={{ height: '100%', width: '100%' }} />;
}
