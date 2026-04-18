import type { WorkspaceState } from '@/state/workspaceStore';

export function serializeLayout(ws: WorkspaceState): string {
  const json = JSON.stringify(ws);
  const b64 = btoa(unescape(encodeURIComponent(json)));
  return b64.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function deserializeLayout(s: string): WorkspaceState | null {
  if (!s) return null;
  try {
    const b64 = s.replace(/-/g, '+').replace(/_/g, '/');
    const padded = b64 + '='.repeat((4 - (b64.length % 4)) % 4);
    const json = decodeURIComponent(escape(atob(padded)));
    const parsed = JSON.parse(json) as WorkspaceState;
    if (typeof parsed !== 'object' || parsed === null || !('panels' in parsed)) return null;
    return parsed;
  } catch {
    return null;
  }
}
