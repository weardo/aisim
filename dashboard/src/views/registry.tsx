import { lazy } from 'react';
import type { ViewKind } from '@/state/workspaceStore';

export interface ViewProps { params: Record<string, unknown>; }

const TimelineView = lazy(() =>
  import('./timeline/TimelineView').then(m => ({ default: m.TimelineView })));
const NetworkView = lazy(() =>
  import('./network/NetworkView').then(m => ({ default: m.NetworkView })));
const EntityView = lazy(() =>
  import('./entity/EntityView').then(m => ({ default: m.EntityView })));
const BranchesView = lazy(() =>
  import('./branches/BranchesView').then(m => ({ default: m.BranchesView })));
const ConsequencesView = lazy(() =>
  import('./consequences/ConsequencesView').then(m => ({ default: m.ConsequencesView })));
const AccuracyView = lazy(() =>
  import('./accuracy/AccuracyView').then(m => ({ default: m.AccuracyView })));
const EventsView = lazy(() =>
  import('./events/EventsView').then(m => ({ default: m.EventsView })));

export const viewRegistry: Record<ViewKind, React.FC<ViewProps>> = {
  timeline: TimelineView,
  network: NetworkView,
  consequences: ConsequencesView,
  branches: BranchesView,
  entity: EntityView,
  accuracy: AccuracyView,
  events: EventsView,
};
