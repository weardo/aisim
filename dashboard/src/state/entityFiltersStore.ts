import { create } from 'zustand';

// Default visibility — nations + major groupings ON, niche types OFF
const DEFAULT_VISIBLE: Record<string, boolean> = {
  nation: true,
  corporation: true,
  alliance: true,
  organization: true,
  state: true,
  lobby: false,
  ngo: false,
};

interface Store {
  visibleTypes: Record<string, boolean>;
  setVisible: (type: string, visible: boolean) => void;
  enableAll: () => void;
  disableAll: () => void;
  reset: () => void;
}

export const useEntityFiltersStore = create<Store>(set => ({
  visibleTypes: { ...DEFAULT_VISIBLE },
  setVisible: (type, visible) => set(s => ({
    visibleTypes: { ...s.visibleTypes, [type]: visible },
  })),
  enableAll: () => set(s => ({
    visibleTypes: Object.fromEntries(Object.keys(s.visibleTypes).map(k => [k, true])),
  })),
  disableAll: () => set(s => ({
    visibleTypes: Object.fromEntries(Object.keys(s.visibleTypes).map(k => [k, false])),
  })),
  reset: () => set({ visibleTypes: { ...DEFAULT_VISIBLE } }),
}));

export { DEFAULT_VISIBLE as ENTITY_DEFAULT_VISIBLE };
