import { describe, it, expect } from 'vitest';
import { tokens } from './theme';

describe('theme tokens', () => {
  it('defines a primary background', () => {
    expect(tokens.bg.app).toMatch(/^#[0-9a-f]{6}$/i);
  });
  it('covers all 12 domains', () => {
    expect(Object.keys(tokens.domain)).toHaveLength(12);
  });
});
