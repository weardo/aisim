import { stratify, tree, type HierarchyPointNode } from 'd3-hierarchy';
import type { Branch } from '@/api/types';

export function buildBranchTree(branches: Branch[], width: number, height: number): {
  nodes: HierarchyPointNode<Branch>[];
  links: { source: HierarchyPointNode<Branch>; target: HierarchyPointNode<Branch> }[];
} {
  if (branches.length === 0) return { nodes: [], links: [] };
  const hierarchy = stratify<Branch>()
    .id(b => b.id)
    .parentId(b => b.parent_branch_id ?? undefined)
    (branches);
  const layout = tree<Branch>().size([height - 40, width - 80]);
  const laid = layout(hierarchy);
  return {
    nodes: laid.descendants(),
    links: laid.links(),
  };
}
