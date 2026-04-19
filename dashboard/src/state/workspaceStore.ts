import { create } from 'zustand';
import type { MosaicNode } from 'react-mosaic-component';

export type ViewKind = 'timeline' | 'network' | 'consequences' | 'branches' | 'entity' | 'accuracy' | 'events';
export type PanelId = string;
export interface Panel { kind: ViewKind; params: Record<string, unknown>; }
export type Layout = MosaicNode<PanelId> | null;
export interface WorkspaceState { layout: Layout; panels: Record<PanelId, Panel>; }

interface Store extends WorkspaceState {
  dragTick: number | null;
  setWorkspace: (ws: WorkspaceState) => void;
  setLayout: (layout: Layout) => void;
  setPanel: (id: PanelId, panel: Panel) => void;
  removePanel: (id: PanelId) => void;
  setDragTick: (t: number | null) => void;
  reset: () => void;
}

export const useWorkspaceStore = create<Store>(set => ({
  layout: null,
  panels: {},
  dragTick: null,
  setWorkspace: ws => set(ws),
  setLayout: layout => set({ layout }),
  setPanel: (id, panel) => set(s => ({ panels: { ...s.panels, [id]: panel } })),
  removePanel: id => set(s => {
    const { [id]: _, ...rest } = s.panels;
    return { panels: rest };
  }),
  setDragTick: t => set({ dragTick: t }),
  reset: () => set({ layout: null, panels: {}, dragTick: null }),
}));
