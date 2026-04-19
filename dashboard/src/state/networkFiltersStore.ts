import { create } from 'zustand';
import { RELATIONSHIP_DEFAULT_VISIBLE } from '@/views/network/buildGraph';

interface Store {
  visibleTypes: Record<string, boolean>;
  setVisible: (type: string, visible: boolean) => void;
  enableAll: () => void;
  disableAll: () => void;
  reset: () => void;
}

export const useNetworkFiltersStore = create<Store>(set => ({
  visibleTypes: { ...RELATIONSHIP_DEFAULT_VISIBLE },
  setVisible: (type, visible) => set(s => ({
    visibleTypes: { ...s.visibleTypes, [type]: visible },
  })),
  enableAll: () => set(s => ({
    visibleTypes: Object.fromEntries(
      Object.keys(s.visibleTypes).map(k => [k, true]),
    ),
  })),
  disableAll: () => set(s => ({
    visibleTypes: Object.fromEntries(
      Object.keys(s.visibleTypes).map(k => [k, false]),
    ),
  })),
  reset: () => set({ visibleTypes: { ...RELATIONSHIP_DEFAULT_VISIBLE } }),
}));
