import { MosaicWindow } from 'react-mosaic-component';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { viewRegistry } from '@/views/registry';
import { ErrorBoundary, PanelLevelFallback } from '@/components/ErrorBoundary';

interface Props { path: unknown[]; id: string; }

export function PanelHost({ path, id }: Props) {
  const panel = useWorkspaceStore(s => s.panels[id]);
  if (!panel) {
    return (
      <MosaicWindow<string> path={path} title="Empty">
        <div style={{ padding: 16, color: 'var(--text-muted)' }}>No panel</div>
      </MosaicWindow>
    );
  }
  const View = viewRegistry[panel.kind];
  return (
    <MosaicWindow<string> path={path} title={panel.kind}>
      <ErrorBoundary fallback={PanelLevelFallback}>
        <View params={panel.params} />
      </ErrorBoundary>
    </MosaicWindow>
  );
}
