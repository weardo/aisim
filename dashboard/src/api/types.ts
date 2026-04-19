export type SessionId = string;
export type BranchId = string;
export type JobId = string;
export type EntityId = string;

export type SessionStatus = 'queued' | 'running' | 'complete' | 'failed' | 'cancelled';

export interface Session {
  session_id: SessionId;
  scenario: string;
  scenario_path: string;
  created_at: string;
  last_touched_at: string;
  expires_at: string;
  branch_count: number;
  world_rehydrated: boolean;
  // Optional extensions for UI convenience — not from API but inferred from jobs
  status?: SessionStatus;
  current_tick?: number;
  total_ticks?: number;
  job_id?: string;
  error?: string;
}

export interface Branch {
  id: BranchId;
  name: string;
  parent_branch_id: BranchId | null;
  fork_tick: number;
  created_at: string;
  last_tick: number;
}

export interface Snapshot {
  session_id: SessionId;
  branch_id: BranchId;
  tick: number;
  entities: SnapshotEntity[];
  relationships: SnapshotRelationship[];
}

export interface SnapshotEntity {
  id: EntityId;
  name: string;
  type: string;
  domain: string;
  components: Record<string, Record<string, number | string | boolean>>;
}

export interface SnapshotRelationship {
  source: EntityId;
  target: EntityId;
  type: string;
  strength: number;
}

export interface Event {
  tick: number;
  event_id: string;
  event_type: string;
  payload: Record<string, unknown>;
  source_eid?: number | null;
  target_eid?: number | null;
  source_name?: string | null;
  target_name?: string | null;
  origin?: string | null;
}

export interface CascadeNode {
  event_id: string;
  event_type: string;
  tick: number;
  impact: number;
  domain: string;
  confidence: number;
}

export interface CascadeEdge {
  from: string;
  to: string;
  weight: number;
  rule: string;
}

export interface Cascade {
  nodes: CascadeNode[];
  edges: CascadeEdge[];
}

export interface Job {
  id: JobId;
  kind: 'run' | 'calibrate' | 'ingest';
  status: SessionStatus | 'cancelling';
  progress: number;
  session_id?: SessionId;
  started_at?: string;
  ended_at?: string;
  error?: string;
}

export interface CalibrationStatus {
  total_confirmed: number;
  total_missed: number;
  total_surprise: number;
  learned_counter_rows: number;
  top_path_signatures: {
    path_signature: string;
    confirmed: number;
    missed: number;
    accuracy: number;
  }[];
}

export interface SignatureRow {
  path_signature: string;
  confirmed: number;
  missed: number;
  accuracy: number;
}

export interface Scenario { name: string; path: string; description?: string; }
export interface Coefficient { name: string; value: number | string | boolean | null; }

export interface BaseDataSet {
  path: string;
  name: string;
  description: string;
  has_gdelt: boolean;
  entity_count: number | null;
}

export interface CustomEvent {
  tick: number;
  type: string;
  source?: string;
  target?: string;
  payload?: Record<string, unknown>;
}

export interface GdeltRange {
  start: string;  // YYYY-MM-DD
  end: string;
}

export interface ComposedSessionInput {
  base_data: string;
  duration_ticks: number;
  name?: string;
  gdelt_range?: GdeltRange | null;
  events?: CustomEvent[];
}

export interface ShortcutSessionInput {
  scenario_path: string;
}
