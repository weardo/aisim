import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { Job } from '../types';

export function useJob(jobId: string | null) {
  return useQuery({
    queryKey: ['job', jobId],
    queryFn: () => api.get<Job>(`/jobs/${jobId}`),
    enabled: !!jobId,
    refetchInterval: q => {
      const status = q.state.data?.status;
      return status === 'running' || status === 'queued' || status === 'cancelling' ? 1000 : false;
    },
  });
}
