import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Session } from '../types';

export function useSession(sessionId: string | undefined) {
  return useQuery({
    queryKey: ['session', sessionId],
    queryFn: () => api.get<Session>(`/sessions/${sessionId}`),
    enabled: sessionId !== undefined,
  });
}
