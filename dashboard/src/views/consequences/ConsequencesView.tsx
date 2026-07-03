import { useEffect, useRef, useState } from 'react';
import { useParams, useSearchParams } from 'react-router';
import Sigma from 'sigma';
import { useCascade } from '@/api/queries/useCascade';
import { tokens } from '@/app/theme';
import { buildCascadeGraph } from './buildCascadeGraph';
import { layoutWithElk } from './elkLayout';

interface ViewProps { params: Record<string, unknown>; }

/** Escape a string so it is safe to embed as text inside an HTML attribute or element. */
function escHtml(s: unknown): string {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/** Sigma label renderer that strokes a dark outline behind the text for contrast. */
function drawNodeLabelWithOutline(
  context: CanvasRenderingContext2D,
  data: { label?: string | null; x: number; y: number; size: number },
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
  context.strokeStyle = 'rgba(11, 13, 18, 0.92)';
  context.strokeText(data.label, x, y);
  context.fillStyle = settings.labelColor.color ?? tokens.text.primary;
  context.fillText(data.label, x, y);
}

export function ConsequencesView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const [searchParams] = useSearchParams();
  const eventId = searchParams.get('event');
  const t = Number(tick ?? 0);
  const { data: cascade, isLoading, error } = useCascade(sessionId, eventId, t);
  const ref = useRef<HTMLDivElement>(null);
  const sigmaRef = useRef<Sigma | null>(null);
  const [layoutErr, setLayoutErr] = useState<string | null>(null);
  const [tooltip, setTooltip] = useState<{ x: number; y: number; html: string } | null>(null);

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
        labelColor: { color: tokens.text.primary },
        labelSize: 11,
        labelFont: 'var(--font-sans)',
        labelDensity: 1,
        labelGridCellSize: 80,
        renderLabels: true,
        defaultDrawNodeLabel: drawNodeLabelWithOutline,
        defaultDrawNodeHover: drawNodeLabelWithOutline,
      });

      sigmaRef.current.on('enterNode', ({ node }: { node: string }) => {
        const attrs = sigmaRef.current!.getGraph().getNodeAttributes(node) as Record<string, unknown>;
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        const cn = attrs.cascadeNode as any;
        if (!cn) return;
        const entityLabel = cn.entity_name
          ? `<b>${escHtml(cn.entity_name)}</b>`
          : `<b>${escHtml(cn.event_type)}</b>`;
        const field = cn.field ? `.${escHtml(cn.field)}` : '';
        const impact = typeof cn.impact === 'number' ? cn.impact.toExponential(2) : '—';
        const rule = escHtml(cn.rule ?? '—');
        // All interpolated values are escaped above; this HTML is safe.
        const html = `${entityLabel}${field}<br/>`
          + `<span style="color: ${tokens.text.muted};">impact: ${impact}</span><br/>`
          + `<span style="color: ${tokens.text.muted}; font-size: 10px;">`
          + `hop ${cn.hop_depth ?? '?'} · conf ${(cn.confidence ?? 0).toExponential(1)} · rule ${rule}`
          + `</span>`;
        const view = sigmaRef.current!.getNodeDisplayData(node);
        if (!view) return;
        const rect = ref.current!.getBoundingClientRect();
        setTooltip({
          x: rect.left + view.x + 12,
          y: rect.top + view.y + 12,
          html,
        });
      });
      sigmaRef.current.on('leaveNode', () => setTooltip(null));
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
  return (
    <>
      <div ref={ref} style={{ height: '100%', width: '100%' }} />
      {tooltip && (
        // html is assembled from escHtml()-sanitized simulation data only
        // eslint-disable-next-line react/no-danger
        <div
          style={{
            position: 'fixed',
            left: tooltip.x, top: tooltip.y,
            background: 'var(--bg-panel)',
            border: '1px solid var(--border-strong)',
            padding: '6px 10px',
            borderRadius: 4,
            fontSize: 12,
            pointerEvents: 'none',
            zIndex: 1000,
            maxWidth: 300,
          }}
          dangerouslySetInnerHTML={{ __html: tooltip.html }}
        />
      )}
    </>
  );
}
