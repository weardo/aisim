import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import { useSessionJobStore } from '@/state/sessionJobStore';

export interface CreateSessionInput {
  scenario: string;
  ticks: number;
  coefficients?: Record<string, number | string | boolean>;
}

export interface CreateSessionOutput {
  session_id: string;
  job_id: string;
}

export function useCreateSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: CreateSessionInput): Promise<CreateSessionOutput> => {
      // Step 1: create session
      const scenarioPath = `scenarios/${input.scenario}.yaml`;
      const session = await api.post<{ session_id: string }>('/session', { scenario_path: scenarioPath });
      // Step 2: start simulate job
      const job = await api.post<{ job_id: string }>(
        `/session/${session.session_id}/simulate`,
        { duration_ticks: input.ticks },
      );
      return { session_id: session.session_id, job_id: job.job_id };
    },
    onSuccess: (result) => {
      useSessionJobStore.getState().setSessionJob(result.session_id, result.job_id);
      qc.invalidateQueries({ queryKey: ['sessions'] });
    },
  });
}
