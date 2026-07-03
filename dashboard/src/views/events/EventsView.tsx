import { Fragment, useState, useRef, useEffect } from 'react';
import { useParams, useSearchParams } from 'react-router';
import { useSession } from '@/api/queries/useSession';
import { useSessionEvents } from '@/api/queries/useSessionEvents';
import type { Event } from '@/api/types';

interface ViewProps { params: Record<string, unknown>; }

export function EventsView(_: ViewProps) {
  const { sessionId } = useParams<{ sessionId?: string }>();
  const [searchParams, setSearchParams] = useSearchParams();
  const selectedEvent = searchParams.get('event');
  const { data: session } = useSession(sessionId);
  const total = session?.total_ticks ?? 1000;
  const { data: events, isLoading } = useSessionEvents(sessionId, 0, total);
  const [expanded, setExpanded] = useState<string | null>(null);

  // Flash newest on arrival
  const prevCountRef = useRef(0);
  const [flashTick, setFlashTick] = useState<number | null>(null);

  const sorted = events ? [...events].sort((a, b) => b.tick - a.tick) : [];

  useEffect(() => {
    if (!events) return;
    if (events.length > prevCountRef.current && events.length > 0) {
      const newest = [...events].sort((a, b) => b.tick - a.tick)[0];
      if (newest) {
        setFlashTick(newest.tick);
        const t = setTimeout(() => setFlashTick(null), 1800);
        prevCountRef.current = events.length;
        return () => clearTimeout(t);
      }
    }
    prevCountRef.current = events.length;
  }, [events?.length]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isLoading) return <div style={{ padding: 16, color: 'var(--text-muted)' }}>Loading events…</div>;
  if (!events || events.length === 0) {
    return (
      <div style={{ padding: 16, color: 'var(--text-muted)' }}>
        No events yet. Run or step the simulation.
      </div>
    );
  }

  const selectEvent = (ev: Event) => {
    setSearchParams(prev => {
      const next = new URLSearchParams(prev);
      next.set('event', ev.event_id);
      return next;
    }, { replace: true });
  };

  const toggleExpanded = (eventId: string) => {
    setExpanded(prev => (prev === eventId ? null : eventId));
  };

  return (
    <div style={{ height: '100%', overflow: 'auto' }}>
      <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{
            color: 'var(--text-muted)', textAlign: 'left',
            position: 'sticky', top: 0, background: 'var(--bg-panel)',
          }}>
            <th style={{ padding: '6px 8px', width: 18 }} aria-label="expand" />
            <th style={{ padding: '6px 8px' }}>Tick</th>
            <th style={{ padding: '6px 8px' }}>Type</th>
            <th style={{ padding: '6px 8px' }}>Source</th>
            <th style={{ padding: '6px 8px' }}>Target</th>
            <th style={{ padding: '6px 8px' }}>Origin</th>
            <th style={{ padding: '6px 8px' }}>Summary</th>
          </tr>
        </thead>
        <tbody>
          {sorted.slice(0, 500).map(e => {
            const isSelected = selectedEvent === e.event_id;
            const isExpanded = expanded === e.event_id;
            return (
              <Fragment key={e.event_id}>
                <tr
                  onClick={() => selectEvent(e)}
                  aria-expanded={isExpanded}
                  style={{
                    borderTop: '1px solid var(--border-subtle)',
                    cursor: 'pointer',
                    background: isSelected ? 'var(--bg-selected)'
                      : flashTick === e.tick ? 'rgba(122,169,255,0.25)'
                      : 'transparent',
                    transition: 'background 600ms ease-out',
                  }}
                  onMouseEnter={ev => {
                    if (!isSelected && flashTick !== e.tick)
                      (ev.currentTarget as HTMLTableRowElement).style.background = 'var(--bg-hover)';
                  }}
                  onMouseLeave={ev => {
                    if (!isSelected)
                      (ev.currentTarget as HTMLTableRowElement).style.background = 'transparent';
                  }}
                >
                  <td
                    onClick={ev => { ev.stopPropagation(); toggleExpanded(e.event_id); }}
                    role="button"
                    aria-label={isExpanded ? 'Collapse event details' : 'Expand event details'}
                    style={{
                      padding: '4px 0 4px 8px',
                      color: isExpanded ? 'var(--text-accent)' : 'var(--text-muted)',
                      fontSize: 10,
                      userSelect: 'none',
                      width: 18,
                      cursor: 'pointer',
                    }}
                  >
                    <span style={{
                      display: 'inline-block',
                      transform: isExpanded ? 'rotate(90deg)' : 'rotate(0deg)',
                      transition: 'transform 120ms ease-out',
                    }}>▸</span>
                  </td>
                  <td style={{ padding: '4px 8px', fontFamily: 'var(--font-mono)' }}>{e.tick}</td>
                  <td style={{ padding: '4px 8px' }}>{e.event_type}</td>
                  <td style={{ padding: '4px 8px', color: e.source_name ? 'var(--text-primary)' : 'var(--text-muted)' }}>
                    {e.source_name ?? (e.source_eid ? `#${e.source_eid}` : '—')}
                  </td>
                  <td style={{ padding: '4px 8px', color: e.target_name ? 'var(--text-primary)' : 'var(--text-muted)' }}>
                    {e.target_name ?? (e.target_eid ? `#${e.target_eid}` : '—')}
                  </td>
                  <td style={{ padding: '4px 8px', color: 'var(--text-muted)', fontSize: 10 }}>
                    {e.origin ?? '—'}
                  </td>
                  <td style={{ padding: '4px 8px', color: 'var(--text-secondary)', maxWidth: 260, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {summarizePayload(e.payload)}
                  </td>
                </tr>
                {isExpanded && (
                  <tr>
                    <td colSpan={7} style={{ padding: 0, background: 'var(--bg-app)' }}>
                      <pre style={{
                        margin: 0, padding: 12,
                        fontSize: 11, fontFamily: 'var(--font-mono)',
                        color: 'var(--text-primary)',
                        borderLeft: '2px solid var(--text-accent)',
                        whiteSpace: 'pre-wrap', wordBreak: 'break-all',
                      }}>{formatPayload(e)}</pre>
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
      {sorted.length > 500 && (
        <div style={{ padding: 8, color: 'var(--text-muted)', fontSize: 11, textAlign: 'center' }}>
          showing 500 of {sorted.length}
        </div>
      )}
    </div>
  );
}

function summarizePayload(payload: Record<string, unknown>): string {
  if (!payload || typeof payload !== 'object') return '';
  const entries = Object.entries(payload)
    .filter(([k]) => !['source_name', 'target_name'].includes(k))
    .slice(0, 3)
    .map(([k, v]) => `${k}=${formatValue(v)}`);
  return entries.join(' · ');
}

function formatValue(v: unknown): string {
  if (Array.isArray(v)) return `[${v.slice(0, 3).map(x => String(x)).join(',')}${v.length > 3 ? '…' : ''}]`;
  if (typeof v === 'object' && v !== null) return '{…}';
  return String(v);
}

function formatPayload(e: Event): string {
  const obj = {
    tick: e.tick,
    event_type: e.event_type,
    event_id: e.event_id,
    origin: e.origin,
    source: e.source_name || (e.source_eid ? `#${e.source_eid}` : null),
    target: e.target_name || (e.target_eid ? `#${e.target_eid}` : null),
    payload: e.payload,
  };
  return JSON.stringify(obj, null, 2);
}
