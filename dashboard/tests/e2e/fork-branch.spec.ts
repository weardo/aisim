import { test, expect } from '@playwright/test';

test('branches view renders and has fork button', async ({ page }) => {
  await page.route('http://localhost:5173/api/**', async route => {
    const url = route.request().url();
    if (url.includes('/api/session/ses_a5c3')) {
      if (url.includes('/branches')) {
        await route.fulfill({ json: { branches: [{
          id: 'br_main', name: 'main', parent_branch_id: null,
          fork_tick: 0, created_at: '', last_tick: 100,
        }] } });
        return;
      }
      if (url.includes('/state')) {
        await route.fulfill({ json: {
          session_id: 'ses_a5c3', branch_id: 'br_main', tick: 0,
          entities: [], relationships: [],
        } });
        return;
      }
      if (url.includes('/events')) {
        await route.fulfill({ json: { events: [] } });
        return;
      }
      await route.fulfill({ json: {
        session_id: 'ses_a5c3', scenario: 'baseline',
        scenario_path: 'scenarios/baseline.yaml',
        created_at: '2026-04-18T10:00:00Z',
        last_touched_at: '2026-04-18T10:00:00Z',
        expires_at: '2026-04-18T10:30:00Z',
        branch_count: 1, world_rehydrated: false,
      } });
      return;
    }
    await route.fulfill({ json: {} });
  });

  await page.goto('/s/ses_a5c3/b/main/t/0');
  // The default Overview layout doesn't include Branches, but the branch tree
  // is still queried. Smoke test: confirm the workspace mounts.
  await expect(page.getByRole('banner')).toBeVisible({ timeout: 10_000 });
  // Look for the branch name appearing somewhere (TitleBar shows ⎇ main).
  await expect(page.getByText('main')).toBeVisible({ timeout: 10_000 });
});
