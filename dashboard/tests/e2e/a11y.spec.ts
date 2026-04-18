import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

test('landing page has no serious a11y violations', async ({ page }) => {
  await page.route('http://localhost:5173/api/**', async route => {
    await route.fulfill({ json: { sessions: [] } });
  });

  await page.goto('/');
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa'])
    .disableRules(['color-contrast']) // dark-theme overrides known
    .analyze();
  const serious = results.violations.filter(
    v => v.impact === 'serious' || v.impact === 'critical',
  );
  expect(serious).toEqual([]);
});
