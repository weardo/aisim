import type { RouteObject } from 'react-router';
import { AppShell } from './AppShell';
import { LandingPage } from '@/views/landing/LandingPage';
import { Workspace } from '@/workspace/Workspace';

export const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <LandingPage /> },
      { path: 'new', element: <LandingPage /> },
      { path: 's/:sessionId', element: <Workspace /> },
      { path: 's/:sessionId/b/:branchId', element: <Workspace /> },
      { path: 's/:sessionId/b/:branchId/t/:tick', element: <Workspace /> },
      { path: 's/:sessionId/t/:tick', element: <Workspace /> },
    ],
  },
];
