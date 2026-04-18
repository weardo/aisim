import { test, expect } from '@playwright/test';

/**
 * Thorough integration tests — exercised against the real backend at :8000
 * via Vite proxy at :5173. These tests assume both servers are running.
 */

test.describe('Landing page', () => {
  test('renders title and new session button', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'AISim Dashboard' })).toBeVisible();
    await expect(page.getByRole('button', { name: /new session/i })).toBeVisible();
    expect(errors).toEqual([]);
  });

  test('loads real scenarios from backend', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: /new session/i }).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await expect(page.getByText('baseline')).toBeVisible();
    await expect(page.getByText('taiwan_crisis')).toBeVisible();
  });

  test('dialog backdrop closes modal', async ({ page }) => {
    await page.goto('/new');
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    // Click backdrop (outside inner content)
    await dialog.click({ position: { x: 10, y: 10 } });
    await expect(dialog).not.toBeVisible();
  });

  test('cancel button closes modal', async ({ page }) => {
    await page.goto('/new');
    await page.getByRole('button', { name: 'Cancel' }).click();
    await expect(page.getByRole('dialog')).not.toBeVisible();
    await expect(page).toHaveURL('/');
  });
});

test.describe('Workspace', () => {
  test('direct URL loads workspace with default Overview layout', async ({ page }) => {
    const errors: string[] = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.goto('/s/fake-id/b/main/t/0');
    // TitleBar renders even without real session
    await expect(page.locator('header')).toBeVisible();
    // Status bar renders
    await expect(page.locator('footer')).toBeVisible();
    // Wait for URL to serialize default layout
    await page.waitForURL(/\?panel=/, { timeout: 5000 });
    expect(errors).toEqual([]);
  });

  test('layout preset picker swaps layouts', async ({ page }) => {
    await page.goto('/s/fake-id/b/main/t/0');
    await page.waitForURL(/\?panel=/);
    const initialPanel = new URL(page.url()).searchParams.get('panel');
    const picker = page.locator('select');
    await expect(picker).toBeVisible();
    await picker.selectOption('calibration');
    // Poll for the panel query param to change (URL gets rewritten on store change)
    await expect.poll(
      () => new URL(page.url()).searchParams.get('panel'),
      { timeout: 5000 },
    ).not.toBe(initialPanel);
  });
});

test.describe('Keyboard shortcuts', () => {
  test('ArrowRight increments tick', async ({ page }) => {
    await page.goto('/s/fake/b/main/t/5');
    await page.waitForURL(/\?panel=/);
    await page.locator('body').click();
    await page.keyboard.press('ArrowRight');
    await expect(page).toHaveURL(/\/t\/6/);
  });

  test('ArrowLeft decrements tick', async ({ page }) => {
    await page.goto('/s/fake/b/main/t/5');
    await page.waitForURL(/\?panel=/);
    await page.locator('body').click();
    await page.keyboard.press('ArrowLeft');
    await expect(page).toHaveURL(/\/t\/4/);
  });

  test('Shift+ArrowRight steps by 10', async ({ page }) => {
    await page.goto('/s/fake/b/main/t/5');
    await page.waitForURL(/\?panel=/);
    await page.locator('body').click();
    await page.keyboard.press('Shift+ArrowRight');
    await expect(page).toHaveURL(/\/t\/15/);
  });

  test('ArrowLeft clamps at 0', async ({ page }) => {
    await page.goto('/s/fake/b/main/t/0');
    await page.waitForURL(/\?panel=/);
    await page.locator('body').click();
    await page.keyboard.press('ArrowLeft');
    // Should stay at 0
    await expect(page).toHaveURL(/\/t\/0/);
  });
});

test.describe('Navigation', () => {
  test('home link returns to landing', async ({ page }) => {
    await page.goto('/s/fake/b/main/t/0');
    await page.waitForURL(/\?panel=/);
    await page.getByRole('link', { name: /AISim/i }).click();
    await expect(page).toHaveURL('/');
    await expect(page.getByRole('heading', { name: 'AISim Dashboard' })).toBeVisible();
  });

  test('workspace URL roundtrips through reload', async ({ page }) => {
    await page.goto('/s/fake/b/main/t/42');
    await page.waitForURL(/\?panel=/);
    const urlBeforeReload = page.url();
    await page.reload();
    await expect(page).toHaveURL(urlBeforeReload);
  });
});

test.describe('No page errors on common routes', () => {
  const routes = [
    '/',
    '/new',
    '/s/fake/b/main/t/0',
    '/s/fake/b/main/t/10',
  ];

  for (const route of routes) {
    test(`${route} — no uncaught page errors`, async ({ page }) => {
      // Only gate on pageerror (real exceptions), not console.error
      // (which includes React 19 deprecation warnings from react-mosaic-component).
      const errors: string[] = [];
      page.on('pageerror', e => errors.push(`pageerror: ${e.message}`));
      await page.goto(route);
      await page.waitForTimeout(1500);
      const realErrors = errors.filter(
        e => !/404|AbortError|NetworkError|Failed to fetch|not found/i.test(e),
      );
      expect(realErrors).toEqual([]);
    });
  }
});

test.describe('Console quality audit (informational)', () => {
  // This test documents known library warnings rather than gating on them.
  test('library deprecation warnings inventory', async ({ page }) => {
    const warnings: string[] = [];
    page.on('console', msg => {
      if (msg.type() === 'error' || msg.type() === 'warning') {
        warnings.push(`${msg.type()}: ${msg.text().slice(0, 200)}`);
      }
    });
    await page.goto('/s/fake/b/main/t/0');
    await page.waitForTimeout(2000);
    // Categorize: ours vs library
    const libraryKnown = warnings.filter(w =>
      /element\.ref was removed|mosaic|blueprint|Each child in a list/i.test(w),
    );
    const uncategorized = warnings.filter(w => !libraryKnown.includes(w));
    // Uncategorized warnings are the ones worth investigating
    console.log(`[audit] library known: ${libraryKnown.length}, uncategorized: ${uncategorized.length}`);
    for (const w of uncategorized) console.log(`[audit] unknown: ${w}`);
    expect(uncategorized).toEqual([]);
  });
});
