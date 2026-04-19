import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { BaseDataSet } from '../types';

export function useBaseData() {
  return useQuery({
    queryKey: ['base-data'],
    queryFn: () =>
      api.get<{ base_data: BaseDataSet[] }>('/base-data').then(r => r.base_data),
    staleTime: 60_000,
  });
}
