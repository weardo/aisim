import { test, expect } from '@playwright/test';

test('create session and land in workspace', async ({ page }) => {
  await page.route('http://localhost:5173/api/**', async route => {
    const url = route.request().url();
    const method = route.request().method();

    if (url.includes('/api/sessions') && method === 'POST') {
      await route.fulfill({ json: { session_id: 'ses_e2e', job_id: 'job_e2e' } });
      return;
    }
    if (url.includes('/api/scenarios')) {
      await route.fulfill({ json: { scenarios: ['baseline', 'taiwan-2027'] } });
      return;
    }
    if (url.includes('/api/sessions/ses_e2e')) {
      await route.fulfill({ json: {
        id: 'ses_e2e', scenario: 'baseline', status: 'complete',
        created_at: '2026-04-18T10:00:00Z', current_tick: 100, total_ticks: 100,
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
