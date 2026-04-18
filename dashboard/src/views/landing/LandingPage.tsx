import { Link, useNavigate, useLocation } from 'react-router';
import { useSessions } from '@/api/queries/useSessions';
import { ScenarioPickerModal } from './ScenarioPickerModal';

export function LandingPage() {
  const { data: sessions, isLoading, error } = useSessions();
  const navigate = useNavigate();
  const location = useLocation();
  const showModal = location.pathname === '/new';

  return (
    <div style={{ maxWidth: 560, margin: '80px auto', padding: 24 }}>
      <h1 style={{ margin: 0, fontSize: 28 }}>AISim Dashboard</h1>
      <p style={{ color: 'var(--text-secondary)', marginTop: 4 }}>World Simulator</p>
      <button
        type="button"
        onClick={() => navigate('/new')}
        style={{
          marginTop: 32, padding: '10px 16px', fontSize: 15,
          background: 'var(--text-accent)', color: 'var(--bg-app)',
          border: 0, borderRadius: 4, cursor: 'pointer', fontWeight: 600,
        }}
      >
        + New Session
      </button>
      <h2 style={{ marginTop: 40, fontSize: 14, color: 'var(--text-muted)', textTransform: 'uppercase' }}>
        Recent
      </h2>
      {isLoading && <div>Loading…</div>}
      {error && <div style={{ color: 'var(--text-error)' }}>Failed to load sessions.</div>}
      <ul style={{ listStyle: 'none', padding: 0, marginTop: 8 }}>
        {sessions?.slice(0, 3).map(s => (
          <li key={s.session_id} style={{ padding: 8, borderBottom: '1px solid var(--border-subtle)' }}>
            <Link to={`/s/${s.session_id}`} style={{ color: 'var(--text-primary)', textDecoration: 'none' }}>
              <span style={{ color: statusColor(s.status) }}>●</span>{' '}
              {s.scenario} <code style={{ color: 'var(--text-muted)' }}>{s.session_id}</code>
            </Link>
          </li>
        ))}
      </ul>
      {sessions && sessions.length === 0 && (
        <p style={{ color: 'var(--text-muted)' }}>No sessions yet. Run your first scenario.</p>
      )}
      {showModal && <ScenarioPickerModal onClose={() => navigate('/')} />}
    </div>
  );
}

function statusColor(s: string | undefined): string {
  switch (s) {
    case 'running': return 'var(--text-accent)';
    case 'complete': return 'var(--text-success)';
    case 'failed': return 'var(--text-error)';
    default: return 'var(--text-muted)';
  }
}
