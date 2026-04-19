import { useRef, useEffect, useState } from 'react';
import { useParams, useSearchParams } from 'react-router';
import { useSession } from '@/api/queries/useSession';
import { useSessionEvents } from '@/api/queries/useSessionEvents';

interface ViewProps { params: Record<string, unknown>; }

export function EventsView(_: ViewProps) {
  const { sessionId } = useParams<{ sessionId?: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedEvent = searchParams.get('event');
  const { data: session } = useSession(sessionId);
  const total = session?.total_ticks ?? 1000;
  const { data: events, isLoading } = useSessionEvents(sessionId, 0, total);

  // Flash state — must be declared before any early returns (Rules of Hooks)
  const prevCountRef = useRef(0);
  const [flashTick, setFlashTick] = useState<number | null>(null);

  const sorted = events ? [...events].sort((a, b) => b.tick - a.tick) : [];

  useEffect(() => {
    if (!events) return;
    if (events.length > prevCountRef.current) {
      // New events arrived — flash the topmost (newest) row briefly
      const newest = sorted[0];
      if (newest) {
        setFlashTick(newest.tick);
        const timer = setTimeout(() => setFlashTick(null), 1800);
        return () => clearTimeout(timer);
      }
    }
    prevCountRef.current = events.length;
  }, [events?.length]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isLoading) return <div style={{ padding: 16, color: 'var(--text-muted)' }}>Loading events…</div>;
  if (!events || events.length === 0) {
    return (
      <div style={{ padding: 16, color: 'var(--text-muted)' }}>
        No events yet. Step the simulation or run to see events here.
      </div>
    );
  }

  return (
    <div style={{ height: '100%', overflow: 'auto' }}>
      <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{ color: 'var(--text-muted)', textAlign: 'left', position: 'sticky', top: 0, background: 'var(--bg-panel)' }}>
            <th style={{ padding: '6px 8px' }}>Tick</th>
            <th style={{ padding: '6px 8px' }}>Type</th>
            <th style={{ padding: '6px 8px' }}>Event ID</th>
          </tr>
        </thead>
        <tbody>
          {sorted.slice(0, 500).map(e => (
            <tr
              key={e.event_id}
              onClick={() => {
                setSearchParams(prev => {
                  const next = new URLSearchParams(prev);
                  next.set('event', e.event_id);
                  return next;
                }, { replace: true });
              }}
              style={{
                borderTop: '1px solid var(--border-subtle)',
                cursor: 'pointer',
                background: selectedEvent === e.event_id
                  ? 'var(--bg-selected)'
                  : flashTick === e.tick
                    ? 'rgba(122, 169, 255, 0.25)'
                    : 'transparent',
                transition: 'background 600ms ease-out',
              }}
              onMouseEnter={ev => {
                if (selectedEvent !== e.event_id && flashTick !== e.tick)
                  (ev.currentTarget as HTMLTableRowElement).style.background = 'var(--bg-hover)';
              }}
              onMouseLeave={ev => {
                if (selectedEvent !== e.event_id)
                  (ev.currentTarget as HTMLTableRowElement).style.background = 'transparent';
              }}
            >
              <td style={{ padding: '4px 8px', fontFamily: 'var(--font-mono)' }}>{e.tick}</td>
              <td style={{ padding: '4px 8px' }}>{e.event_type}</td>
              <td style={{ padding: '4px 8px', fontFamily: 'var(--font-mono)', color: 'var(--text-muted)', fontSize: 10 }}>
                {String(e.event_id).slice(0, 24)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {sorted.length > 500 && (
        <div style={{ padding: 8, color: 'var(--text-muted)', fontSize: 11, textAlign: 'center' }}>
          (showing 500 of {sorted.length})
        </div>
      )}
    </div>
  );
}
