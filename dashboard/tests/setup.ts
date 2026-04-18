import React from 'react';
import '@testing-library/jest-dom/vitest';
import { setupServer } from 'msw/node';
import { afterAll, afterEach, beforeAll, vi } from 'vitest';
import { defaultHandlers } from './msw/handlers';

export const mswServer = setupServer(...defaultHandlers);

beforeAll(() => mswServer.listen({ onUnhandledRequest: 'error' }));
afterEach(() => mswServer.resetHandlers());
afterAll(() => mswServer.close());

// Sigma + ECharts + ELK are heavy browser-only libs. Mock at module boundary.
vi.mock('sigma', () => ({
  default: class MockSigma {
    constructor(public graph: unknown, public container: HTMLElement) {}
    kill() {}
    on() { return this; }
    refresh() {}
    getGraph() { return this.graph; }
    getCamera() { return { animate: () => {}, goTo: () => {} }; }
  },
}));

vi.mock('echarts-for-react', () => ({
  default: ({ option }: { option: unknown }) =>
    React.createElement('div', {
      'data-testid': 'echarts-mock',
      'data-option': JSON.stringify(option),
    }),
}));

vi.mock('elkjs', () => ({
  default: class MockELK {
    async layout(graph: { children: { id: string }[]; edges: { id: string }[] }) {
      return {
        children: graph.children.map((n, i) => ({ ...n, x: i * 100, y: i * 50 })),
        edges: graph.edges,
      };
    }
  },
}));
