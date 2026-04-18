import { Component, type ReactNode } from 'react';

interface Props { children: ReactNode; fallback: (err: Error) => ReactNode; }
interface State { err: Error | null; }

export class ErrorBoundary extends Component<Props, State> {
  state: State = { err: null };
  static getDerivedStateFromError(err: Error): State { return { err }; }
  componentDidCatch(err: Error) { console.error('[ErrorBoundary]', err); }
  render() {
    if (this.state.err) return this.props.fallback(this.state.err);
    return this.props.children;
  }
}

export const AppLevelFallback = (err: Error) => (
  <div style={{ padding: 40, maxWidth: 560, margin: '80px auto' }}>
    <h1 style={{ color: 'var(--text-error)' }}>Dashboard failed to load</h1>
    <pre style={{
      background: 'var(--bg-tile)', padding: 12, borderRadius: 4,
      overflow: 'auto', fontSize: 12,
    }}>{err.message}</pre>
    <button
      type="button" onClick={() => window.location.reload()}
      style={{ marginTop: 16, padding: '8px 16px' }}
    >Reload</button>
  </div>
);

export const PanelLevelFallback = (err: Error) => (
  <div style={{ padding: 16 }}>
    <div style={{ color: 'var(--text-error)', fontWeight: 600 }}>Panel error</div>
    <div style={{ marginTop: 4, fontSize: 12, fontFamily: 'var(--font-mono)' }}>{err.message}</div>
  </div>
);
