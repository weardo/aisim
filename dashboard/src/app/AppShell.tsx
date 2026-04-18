import { Outlet } from 'react-router';
import { TitleBar } from './TitleBar';
import { StatusBar } from './StatusBar';
import { useKeyboardShortcuts } from './useKeyboardShortcuts';

export function AppShell() {
  useKeyboardShortcuts();
  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <TitleBar />
      <main style={{ flex: 1, overflow: 'hidden' }}>
        <Outlet />
      </main>
      <StatusBar />
    </div>
  );
}
