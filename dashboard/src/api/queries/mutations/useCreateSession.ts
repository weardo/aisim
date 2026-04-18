import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';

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
    mutationFn: (input: CreateSessionInput) =>
      api.post<CreateSessionOutput>('/sessions', input),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sessions'] }),
  });
}
