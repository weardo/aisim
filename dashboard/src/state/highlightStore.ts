import { create } from 'zustand';

export interface Highlight { eid: string; until: number; /* epoch ms */ }

interface Store {
  highlighted: Record<string, Highlight>;
  highlight: (eids: string[], durationMs?: number) => void;
  clear: () => void;
  isActive: (eid: string) => boolean;
}

export const useHighlightStore = create<Store>((set, get) => ({
  highlighted: {},
  highlight: (eids, durationMs = 3000) => {
    const until = Date.now() + durationMs;
    set(s => {
      const next = { ...s.highlighted };
      for (const eid of eids) next[eid] = { eid, until };
      return { highlighted: next };
    });
    setTimeout(() => {
      const now = Date.now();
      set(s => ({
        highlighted: Object.fromEntries(
          Object.entries(s.highlighted).filter(([_, h]) => h.until > now),
        ),
      }));
    }, durationMs + 100);
  },
  clear: () => set({ highlighted: {} }),
  isActive: (eid) => {
    const h = get().highlighted[eid];
    return !!h && h.until > Date.now();
  },
}));
