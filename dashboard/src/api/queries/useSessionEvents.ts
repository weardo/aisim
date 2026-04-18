import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Event } from '../types';

export function useSessionEvents(sessionId: string | undefined, from: number, to: number) {
  return useQuery({
    queryKey: ['session', sessionId, 'events', from, to],
    queryFn: () =>
      api.get<{ events: Event[] }>(`/sessions/${sessionId}/events?from_tick=${from}&to_tick=${to}`)
        .then(r => r.events),
    enabled: sessionId !== undefined,
    staleTime: 30_000,
  });
}
