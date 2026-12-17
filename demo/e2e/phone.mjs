// Browser check for the demo at iPhone width (and one desktop pass).
// Not published: Pages uploads demo/site only.
//
//   python demo/build.py
//   node demo/e2e/phone.mjs <out-dir>
//
// Needs Playwright with Chromium (preinstalled in the Claude Code sandbox).
import { createRequire } from 'node:module';
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const { chromium, devices } = require('playwright');
const SITE = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'site');
const OUT = path.resolve(process.argv[2] || 'demo-e2e-out');
fs.mkdirSync(OUT, { recursive: true });

const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };
// Serve under /market-structure-notes/ so relative asset paths are exercised
// exactly as on GitHub Pages.
const BASE = '/market-structure-notes/';
const server = http.createServer((req, res) => {
  if (!req.url.startsWith(BASE)) { res.writeHead(404); return res.end(); }
  let rel = decodeURIComponent(req.url.slice(BASE.length).split('?')[0]) || 'index.html';
  const file = path.join(SITE, rel);
  if (!file.startsWith(SITE) || !fs.existsSync(file)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(file)] || 'application/octet-stream' });
  fs.createReadStream(file).pipe(res);
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const origin = `http://127.0.0.1:${server.address().port}`;
const url = origin + BASE;

const browser = await chromium.launch();
const results = [];
const check = (name, fn) => fn().then(() => results.push(['ok', name]), (e) => { results.push(['FAIL', name + ' :: ' + e.message]); });

async function open(contextOpts) {
  const ctx = await browser.newContext(contextOpts);
  const page = await ctx.newPage();
  const requests = [];
  page.on('request', (r) => requests.push({ url: r.url(), method: r.method() }));
  page.on('pageerror', (e) => results.push(['FAIL', 'page error: ' + e.message]));
  page.on('console', (m) => { if (m.type() === 'error') results.push(['FAIL', 'console error: ' + m.text()]); });
  await page.goto(url);
  return { ctx, page, requests };
}
const sampleValue = async (page, label) => page.getByLabel(label, { exact: true }).inputValue();

// ---------------- phone ----------------
const phone = await open({ ...devices['iPhone 13'] });
const { page } = phone;

await check('first screen: fictional badge, sample preview, download button visible without scrolling', async () => {
  await page.getByText('Fictional sample').waitFor();
  assert.equal(await page.locator('#out-rendered h1').textContent(), 'Wyckoff Structure Note');
  const box = await page.locator('#download').boundingBox();
  const vh = page.viewportSize().height;
  assert.ok(box && box.y + box.height <= vh && box.height >= 44, `download button not in first viewport: ${JSON.stringify(box)}`);
  assert.ok((await page.locator('#out-rendered').textContent()).includes('Symbol: BTC'));
  assert.ok((await page.locator('#out-rendered').textContent()).includes('Timeframe: 4H'));
  // The readable sample matters most: its first section heading must sit above the action bar.
  const h2 = await page.locator('#out-rendered h2').first().boundingBox();
  const dock = await page.locator('.dock').boundingBox();
  assert.ok(h2.y + h2.height < dock.y, `sample hidden behind action bar: h2 bottom ${h2.y + h2.height}, dock top ${dock.y}`);
  await page.screenshot({ path: path.join(OUT, 'mobile-first-screen.png') });
});

await check('no horizontal overflow at 390px', async () => {
  const o = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  assert.ok(o <= 0, 'overflow ' + o);
});

await check('template selection (Price Action, Minimal, back to Wyckoff)', async () => {
  await page.getByRole('button', { name: 'Price Action' }).click();
  assert.equal(await page.locator('#out-rendered h1').textContent(), 'Price Action Note');
  await page.getByRole('button', { name: 'Minimal' }).click();
  assert.equal(await page.locator('#out-rendered h1').textContent(), 'Minimal Structure Note');
  await page.getByRole('button', { name: 'Wyckoff' }).click();
  assert.equal(await page.locator('#out-rendered h1').textContent(), 'Wyckoff Structure Note');
});

await check('editing symbol, timeframe and a note field updates the preview live', async () => {
  await page.getByRole('tab', { name: 'Edit' }).click();
  await page.locator('#in-symbol').fill('eth');
  await page.locator('#in-timeframe').fill('1h');
  await page.getByLabel('Invalidation level').fill('4H close below 96.5');
  await page.screenshot({ path: path.join(OUT, 'mobile-edit.png') });
  await page.getByRole('tab', { name: 'Preview' }).click();
  const t = await page.locator('#out-rendered').textContent();
  assert.ok(t.includes('Symbol: ETH') && t.includes('Timeframe: 1H') && t.includes('Invalidation level: 4H close below 96.5'), t);
  assert.equal(await page.locator('#filename').textContent(), '2026-01-15-ETH-1H.md');
});

await check('switching templates keeps edits, says so, and marks the template edited', async () => {
  await page.getByRole('button', { name: 'Minimal' }).click();
  const status = await page.locator('#status').textContent();
  assert.ok(/Wyckoff edits are kept/.test(status), status);
  assert.ok(await page.locator('.tpl[data-template="wyckoff"] .dot').count() === 1);
  // symbol/timeframe are shared across templates
  assert.ok((await page.locator('#out-rendered').textContent()).includes('Symbol: ETH'));
  await page.getByRole('button', { name: /Wyckoff/ }).click();
  await page.getByRole('tab', { name: 'Edit' }).click();
  assert.equal(await sampleValue(page, 'Invalidation level'), '4H close below 96.5');
  await page.getByRole('tab', { name: 'Preview' }).click();
});

