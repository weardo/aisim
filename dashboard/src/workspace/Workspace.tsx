import { useEffect } from 'react';
import { Mosaic } from 'react-mosaic-component';
import { useSearchParams } from 'react-router';
import 'react-mosaic-component/react-mosaic-component.css';
import '@blueprintjs/core/lib/css/blueprint.css';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { defaultLayouts } from './defaultLayouts';
import { PanelHost } from './PanelHost';
import { serializeLayout, deserializeLayout } from './LayoutSerializer';
import { AddPanelMenu } from './AddPanelMenu';
import { LayoutPresetPicker } from './LayoutPresetPicker';

export function Workspace() {
  const [searchParams, setSearchParams] = useSearchParams();
  const panelParam = searchParams.get('panel');
  const { layout, panels, setWorkspace, setLayout } = useWorkspaceStore();

  // On mount + when URL changes: pull from URL, or fall back to default.
  useEffect(() => {
    if (panelParam) {
      const ws = deserializeLayout(panelParam);
      if (ws) { setWorkspace(ws); return; }
    }
    setWorkspace(defaultLayouts.overview);
  }, [panelParam, setWorkspace]);

  // Whenever store state changes, write serialized form back to URL.
  useEffect(() => {
    if (layout === null && Object.keys(panels).length === 0) return;
    const serialized = serializeLayout({ layout, panels });
    if (serialized !== panelParam) {
      setSearchParams(prev => {
        const next = new URLSearchParams(prev);
        next.set('panel', serialized);
        return next;
      }, { replace: true });
    }
  }, [layout, panels, panelParam, setSearchParams]);

  return (
    <div className="mosaic-blueprint-theme bp5-dark" style={{ height: '100%', width: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{
        display: 'flex', gap: 8, padding: '4px 8px',
        borderBottom: '1px solid var(--border-subtle)',
        background: 'var(--bg-panel)',
        alignItems: 'center',
      }}>
        <AddPanelMenu />
        <div style={{ color: 'var(--text-muted)', fontSize: 11, fontFamily: 'var(--font-mono)' }}>·</div>
        <LayoutPresetPicker />
      </div>
      <div style={{ flex: 1, minHeight: 0 }}>
        <Mosaic<string>
          renderTile={(id, path) => <PanelHost id={id} path={path} />}
          value={layout}
          onChange={next => setLayout(next)}
        />
      </div>
    </div>
  );
}
