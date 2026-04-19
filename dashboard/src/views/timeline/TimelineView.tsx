import { useNavigate, useParams, useSearchParams } from 'react-router';
import ReactECharts from 'echarts-for-react';
import { useSessionEvents } from '@/api/queries/useSessionEvents';
import { useSession } from '@/api/queries/useSession';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { buildTimelineOption } from './buildTimelineOption';
import { TimelineScrubber } from './TimelineScrubber';

interface ViewProps { params: Record<string, unknown>; }

export function TimelineView(_: ViewProps) {
  const { sessionId, branchId, tick } = useParams<{ sessionId?: string; branchId?: string; tick?: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const dragTick = useWorkspaceStore(s => s.dragTick);
  const setDragTick = useWorkspaceStore(s => s.setDragTick);
  const urlTick = Number(tick ?? 0);
  const displayTick = dragTick ?? urlTick;
  const { data: session } = useSession(sessionId);
  const totalTicks = session?.total_ticks ?? 100;
  const isRunning = session?.status === 'running';
  const maxScrubber = isRunning ? (session?.current_tick ?? 0) : totalTicks;
  const { data: events } = useSessionEvents(sessionId, 0, totalTicks);
  const selectedEventId = searchParams.get('event');
  const option = buildTimelineOption({ events: events ?? [], currentTick: displayTick, totalTicks, selectedEventId });

  const commit = (v: number) => {
    setDragTick(null);
    const b = branchId ?? 'main';
    navigate(`/s/${sessionId}/b/${b}/t/${v}`, { replace: true });
  };

  const onEvents = {
    click: (p: { seriesName?: string; data?: { value?: [number, number]; event_id?: string }; name?: string }) => {
      const validSeries = ['past', 'present', 'future', 'selected'];
      if (!p.seriesName || !validSeries.includes(p.seriesName)) return;
      const clickedTick = p.data?.value?.[0];
      if (clickedTick === undefined) return;
      const eventId = p.data?.event_id;
      const match = eventId
        ? (events ?? []).find(e => e.event_id === eventId)
        : (events ?? []).find(e => e.tick === clickedTick);
      if (!match) return;
      const b = branchId ?? 'main';
      navigate(`/s/${sessionId}/b/${b}/t/${clickedTick}?event=${match.event_id}`, { replace: true });
    },
  };

  return (
    <div style={{ padding: 8, height: '100%', display: 'flex', flexDirection: 'column' }}>
      {events && events.length > 0 && (
        <div style={{
          display: 'flex', gap: 12, padding: '4px 8px',
          fontSize: 11, color: 'var(--text-secondary)', flexWrap: 'wrap',
          borderBottom: '1px solid var(--border-subtle)',
        }}>
          <span style={{ fontFamily: 'var(--font-mono)' }}>{events.length} events</span>
          {Object.entries(
            events.reduce<Record<string, number>>((acc, e) => {
              acc[e.event_type] = (acc[e.event_type] || 0) + 1;
              return acc;
            }, {})
          ).slice(0, 8).map(([type, n]) => (
            <span key={type}>
              <span style={{ color: 'var(--text-accent)' }}>●</span> {type}: {n}
            </span>
          ))}
        </div>
      )}
      <div style={{ flex: 1 }}>
        <ReactECharts option={option} onEvents={onEvents} style={{ height: '100%', width: '100%' }} />
      </div>
      <TimelineScrubber
        value={displayTick} min={0} max={maxScrubber}
        onChange={setDragTick} onCommit={commit}
      />
    </div>
  );
}
