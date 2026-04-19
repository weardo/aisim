import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { ComposedSessionInput } from '@/api/types';

export interface SaveScenarioInput extends ComposedSessionInput {
  filename: string;
}

export interface SaveScenarioOutput {
  path: string;
  name: string;
}

export function useSaveScenario() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: SaveScenarioInput) =>
      api.post<SaveScenarioOutput>('/scenario', input),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['scenarios'] });
    },
  });
}
