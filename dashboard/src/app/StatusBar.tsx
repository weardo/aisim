import { useMemo } from 'react';
import { useParams, useNavigate, useSearchParams } from 'react-router';
import { useCalibrationStatus } from '@/api/queries/useCalibration';
import { useSession } from '@/api/queries/useSession';
import { useJob } from '@/api/queries/useJob';
import { useSessionJobStore } from '@/state/sessionJobStore';
import { useStepSession } from '@/api/queries/mutations/useStepSession';
import { useHighlightStore } from '@/state/highlightStore';
import { useSessionEvents } from '@/api/queries/useSessionEvents';

export function StatusBar() {
  const { sessionId, branchId, tick } = useParams<{ sessionId?: string; branchId?: string; tick?: string }>();
  const navigate = useNavigate();
  const step = useStepSession(sessionId);
  const highlight = useHighlightStore(s => s.highlight);

  const doStep = async (n: number) => {
    if (!sessionId) return;
    const result = await step.mutateAsync({ ticks: n });
    // Collect affected entity IDs from new_affects and from event source fields
    const affectedEids = new Set<string>();
    for (const a of result.new_affects) affectedEids.add(String(a.entity_eid));
    for (const e of result.events) {
      const eid = (e as unknown as { source?: number }).source;
      if (eid != null) affectedEids.add(String(eid));
    }
    if (affectedEids.size) highlight([...affectedEids], 3000);
    const b = branchId ?? 'main';
    navigate(`/s/${sessionId}/b/${b}/t/${result.to_tick}`, { replace: true });
  };
  const [searchParams] = useSearchParams();
  const currentTick = Number(tick ?? 0);
  const { data: cal } = useCalibrationStatus();
  const { data: session } = useSession(sessionId);
  const jobId = useSessionJobStore(s => s.getJobForSession(sessionId));
  const { data: job } = useJob(jobId);
  const { data: events } = useSessionEvents(sessionId, 0, session?.total_ticks ?? 10_000);

  const nextEvent = useMemo(() => {
    if (!events || events.length === 0) return null;
    const sorted = [...events].sort((a, b) => a.tick - b.tick);
    return sorted.find(e => e.tick > currentTick) ?? null;
  }, [events, currentTick]);

  const jumpToNextEvent = () => {
    if (!nextEvent || !sessionId) return;
    const b = branchId ?? 'main';
    const next = new URLSearchParams(searchParams);
    next.set('event', nextEvent.event_id);
    navigate(`/s/${sessionId}/b/${b}/t/${nextEvent.tick}?${next.toString()}`, { replace: true });
  };

  return (
    <footer
      style={{
        height: 28, display: 'flex', alignItems: 'center',
        padding: '0 12px', gap: 16,
        background: 'var(--bg-panel)', borderTop: '1px solid var(--border-subtle)',
        fontSize: 12, color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)',
      }}
    >
      {session ? (
        <>
          <span>
            ●{' '}
            <span style={{ color: statusColor(job?.status) }}>
              {job?.status ?? 'loaded'}
            </span>
            {' · '}
            {session.scenario}
          </span>
          {tick !== undefined && (
            <span style={{ color: 'var(--text-accent)', fontWeight: 700, letterSpacing: '0.05em' }}>
              t{tick}
            </span>
          )}
          {job?.status === 'running' && (
            <span style={{ color: 'var(--text-accent)' }}>
              {Math.round(job.progress * 100)}%
            </span>
          )}
          <div style={{ display: 'flex', gap: 4, alignItems: 'center' }}>
            <button
              type="button"
              onClick={() => doStep(1)}
              disabled={step.isPending}
              style={stepBtn}
              title="Advance 1 tick"
            >
              {step.isPending ? '…' : '▶ Step'}
            </button>
            <button
              type="button"
              onClick={() => doStep(10)}
              disabled={step.isPending}
              style={stepBtn}
              title="Advance 10 ticks"
            >
              ▶▶ +10
            </button>
            <button
              type="button"
              onClick={jumpToNextEvent}
              disabled={!nextEvent}
              style={{
                ...stepBtn,
                background: nextEvent ? 'var(--text-success)' : 'var(--bg-tile)',
                color: nextEvent ? 'var(--bg-app)' : 'var(--text-muted)',
                cursor: nextEvent ? 'pointer' : 'not-allowed',
                opacity: nextEvent ? 1 : 0.6,
              }}
              title={nextEvent ? `Jump to next event: ${nextEvent.event_type} @ tick ${nextEvent.tick}` : 'No more events after current tick'}
            >
              {nextEvent ? `▶ ${nextEvent.event_type}@${nextEvent.tick}` : '▶ Next event'}
            </button>
            {step.isPending && (
              <span style={{ color: 'var(--text-accent)', marginLeft: 4 }}>stepping…</span>
            )}
          </div>
          {cal && (
            <button
              type="button"
              onClick={() => navigate(`/s/${sessionId}`)}
              style={ghostBtn}
            >
              cal {(cal.total_confirmed / Math.max(1, cal.total_confirmed + cal.total_missed)).toFixed(3)}
            </button>
          )}
        </>
      ) : (
        <span>idle</span>
      )}
    </footer>
  );
}

const stepBtn: React.CSSProperties = {
  background: 'var(--text-accent)', color: 'var(--bg-app)',
  border: 0, padding: '3px 10px', borderRadius: 3,
  cursor: 'pointer', fontSize: 11, fontWeight: 600,
  fontFamily: 'var(--font-mono)',
};

const ghostBtn: React.CSSProperties = {
  background: 'transparent', border: '1px solid var(--border-subtle)',
  color: 'var(--text-secondary)', padding: '2px 8px', borderRadius: 3,
  cursor: 'pointer', fontSize: 11, fontFamily: 'var(--font-mono)',
};

function statusColor(s: string | undefined) {
  switch (s) {
    case 'running': return 'var(--text-accent)';
    case 'done': case 'complete': return 'var(--text-success)';
    case 'failed': return 'var(--text-error)';
    case 'cancelled': case 'cancelling': return 'var(--text-muted)';
    default: return 'var(--text-secondary)';
  }
}
