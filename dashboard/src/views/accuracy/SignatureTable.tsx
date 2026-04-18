import { useState, useMemo } from 'react';
import type { SignatureRow } from '@/api/types';

interface Props { rows: SignatureRow[]; }

type SortKey = 'path_signature' | 'confirmed' | 'missed' | 'accuracy';

export function SignatureTable({ rows }: Props) {
  const [sortKey, setSortKey] = useState<SortKey>('accuracy');
  const [asc, setAsc] = useState(false);
  const [filter, setFilter] = useState('');
  const sorted = useMemo(() => {
    const filtered = filter
      ? rows.filter(r => r.path_signature.toLowerCase().includes(filter.toLowerCase()))
      : rows;
    return [...filtered].sort((a, b) => {
      const av = a[sortKey]; const bv = b[sortKey];
      if (typeof av === 'number' && typeof bv === 'number') return asc ? av - bv : bv - av;
      return asc
        ? String(av).localeCompare(String(bv))
        : String(bv).localeCompare(String(av));
    });
  }, [rows, sortKey, asc, filter]);

  return (
    <div>
      <input
        type="text" placeholder="Filter signatures…" value={filter}
        onChange={e => setFilter(e.target.value)}
        style={{
          width: '100%', padding: 6, margin: '8px 0',
          background: 'var(--bg-tile)', border: '1px solid var(--border-subtle)',
          color: 'var(--text-primary)', borderRadius: 4, fontFamily: 'var(--font-mono)',
        }}
      />
      <table style={{ width: '100%', fontSize: 12, borderCollapse: 'collapse' }}>
        <thead>
          <tr style={{ color: 'var(--text-muted)', textAlign: 'left' }}>
            {(['path_signature', 'confirmed', 'missed', 'accuracy'] as SortKey[]).map(k => (
              <th
                key={k}
                style={{ padding: 4, cursor: 'pointer', userSelect: 'none' }}
                onClick={() => {
                  if (sortKey === k) setAsc(!asc);
                  else { setSortKey(k); setAsc(false); }
                }}
              >{k} {sortKey === k ? (asc ? '▲' : '▼') : ''}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.slice(0, 200).map(r => (
            <tr key={r.path_signature} style={{ borderTop: '1px solid var(--border-subtle)' }}>
              <td style={{ padding: 4, fontFamily: 'var(--font-mono)' }}>{r.path_signature}</td>
              <td style={{ padding: 4 }}>{r.confirmed}</td>
              <td style={{ padding: 4 }}>{r.missed}</td>
              <td style={{ padding: 4, color: r.accuracy > 0.8 ? 'var(--text-success)' : r.accuracy > 0.5 ? 'var(--text-warn)' : 'var(--text-error)' }}>
                {r.accuracy?.toFixed(3) ?? '—'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
