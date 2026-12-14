import { chromium } from 'playwright-core';
import { existsSync, mkdirSync, readdirSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

const BASE = process.env.APP_URL ?? 'http://127.0.0.1:5173';
const OUT = process.env.OUT_DIR ?? new URL('../screenshots/', import.meta.url).pathname;
const only = process.argv.slice(2);

const findChrome = () => {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  const root = join(homedir(), 'Library/Caches/ms-playwright');
  if (!existsSync(root)) return undefined;
  const dirs = readdirSync(root).filter((d) => d.startsWith('chromium-')).sort().reverse();
  for (const d of dirs) {
    for (const rel of ['chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing', 'chrome-mac-x64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing', 'chrome-mac-arm64/Chromium.app/Contents/MacOS/Chromium', 'chrome-linux/chrome']) {
      const p = join(root, d, rel);
      if (existsSync(p)) return p;
    }
  }
  return undefined;
};

const VIEWS = [
  { name: 'desktop', width: 1440, height: 900, dark: false },
  { name: 'panel480', width: 480, height: 900, dark: false },
  { name: 'mobile390', width: 390, height: 844, dark: false },
  { name: 'dark', width: 1440, height: 900, dark: true }
];

const S = 'synthetic-practice';
const review = (section, layer) => `#/p/${S}/review/${section}/${layer}`;
const SCREENS = [
  { name: 'start', hash: '#/' },
  { name: 'queue-practice', hash: `#/p/${S}/queue`, full: true },
  { name: 'review-measured', hash: review('synthetic-xenium-cells', 'xenium_cells'), wait: 1500, full: true },
  { name: 'review-visium', hash: review('synthetic-visium-shifted', 'visium_spots'), wait: 1500, full: true },
  { name: 'review-pending', hash: review('synthetic-xenium-flipped', 'xenium_cells'), wait: 1500, full: true },
  { name: 'review-proposed', hash: review('synthetic-xenium-proposed', 'xenium_cells'), wait: 1500, full: true },
  { name: 'review-caution', hash: review('synthetic-visium-caution', 'visium_spots'), wait: 1500, full: true },
  { name: 'report-practice', hash: `#/p/${S}/report`, full: true },
  { name: 'settings', hash: `#/p/${S}/settings`, full: true }
];

mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch({ executablePath: findChrome(), args: ['--no-sandbox'] });
for (const view of VIEWS) {
  const context = await browser.newContext({
    viewport: { width: view.width, height: view.height },
    colorScheme: view.dark ? 'dark' : 'light',
    deviceScaleFactor: 1
  });
  const page = await context.newPage();
  const problems = [];
  page.on('response', (r) => r.status() >= 400 && problems.push(`http ${r.status()} ${r.url()}`));
  page.on('console', (m) => m.type() === 'error' && problems.push(`console: ${m.text()}`));
  page.on('pageerror', (e) => problems.push(`pageerror: ${e.message}`));
  for (const s of SCREENS) {
    const id = `${s.name}-${view.name}`;
    if (only.length && !only.some((o) => id.includes(o))) continue;
    await page.goto(`${BASE}/${s.hash}`);
    await page.reload();
    await page.waitForLoadState('networkidle');
    await page.waitForTimeout(s.wait ?? 700);
    await page.evaluate(async () => {
      for (let y = 0; y < document.body.scrollHeight; y += 600) {
        window.scrollTo(0, y);
        await new Promise((r) => setTimeout(r, 40));
      }
      window.scrollTo(0, 0);
    });
    await page.waitForTimeout(300);
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    if (wide > 0) problems.push(`${id}: page is ${wide}px wider than the window`);
    await page.screenshot({ path: `${OUT}${id}.png`, fullPage: Boolean(s.full) });
    console.log('saved', id);
  }
  if (problems.length) console.log(view.name, [...new Set(problems)].slice(0, 8));
  await context.close();
}
await browser.close();
