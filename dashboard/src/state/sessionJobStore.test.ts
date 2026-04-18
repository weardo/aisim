import { describe, it, expect, beforeEach } from 'vitest';
import { useSessionJobStore } from './sessionJobStore';

describe('sessionJobStore', () => {
  beforeEach(() => {
    useSessionJobStore.setState({ jobsBySession: {} });
  });

  it('stores a session→job mapping', () => {
    useSessionJobStore.getState().setSessionJob('ses_1', 'job_a');
    expect(useSessionJobStore.getState().getJobForSession('ses_1')).toBe('job_a');
  });

  it('returns null for undefined sessionId', () => {
    expect(useSessionJobStore.getState().getJobForSession(undefined)).toBeNull();
  });

  it('returns null for unknown session', () => {
    expect(useSessionJobStore.getState().getJobForSession('no-such')).toBeNull();
  });

  it('clears a session binding', () => {
    useSessionJobStore.getState().setSessionJob('ses_1', 'job_a');
    useSessionJobStore.getState().clear('ses_1');
    expect(useSessionJobStore.getState().getJobForSession('ses_1')).toBeNull();
  });
});
