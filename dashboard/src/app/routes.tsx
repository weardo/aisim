import type { RouteObject } from 'react-router';
import { AppShell } from './AppShell';
import { LandingPage } from '@/views/landing/LandingPage';

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <LandingPage /> },
      { path: 'new', element: <LandingPage /> },
      { path: 's/:sessionId', element: <div>Session (placeholder)</div> },
      { path: 's/:sessionId/b/:branchId', element: <div>Branch (placeholder)</div> },
      { path: 's/:sessionId/b/:branchId/t/:tick', element: <div>Tick (placeholder)</div> },
      { path: 's/:sessionId/t/:tick', element: <div>Tick without explicit branch (placeholder)</div> },
    ],
  },
];
