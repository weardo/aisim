import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import { useSessionJobStore } from '@/state/sessionJobStore';
import type { ComposedSessionInput, ShortcutSessionInput } from '@/api/types';

type CreateSessionBody = ShortcutSessionInput | ComposedSessionInput;

export interface CreateSessionOutput {
  session_id: string;
  job_id: string;
}

export function useCreateSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: CreateSessionBody): Promise<CreateSessionOutput> => {
      // Step 1: create session
      const session = await api.post<{ session_id: string }>('/session', input);
      // Step 2: start simulate job. duration_ticks may come from composed input
      // or be the implicit duration of the scenario YAML; either way we pass
      // the user's input if they specified one, otherwise omit and let the
      // server use scenario.duration_ticks.
      const ticks = 'duration_ticks' in input ? input.duration_ticks : undefined;
      const job = await api.post<{ job_id: string }>(
        `/session/${session.session_id}/simulate`,
        ticks !== undefined ? { duration_ticks: ticks } : {},
      );
      return { session_id: session.session_id, job_id: job.job_id };
    },
    onSuccess: (result) => {
      useSessionJobStore.getState().setSessionJob(result.session_id, result.job_id);
      qc.invalidateQueries({ queryKey: ['sessions'] });
    },
  });
}
