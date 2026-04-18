import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Event } from '../types';

export function useEntityEvents(sessionId: string | undefined, entityId: string | null, to: number) {
  return useQuery({
    queryKey: ['session', sessionId, 'events', 'entity', entityId, to],
    queryFn: () =>
      api.get<{ events: Event[] }>(`/sessions/${sessionId}/events?from_tick=0&to_tick=${to}`)
        .then(r => r.events.filter(e => {
          const p = e.payload;
          if (typeof p === 'object' && p !== null) {
            const involved = (p as Record<string, unknown>).entities;
            if (Array.isArray(involved)) return involved.includes(entityId);
          }
          return false;
        })),
    enabled: !!sessionId && !!entityId,
  });
}
