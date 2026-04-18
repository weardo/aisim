import { create } from 'zustand';
import type { SessionId, JobId } from '@/api/types';

interface Store {
  jobsBySession: Record<SessionId, JobId>;
  setSessionJob: (sessionId: SessionId, jobId: JobId) => void;
  getJobForSession: (sessionId: SessionId | undefined) => JobId | null;
  clear: (sessionId: SessionId) => void;
}

export const useSessionJobStore = create<Store>((set, get) => ({
  jobsBySession: {},
  setSessionJob: (sessionId, jobId) => set(s => ({
    jobsBySession: { ...s.jobsBySession, [sessionId]: jobId },
  })),
  getJobForSession: (sessionId) => {
    if (!sessionId) return null;
    return get().jobsBySession[sessionId] ?? null;
  },
  clear: (sessionId) => set(s => {
    const { [sessionId]: _, ...rest } = s.jobsBySession;
    return { jobsBySession: rest };
  }),
}));
