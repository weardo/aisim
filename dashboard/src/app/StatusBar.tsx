import { useParams, useNavigate } from 'react-router';
import { useCalibrationStatus } from '@/api/queries/useCalibration';
import { useSession } from '@/api/queries/useSession';
import { useJob } from '@/api/queries/useJob';
import { useSessionJobStore } from '@/state/sessionJobStore';

export function StatusBar() {
  const { sessionId } = useParams<{ sessionId?: string }>();
  const navigate = useNavigate();
  const { data: cal } = useCalibrationStatus();
  const { data: session } = useSession(sessionId);
  const jobId = useSessionJobStore(s => s.getJobForSession(sessionId));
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
            ●{' '}
            <span style={{ color: statusColor(job?.status) }}>
              {job?.status ?? 'loaded'}
            </span>
            {' · '}
            {session.scenario}
          </span>
          {job?.status === 'running' && (
            <span style={{ color: 'var(--text-accent)' }}>
              {Math.round(job.progress * 100)}%
            </span>
          )}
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
