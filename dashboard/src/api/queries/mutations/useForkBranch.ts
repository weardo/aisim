import { useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { Branch } from '@/api/types';

export function useForkBranch(sessionId: string | undefined) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (input: { fromTick: number; name?: string }) =>
      api.post<Branch>(`/sessions/${sessionId}/branches`, input),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['session', sessionId, 'branches'] }),
  });
}
