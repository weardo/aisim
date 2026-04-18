import { useParams } from 'react-router';
import { useCalibrationStatus } from '@/api/queries/useCalibration';

export function StatusBar() {
  const { sessionId, tick } = useParams<{ sessionId?: string; tick?: string }>();
  const { data: cal } = useCalibrationStatus();

  return (
    <footer
      style={{
        height: 28, display: 'flex', alignItems: 'center',
        padding: '0 12px', gap: 16,
        background: 'var(--bg-panel)', borderTop: '1px solid var(--border-subtle)',
        fontSize: 12, color: 'var(--text-secondary)', fontFamily: 'var(--font-mono)',
      }}
    >
      {sessionId ? (
        <>
          <span>● <code>{sessionId.slice(-4)}</code></span>
          {tick !== undefined && <span>tick {tick}</span>}
        </>
      ) : (
        <span>idle</span>
      )}
      <span style={{ marginLeft: 'auto' }}>
        {cal && `cal ${(cal.total_confirmed / (cal.total_confirmed + cal.total_missed || 1)).toFixed(3)}`}
      </span>
    </footer>
  );
}
