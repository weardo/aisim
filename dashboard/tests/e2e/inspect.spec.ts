import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * Visual inspection — takes a screenshot + page dump at every key UI state.
 * Screenshots go to tests/e2e/shots/{step}.png for the assistant to Read.
 */

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const shotsDir = path.resolve(__dirname, 'shots');
if (!fs.existsSync(shotsDir)) fs.mkdirSync(shotsDir, { recursive: true });

async function shot(page: any, name: string, label?: string) {
  await page.screenshot({ path: path.join(shotsDir, `${name}.png`), fullPage: false });
  if (label) console.log(`[${name}] ${label}`);
}

test('inspect: landing page', async ({ page }) => {
  test.setTimeout(30_000);
  await page.goto('/');
  await page.waitForTimeout(500);
  await shot(page, '01-landing', 'Landing page');
});

test('inspect: new session modal', async ({ page }) => {
  test.setTimeout(30_000);
  await page.goto('/');
  await page.getByRole('button', { name: /new session/i }).click();
  await page.waitForTimeout(800); // let scenarios query settle
  await shot(page, '02-modal', 'Scenario picker modal');
});

test('inspect: workspace after session create', async ({ page }) => {
  test.setTimeout(60_000);
  const pageErrors: string[] = [];
  page.on('pageerror', e => pageErrors.push(e.message));

  await page.goto('/');
  await page.getByRole('button', { name: /new session/i }).click();
  await expect(page.getByText('baseline', { exact: true })).toBeVisible({ timeout: 10_000 });
  await page.getByText('baseline', { exact: true }).click();
  await page.locator('input[type="number"]').fill('5');
  await page.getByRole('button', { name: /^run$/i }).click();
  await page.waitForURL(/\/s\/[^/]+\/t\/0/, { timeout: 20_000 });
  await page.waitForTimeout(2000); // let panels mount + queries settle
  await shot(page, '03-workspace-overview', 'Workspace with Overview layout');
  console.log(`URL: ${page.url()}`);
  console.log(`pageErrors: ${pageErrors.length ? pageErrors.join('\n') : 'none'}`);
});

test('inspect: workspace after seek to t=10', async ({ page }) => {
  test.setTimeout(60_000);
  // Reuse a session from landing list if exists
  await page.goto('/');
  const firstSession = page.locator('ul li a').first();
  await expect(firstSession).toBeVisible({ timeout: 10_000 });
  const href = await firstSession.getAttribute('href');
  expect(href).toBeTruthy();
  await firstSession.click();
  await page.waitForURL(/\/s\/[^/]+/, { timeout: 10_000 });
  await page.waitForTimeout(1000);

  await page.locator('body').click();
  for (let i = 0; i < 10; i++) {
    await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(50);
  }
  await page.waitForTimeout(1500);
  await shot(page, '04-workspace-tick10', 'Workspace at tick ~10');
  console.log(`URL: ${page.url()}`);
});

test('inspect: analyst preset', async ({ page }) => {
  test.setTimeout(60_000);
  await page.goto('/');
  const firstSession = page.locator('ul li a').first();
  await expect(firstSession).toBeVisible({ timeout: 10_000 });
  await firstSession.click();
  await page.waitForURL(/\/s\/[^/]+/, { timeout: 10_000 });
  await page.waitForTimeout(1000);

  await page.locator('select').selectOption('analyst');
  await page.waitForTimeout(2000);
  await shot(page, '05-analyst-preset', 'Analyst preset (Network + Entity + Timeline)');
});

test('inspect: calibration preset', async ({ page }) => {
  test.setTimeout(60_000);
  await page.goto('/');
  const firstSession = page.locator('ul li a').first();
  await expect(firstSession).toBeVisible({ timeout: 10_000 });
  await firstSession.click();
  await page.waitForURL(/\/s\/[^/]+/, { timeout: 10_000 });
  await page.waitForTimeout(1000);

  await page.locator('select').selectOption('calibration');
  await page.waitForTimeout(2000);
  await shot(page, '06-calibration-preset', 'Calibration preset (Accuracy + Timeline)');
});
