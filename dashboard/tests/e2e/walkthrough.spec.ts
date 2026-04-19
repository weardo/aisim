import { test, expect } from '@playwright/test';

/**
 * Slow-motion walkthrough — exercises the dashboard in a way you can watch.
 * Run with: npx playwright test --headed --project=chromium tests/e2e/walkthrough.spec.ts
 */

test('full walkthrough (slow-motion)', async ({ page }) => {
  test.slow();
  test.setTimeout(120_000);

  const step = async (name: string) => {
    console.log(`\n==> ${name}`);
    await page.waitForTimeout(1200);
  };

  await page.goto('/');
  await step('Landing page visible');

  await page.getByRole('button', { name: /new session/i }).click();
  await step('Modal opened');
  await expect(page.getByRole('dialog')).toBeVisible();

  // Pick baseline from real backend
  await page.getByText('baseline', { exact: true }).click();
  await step('baseline selected');

  await page.locator('input[type="number"]').fill('5');
  await step('ticks=5');

  await page.getByRole('button', { name: /^run$/i }).click();
  await step('Run clicked — expect navigation');
  await page.waitForURL(/\/s\/[^/]+\/t\/0/, { timeout: 15_000 });
  await step(`Workspace loaded: ${page.url()}`);

  // TitleBar should show scenario name
  await expect(page.getByRole('banner')).toContainText('baseline', { timeout: 10_000 });
  await step('TitleBar shows scenario');

  // Step through some ticks via keyboard
  await page.locator('body').click();
  await step('body focused');
  for (let i = 0; i < 3; i++) {
    await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(500);
  }
  await step('stepped +3 ticks via keyboard');

  // Shift+ArrowRight for +10
  await page.keyboard.press('Shift+ArrowRight');
  await step('+10 via Shift+ArrowRight');

  // Swap workspace preset
  await page.locator('select').selectOption('analyst');
  await step('switched to Analyst preset');

  await page.waitForTimeout(1500);

  await page.locator('select').selectOption('calibration');
  await step('switched to Calibration preset');

  await page.waitForTimeout(1500);

  // Return to landing
  await page.getByRole('link', { name: /AISim/i }).click();
  await step('returned to landing');
  await expect(page).toHaveURL('/');
  await page.waitForTimeout(1500);

  console.log('\n✓ Walkthrough complete — closing in 3s');
  await page.waitForTimeout(3000);
});
