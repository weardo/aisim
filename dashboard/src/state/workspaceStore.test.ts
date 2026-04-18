import { describe, it, expect, beforeEach } from 'vitest';
import { useWorkspaceStore } from './workspaceStore';

describe('workspaceStore', () => {
  beforeEach(() => useWorkspaceStore.getState().reset());

  it('starts empty', () => {
    const s = useWorkspaceStore.getState();
    expect(s.layout).toBeNull();
    expect(s.panels).toEqual({});
  });

  it('setWorkspace replaces both layout and panels atomically', () => {
    useWorkspaceStore.getState().setWorkspace({
      layout: 'p1',
      panels: { p1: { kind: 'timeline', params: {} } },
    });
    const s = useWorkspaceStore.getState();
    expect(s.layout).toBe('p1');
    expect(s.panels.p1.kind).toBe('timeline');
  });

  it('setDragTick updates ephemeral tick', () => {
    useWorkspaceStore.getState().setDragTick(42);
    expect(useWorkspaceStore.getState().dragTick).toBe(42);
    useWorkspaceStore.getState().setDragTick(null);
    expect(useWorkspaceStore.getState().dragTick).toBeNull();
  });
});
