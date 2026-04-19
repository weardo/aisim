import { Suspense } from 'react';
import { MosaicWindow } from 'react-mosaic-component';
import type { MosaicBranch } from 'react-mosaic-component';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { viewRegistry } from '@/views/registry';
import { ErrorBoundary, PanelLevelFallback } from '@/components/ErrorBoundary';
import { PanelKindPicker } from './PanelKindPicker';

interface Props { path: MosaicBranch[]; id: string; }

function removeFromLayout(
  layout: unknown,
  target: string,
): unknown {
  if (layout === target) return null;
  if (!layout || typeof layout !== 'object') return layout;
  const l = layout as { first?: unknown; second?: unknown; direction?: string; splitPercentage?: number };
  if (!('first' in l) || !('second' in l)) return layout;
  const first = removeFromLayout(l.first, target);
  const second = removeFromLayout(l.second, target);
  if (first === null && second === null) return null;
  if (first === null) return second;
  if (second === null) return first;
  return { ...l, first, second };
}

export function PanelHost({ path, id }: Props) {
  const panel = useWorkspaceStore(s => s.panels[id]);
  const removePanel = useWorkspaceStore(s => s.removePanel);
  const layout = useWorkspaceStore(s => s.layout);
  const setWorkspace = useWorkspaceStore(s => s.setWorkspace);
  const panels = useWorkspaceStore(s => s.panels);

  const close = () => {
    const newLayout = removeFromLayout(layout, id);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    setWorkspace({ layout: newLayout as any, panels: Object.fromEntries(Object.entries(panels).filter(([k]) => k !== id)) });
    removePanel(id);
  };

  if (!panel) {
    return (
      <MosaicWindow<string> path={path} title="Empty" toolbarControls={<span />}>
        <div style={{ padding: 16, color: 'var(--text-muted)' }}>No panel</div>
      </MosaicWindow>
    );
  }
  const View = viewRegistry[panel.kind];
  const controls = (
    <div style={{ display: 'flex', gap: 4, alignItems: 'center', paddingRight: 4 }}>
      <PanelKindPicker panelId={id} />
      <button
        type="button"
        onClick={close}
        title="Close panel"
        style={{
          background: 'transparent', border: 0,
          color: 'var(--text-muted)',
          padding: '2px 6px', fontSize: 14,
          cursor: 'pointer', lineHeight: 1,
        }}
        onMouseEnter={e => (e.currentTarget.style.color = 'var(--text-error)')}
        onMouseLeave={e => (e.currentTarget.style.color = 'var(--text-muted)')}
      >×</button>
    </div>
  );
  return (
    <MosaicWindow<string> path={path} title={panel.kind} toolbarControls={controls}>
      <ErrorBoundary fallback={PanelLevelFallback}>
        <Suspense fallback={<div style={{ padding: 16, color: 'var(--text-muted)' }}>Loading view…</div>}>
          <View params={panel.params} />
        </Suspense>
      </ErrorBoundary>
    </MosaicWindow>
  );
}
