import { useState } from 'react';
import { useNavigate } from 'react-router';
import { useScenarios } from '@/api/queries/useScenarios';
import { useCreateSession } from '@/api/queries/mutations/useCreateSession';

interface Props { onClose: () => void; }

export function ScenarioPickerModal({ onClose }: Props) {
  const { data: scenarios, isLoading } = useScenarios();
  const [selected, setSelected] = useState<string | null>(null);
  const [ticks, setTicks] = useState(100);
  const create = useCreateSession();
  const navigate = useNavigate();

  const submit = async () => {
    if (!selected) return;
    const { session_id } = await create.mutateAsync({ scenario: selected, ticks });
    onClose();
    navigate(`/s/${session_id}/t/0`);
  };

  return (
    <div
      role="dialog"
      aria-modal
      aria-labelledby="scenario-picker-title"
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.6)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 100,
      }}
      onClick={onClose}
    >
      <div
        onClick={e => e.stopPropagation()}
        style={{
          background: 'var(--bg-panel)', border: '1px solid var(--border-subtle)',
          borderRadius: 6, padding: 24, width: 480, maxHeight: '70vh', overflow: 'auto',
        }}
      >
        <h2 id="scenario-picker-title" style={{ marginTop: 0 }}>New Session</h2>
        <label style={{ display: 'block', marginBottom: 6, fontSize: 12, color: 'var(--text-muted)' }}>
          SCENARIO
        </label>
        {isLoading && <div>Loading…</div>}
        <ul style={{ listStyle: 'none', padding: 0, margin: 0, maxHeight: 240, overflow: 'auto' }}>
          {scenarios?.map(s => (
            <li key={s.name}>
              <button
                type="button"
                onClick={() => setSelected(s.name)}
                style={{
                  width: '100%', textAlign: 'left', padding: '8px 12px',
                  background: selected === s.name ? 'var(--bg-selected)' : 'var(--bg-tile)',
                  border: '1px solid var(--border-subtle)', borderRadius: 4,
                  color: 'var(--text-primary)', cursor: 'pointer', marginBottom: 4,
                }}
              >
                {s.name}
              </button>
            </li>
          ))}
        </ul>
        <label style={{ display: 'block', marginTop: 16, fontSize: 12, color: 'var(--text-muted)' }}>
          TICKS
          <input
            type="number" min={1} value={ticks}
            onChange={e => setTicks(Number(e.target.value))}
            style={{
              display: 'block', width: '100%', marginTop: 4, padding: 6,
              background: 'var(--bg-tile)', border: '1px solid var(--border-subtle)',
              color: 'var(--text-primary)', borderRadius: 4,
            }}
          />
        </label>
        <div style={{ marginTop: 20, display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
          <button type="button" onClick={onClose} style={btn('ghost')}>Cancel</button>
          <button
            type="button" onClick={submit}
            disabled={!selected || create.isPending}
            style={btn('primary')}
          >
            {create.isPending ? 'Starting…' : 'Run'}
          </button>
        </div>
      </div>
    </div>
  );
}

function btn(kind: 'primary' | 'ghost'): React.CSSProperties {
  return {
    padding: '8px 16px', borderRadius: 4, fontSize: 14, cursor: 'pointer',
    border: '1px solid var(--border-subtle)',
    background: kind === 'primary' ? 'var(--text-accent)' : 'transparent',
    color: kind === 'primary' ? 'var(--bg-app)' : 'var(--text-primary)',
    fontWeight: kind === 'primary' ? 600 : 400,
  };
}
