import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Scenario } from '../types';

export function useScenarios() {
  return useQuery({
    queryKey: ['scenarios'],
    queryFn: () => api.get<{ scenarios: Scenario[] | string[] }>('/scenarios').then(r => {
      const arr = r.scenarios;
      if (arr.length === 0) return [] as Scenario[];
      if (typeof arr[0] === 'string') {
        return (arr as string[]).map(name => ({ name, path: `scenarios/${name}.yaml` }));
      }
      return arr as Scenario[];
    }),
    staleTime: 60_000,
  });
}
