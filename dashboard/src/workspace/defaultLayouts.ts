import type { WorkspaceState } from '@/state/workspaceStore';

export const defaultLayouts: Record<string, WorkspaceState> = {
  overview: {
    layout: {
      direction: 'row',
      first: 'net',
      second: {
        direction: 'column',
        first: 'tl',
        second: { direction: 'column', first: 'evt', second: 'cons', splitPercentage: 55 },
        splitPercentage: 33,
      },
      splitPercentage: 50,
    },
    panels: {
      net: { kind: 'network', params: {} },
      tl: { kind: 'timeline', params: {} },
      evt: { kind: 'events', params: {} },
      cons: { kind: 'consequences', params: {} },
    },
  },
  analyst: {
    layout: {
      direction: 'row',
      first: 'net',
      second: {
        direction: 'column',
        first: 'ent',
        second: { direction: 'column', first: 'evt', second: 'tl', splitPercentage: 50 },
        splitPercentage: 50,
      },
      splitPercentage: 40,
    },
    panels: {
      net: { kind: 'network', params: {} },
      ent: { kind: 'entity', params: {} },
      evt: { kind: 'events', params: {} },
      tl: { kind: 'timeline', params: {} },
    },
  },
  calibration: {
    layout: { direction: 'column', first: 'acc', second: 'tl', splitPercentage: 60 },
    panels: {
      acc: { kind: 'accuracy', params: {} },
      tl: { kind: 'timeline', params: {} },
    },
  },
  liveStep: {
    layout: {
      direction: 'row',
      first: 'net',
      second: { direction: 'column', first: 'evt', second: 'cons', splitPercentage: 60 },
      splitPercentage: 50,
    },
    panels: {
      net: { kind: 'network', params: {} },
      evt: { kind: 'events', params: {} },
      cons: { kind: 'consequences', params: {} },
    },
  },
  empty: { layout: null, panels: {} },
};
