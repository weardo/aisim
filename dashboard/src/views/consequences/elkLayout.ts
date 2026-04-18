import ELK from 'elkjs';
import type Graph from 'graphology';

const elk = new ELK();

export async function layoutWithElk(graph: Graph, timeoutMs = 5000): Promise<void> {
  const nodes = graph.nodes().map(id => ({
    id,
    width: (graph.getNodeAttribute(id, 'size') as number) * 2 + 40,
    height: 30,
  }));
  const edges = graph.edges().map(id => {
    const [s, t] = graph.extremities(id);
    return { id, sources: [s], targets: [t] };
  });
  const input = {
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'DOWN',
      'elk.layered.spacing.nodeNodeBetweenLayers': '60',
      'elk.spacing.nodeNode': '40',
    },
    children: nodes, edges,
  };
  const result = await withTimeout(elk.layout(input), timeoutMs);
  for (const n of result.children ?? []) {
    graph.setNodeAttribute(n.id, 'x', n.x ?? 0);
    graph.setNodeAttribute(n.id, 'y', -(n.y ?? 0));
  }
}

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return Promise.race([
    p,
    new Promise<T>((_, reject) => setTimeout(() => reject(new Error('ELK timeout')), ms)),
  ]);
}
