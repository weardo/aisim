import { useParams, useSearchParams } from 'react-router';
import ReactECharts from 'echarts-for-react';
import { useEntityHistory } from '@/api/queries/useEntityHistory';
import { useEntityEvents } from '@/api/queries/useEntityEvents';
import { useSession } from '@/api/queries/useSession';
import { buildEntityMetricChart, pickMetrics } from './buildEntityOptions';

interface ViewProps { params: Record<string, unknown>; }

export function EntityView({ params }: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const [searchParams] = useSearchParams();
  const entityId = (params.entityId as string | undefined) ?? searchParams.get('entity');
  const { data: session } = useSession(sessionId);
  const total = session?.total_ticks ?? 100;
  const { data: history, isLoading } = useEntityHistory(sessionId, entityId, 0, total);
  const { data: events } = useEntityEvents(sessionId, entityId, total);
  const currentTick = Number(tick ?? 0);

  if (!entityId) {
    return (
      <div style={{ padding: 16, color: 'var(--text-muted)' }}>
        Select an entity in the Network panel or use ⌘K.
      </div>
    );
  }
  if (isLoading || !history) return <div style={{ padding: 16 }}>Loading history…</div>;
  const metrics = pickMetrics(history);
  return (
    <div style={{ padding: 8, height: '100%', overflow: 'auto' }}>
      <div style={{
        padding: 12, marginBottom: 8, background: 'var(--bg-panel)',
        borderRadius: 4, display: 'flex', alignItems: 'center', gap: 12,
      }}>
        <strong style={{ fontSize: 16 }}>{entityId}</strong>
        <span style={{ color: 'var(--text-muted)', fontFamily: 'var(--font-mono)' }}>
          tick {currentTick} / {total}
        </span>
      </div>
      <div style={{
        display: 'grid',
        gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
        gap: 8,
      }}>
        {metrics.map(([comp, field]) => (
          <div
            key={`${comp}.${field}`}
            style={{ background: 'var(--bg-panel)', borderRadius: 4, minHeight: 140 }}
          >
            <ReactECharts
              option={buildEntityMetricChart(history, comp, field, currentTick)}
              style={{ height: 140, width: '100%' }}
            />
          </div>
        ))}
      </div>
      {events && events.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <h3 style={{ fontSize: 12, color: 'var(--text-muted)', textTransform: 'uppercase', margin: '8px 0' }}>
            Events affecting this entity
          </h3>
          <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ color: 'var(--text-muted)', textAlign: 'left' }}>
                <th style={{ padding: 4 }}>Tick</th>
                <th style={{ padding: 4 }}>Type</th>
              </tr>
            </thead>
            <tbody>
              {events.slice(0, 50).map(e => (
                <tr key={e.event_id} style={{ borderTop: '1px solid var(--border-subtle)' }}>
                  <td style={{ padding: 4, fontFamily: 'var(--font-mono)' }}>{e.tick}</td>
                  <td style={{ padding: 4 }}>{e.event_type}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
