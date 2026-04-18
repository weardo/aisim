import { useParams, useSearchParams } from 'react-router';
import ReactECharts from 'echarts-for-react';
import { useEntityHistory } from '@/api/queries/useEntityHistory';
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
    </div>
  );
}
