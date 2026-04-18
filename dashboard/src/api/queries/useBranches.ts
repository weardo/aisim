import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Branch } from '../types';

export function useBranches(sessionId: string | undefined) {
  return useQuery({
    queryKey: ['session', sessionId, 'branches'],
    queryFn: () =>
      api.get<{ branches: Branch[] }>(`/sessions/${sessionId}/branches`).then(r => r.branches),
    enabled: !!sessionId,
  });
}
