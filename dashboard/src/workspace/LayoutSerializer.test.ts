import { describe, it, expect } from 'vitest';
import { serializeLayout, deserializeLayout } from './LayoutSerializer';
import type { WorkspaceState } from '@/state/workspaceStore';
import { defaultLayouts } from './defaultLayouts';

describe('LayoutSerializer', () => {
  it('roundtrips the Overview default', () => {
    const s = serializeLayout(defaultLayouts.overview);
    const r = deserializeLayout(s);
    expect(r).toEqual(defaultLayouts.overview);
  });

  it('roundtrips the empty layout', () => {
    const empty: WorkspaceState = { layout: null, panels: {} };
    expect(deserializeLayout(serializeLayout(empty))).toEqual(empty);
  });

  it('produces URL-safe strings (no + / = padding)', () => {
    const s = serializeLayout(defaultLayouts.analyst);
    expect(s).toMatch(/^[A-Za-z0-9_-]+$/);
  });

  it('returns null for malformed input', () => {
    expect(deserializeLayout('!!not valid!!')).toBeNull();
    expect(deserializeLayout('')).toBeNull();
  });

  it('keeps serialized Overview under 1500 chars (URL budget)', () => {
    expect(serializeLayout(defaultLayouts.overview).length).toBeLessThan(1500);
  });
});
