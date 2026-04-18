import { Outlet } from 'react-router';
import { StatusBar } from './StatusBar';

export function AppShell() {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <header
        style={{
          height: 40,
          background: 'var(--bg-panel)',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          padding: '0 12px',
        }}
      >
        <span style={{ fontWeight: 600 }}>AISim</span>
      </header>
      <main style={{ flex: 1, overflow: 'hidden' }}>
        <Outlet />
      </main>
      <StatusBar />
    </div>
  );
}
