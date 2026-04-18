import ReactECharts from 'echarts-for-react';
import { useSignatures } from '@/api/queries/useSignatures';
import { buildHeatmapOption } from './buildHeatmapOption';
import { SignatureTable } from './SignatureTable';

interface ViewProps { params: Record<string, unknown>; }

export function AccuracyView(_: ViewProps) {
  const { data: sigs, isLoading } = useSignatures();
  if (isLoading || !sigs) return <div style={{ padding: 16 }}>Loading calibration data…</div>;
  if (sigs.length === 0) {
    return <div style={{ padding: 16, color: 'var(--text-muted)' }}>
      Calibration hasn't run yet. Run a session to accumulate signatures.
    </div>;
  }
  return (
    <div style={{ padding: 8, height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ flex: 1, minHeight: 240 }}>
        <ReactECharts option={buildHeatmapOption(sigs)} style={{ height: '100%', width: '100%' }} />
      </div>
      <div style={{ flex: 1, overflow: 'auto' }}>
        <SignatureTable rows={sigs} />
      </div>
    </div>
  );
}
