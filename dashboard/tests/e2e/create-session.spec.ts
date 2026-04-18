import { test, expect } from '@playwright/test';

test('create session and land in workspace', async ({ page }) => {
  await page.route('http://localhost:5173/api/**', async route => {
    const url = route.request().url();
    const method = route.request().method();

    // Two-step create flow: POST /session then POST /session/{id}/simulate
    if (url.endsWith('/api/session') && method === 'POST') {
      await route.fulfill({ json: {
        session_id: 'ses_e2e', scenario: 'baseline',
        scenario_path: 'scenarios/baseline.yaml',
        created_at: '2026-04-18T10:00:00Z',
        last_touched_at: '2026-04-18T10:00:00Z',
        expires_at: '2026-04-18T10:30:00Z',
        branch_count: 0, world_rehydrated: false,
      } });
      return;
    }
    if (url.includes('/api/session/ses_e2e/simulate') && method === 'POST') {
      await route.fulfill({ json: { job_id: 'job_e2e' } });
      return;
    }
    if (url.includes('/api/scenarios')) {
      await route.fulfill({ json: { scenarios: ['baseline', 'taiwan_crisis'] } });
      return;
    }
    if (url.includes('/api/session/ses_e2e')) {
      await route.fulfill({ json: {
        session_id: 'ses_e2e', scenario: 'baseline',
        scenario_path: 'scenarios/baseline.yaml',
        created_at: '2026-04-18T10:00:00Z',
        last_touched_at: '2026-04-18T10:00:00Z',
        expires_at: '2026-04-18T10:30:00Z',
        branch_count: 0, world_rehydrated: false,
      } });
      return;
    }
    if (url.includes('/api/job/job_e2e')) {
      await route.fulfill({ json: {
        id: 'job_e2e', kind: 'run', status: 'done', progress: 1,
      } });
      return;
    }
    if (url.includes('/api/sessions') && method === 'GET') {
      await route.fulfill({ json: { sessions: [] } });
      return;
    }
    await route.fulfill({ json: {} });
  });

  await page.goto('/');
  await page.getByRole('button', { name: /new session/i }).click();
  await page.getByText('baseline').click();
  await page.getByRole('button', { name: /^run$/i }).click();
  await expect(page).toHaveURL(/\/s\/ses_e2e/);
});
