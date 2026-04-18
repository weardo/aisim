import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { SignatureRow } from '../types';

export function useSignatures(minSamples = 5) {
  return useQuery({
    queryKey: ['calibration', 'signatures', minSamples],
    queryFn: () =>
      api.get<{ signatures: SignatureRow[] }>(`/calibration/signatures?min_samples=${minSamples}`)
        .then(r => r.signatures),
    staleTime: 30_000,
  });
}
