import type { ViewKind } from '@/state/workspaceStore';
import { TimelineView } from './timeline/TimelineView';
import { NetworkView } from './network/NetworkView';
import { EntityView } from './entity/EntityView';
import { BranchesView } from './branches/BranchesView';
import { ConsequencesView } from './consequences/ConsequencesView';

interface ViewProps { params: Record<string, unknown>; }

const Placeholder = (name: string) => (props: ViewProps) =>
  <div style={{ padding: 16, color: 'var(--text-muted)' }}>{name} view ({JSON.stringify(props.params)})</div>;

export const viewRegistry: Record<ViewKind, React.FC<ViewProps>> = {
  timeline: TimelineView,
  network: NetworkView,
  consequences: ConsequencesView,
  branches: BranchesView,
  entity: EntityView,
  accuracy: Placeholder('Accuracy'),
};
