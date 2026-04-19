// Connect to running Chromium via CDP and drive the dashboard.
// Usage: node /tmp/drive.mjs <action> [arg]
//   navigate <url>
//   click <role:name>     e.g. "button:New Session"
//   fill <selector> <val>
//   key <keyname>          e.g. "ArrowRight"
//   text                   dump page text
//   shot <filename>        screenshot
//   eval '<jsexpr>'        evaluate on page
//
// Keeps no state between runs — each run reconnects, finds an active page.

import { chromium } from 'playwright';
import path from 'node:path';

const CDP = 'http://127.0.0.1:9222';
const SHOTS_DIR = '/mnt/data/astra/projects/aisim/dashboard/tests/e2e/shots';

const action = process.argv[2];
const args = process.argv.slice(3);

const browser = await chromium.connectOverCDP(CDP);
const ctx = browser.contexts()[0] ?? await browser.newContext();
let page = ctx.pages()[0];
if (!page) page = await ctx.newPage();

try {
  switch (action) {
    case 'navigate': {
      await page.goto(args[0], { waitUntil: 'domcontentloaded' });
      await page.waitForTimeout(500);
      console.log('URL:', page.url());
      console.log('Title:', await page.title());
      break;
    }
    case 'url': {
      console.log(page.url());
      break;
    }
    case 'text': {
      const body = await page.locator('body').innerText({ timeout: 5000 });
      console.log(body.slice(0, 3000));
      break;
    }
    case 'role': {
      // list ARIA roles visible on page
      const snap = await page.accessibility.snapshot();
      const dump = (n, depth = 0) => {
        if (!n || depth > 4) return;
        const indent = '  '.repeat(depth);
        console.log(`${indent}${n.role}${n.name ? ` "${n.name}"` : ''}`);
        for (const c of (n.children ?? []).slice(0, 20)) dump(c, depth + 1);
      };
      dump(snap);
      break;
    }
    case 'click': {
      // format: role:name OR css selector if starts with `.` or `#` or has spaces
      const target = args.join(' ');
      if (target.includes(':')) {
        const [role, ...nameParts] = target.split(':');
        const name = nameParts.join(':');
        await page.getByRole(role, { name: new RegExp(name, 'i') }).click();
      } else {
        await page.locator(target).click();
      }
      await page.waitForTimeout(300);
      console.log('Clicked:', target);
      console.log('URL:', page.url());
      break;
    }
    case 'click-text': {
      await page.getByText(args.join(' '), { exact: false }).click();
      await page.waitForTimeout(300);
      console.log('URL:', page.url());
      break;
    }
    case 'fill': {
      const [selector, ...rest] = args;
      const value = rest.join(' ');
      await page.locator(selector).fill(value);
      console.log(`Filled ${selector} with ${value}`);
      break;
    }
    case 'key': {
      await page.keyboard.press(args[0]);
      await page.waitForTimeout(200);
      console.log('Pressed:', args[0]);
      console.log('URL:', page.url());
      break;
    }
    case 'shot': {
      const name = args[0] ?? `shot-${Date.now()}`;
      const outPath = path.join(SHOTS_DIR, `${name}.png`);
      await page.screenshot({ path: outPath });
      console.log('Saved:', outPath);
      break;
    }
    case 'eval': {
      const expr = args.join(' ');
      const result = await page.evaluate(expr);
      console.log(JSON.stringify(result, null, 2));
      break;
    }
    case 'console': {
      // Attach listener briefly
      const msgs = [];
      page.on('console', m => msgs.push(`${m.type()}: ${m.text()}`));
      page.on('pageerror', e => msgs.push(`pageerror: ${e.message}`));
      await page.waitForTimeout(3000);
      console.log(msgs.join('\n'));
      break;
    }
    case 'wait': {
      await page.waitForTimeout(Number(args[0] ?? 1000));
      break;
    }
    default:
      console.log('Unknown action:', action);
      process.exit(1);
  }
} finally {
  await browser.close();
}
