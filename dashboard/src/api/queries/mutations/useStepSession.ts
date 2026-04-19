import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';

export interface StepInput { ticks?: number; }

export interface StepOutput {
  from_tick: number;
  to_tick: number;
  events: Array<{ tick: number; event_type: string; event_id: number | string | null; origin: string | null }>;
  affects_added: number;
  new_affects: Array<{ event_id: number; entity_eid: number; entity_name: string | null }>;
}

export function useStepSession(sessionId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: StepInput) =>
      api.post<StepOutput>(`/session/${sessionId}/step?ticks=${input.ticks ?? 1}`),
    onSuccess: (result) => {
      // Invalidate queries that depend on tick state
      qc.invalidateQueries({ queryKey: ['session', sessionId, 'events'] });
      qc.invalidateQueries({ queryKey: ['session', sessionId, 'tick', result.to_tick] });
      qc.invalidateQueries({ queryKey: ['session', sessionId, 'tick', result.from_tick] });
      qc.invalidateQueries({ queryKey: ['session', sessionId, 'branches'] });
    },
  });
}
