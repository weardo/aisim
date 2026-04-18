import { useQuery, keepPreviousData } from '@tanstack/react-query';
import { api } from '../client';
import type { Snapshot } from '../types';

export function useTickSnapshot(sessionId: string | undefined, tick: number | undefined) {
  return useQuery({
    queryKey: ['session', sessionId, 'tick', tick],
    queryFn: () => api.get<Snapshot>(`/sessions/${sessionId}/state?tick=${tick}`),
    enabled: sessionId !== undefined && tick !== undefined,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}
