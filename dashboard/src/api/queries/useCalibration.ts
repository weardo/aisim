import { useQuery } from '@tanstack/react-query';
import { api } from '../client';
import type { CalibrationStatus } from '../types';

export function useCalibrationStatus() {
  return useQuery({
    queryKey: ['calibration'],
    queryFn: () => api.get<CalibrationStatus>('/calibration/status'),
    staleTime: 30_000,
  });
}
