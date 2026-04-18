import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Session } from '../types';

export function useSessions() {
  return useQuery({
    queryKey: ['sessions'],
    queryFn: () => api.get<{ sessions: Session[] }>('/sessions').then(r => r.sessions),
  });
}
