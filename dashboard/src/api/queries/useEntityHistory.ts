import { useQueries } from '@tanstack/react-query';
import { api } from '../client';
import type { Snapshot } from '../types';

export interface EntityHistoryPoint {
  tick: number;
  components: Record<string, Record<string, number>>;
}

export function useEntityHistory(
  sessionId: string | undefined,
  entityId: string | null,
  fromTick: number,
  toTick: number,
  step: number = 5,
) {
  const ticks: number[] = [];
  for (let t = fromTick; t <= toTick; t += step) ticks.push(t);

  const results = useQueries({
    queries: ticks.map(t => ({
      queryKey: ['session', sessionId, 'tick', t, 'entity', entityId],
      queryFn: async () => {
        const snap = await api.get<Snapshot>(`/sessions/${sessionId}/state?tick=${t}`);
        const ent = snap.entities.find(e => e.id === entityId);
        return { tick: t, components: (ent?.components as Record<string, Record<string, number>>) ?? {} };
      },
      enabled: !!sessionId && !!entityId,
      staleTime: Infinity,
    })),
  });
  return {
    data: results.every(r => r.data !== undefined) ? results.map(r => r.data!) : undefined,
    isLoading: results.some(r => r.isLoading),
    error: results.find(r => r.error)?.error,
  };
}
