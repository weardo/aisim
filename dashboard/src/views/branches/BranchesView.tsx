import { useParams, useNavigate } from 'react-router';
import { useBranches } from '@/api/queries/useBranches';
import { buildBranchTree } from './buildBranchTree';
import { tokens } from '@/app/theme';

interface ViewProps { params: Record<string, unknown>; }

const WIDTH = 400;
const HEIGHT = 300;

export function BranchesView(_: ViewProps) {
  const { sessionId, branchId } = useParams<{ sessionId?: string; branchId?: string }>();
  const navigate = useNavigate();
  const { data: branches } = useBranches(sessionId);
  if (!branches) return <div style={{ padding: 16 }}>Loading branches…</div>;
  const { nodes, links } = buildBranchTree(branches, WIDTH, HEIGHT);
  return (
    <svg width={WIDTH} height={HEIGHT} style={{ display: 'block', margin: 16 }}>
      {links.map((l, i) => (
        <line
          key={i}
          x1={l.source.y + 40} y1={l.source.x + 20}
          x2={l.target.y + 40} y2={l.target.x + 20}
          stroke={tokens.border.strong} strokeWidth={1.5}
        />
      ))}
      {nodes.map(n => (
        <g
          key={n.data.id}
          transform={`translate(${n.y + 40}, ${n.x + 20})`}
          style={{ cursor: 'pointer' }}
          onClick={() => navigate(`/s/${sessionId}/b/${n.data.id}/t/${n.data.last_tick}`)}
        >
          <circle r={6} fill={branchId === n.data.id ? tokens.text.accent : tokens.text.secondary} />
          <text dx={10} dy={4} fill={tokens.text.primary} fontSize={12}>{n.data.name}</text>
        </g>
      ))}
    </svg>
  );
}
