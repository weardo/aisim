import { useNavigate, useParams } from 'react-router';
import ReactECharts from 'echarts-for-react';
import { useSessionEvents } from '@/api/queries/useSessionEvents';
import { useSession } from '@/api/queries/useSession';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { buildTimelineOption } from './buildTimelineOption';
import { TimelineScrubber } from './TimelineScrubber';

interface ViewProps { params: Record<string, unknown>; }

export function TimelineView(_: ViewProps) {
  const { sessionId, branchId, tick } = useParams<{ sessionId?: string; branchId?: string; tick?: string }>();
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
  const option = buildTimelineOption({ events: events ?? [], currentTick: displayTick, totalTicks });

  const commit = (v: number) => {
    setDragTick(null);
    const b = branchId ?? 'main';
    navigate(`/s/${sessionId}/b/${b}/t/${v}`, { replace: true });
  };

  const onEvents = {
    click: (p: { seriesName?: string; data?: [number, number]; name?: string }) => {
      if (p.seriesName !== 'events') return;
      const clickedTick = p.data?.[0];
      if (clickedTick === undefined) return;
      const match = (events ?? []).find(e => e.tick === clickedTick);
      if (!match) return;
      const b = branchId ?? 'main';
      navigate(`/s/${sessionId}/b/${b}/t/${clickedTick}?event=${match.event_id}`, { replace: true });
    },
  };

  return (
    <div style={{ padding: 8, height: '100%', display: 'flex', flexDirection: 'column' }}>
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
