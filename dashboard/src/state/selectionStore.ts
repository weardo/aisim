import { create } from 'zustand';

interface Store {
  hoverEntity: string | null;
  setHoverEntity: (id: string | null) => void;
}

export const useSelectionStore = create<Store>(set => ({
  hoverEntity: null,
  setHoverEntity: id => set({ hoverEntity: id }),
}));
