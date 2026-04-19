import { useState, useRef, useEffect } from 'react';
import { useWorkspaceStore, type ViewKind, type PanelId } from '@/state/workspaceStore';
import type { MosaicNode } from 'react-mosaic-component';

const VIEW_KINDS: Array<{ kind: ViewKind; label: string }> = [
  { kind: 'timeline', label: 'Timeline' },
  { kind: 'network', label: 'Network' },
  { kind: 'events', label: 'Events' },
  { kind: 'consequences', label: 'Consequences' },
  { kind: 'branches', label: 'Branches' },
  { kind: 'entity', label: 'Entity' },
  { kind: 'accuracy', label: 'Accuracy' },
];

function genId(kind: ViewKind, existing: Record<string, unknown>): string {
  let i = 1;
  while (existing[`${kind}-${i}`]) i += 1;
  return `${kind}-${i}`;
}

/**
 * Append a new tile to the current layout as the right-most/lower split.
 */
function appendTile(layout: MosaicNode<PanelId> | null, newId: PanelId): MosaicNode<PanelId> {
  if (layout === null) return newId;
  return { direction: 'row', first: layout, second: newId, splitPercentage: 75 };
}

export function AddPanelMenu() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const panels = useWorkspaceStore(s => s.panels);
  const layout = useWorkspaceStore(s => s.layout);
  const setWorkspace = useWorkspaceStore(s => s.setWorkspace);

  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener('mousedown', onClick);
    return () => window.removeEventListener('mousedown', onClick);
  }, [open]);

  const add = (kind: ViewKind) => {
    const id = genId(kind, panels);
    setWorkspace({
      layout: appendTile(layout, id),
      panels: { ...panels, [id]: { kind, params: {} } },
    });
    setOpen(false);
  };

  return (
    <div ref={ref} style={{ position: 'relative' }}>
      <button
        type="button"
        onClick={() => setOpen(v => !v)}
        style={{
          background: 'var(--bg-tile)',
          color: 'var(--text-primary)',
          border: '1px solid var(--border-subtle)',
          padding: '4px 10px',
          borderRadius: 4,
          fontSize: 12,
          cursor: 'pointer',
        }}
      >
        + Add panel
      </button>
      {open && (
        <div
          style={{
            position: 'absolute',
            top: '100%', left: 0, marginTop: 4,
            background: 'var(--bg-panel)',
            border: '1px solid var(--border-subtle)',
            borderRadius: 4,
            boxShadow: '0 8px 16px rgba(0,0,0,0.4)',
            minWidth: 160, zIndex: 50,
          }}
        >
          {VIEW_KINDS.map(v => (
            <button
              type="button"
              key={v.kind}
              onClick={() => add(v.kind)}
              style={{
                display: 'block', width: '100%', textAlign: 'left',
                background: 'transparent', border: 0,
                color: 'var(--text-primary)',
                padding: '6px 12px', fontSize: 12,
                cursor: 'pointer',
              }}
              onMouseEnter={e => (e.currentTarget.style.background = 'var(--bg-hover)')}
              onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
            >
              {v.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
