import { Link, useParams } from 'react-router';
import { useSession } from '@/api/queries/useSession';
import { useBranches } from '@/api/queries/useBranches';
import { LayoutPresetPicker } from '@/workspace/LayoutPresetPicker';

export function TitleBar() {
  const { sessionId, branchId } = useParams<{ sessionId?: string; branchId?: string }>();
  const { data: session } = useSession(sessionId);
  const { data: branches } = useBranches(sessionId);
  const currentBranch = branches?.find(b => b.id === branchId) ?? branches?.[0];

  return (
    <header
      style={{
        height: 40, display: 'flex', alignItems: 'center',
        padding: '0 12px', gap: 12,
        background: 'var(--bg-panel)', borderBottom: '1px solid var(--border-subtle)',
      }}
    >
      <Link to="/" style={{ color: 'var(--text-primary)', textDecoration: 'none', fontWeight: 600 }}>
        ◱ AISim
      </Link>
      {session && (
        <span style={{ color: 'var(--text-secondary)' }}>
          › {session.scenario} <code style={{ color: 'var(--text-muted)' }}>#{session.session_id.slice(-4)}</code>
        </span>
      )}
      {currentBranch && (
        <span style={{ color: 'var(--text-secondary)', marginLeft: 12 }}>
          ⎇ {currentBranch.name}
        </span>
      )}
      <div style={{ marginLeft: 'auto', display: 'flex', gap: 8, alignItems: 'center' }}>
        {sessionId && <LayoutPresetPicker />}
      </div>
    </header>
  );
}
