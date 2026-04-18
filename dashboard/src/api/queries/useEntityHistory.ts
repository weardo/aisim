import { useQueries } from '@tanstack/react-query';
import { api } from '../client';
import type { Snapshot } from '../types';

export interface EntityHistoryPoint {
  tick: number;
  components: Record<string, Record<string, number>>;
}

const MAX_SAMPLES = 6;

export function pickTicks(fromTick: number, toTick: number): number[] {
  const span = Math.max(0, toTick - fromTick);
  if (span === 0) return [fromTick];
  const count = Math.min(MAX_SAMPLES, span + 1);
  const step = span / (count - 1);
  const ticks: number[] = [];
  for (let i = 0; i < count; i++) {
    ticks.push(Math.round(fromTick + i * step));
  }
  // Dedupe in case rounding collapses
  return Array.from(new Set(ticks));
}

export function useEntityHistory(
  sessionId: string | undefined,
  entityId: string | null,
  fromTick: number,
  toTick: number,
) {
  const ticks = pickTicks(fromTick, toTick);

  const results = useQueries({
    queries: ticks.map(t => ({
      queryKey: ['session', sessionId, 'tick', t, 'entity', entityId],
      queryFn: async () => {
        const snap = await api.get<Snapshot>(`/session/${sessionId}/state?tick=${t}`);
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
