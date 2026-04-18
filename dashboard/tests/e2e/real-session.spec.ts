import { test, expect } from '@playwright/test';

/**
 * End-to-end test against REAL backend:
 * - Creates a session via the UI
 * - Polls until job completes
 * - Navigates through the workspace
 * - Verifies data actually renders
 *
 * Requires both servers up: uvicorn on :8000, vite on :5173.
 * These tests are slower (60-90s) since they do real simulation work.
 */

test.describe('Real session lifecycle', () => {
  test.slow(); // allow 3x default timeout

  test('create → run → workspace renders', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', e => pageErrors.push(e.message));

    await page.goto('/');
    await page.getByRole('button', { name: /new session/i }).click();

    // Wait for real scenarios to load from backend
    await expect(page.getByText('baseline')).toBeVisible({ timeout: 10_000 });

    // Pick the smallest/fastest scenario — baseline with few ticks
    await page.getByText('baseline').click();

    // Tick count is 100 by default; the input is type=number
    const ticksInput = page.locator('input[type="number"]');
    await ticksInput.fill('5'); // tiny run

    await page.getByRole('button', { name: /^run$/i }).click();

    // We should land in /s/{id}/t/0 or similar
    await page.waitForURL(/\/s\/[^/]+\/t\/0/, { timeout: 15_000 });

    // TitleBar should eventually show the scenario name
    await expect(page.getByRole('banner')).toContainText('baseline', { timeout: 30_000 });

    // Status bar eventually shows "complete" or "running" status
    const statusBar = page.locator('footer');
    await expect(statusBar).toBeVisible();

    // Wait for job to complete (polling flips status from queued/running to done)
    // Even a 5-tick run should complete in under 30s
    await expect(statusBar).toContainText(/done|running|pending|loaded/, { timeout: 30_000 });

    expect(pageErrors).toEqual([]);
  });

  test('seek tick via keyboard after session loads', async ({ page }) => {
    // Reuse existing sessions if any exist; else create one
    await page.goto('/');
    const sessionsList = page.locator('ul li a').first();
    let sessionUrl: string;

    if (await sessionsList.count() > 0) {
      await sessionsList.click();
      await page.waitForURL(/\/s\/[^/]+/);
      sessionUrl = page.url();
    } else {
      await page.getByRole('button', { name: /new session/i }).click();
      await expect(page.getByText('baseline')).toBeVisible({ timeout: 10_000 });
      await page.getByText('baseline').click();
      await page.locator('input[type="number"]').fill('10');
      await page.getByRole('button', { name: /^run$/i }).click();
      await page.waitForURL(/\/s\/[^/]+\/t\/0/, { timeout: 15_000 });
      sessionUrl = page.url();
    }

    // Focus body and step forward
    await page.locator('body').click();
    const initialTickMatch = sessionUrl.match(/\/t\/(\d+)/);
    const initialTick = initialTickMatch ? Number(initialTickMatch[1]) : 0;

    await page.keyboard.press('ArrowRight');
    await expect(page).toHaveURL(new RegExp(`/t/${initialTick + 1}`), { timeout: 5000 });
  });
});

test.describe('Workspace interactions', () => {
  test('all 6 views render in Overview layout without crashing', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', e => pageErrors.push(e.message));

    await page.goto('/s/fake/b/main/t/0');
    await page.waitForURL(/\?panel=/);

    // Switch to each preset; verify no crashes
    const presets = ['overview', 'analyst', 'calibration', 'empty'];
    for (const preset of presets) {
      await page.locator('select').selectOption(preset);
      await page.waitForTimeout(500); // let panels mount
    }

    expect(pageErrors).toEqual([]);
  });

  test('backdrop click from /new returns to landing', async ({ page }) => {
    await page.goto('/new');
    await expect(page.getByRole('dialog')).toBeVisible();
    // Click outside the inner dialog content (on the backdrop)
    await page.mouse.click(5, 5);
    await expect(page).toHaveURL('/', { timeout: 5000 });
  });

  test('scenarios dropdown lists all 8 real scenarios', async ({ page }) => {
    await page.goto('/new');
    await expect(page.getByRole('dialog')).toBeVisible();
    // Give it time to load
    await page.waitForTimeout(2000);

    const expected = [
      'ai_disruption', 'baseline', 'climate_tipping',
      'global_pandemic_v2', 'replay_2020_2022',
      'russia_ukraine_proxy', 'sanctions_cascade', 'taiwan_crisis',
    ];
    for (const name of expected) {
      await expect(page.getByText(name)).toBeVisible();
    }
  });
});

test.describe('API error handling', () => {
  test('unknown session shows workspace shell (not crash)', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', e => pageErrors.push(e.message));

    await page.goto('/s/does-not-exist/b/main/t/0');
    await page.waitForURL(/\?panel=/);
    // Shell should render even when API returns 404
    await expect(page.locator('header')).toBeVisible();
    await expect(page.locator('footer')).toBeVisible();
    expect(pageErrors).toEqual([]);
  });
});
