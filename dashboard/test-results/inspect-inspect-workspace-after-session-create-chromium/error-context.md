# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: inspect.spec.ts >> inspect: workspace after session create
- Location: tests/e2e/inspect.spec.ts:35:1

# Error details

```
Error: expect(locator).toBeVisible() failed

Locator: getByText('baseline', { exact: true })
Expected: visible
Timeout: 10000ms
Error: element(s) not found

Call log:
  - Expect "toBeVisible" with timeout 10000ms
  - waiting for getByText('baseline', { exact: true })

```

# Page snapshot

```yaml
- generic [ref=e3]:
  - banner [ref=e4]:
    - link "◱ AISim" [ref=e5] [cursor=pointer]:
      - /url: /
  - main [ref=e6]:
    - generic [ref=e7]:
      - heading "AISim Dashboard" [level=1] [ref=e8]
      - paragraph [ref=e9]: World Simulator
      - button "+ New Session" [active] [ref=e10] [cursor=pointer]
      - heading "Recent" [level=2] [ref=e11]
      - generic [ref=e12]: Loading…
      - list
      - dialog "New Session" [ref=e13]:
        - generic [ref=e14]:
          - heading "New Session" [level=2] [ref=e15]
          - generic [ref=e16]: SCENARIO
          - generic [ref=e17]: Loading…
          - list
          - generic [ref=e18]:
            - text: TICKS
            - spinbutton "TICKS" [ref=e19]: "100"
          - generic [ref=e20]:
            - button "Cancel" [ref=e21] [cursor=pointer]
            - button "Run" [disabled] [ref=e22] [cursor=pointer]
  - contentinfo [ref=e23]:
    - generic [ref=e24]: idle
```

# Test source

```ts
  1   | import { test, expect } from '@playwright/test';
  2   | import fs from 'node:fs';
  3   | import path from 'node:path';
  4   | import { fileURLToPath } from 'node:url';
  5   | 
  6   | /**
  7   |  * Visual inspection — takes a screenshot + page dump at every key UI state.
  8   |  * Screenshots go to tests/e2e/shots/{step}.png for the assistant to Read.
  9   |  */
  10  | 
  11  | const __dirname = path.dirname(fileURLToPath(import.meta.url));
  12  | const shotsDir = path.resolve(__dirname, 'shots');
  13  | if (!fs.existsSync(shotsDir)) fs.mkdirSync(shotsDir, { recursive: true });
  14  | 
  15  | async function shot(page: any, name: string, label?: string) {
  16  |   await page.screenshot({ path: path.join(shotsDir, `${name}.png`), fullPage: false });
  17  |   if (label) console.log(`[${name}] ${label}`);
  18  | }
  19  | 
  20  | test('inspect: landing page', async ({ page }) => {
  21  |   test.setTimeout(30_000);
  22  |   await page.goto('/');
  23  |   await page.waitForTimeout(500);
  24  |   await shot(page, '01-landing', 'Landing page');
  25  | });
  26  | 
  27  | test('inspect: new session modal', async ({ page }) => {
  28  |   test.setTimeout(30_000);
  29  |   await page.goto('/');
  30  |   await page.getByRole('button', { name: /new session/i }).click();
  31  |   await page.waitForTimeout(800); // let scenarios query settle
  32  |   await shot(page, '02-modal', 'Scenario picker modal');
  33  | });
  34  | 
  35  | test('inspect: workspace after session create', async ({ page }) => {
  36  |   test.setTimeout(60_000);
  37  |   const pageErrors: string[] = [];
  38  |   page.on('pageerror', e => pageErrors.push(e.message));
  39  | 
  40  |   await page.goto('/');
  41  |   await page.getByRole('button', { name: /new session/i }).click();
> 42  |   await expect(page.getByText('baseline', { exact: true })).toBeVisible({ timeout: 10_000 });
      |                                                             ^ Error: expect(locator).toBeVisible() failed
  43  |   await page.getByText('baseline', { exact: true }).click();
  44  |   await page.locator('input[type="number"]').fill('5');
  45  |   await page.getByRole('button', { name: /^run$/i }).click();
  46  |   await page.waitForURL(/\/s\/[^/]+\/t\/0/, { timeout: 20_000 });
  47  |   await page.waitForTimeout(2000); // let panels mount + queries settle
  48  |   await shot(page, '03-workspace-overview', 'Workspace with Overview layout');
  49  |   console.log(`URL: ${page.url()}`);
  50  |   console.log(`pageErrors: ${pageErrors.length ? pageErrors.join('\n') : 'none'}`);
  51  | });
  52  | 
  53  | test('inspect: workspace after seek to t=10', async ({ page }) => {
  54  |   test.setTimeout(60_000);
  55  |   // Reuse a session from landing list if exists
  56  |   await page.goto('/');
  57  |   const firstSession = page.locator('ul li a').first();
  58  |   await expect(firstSession).toBeVisible({ timeout: 10_000 });
  59  |   const href = await firstSession.getAttribute('href');
  60  |   expect(href).toBeTruthy();
  61  |   await firstSession.click();
  62  |   await page.waitForURL(/\/s\/[^/]+/, { timeout: 10_000 });
  63  |   await page.waitForTimeout(1000);
  64  | 
  65  |   await page.locator('body').click();
  66  |   for (let i = 0; i < 10; i++) {
  67  |     await page.keyboard.press('ArrowRight');
  68  |     await page.waitForTimeout(50);
  69  |   }
  70  |   await page.waitForTimeout(1500);
  71  |   await shot(page, '04-workspace-tick10', 'Workspace at tick ~10');
  72  |   console.log(`URL: ${page.url()}`);
  73  | });
  74  | 
  75  | test('inspect: analyst preset', async ({ page }) => {
  76  |   test.setTimeout(60_000);
  77  |   await page.goto('/');
  78  |   const firstSession = page.locator('ul li a').first();
  79  |   await expect(firstSession).toBeVisible({ timeout: 10_000 });
  80  |   await firstSession.click();
  81  |   await page.waitForURL(/\/s\/[^/]+/, { timeout: 10_000 });
  82  |   await page.waitForTimeout(1000);
  83  | 
  84  |   await page.locator('select').selectOption('analyst');
  85  |   await page.waitForTimeout(2000);
  86  |   await shot(page, '05-analyst-preset', 'Analyst preset (Network + Entity + Timeline)');
  87  | });
  88  | 
  89  | test('inspect: calibration preset', async ({ page }) => {
  90  |   test.setTimeout(60_000);
  91  |   await page.goto('/');
  92  |   const firstSession = page.locator('ul li a').first();
  93  |   await expect(firstSession).toBeVisible({ timeout: 10_000 });
  94  |   await firstSession.click();
  95  |   await page.waitForURL(/\/s\/[^/]+/, { timeout: 10_000 });
  96  |   await page.waitForTimeout(1000);
  97  | 
  98  |   await page.locator('select').selectOption('calibration');
  99  |   await page.waitForTimeout(2000);
  100 |   await shot(page, '06-calibration-preset', 'Calibration preset (Accuracy + Timeline)');
  101 | });
  102 | 
```