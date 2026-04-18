import { Outlet } from 'react-router';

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
      <footer
        style={{
          height: 28,
          background: 'var(--bg-panel)',
          borderTop: '1px solid var(--border-subtle)',
          padding: '0 12px',
          display: 'flex',
          alignItems: 'center',
          fontSize: 12,
          color: 'var(--text-secondary)',
        }}
      >
        <span>status: idle</span>
      </footer>
    </div>
  );
}