await check('Reset sample asks first, Keep editing preserves edits', async () => {
  await page.locator('#reset').click();
  await page.locator('#confirm').waitFor({ state: 'visible' });
  await page.locator('#confirm-keep').click();
  assert.ok(await page.locator('#confirm').isHidden());
  assert.ok((await page.locator('#out-rendered').textContent()).includes('Symbol: ETH'));
});

await check('Reset sample restores the sample in every template', async () => {
  await page.locator('#reset').click();
  await page.locator('#confirm-reset').click();
  const t = await page.locator('#out-rendered').textContent();
  assert.ok(t.includes('Symbol: BTC') && t.includes('Timeframe: 4H') && t.includes('Invalidation level: 4H close below 97.0'), t);
  assert.equal(await page.locator('.tpl .dot').count(), 0);
  assert.equal(await page.locator('#filename').textContent(), '2026-01-15-BTC-4H.md');
});

await check('actual download: file name and bytes match the Markdown preview', async () => {
  await page.getByRole('button', { name: 'Price Action' }).click();
  await page.getByRole('tab', { name: 'Edit' }).click();
  await page.getByLabel('Setup', { exact: true }).fill('Paper long on retest\nsecond line');
  await page.getByRole('tab', { name: 'Preview' }).click();
  await page.getByRole('button', { name: 'Markdown', exact: true }).click();
  await page.screenshot({ path: path.join(OUT, 'mobile-markdown.png') });
  const shown = await page.locator('#out-markdown').textContent();
  const [dl] = await Promise.all([page.waitForEvent('download'), page.locator('#download').click()]);
  assert.equal(dl.suggestedFilename(), '2026-01-15-BTC-4H.md');
  const saved = path.join(OUT, dl.suggestedFilename());
  await dl.saveAs(saved);
  const bytes = fs.readFileSync(saved, 'utf8');
  assert.equal(bytes, shown);
  assert.ok(bytes.includes('- Setup: Paper long on retest\n  second line\n'), 'continuation line is indented');
  assert.ok(!bytes.includes('\r'));
  assert.ok((await page.locator('#status').textContent()).includes('Nothing was uploaded'));
  fs.copyFileSync(saved, path.join(OUT, 'sample-export-price-action.md'));
});

await check('download of the untouched Wyckoff sample', async () => {
  await page.locator('#reset').click();
  if (await page.locator('#confirm').isVisible()) await page.locator('#confirm-reset').click();
  await page.getByRole('button', { name: 'Wyckoff' }).click();
  const [dl] = await Promise.all([page.waitForEvent('download'), page.locator('#download').click()]);
  await dl.saveAs(path.join(OUT, 'sample-export-wyckoff.md'));
});

await check('invalid symbol disables download and explains why', async () => {
  await page.getByRole('tab', { name: 'Edit' }).click();
  await page.locator('#in-symbol').fill('BTC/USDT');
  assert.ok(await page.locator('#download').isDisabled());
  assert.ok((await page.locator('#err-symbol').textContent()).includes('letters, digits'));
  await page.locator('#in-symbol').fill('BTC');
  assert.ok(await page.locator('#download').isEnabled());
});

await check('markup typed into a field is shown as text, never parsed', async () => {
  await page.getByLabel('Notes', { exact: true }).fill('<img src=x onerror=window.__x=1> ## not a heading');
  await page.getByRole('tab', { name: 'Preview' }).click();
  assert.equal(await page.locator('#out-rendered img').count(), 0);
  assert.equal(await page.evaluate(() => window.__x), undefined);
  assert.equal(await page.locator('#out-rendered h2').count(), 4); // only the template's own headings
});

await check('network: only this site\'s own files, GET only', async () => {
  const bad = phone.requests.filter((r) => !r.url.startsWith(origin + BASE) && !r.url.startsWith('data:'));
  assert.deepEqual(bad, []);
  assert.deepEqual(phone.requests.filter((r) => r.method !== 'GET' && !r.url.startsWith('blob:')), []);
});

await check('nothing stored: no localStorage, sessionStorage or cookies', async () => {
  const s = await page.evaluate(() => ({ l: localStorage.length, s: sessionStorage.length, c: document.cookie }));
  assert.deepEqual(s, { l: 0, s: 0, c: '' });
  assert.deepEqual(await phone.ctx.cookies(), []);
});

// ---------------- desktop ----------------
const desk = await open({ viewport: { width: 1280, height: 800 } });
await check('desktop: editor and preview side by side', async () => {
  const e = await desk.page.locator('#pane-edit').boundingBox();
  const p = await desk.page.locator('#pane-preview').boundingBox();
  assert.ok(e && p && p.x > e.x + e.width - 2 && Math.abs(p.y - e.y) < 40, JSON.stringify({ e, p }));
  assert.ok(await desk.page.locator('#viewtabs').isHidden());
  await desk.page.screenshot({ path: path.join(OUT, 'desktop.png') });
});

await browser.close();
server.close();
for (const [s, n] of results) console.log(`${s === 'ok' ? '✓' : '✗'} ${n}`);
const failed = results.filter(([s]) => s !== 'ok');
console.log(failed.length ? `\n${failed.length} FAILED` : `\nall ${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
