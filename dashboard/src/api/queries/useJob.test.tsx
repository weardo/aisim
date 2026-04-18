import { describe, it, expect } from 'vitest';
import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { http, HttpResponse } from 'msw';
import { mswServer } from '../../../tests/setup';
import { useJob } from './useJob';

describe('useJob', () => {
  it('fetches job status', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>;

    const { result } = renderHook(() => useJob('job_abc'), { wrapper });
    await waitFor(() => expect(result.current.data?.status).toBe('complete'));
  });

  it('does not fetch when jobId is null', () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>;

    const { result } = renderHook(() => useJob(null), { wrapper });
    expect(result.current.fetchStatus).toBe('idle');
  });

  it('polls while running', async () => {
    let hits = 0;
    mswServer.use(
      http.get('/api/jobs/:id', () => {
        hits++;
        return HttpResponse.json({
          id: 'j1', kind: 'run',
          status: hits >= 3 ? 'complete' : 'running',
          progress: hits / 3,
        });
      }),
    );
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    const wrapper = ({ children }: { children: React.ReactNode }) =>
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>;

    const { result } = renderHook(() => useJob('j1'), { wrapper });
    await waitFor(() => expect(result.current.data?.status).toBe('complete'), { timeout: 5000 });
    expect(hits).toBeGreaterThanOrEqual(3);
  });
});
