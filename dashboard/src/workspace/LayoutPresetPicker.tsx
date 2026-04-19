import { useWorkspaceStore } from '@/state/workspaceStore';
import { defaultLayouts } from './defaultLayouts';

export function LayoutPresetPicker() {
  const setWorkspace = useWorkspaceStore(s => s.setWorkspace);
  return (
    <select
      onChange={e => setWorkspace(defaultLayouts[e.target.value])}
      defaultValue="overview"
      style={{
        background: 'var(--bg-tile)', color: 'var(--text-primary)',
        border: '1px solid var(--border-subtle)', padding: '4px 8px', borderRadius: 4,
        fontSize: 12,
      }}
    >
      <option value="overview">Overview</option>
      <option value="analyst">Analyst</option>
      <option value="calibration">Calibration</option>
      <option value="liveStep">Live Step</option>
      <option value="empty">Empty</option>
    </select>
  );
}
