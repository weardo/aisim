import { useEffect } from 'react';
import { Mosaic } from 'react-mosaic-component';
import 'react-mosaic-component/react-mosaic-component.css';
import '@blueprintjs/core/lib/css/blueprint.css';
import { useWorkspaceStore } from '@/state/workspaceStore';
import { defaultLayouts } from './defaultLayouts';
import { PanelHost } from './PanelHost';

export function Workspace() {
  const { layout, setWorkspace, setLayout } = useWorkspaceStore();
  useEffect(() => {
    if (layout === null) setWorkspace(defaultLayouts.overview);
  }, [layout, setWorkspace]);
  return (
    <div className="mosaic-blueprint-theme bp5-dark" style={{ height: '100%', width: '100%' }}>
      <Mosaic<string>
        renderTile={(id, path) => <PanelHost id={id} path={path} />}
        value={layout}
        onChange={next => setLayout(next)}
      />
    </div>
  );
}
