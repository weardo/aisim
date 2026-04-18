import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Cascade } from '../types';

export function useCascade(sessionId: string | undefined, eventId: string | null, tick: number) {
  return useQuery({
    queryKey: ['session', sessionId, 'tick', tick, 'consequences', eventId],
    queryFn: () =>
      api.get<Cascade>(
        `/sessions/${sessionId}/consequences?event_id=${eventId}&tick=${tick}`,
      ),
    enabled: !!sessionId && !!eventId,
    staleTime: Infinity,
  });
}
