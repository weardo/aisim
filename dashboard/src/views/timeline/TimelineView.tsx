import { useParams } from 'react-router';
import ReactECharts from 'echarts-for-react';
import { useSessionEvents } from '@/api/queries/useSessionEvents';
import { useSession } from '@/api/queries/useSession';
import { buildTimelineOption } from './buildTimelineOption';

interface ViewProps { params: Record<string, unknown>; }

export function TimelineView(_: ViewProps) {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const t = Number(tick ?? 0);
  const { data: session } = useSession(sessionId);
  const totalTicks = session?.total_ticks ?? 100;
  const { data: events } = useSessionEvents(sessionId, 0, totalTicks);
  const option = buildTimelineOption({
    events: events ?? [], currentTick: t, totalTicks,
  });
  return (
    <div style={{ padding: 8, height: '100%' }}>
      <ReactECharts option={option} style={{ height: '100%', width: '100%' }} />
    </div>
  );
}
