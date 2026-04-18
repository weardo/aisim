import type { ViewKind } from '@/state/workspaceStore';
import { TimelineView } from './timeline/TimelineView';
import { NetworkView } from './network/NetworkView';
import { EntityView } from './entity/EntityView';
import { BranchesView } from './branches/BranchesView';
import { ConsequencesView } from './consequences/ConsequencesView';
import { AccuracyView } from './accuracy/AccuracyView';

interface ViewProps { params: Record<string, unknown>; }

export const viewRegistry: Record<ViewKind, React.FC<ViewProps>> = {
  timeline: TimelineView,
  network: NetworkView,
  consequences: ConsequencesView,
  branches: BranchesView,
  entity: EntityView,
  accuracy: AccuracyView,
};
