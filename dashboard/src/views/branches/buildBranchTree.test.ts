import { describe, it, expect } from 'vitest';
import { buildBranchTree } from './buildBranchTree';
import type { Branch } from '@/api/types';

const main: Branch = { id: 'br_main', name: 'main', parent_branch_id: null, fork_tick: 0, created_at: '', last_tick: 100 };
const fork: Branch = { id: 'br_1', name: 'fork-1', parent_branch_id: 'br_main', fork_tick: 50, created_at: '', last_tick: 80 };

describe('buildBranchTree', () => {
  it('handles a single-branch session', () => {
    const { nodes, links } = buildBranchTree([main], 400, 200);
    expect(nodes).toHaveLength(1);
    expect(links).toHaveLength(0);
  });
  it('produces one link per parent-child pair', () => {
    const { nodes, links } = buildBranchTree([main, fork], 400, 200);
    expect(nodes).toHaveLength(2);
    expect(links).toHaveLength(1);
  });
  it('returns empty for no branches', () => {
    const { nodes, links } = buildBranchTree([], 400, 200);
    expect(nodes).toEqual([]);
    expect(links).toEqual([]);
  });
});
