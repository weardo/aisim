import { useParams, useNavigate } from 'react-router';
import { useCalibrationStatus } from '@/api/queries/useCalibration';
import { useSession } from '@/api/queries/useSession';
import { useJob } from '@/api/queries/useJob';

export function StatusBar() {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const navigate = useNavigate();
  const { data: cal } = useCalibrationStatus();
  const { data: session } = useSession(sessionId);
  const jobId = (session as unknown as { job_id?: string })?.job_id ?? null;
  const { data: job } = useJob(jobId);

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
            ● <span style={{ color: statusColor(session.status) }}>{session.status ?? session.scenario}</span>
            {session.total_ticks !== undefined && (
              <>{' · '}tick {tick ?? session.current_tick ?? 0}/{session.total_ticks}</>
            )}
          </span>
          {cal && (
            <button
              type="button"
              onClick={() => navigate(`/s/${sessionId}`)}
              style={ghostBtn}
            >
              cal {(cal.total_confirmed / Math.max(1, cal.total_confirmed + cal.total_missed)).toFixed(3)}
            </button>
          )}
          {job && job.status === 'running' && (
            <span style={{ color: 'var(--text-accent)' }}>
              running {Math.round(job.progress * 100)}%
            </span>
          )}
        </>
      ) : (
        <span>idle</span>
      )}
    </footer>
  );
}

const ghostBtn: React.CSSProperties = {
  background: 'transparent', border: '1px solid var(--border-subtle)',
  color: 'var(--text-secondary)', padding: '2px 8px', borderRadius: 3,
  cursor: 'pointer', fontSize: 11, fontFamily: 'var(--font-mono)',
};

function statusColor(s: string | undefined) {
  switch (s) {
    case 'running': return 'var(--text-accent)';
    case 'complete': return 'var(--text-success)';
    case 'failed': return 'var(--text-error)';
    default: return 'var(--text-muted)';
  }
}
