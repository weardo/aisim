import { test, expect } from '@playwright/test';

test('arrow keys step tick', async ({ page }) => {
  await page.route('http://localhost:5173/api/**', async route => {
    const url = route.request().url();
    if (url.includes('/api/sessions/ses_a5c3')) {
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
        id: 'ses_a5c3', scenario: 'baseline', status: 'complete',
        created_at: '2026-04-18T10:00:00Z', current_tick: 100, total_ticks: 100,
      } });
      return;
    }
    await route.fulfill({ json: {} });
  });

  await page.goto('/s/ses_a5c3/b/main/t/0');
  // Wait for the app to mount (TitleBar should be visible).
  await expect(page.getByRole('banner')).toBeVisible({ timeout: 10_000 });
  // Give keyboard shortcut handler time to register.
  await page.locator('body').click();
  await page.keyboard.press('ArrowRight');
  await expect(page).toHaveURL(/\/t\/1/, { timeout: 5_000 });
  // Re-click body to ensure focus after URL update (workspace adds panel param).
  await page.locator('body').click();
  await page.keyboard.press('ArrowRight');
  await expect(page).toHaveURL(/\/t\/2/, { timeout: 5_000 });
});
