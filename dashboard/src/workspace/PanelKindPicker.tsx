import { useWorkspaceStore, type ViewKind, type PanelId } from '@/state/workspaceStore';

const OPTIONS: Array<{ value: ViewKind; label: string }> = [
  { value: 'timeline', label: 'Timeline' },
  { value: 'network', label: 'Network' },
  { value: 'events', label: 'Events' },
  { value: 'consequences', label: 'Consequences' },
  { value: 'branches', label: 'Branches' },
  { value: 'entity', label: 'Entity' },
  { value: 'accuracy', label: 'Accuracy' },
];

interface Props { panelId: PanelId; }

export function PanelKindPicker({ panelId }: Props) {
  const panel = useWorkspaceStore(s => s.panels[panelId]);
  const setPanel = useWorkspaceStore(s => s.setPanel);
  if (!panel) return null;
  return (
    <select
      value={panel.kind}
      onChange={e => setPanel(panelId, { kind: e.target.value as ViewKind, params: {} })}
      style={{
        background: 'transparent',
        border: '1px solid var(--border-subtle)',
        color: 'var(--text-secondary)',
        padding: '2px 4px',
        fontSize: 11,
        borderRadius: 3,
        fontFamily: 'var(--font-sans)',
      }}
      onClick={e => e.stopPropagation()}
    >
      {OPTIONS.map(o => (
        <option key={o.value} value={o.value}>{o.label}</option>
      ))}
    </select>
  );
}
