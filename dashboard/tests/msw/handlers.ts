import { http, HttpResponse } from 'msw';
import type {
  Session, Branch, Snapshot, Job, CalibrationStatus, SignatureRow,
  Scenario, Coefficient, Event, Cascade, BaseDataSet,
} from '@/api/types';

const BASE = '/api';

const scenarios: Scenario[] = [
  { name: 'baseline', path: 'scenarios/baseline.yaml' },
  { name: 'taiwan-2027', path: 'scenarios/taiwan-2027.yaml' },
  { name: 'trade-war', path: 'scenarios/trade-war.yaml' },
];

const nations = ['United States', 'China', 'Russia', 'India', 'Germany'];

const coefficients: Coefficient[] = [
  { name: 'gdp_growth_base', value: 0.025 },
  { name: 'trade_elasticity', value: 1.2 },
];

const sessionBase: Session = {
  session_id: 'ses_a5c3',
  scenario: 'baseline',
  scenario_path: 'scenarios/baseline.yaml',
  created_at: '2026-04-18T10:00:00Z',
  last_touched_at: '2026-04-18T10:01:00Z',
  expires_at: '2026-04-19T10:00:00Z',
  branch_count: 1,
  world_rehydrated: true,
};

const branchMain: Branch = {
  id: 'br_main',
  name: 'main',
  parent_branch_id: null,
  fork_tick: 0,
  created_at: '2026-04-18T10:00:00Z',
  last_tick: 100,
};

export function makeSnapshot(sessionId: string, branchId: string, tick: number): Snapshot {
  return {
    session_id: sessionId,
    branch_id: branchId,
    tick,
    entities: nations.map((name, i) => ({
      id: `ent_${i}`,
      name,
      type: 'nation',
      domain: 'geopolitics',
      components: {
        Economy: { gdp: 20_000 + i * 1000 + tick * 10 },
        Military: { readiness: 0.7 + i * 0.02 },
      },
    })),
    relationships: [
      { source: 'ent_0', target: 'ent_3', type: 'alliance', strength: 0.8 },
      { source: 'ent_0', target: 'ent_1', type: 'trade', strength: 0.6 },
      { source: 'ent_2', target: 'ent_1', type: 'conflict', strength: 0.4 },
    ],
  };
}

const baseDataSets: BaseDataSet[] = [
  { path: 'data/world_2026', name: 'world_2026', description: 'Default world state 2026', has_gdelt: true, entity_count: 195 },
  { path: 'data/world_2020', name: 'world_2020', description: 'World state 2020', has_gdelt: true, entity_count: 195 },
];

export const defaultHandlers = [
  http.get(`${BASE}/scenarios`, () => HttpResponse.json({ scenarios })),
  http.get(`${BASE}/base-data`, () => HttpResponse.json({ base_data: baseDataSets })),
  http.post(`${BASE}/scenario`, async () => HttpResponse.json({ path: 'scenarios/saved.yaml', name: 'saved' })),
  http.get(`${BASE}/nations`, () => HttpResponse.json({ nations })),
  http.get(`${BASE}/coefficients`, () => HttpResponse.json({ coefficients })),
  http.get(`${BASE}/rules`, () => HttpResponse.json({ rules: [] })),
  http.get(`${BASE}/calibration/status`, () => HttpResponse.json<CalibrationStatus>({
    total_confirmed: 120, total_missed: 30, total_surprise: 0,
    learned_counter_rows: 50,
    top_path_signatures: [
      { path_signature: 'econ:trade:usa', confirmed: 10, missed: 2, accuracy: 0.83 },
      { path_signature: 'mil:alliance:nato', confirmed: 15, missed: 5, accuracy: 0.75 },
    ],
  })),
  http.get(`${BASE}/calibration/signatures`, () => HttpResponse.json<{ signatures: SignatureRow[] }>({
    signatures: [
      { path_signature: 'econ:trade:usa', confirmed: 10, missed: 2, accuracy: 0.83 },
      { path_signature: 'mil:alliance:nato', confirmed: 15, missed: 5, accuracy: 0.75 },
    ],
  })),
  // Collection — plural
  http.get(`${BASE}/sessions`, () => HttpResponse.json({ sessions: [sessionBase] })),
  // Instance — singular
  http.get(`${BASE}/session/:id`, ({ params }) =>
    HttpResponse.json({ ...sessionBase, session_id: params.id as string })),
  http.post(`${BASE}/session`, async () => {
    return HttpResponse.json({ session_id: 'ses_new' });
  }),
  http.post(`${BASE}/session/:id/simulate`, () => {
    return HttpResponse.json({ job_id: 'job_mock' });
  }),
  // Branches — singular base path
  http.get(`${BASE}/session/:id/branches`, () => HttpResponse.json({ branches: [branchMain] })),
  http.post(`${BASE}/session/:id/branch`, () => HttpResponse.json<Branch>({
    id: 'br_new', name: 'fork-1', parent_branch_id: 'br_main',
    fork_tick: 50, created_at: new Date().toISOString(), last_tick: 50,
  })),
  // State / events on sessions (plural convention per spec)
  http.get(`${BASE}/sessions/:id/state`, ({ request, params }) => {
    const url = new URL(request.url);
    const tick = Number(url.searchParams.get('tick') ?? 0);
    return HttpResponse.json(makeSnapshot(params.id as string, 'br_main', tick));
  }),
  http.get(`${BASE}/sessions/:id/events`, ({ request }) => {
    const url = new URL(request.url);
    const from = Number(url.searchParams.get('from_tick') ?? 0);
    const to = Number(url.searchParams.get('to_tick') ?? 100);
    const events: Event[] = [];
    for (let t = from; t <= to; t += 5) {
      events.push({ tick: t, event_id: `e_${t}`, event_type: 'TradeDeal', payload: {} });
    }
    return HttpResponse.json({ events });
  }),
  http.get(`${BASE}/sessions/:id/consequences`, () => HttpResponse.json<Cascade>({
    nodes: [
      { event_id: 'e_5', event_type: 'TradeDeal', tick: 5, impact: 0.6, domain: 'economy', confidence: 0.9 },
      { event_id: 'e_10', event_type: 'PriceShift', tick: 10, impact: 0.4, domain: 'economy', confidence: 0.7 },
    ],
    edges: [{ from: 'e_5', to: 'e_10', weight: 0.5, rule: 'rule:trade-propagation' }],
  })),
  // Jobs — singular for GET, plural for cancel (per spec asymmetry)
  http.get(`${BASE}/job/:id`, ({ params }) => HttpResponse.json<Job>({
    id: params.id as string, kind: 'run', status: 'complete',
    progress: 1, session_id: 'ses_a5c3',
  })),
  http.post(`${BASE}/jobs/:id/cancel`, ({ params }) => HttpResponse.json<Job>({
    id: params.id as string, kind: 'run', status: 'cancelled', progress: 0.5,
  })),
];
