import { http, HttpResponse, type HttpHandler } from 'msw';
import type { Job, Session } from '@/api/types';

const BASE = '/api';

export const scenarios = {
  happyBaseline: [] as HttpHandler[],

  emptyDashboard: [
    http.get(`${BASE}/sessions`, () => HttpResponse.json({ sessions: [] })),
  ],

  runningSession: [
    http.get(`${BASE}/session/:id`, ({ params }) => HttpResponse.json<Session>({
      session_id: params.id as string,
      scenario: 'baseline',
      scenario_path: 'scenarios/baseline.yaml',
      created_at: '2026-04-18T10:00:00Z',
      last_touched_at: '2026-04-18T10:01:00Z',
      expires_at: '2026-04-19T10:00:00Z',
      branch_count: 1,
      world_rehydrated: true,
      status: 'running',
      current_tick: 200,
      total_ticks: 1000,
    })),
    http.get(`${BASE}/job/:id`, ({ params }) => HttpResponse.json<Job>({
      id: params.id as string, kind: 'run', status: 'running',
      progress: 0.2, session_id: 'ses_a5c3',
    })),
  ],

  failedSession: [
    http.get(`${BASE}/session/:id`, ({ params }) => HttpResponse.json<Session>({
      session_id: params.id as string,
      scenario: 'baseline',
      scenario_path: 'scenarios/baseline.yaml',
      created_at: '2026-04-18T10:00:00Z',
      last_touched_at: '2026-04-18T10:01:00Z',
      expires_at: '2026-04-19T10:00:00Z',
      branch_count: 1,
      world_rehydrated: false,
      status: 'failed',
      current_tick: 47,
      total_ticks: 100,
      error: 'RulesEngine: rule X threw KeyError on entity Y',
    })),
  ],

  apiDown: [
    http.all(`${BASE}/*`, () => HttpResponse.error()),
  ],

  denseGraph: [
    http.get(`${BASE}/sessions/:id/state`, () => HttpResponse.json({
      session_id: 'ses_dense', branch_id: 'br_main', tick: 0,
      entities: Array.from({ length: 1200 }, (_, i) => ({
        id: `ent_${i}`, name: `E${i}`, type: 'node', domain: 'geopolitics',
        components: {},
      })),
      relationships: [],
    })),
  ],
};

export type ScenarioKey = keyof typeof scenarios;
