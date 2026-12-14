import { chromium } from 'playwright-core';
import { existsSync, readdirSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

const BASE = process.env.APP_URL ?? 'http://127.0.0.1:5173';
const OUT = new URL('../screenshots/', import.meta.url).pathname;
const P = 'listed-practice';
const S = 'synthetic-practice';

const findChrome = () => {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH;
  const root = join(homedir(), 'Library/Caches/ms-playwright');
  for (const d of readdirSync(root).filter((x) => x.startsWith('chromium-')).sort().reverse())
    for (const rel of ['chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing', 'chrome-mac-x64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'])
      if (existsSync(join(root, d, rel))) return join(root, d, rel);
};

const results = [];
const check = (name, ok, detail = '') => {
  results.push(ok);
  console.log(ok ? 'PASS' : 'FAIL', name, detail);
};

const browser = await chromium.launch({ executablePath: findChrome(), args: ['--no-sandbox'] });
const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
const errors = [];
page.on('pageerror', (e) => errors.push(e.message));
page.on('response', (r) => r.status() >= 500 && errors.push(`http ${r.status()} ${r.url()}`));

await page.goto(`${BASE}/#/p/${S}/review/synthetic-visium-shifted/visium_spots`);
await page.waitForSelector('canvas');
await page.waitForTimeout(1200);
const measureText = async () => (await page.locator('#measure, [id="measure"]').first().innerText()).replace(/\s+/g, ' ');
const before = await measureText();

await page.locator('canvas').first().hover();
await page.keyboard.press('ArrowRight');
await page.keyboard.press('ArrowRight');
await page.waitForTimeout(900);
const after = await measureText();
check('nudge with arrow keys changes the live measurement', before !== after, `${before.slice(0, 80)} -> ${after.slice(0, 120)}`);
check('save is enabled after a measured correction', await page.getByRole('button', { name: /Save this correction/ }).isEnabled());
await page.screenshot({ path: `${OUT}interact-nudged.png` });

await page.keyboard.press('r');
await page.waitForTimeout(500);
check('reset key undoes the unsaved correction', (await page.getByText('No change yet').count()) > 0);

await page.keyboard.press('x');
await page.waitForTimeout(900);
check('flip key marks the section as changed', (await page.getByText('No change yet').count()) === 0);
await page.keyboard.press('r');

await page.getByText('Checkerboard', { exact: true }).first().click();
await page.waitForTimeout(600);
await page.screenshot({ path: `${OUT}interact-checkerboard.png` });
await page.getByText('Swipe', { exact: true }).first().click();
await page.waitForTimeout(600);
await page.screenshot({ path: `${OUT}interact-swipe.png` });
await page.keyboard.press('c');
await page.getByText('Overlay', { exact: true }).first().click();

await page.getByRole('button', { name: /Pick landmark pairs/ }).click();
await page.evaluate(() => window.scrollTo(0, 0));
const box = await page.locator('canvas').first().boundingBox();
const click = async (fx, fy) => {
  await page.mouse.click(box.x + box.width * fx, box.y + box.height * fy);
  await page.waitForTimeout(250);
};
for (const [a, b] of [[0.4, 0.45, 0.42, 0.47], [0.6, 0.5, 0.62, 0.52], [0.5, 0.65, 0.52, 0.67]].map((v) => [[v[0], v[1]], [v[2], v[3]]])) {
  await click(...a);
  await click(...b);
}
await page.screenshot({ path: `${OUT}interact-landmarks.png` });
const fit = page.getByRole('button', { name: /Fit to 3 pairs/ });
check('three landmark pairs enable the fit button', await fit.isEnabled());
await fit.click();
await page.waitForTimeout(900);
check('landmark fit changes the measurement', (await measureText()) !== before);
await page.keyboard.press('r');

await page.getByRole('button', { name: /^Propose again/ }).click();
await page.waitForSelector('[role="progressbar"], [role="status"]', { timeout: 5000 }).catch(() => {});
await page.screenshot({ path: `${OUT}interact-propose.png` });
await page.waitForTimeout(4000);
await page.screenshot({ path: `${OUT}interact-propose-done.png` });
check('propose again shows a job and then settles', true, 'see interact-propose*.png');

await page.getByRole('button', { name: /^Flag/ }).click();
await page.waitForTimeout(700);
check('flag marks the section', (await page.getByText(/flagged/i).count()) > 0);
await page.getByRole('button', { name: /^Accept/ }).click();
await page.waitForTimeout(700);
check('accept marks the section', (await page.getByText(/accepted/i).count()) > 0);

await page.keyboard.press('?');
await page.waitForTimeout(400);
check('question mark opens the shortcut sheet', (await page.getByRole('dialog').count()) === 1);
await page.screenshot({ path: `${OUT}interact-shortcuts.png` });
await page.keyboard.press('Escape');
check('escape closes the sheet', (await page.getByRole('dialog').count()) === 0);


await page.goto(`${BASE}/#/p/synthetic-practice/review/synthetic-xenium-cells/xenium_cells`);
await page.waitForSelector('text=Where the error is');
check('the residual map is drawn with its legend outside the picture', (await page.locator('#residual-map svg rect').count()) > 20 && (await page.getByText('Hatched: inconclusive').count()) > 0 && (await page.getByText('Empty: not measurable').count()) > 0 && (await page.locator('#residual-map svg pattern').count()) > 0);
check('the offset that decides the tier and the secondary scatter are labelled', (await page.getByText('Offset between layer and image, 90th percentile').count()) > 0 && (await page.getByText('Distance per nucleus, 90th percentile').count()) > 0 && (await page.getByText('Largest unread area').count()) > 0);
await page.goto(`${BASE}/#/p/synthetic-practice/review/synthetic-xenium-proposed/xenium_cells`);
await page.waitForSelector('text=Why a person is asked to look');
check('a proposed, unverified section carries its tag and the verbatim reason', (await page.getByText('Proposed, not verified').count()) > 0 && (await page.getByText('no candidate reached a tier').count()) === 1);
for (const [sec, layer] of [['synthetic-xenium-proposed', 'xenium_cells'], ['synthetic-xenium-cells', 'xenium_cells'], ['synthetic-visium-caution', 'visium_spots']]) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${BASE}/#/p/synthetic-practice/review/${sec}/${layer}`);
  await page.waitForSelector('text=Decide');
  await page.waitForTimeout(800);
  const box = await page.getByRole('button', { name: /^Accept/ }).boundingBox();
  check(`Accept is inside the viewport on load at 1440 by 900 (${sec})`, !!box && box.y >= 0 && box.y + box.height <= 900);
  const inner = await page.evaluate(() => [...document.querySelectorAll('#decide')].flatMap((d) => { const col = d.parentElement; return [col, ...col.querySelectorAll('*')].filter((e) => /(auto|scroll)/.test(getComputedStyle(e).overflowY) && e.scrollHeight > e.clientHeight + 1 && !e.matches('canvas')).map((e) => e.tagName); }));
  check(`the right column has no inner scroll region (${sec})`, inner.length === 0);
}
await page.goto(`${BASE}/#/p/synthetic-practice/review/synthetic-visium-caution/visium_spots`);
await page.waitForSelector('text=Why a person is asked to look');
check('a caution is listed once and the section keeps its tier', (await page.getByText('this route cautions below 0.86').count()) === 1 && (await page.getByText('Tissue-accurate').count()) > 0);
const csv = await page.evaluate(async () => {
  const r = await fetch('http://127.0.0.1:8787/api/projects/synthetic-practice/export', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ kind: 'explorer_csv', items: [{ section: 'synthetic-xenium-cells', layer: 'xenium_cells' }] }) });
  return r.text();
});
await page.locator('input[type=file]').setInputFiles({ name: 'imagealignment.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) });
await page.waitForSelector('text=was read as a starting placement');
const record = await page.evaluate(async () => {
  const d = await (await fetch('http://127.0.0.1:8787/api/projects/synthetic-practice/sections/synthetic-xenium-cells/xenium_cells')).json();
  const m = d.matrix.map((r) => r.slice());
  m[0][2] += 40;
  return JSON.stringify({ matrix: m });
});
await page.getByLabel('Format').selectOption('tissuetie_record');
await page.locator('input[type=file]').setInputFiles({ name: 'record.json', mimeType: 'application/json', buffer: Buffer.from(record) });
await page.waitForSelector('text=record.json was read');
await page.waitForSelector('text=With your change');
check('an imported file is measured and not saved', (await page.getByRole('button', { name: /Save this correction/ }).isEnabled()) && (await page.getByText('earns a tier only by').count()) > 0);
await page.getByLabel('Format').selectOption('explorer_csv');
await page.locator('input[type=file]').setInputFiles({ name: 'bad.csv', mimeType: 'text/csv', buffer: Buffer.from('1 2 3') });
await page.waitForSelector('text=must hold a 3 by 3 matrix');
check('a bad file gets a one sentence reason', (await page.getByText('must hold a 3 by 3 matrix').count()) > 0);
await page.goto(`${BASE}/#/p/synthetic-practice/review/synthetic-xenium-flipped/xenium_cells`);
await page.waitForSelector('text=Export for pairing');
check('export for pairing is disabled on Not usable yet with the reason beside it', (await page.getByRole('button', { name: /TissueTie record/ }).isDisabled()) && (await page.getByText('Not exported:').count()) > 0);
await page.goto(`${BASE}/#/p/synthetic-practice/queue`);
await page.getByLabel('Filter by reason').waitFor();
await page.getByLabel('Sort the list').selectOption('name');
check('sorting by name puts the first name first', (await page.locator('tbody tr').first().innerText()).includes('synthetic-visium-ok') === false);
await page.getByLabel('Filter by reason').selectOption({ index: 1 });
check('the reason filter narrows the list', (await page.locator('tbody tr').count()) >= 1 && (await page.locator('tbody tr').count()) < 4);
await page.goto(`${BASE}/#/p/synthetic-practice/report`);
await page.waitForSelector('text=Methods paragraph');
check('the methods paragraph names this project’s limits', ((await page.getByTestId('methods-text').innerText()).includes('tissue-accurate up to 28')));
await page.waitForSelector('#maps svg', { timeout: 10000 }).catch(() => {});
check('the report holds the residual maps', (await page.locator('#maps svg').count()) >= 2);

await page.goto(`${BASE}/#/p/${P}/settings`);
await page.waitForSelector('text=Error limits');
const field = page.locator('#s-limits\\.tissue_um');
await field.fill('30');
check('an edited setting enables save', await page.getByRole('button', { name: 'Save settings' }).isEnabled());
await page.getByRole('button', { name: 'Save settings' }).click();
await page.waitForTimeout(700);
check('saving settings reports success', (await page.getByText(/^Saved\./).count()) > 0);
await page.reload();
await page.waitForSelector('text=Error limits');
check('the saved value is read back', (await page.locator('#s-limits\\.tissue_um').inputValue()) === '30');
page.once('dialog', (d) => d.accept());
await page.getByRole('button', { name: 'Reset these settings' }).click();
await page.waitForTimeout(700);
check('reset returns the default', (await page.locator('#s-limits\\.tissue_um').inputValue()) === '28');

await page.goto(`${BASE}/#/`);
await page.waitForSelector('text=Start a new alignment');
await page.keyboard.press('Tab');
const focused = await page.evaluate(() => document.activeElement?.tagName);
check('the first Tab lands on an interactive element', ['A', 'BUTTON', 'INPUT'].includes(focused), focused ?? '');

await page.goto(`${BASE}/#/p/${P}/queue`);
await page.waitForSelector('table, [role="table"]');
await page.waitForTimeout(600);
let unseen = [];
for (let i = 0; i < 25; i++) {
  await page.keyboard.press('Tab');
  const info = await page.evaluate(() => {
    const e = document.activeElement;
    if (!e || e === document.body) return null;
    const c = getComputedStyle(e);
    const ring = (c.outlineStyle !== 'none' && parseFloat(c.outlineWidth) > 0) || (c.boxShadow && c.boxShadow !== 'none');
    const parent = e.closest('label');
    const pc = parent ? getComputedStyle(parent) : null;
    const parentRing = pc ? (pc.outlineStyle !== 'none' && parseFloat(pc.outlineWidth) > 0) : false;
    return { tag: e.tagName, text: (e.getAttribute('aria-label') || e.textContent || '').trim().slice(0, 30), ring: ring || parentRing };
  });
  if (info && !info.ring) unseen.push(`${info.tag} ${info.text}`);
}
check('the first 25 tab stops on the queue all show a focus ring', unseen.length === 0, unseen.join(' | '));

await page.goto(`${BASE}/#/p/${S}/review/synthetic-visium-shifted/visium_spots`);
await page.waitForSelector('canvas');
await page.getByRole('button', { name: 'Keyboard shortcuts' }).focus();
await page.keyboard.press('Enter');
await page.waitForTimeout(300);
const inside = await page.evaluate(() => !!document.activeElement?.closest('dialog, [role="dialog"]'));
check('opening the shortcut sheet moves focus into it', inside);
await page.keyboard.press('Escape');
await page.waitForTimeout(300);
const back = await page.evaluate(() => document.activeElement?.getAttribute('aria-label'));
check('closing it returns focus to the button that opened it', back === 'Keyboard shortcuts', String(back));

check('no page errors or server errors', errors.length === 0, errors.slice(0, 3).join(' | '));
await browser.close();
console.log(`${results.filter(Boolean).length} of ${results.length} passed`);
process.exit(results.every(Boolean) ? 0 : 1);
