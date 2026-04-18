import type { ViewKind } from '@/state/workspaceStore';

interface ViewProps { params: Record<string, unknown>; }

const Placeholder = (name: string) => (props: ViewProps) =>
  <div style={{ padding: 16, color: 'var(--text-muted)' }}>{name} view ({JSON.stringify(props.params)})</div>;

export const viewRegistry: Record<ViewKind, React.FC<ViewProps>> = {
  timeline: Placeholder('Timeline'),
  network: Placeholder('Network'),
  consequences: Placeholder('Consequences'),
  branches: Placeholder('Branches'),
  entity: Placeholder('Entity'),
  accuracy: Placeholder('Accuracy'),
};
