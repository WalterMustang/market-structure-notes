// Browser check for the personal journal at iPhone width (390px) and desktop.
// The page is used offline once loaded, then from file://, and the files it
// downloads are fed to a throwaway copy of the real msn CLI.
// Not published: Pages uploads demo/site only.
//
//   python demo/build.py
//   node demo/e2e/journal.mjs <out-dir>
//
// Needs Playwright with Chromium, and python3 (override with PYTHON=...).
import { execFileSync } from 'node:child_process';
import { createRequire } from 'node:module';
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';

const require = createRequire(import.meta.url);
const { chromium, devices } = require('playwright');
const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.join(HERE, '..', '..');
const SITE = path.join(HERE, '..', 'site');
const OUT = path.resolve(process.argv[2] || 'journal-e2e-out');
fs.mkdirSync(OUT, { recursive: true });

const KEY = 'msn.journal.v1';
const A = '2026-03-10-DEMOA-4H';
const B = '2026-03-11-DEMOB-4H';

const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };
const BASE = '/market-structure-notes/';   // the GitHub Pages sub-path
const server = http.createServer((req, res) => {
  if (!req.url.startsWith(BASE)) { res.writeHead(404); return res.end(); }
  const rel = decodeURIComponent(req.url.slice(BASE.length).split(/[?#]/)[0]) || 'index.html';
  const file = path.join(SITE, rel);
  if (!file.startsWith(SITE) || !fs.existsSync(file)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'content-type': TYPES[path.extname(file)] || 'application/octet-stream' });
  fs.createReadStream(file).pipe(res);
});
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const origin = `http://127.0.0.1:${server.address().port}`;

const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH});
const results = [];
async function check(name, fn) {
  try { await fn(); results.push(['ok', name]); }
  catch (e) { results.push(['FAIL', name + ' :: ' + e.message]); }
}
const requests = [];
function watch(page) {
  page.on('request', (r) => requests.push({ url: r.url(), method: r.method() }));
  page.on('pageerror', (e) => results.push(['FAIL', 'page error: ' + e.message]));
  page.on('console', (m) => { if (m.type() === 'error') results.push(['FAIL', 'console error: ' + m.text()]); });
  page.setDefaultTimeout(8000);
  return page;
}

// ---------------- helpers ----------------
const raw = (page) => page.evaluate((k) => localStorage.getItem(k), KEY);
const stored = async (page) => JSON.parse(await raw(page)).notes;
const text = (page, sel) => page.locator(sel).textContent();
const shot = (page, name) => page.screenshot({ path: path.join(OUT, name) });
// The dock's Back and Cancel buttons all lead to the list. Routing is async, so wait for it.
const nav = async (page, view) => {
  await page.locator(`.dock .actions[data-for="${view}"] [data-go]`).click();
  // Not "visible": the list is legitimately blank while the saved data is unreadable.
  await page.locator('#view-list:not([hidden])').waitFor({ state: 'attached' });
};
async function grab(page, selector, name) {
  const [dl] = await Promise.all([page.waitForEvent('download'), page.locator(selector).click()]);
  const to = path.join(OUT, name || dl.suggestedFilename());
  await dl.saveAs(to);
  return { name: dl.suggestedFilename(), path: to, text: fs.readFileSync(to, 'utf8') };
}
async function open(page, id) {
  await page.locator('#cards button', { hasText: id }).click();
  await page.locator('#note-h', { hasText: id }).waitFor();
}
async function toBackup(page) {
  await page.evaluate(() => { location.hash = 'backup'; });
  await page.locator('#view-backup').waitFor({ state: 'visible' });
}
async function createNote(page, symbol, date, template) {
  await page.locator('#new-note').click();
  if (template) await page.locator('#new-template').selectOption(template);
  await page.locator('#new-symbol').fill(symbol);
  await page.locator('#new-timeframe').fill('4h');
  await page.locator('#new-date').fill(date);
  await page.locator('#create').click();
}
// No sideways scrolling, and every visible control is a comfortable tap target.
async function phoneFriendly(page, label) {
  const report = await page.evaluate(() => ({
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    small: [...document.querySelectorAll('button, input:not([type=radio]), select, textarea, summary, a.pill, label.choice')]
      .filter((e) => e.offsetParent !== null)
      .filter((e) => e.getBoundingClientRect().height < 43.5)
      .map((e) => (e.id || e.textContent.trim().slice(0, 30)) + ' ' + e.getBoundingClientRect().height),
    zoomy: [...document.querySelectorAll('input:not([type=file]):not([type=radio]), select, textarea')]
      .filter((e) => e.offsetParent !== null && parseFloat(getComputedStyle(e).fontSize) < 16).map((e) => e.id),
  }));
  assert.ok(report.overflow <= 0, `${label}: overflow ${report.overflow}`);
  assert.deepEqual(report.small, [], `${label}: small tap targets`);
  assert.deepEqual(report.zoomy, [], `${label}: inputs that make iOS zoom`);
}
async function inViewport(page, selector) {
  const box = await page.locator(selector).boundingBox();
  assert.ok(box && box.y >= 0 && box.y + box.height <= page.viewportSize().height + 0.5,
    `${selector} is not in the first screen: ${JSON.stringify(box)}`);
}

// ================= phone, 390px =================
const phone = await browser.newContext({ ...devices['iPhone 13'] });
const page = watch(await phone.newPage());
assert.equal(page.viewportSize().width, 390);

await check('sample page links to the journal; editing the sample puts nothing in it', async () => {
  await page.goto(origin + BASE);
  await page.getByText('Fictional sample').waitFor();
  await page.getByRole('tab', { name: 'Edit' }).click();
  await page.locator('#in-symbol').fill('ETH');
  page.once('dialog', (d) => d.accept());   // the sample warns before leaving edits
  await page.getByRole('link', { name: 'Start my own journal' }).click();
  await page.getByRole('heading', { name: 'My journal' }).waitFor();
  await page.waitForLoadState('load');   // the scripts must be in before the network goes
});

// Everything from here on happens without a network.
await phone.setOffline(true);

await check('journal starts empty, apart from the sample', async () => {
  assert.ok(await page.locator('#empty').isVisible());
  assert.equal(await page.locator('#cards li').count(), 0);
  assert.equal(await raw(page), null);
  await inViewport(page, '#new-note');
  await phoneFriendly(page, 'empty');
  await shot(page, '390-empty.png');
});

await check('trade 1: new note from a template, saved and reopened', async () => {
  await createNote(page, 'demoa', '2026-03-10');
  await page.locator('#note-h', { hasText: A }).waitFor();
  await page.getByLabel('Observation', { exact: true }).fill('Fictional: range between 95 and 110.\nSecond line');
  await inViewport(page, '#save');
  await phoneFriendly(page, 'note tab');
  await shot(page, '390-note.png');
  await page.getByRole('tab', { name: /Trade/ }).click();
  await page.locator('#f-status [data-value="paper"]').click();
  await page.locator('#f-direction').selectOption('long');
  await page.locator('#f-entry').fill('100');
  await page.locator('#f-stop').fill('95');
  await page.locator('#f-target').fill('110');
  assert.match(await text(page, '#readout'), /Planned R:R 2 · Realized R —/);
  await page.locator('#save').click();
  assert.match(await text(page, '#status'), /Saved in this browser/);
  await page.locator('#f-status [data-value="closed"]').click();
  await page.locator('#f-exit').fill('110');
  await page.locator('#f-result').selectOption('win');
  await page.locator('#f-tags').fill('practice');
  assert.match(await text(page, '#readout'), /Realized R \+2R/);
  await phoneFriendly(page, 'trade tab');
  await shot(page, '390-trade.png');
  await page.locator('#save').click();
  await page.getByRole('tab', { name: 'Note' }).click();
  assert.equal(await page.getByLabel('Observation', { exact: true }).inputValue(),
    'Fictional: range between 95 and 110.\nSecond line', 'typed text is not turned into a label');
  const note = (await stored(page))[A];
  assert.equal(note.meta.status, 'closed');
  assert.equal(note.meta.pnl.realized_r, 2);
  assert.ok(note.meta.closed_at);
  assert.ok(note.markdown.includes('- Fictional: range between 95 and 110.\n  Second line\n'), note.markdown);
  assert.ok(await page.locator('#save').isDisabled(), 'nothing left to save');
});

await check('a second note with the same ID is refused and changes nothing', async () => {
  await nav(page, 'note');
  const before = await raw(page);
  await createNote(page, 'DEMOA', '2026-03-10', 'wyckoff');
  await page.locator('#new-exists').waitFor({ state: 'visible' });
  assert.match(await text(page, '#new-exists-text'), /already exists/);
  assert.equal(await raw(page), before);
  await nav(page, 'new');
});

await check('trade 2: a short that loses', async () => {
  await createNote(page, 'demob', '2026-03-11', 'minimal');
  await page.locator('#note-h', { hasText: B }).waitFor();
  await page.getByRole('tab', { name: /Trade/ }).click();
  await page.locator('#f-status [data-value="closed"]').click();
  await page.locator('#f-direction').selectOption('short');
  await page.locator('#f-entry').fill('200');
  await page.locator('#f-stop').fill('205');
  await page.locator('#f-target').fill('190');
  await page.locator('#f-exit').fill('205');
  await page.locator('#f-result').selectOption('loss');
  await page.locator('#f-tags').fill('practice');
  await page.locator('#save').click();
  assert.equal((await stored(page))[B].meta.pnl.realized_r, -1);
  await nav(page, 'note');
});

await check('list, search and status filter', async () => {
  const cards = page.locator('#cards li');
  assert.equal(await cards.count(), 2);
  assert.match(await cards.first().textContent(), /DEMOB.*LOSS.*-1R/s);
  await shot(page, '390-list.png');
  await page.locator('#search').fill('demoa');
  assert.equal(await cards.count(), 1);
  await page.locator('#search').fill('between 95');
  assert.equal(await cards.count(), 1);
  await page.locator('#search').fill('practice');
  assert.equal(await cards.count(), 2);
  await page.locator('#search').fill('');
  await page.getByRole('button', { name: 'Paper', exact: true }).click();
  assert.equal(await cards.count(), 0);
  await page.getByRole('button', { name: 'Closed', exact: true }).click();
  assert.equal(await cards.count(), 2);
  await page.getByRole('button', { name: 'All', exact: true }).click();
  await phoneFriendly(page, 'list');
});

await check('notes survive a reload', async () => {
  await phone.setOffline(false);
  await page.reload();
  await phone.setOffline(true);
  assert.equal(await page.locator('#cards li').count(), 2);
});

const downloads = {};
await check('scorecard: closed trades, drill-down and reload at 390px', async () => {
  const before = await raw(page);
  const summary = page.locator('#score summary');
  await summary.click();
  await page.locator('#score-tag').selectOption('practice');
  assert.match(await text(page, '#score-output'), /Win rate 50.0% \(1\/2\)Average \+0.50R · Total \+1.00R/);
  await phoneFriendly(page, 'scorecard');
  await page.locator('#score').evaluate(e => e.scrollIntoView());
  await shot(page, '390-scorecard.png');
  await page.locator('#score-symbol').selectOption('DEMOA');
  await page.locator('#score-from').fill('9999-01-01');
  assert.match(await text(page, '#score-output'), /No matching closed trades.*Average Unknown/);
  await page.locator('#score-from').fill('');
  await phone.setOffline(false);
  await page.reload();
  await phone.setOffline(true);
  assert.equal(await page.locator('#cards li').count(), 1);
  assert.match(await text(page, '#score-output'), /Average \+2.00R/);
  await open(page, A);
  await nav(page, 'note');
  await page.locator('#score-clear').click();
  assert.equal(await page.locator('#cards li').count(), 2);
  await summary.click();
  assert.equal(await raw(page), before);
});

await check('individual Markdown downloads and the full backup', async () => {
  for (const id of [A, B]) {
    await open(page, id);
    const plain = await grab(page, '#download-md');
    assert.equal(plain.name, `${id}.md`);
    assert.equal(plain.text, (await stored(page))[id].markdown);
    const meta = await grab(page, '#download-meta');
    assert.equal(meta.name, `${id}.msn.md`);
    assert.ok(meta.text.startsWith(`---\nid: ${id}\nstatus: closed\n`), meta.text.slice(0, 120));
    downloads[id] = { plain, meta };
    await nav(page, 'note');
  }
  await toBackup(page);
  assert.match(await text(page, '#backup-status'), /No backup downloaded yet/);
  await phoneFriendly(page, 'backup');
  await shot(page, '390-backup.png');
  downloads.backup = await grab(page, '#download-backup', 'msn-journal-backup.json');
  assert.match(downloads.backup.name, /^msn-journal-backup-\d{4}-\d{2}-\d{2}\.json$/);
  assert.equal(JSON.parse(downloads.backup.text).count, 2);
  assert.match(await text(page, '#backup-status'), /no notes changed since/);
});

await check('downloaded files restore into the real msn CLI: 1 win, 1 loss, +0.50R', async () => {
  const ws = fs.mkdtempSync(path.join(os.tmpdir(), 'msn-journal-'));
  try {
    for (const dir of ['msn', 'templates']) fs.cpSync(path.join(REPO, dir), path.join(ws, dir), { recursive: true });
    const inbox = path.join(ws, 'inbox');
    fs.mkdirSync(inbox);
    fs.mkdirSync(path.join(ws, 'notes'));
    const msn = (...args) => execFileSync(process.env.PYTHON || 'python3', ['-W', 'ignore', '-m', 'msn.cli', ...args],
      { cwd: ws, encoding: 'utf8', env: { ...process.env, PYTHONPATH: ws } });
    for (const id of [A, B]) fs.copyFileSync(downloads[id].meta.path, path.join(inbox, `${id}.msn.md`));
    const imported = msn('import', '--from', inbox);
    for (const id of [A, B]) fs.copyFileSync(downloads[id].plain.path, path.join(ws, 'notes', `${id}.md`));
    const stats = msn('stats');
    fs.writeFileSync(path.join(OUT, 'msn-stats.txt'), imported + msn('list') + stats);
    assert.match(imported, /Imported 2 note\(s\)/);
    assert.match(stats, /Wins \/ Losses \/ BE:\s+1 \/ 1 \/ 0/);
    assert.match(stats, /Expectancy:\s+\+0\.50R per trade/);
  } finally { fs.rmSync(ws, { recursive: true, force: true }); }
});

let original;
await check('recovery: after the browser loses the data, the backup restores it exactly', async () => {
  original = await stored(page);
  await page.evaluate(() => localStorage.clear());
  await nav(page, 'backup');
  assert.ok(await page.locator('#empty').isVisible());
  await toBackup(page);
  await page.locator('#import-files').setInputFiles(downloads.backup.path);
  await page.locator('#apply-import').waitFor();
  assert.match(await text(page, '#import-preview'), /2 new notes/);
  assert.equal(await raw(page), null, 'a preview writes nothing');
  await page.locator('#apply-import').click();
  assert.match(await text(page, '#status'), /2 added, 0 replaced/);
  const restored = await stored(page);
  for (const id of [A, B]) {
    assert.deepEqual(restored[id].meta, original[id].meta);
    assert.equal(restored[id].markdown, original[id].markdown);
  }
});

await check('conflict: preview, keep by default, replace only after confirming', async () => {
  await nav(page, 'backup');
  await open(page, A);
  await page.getByLabel('Levels', { exact: true }).fill('95, 110 (changed after the backup)');
  await page.locator('#save').click();
  await page.getByRole('tab', { name: /Trade/ }).click();
  await page.locator('#f-exit').fill('105');
  await page.locator('#save').click();
  await nav(page, 'note');
  await page.locator('#score summary').click();
  await page.locator('#score-output').getByText(/Average 0.00R/).waitFor();
  const mine = await raw(page);
  await toBackup(page);
  await page.locator('#import-files').setInputFiles(downloads.backup.path);
  const item = page.locator(`.conflict-item[data-id="${A}"]`);
  await item.waitFor();
  assert.match(await text(page, '#import-preview'), /1 already here and identical/);
  assert.ok(await item.getByLabel('Keep mine').isChecked());
  assert.ok(await page.locator('#apply-import').isDisabled());
  await item.locator('summary').click();
  assert.match(await item.locator('.diff').textContent(), /− - 95, 110 \(changed after the backup\)/);
  await phoneFriendly(page, 'conflict preview');
  await item.scrollIntoViewIfNeeded();
  await shot(page, '390-conflict.png');
  await item.getByLabel('Use the file\'s version').check();
  await page.locator('#apply-import').click();
  await page.locator('#confirm').waitFor({ state: 'visible' });
  await inViewport(page, '#confirm-ok');
  await page.locator('#confirm-cancel').click();
  assert.equal(await raw(page), mine, 'cancel writes nothing');
  await page.locator('#apply-import').click();
  await page.getByRole('button', { name: 'Cancel import' }).click();
  assert.ok(await page.locator('#confirm').isHidden(), 'a cancelled import leaves no Replace button behind');
  assert.equal(await raw(page), mine);
  await page.locator('#import-files').setInputFiles(downloads.backup.path);
  await item.getByLabel('Use the file\'s version').check();
  await page.locator('#apply-import').click();
  await page.locator('#confirm-ok').click();
  assert.equal((await stored(page))[A].markdown, original[A].markdown);
  await nav(page, 'backup');
  assert.match(await text(page, '#score-output'), /Average \+0.50R/);
  await page.locator('#score summary').click();
  await toBackup(page);
});

await check('unsaved edits survive leaving and reloading, and can be discarded', async () => {
  await nav(page, 'backup');
  await open(page, A);
  const before = await raw(page);
  await page.getByLabel('Bias', { exact: true }).fill('not saved yet');
  await page.goBack();                                   // like an iPhone swipe back
  await page.locator('#cards button', { hasText: 'Unsaved changes' }).waitFor();
  await phone.setOffline(false);
  await page.reload();
  await phone.setOffline(true);
  await open(page, A);
  await page.locator('#draft-banner').waitFor({ state: 'visible' });
  assert.equal(await page.getByLabel('Bias', { exact: true }).inputValue(), 'not saved yet');
  assert.equal(await raw(page), before);
  await page.locator('#draft-discard').click();
  await page.locator('#confirm-ok').click();
  assert.equal(await page.getByLabel('Bias', { exact: true }).inputValue(), '');
  assert.ok(await page.locator('#draft-banner').isHidden());
});

await check('a second tab cannot be silently overwritten', async () => {
  await page.getByLabel('Bias', { exact: true }).fill('first tab');
  await phone.setOffline(false);
  const other = watch(await phone.newPage());
  await other.goto(origin + BASE + 'journal.html');
  await phone.setOffline(true);
  await open(other, A);
  await other.getByLabel('Bias', { exact: true }).fill('second tab');
  await other.locator('#save').click();
  await page.locator('#conflict').waitFor({ state: 'visible' });
  await page.locator('#save').click();                   // still refused
  assert.match((await stored(page))[A].markdown, /second tab/);
  const draft = await page.evaluate((k) => localStorage.getItem(k + '.drafts'), KEY);
  assert.match(draft || '', /first tab/, 'the refused edits are still kept across a reload');
  await shot(page, '390-two-tabs.png');
  await page.locator('#conflict-overwrite').click();     // explicit choice
  assert.match((await stored(page))[A].markdown, /first tab/);
  await other.close();
});

await check('a tab with no edits of its own leaves another tab\'s draft alone', async () => {
  await phone.setOffline(false);
  const other = watch(await phone.newPage());
  await other.goto(origin + BASE + 'journal.html');
  await phone.setOffline(true);
  await open(other, A);                                  // opened, nothing typed
  await page.getByLabel('Bias', { exact: true }).fill('draft in the first tab');
  await nav(page, 'note');
  await page.evaluate((id) => {                          // then the stored note changes
    const store = MSNStore.create(MSNStore.browserStorage());
    const n = store.read().data.notes[id];
    store.save(id, n.rev, n.meta, n.markdown);
  }, A);
  await other.getByText('Updated from another tab.').waitFor();
  const drafts = await page.evaluate((k) => localStorage.getItem(k + '.drafts'), KEY);
  assert.match(drafts || '', /draft in the first tab/);
  await other.close();
  await open(page, A);
  await page.locator('#draft-discard').click();
  await page.locator('#confirm-ok').click();
});

const breakWrites = () => page.evaluate(() => {
  window.__setItem = Storage.prototype.setItem;
  Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError'); };
});
const fixWrites = () => page.evaluate(() => { Storage.prototype.setItem = window.__setItem; });

await check('full storage: saved note is untouched and the edit can still be downloaded', async () => {
  const before = await raw(page);
  await breakWrites();
  try {
    await page.locator('#view-note').getByLabel('Notes', { exact: true }).fill('written while storage is full');
    assert.match(await text(page, '#status'), /exist only on this screen/);
    await nav(page, 'note');                             // leave the note and come back
    await open(page, A);
    assert.equal(await page.locator('#view-note').getByLabel('Notes', { exact: true }).inputValue(),
      'written while storage is full', 'held while the page is open');
    await page.locator('#save').click();
    assert.match(await text(page, '#status'), /Not saved \(QuotaExceededError\).*unchanged/);
    assert.equal(await raw(page), before);
    assert.equal(await page.locator('#view-note').getByLabel('Notes', { exact: true }).inputValue(), 'written while storage is full');
    assert.match((await grab(page, '#download-md', 'unsaved.md')).text, /written while storage is full/);
  } finally { await fixWrites(); }
  await page.locator('#save').click();
  assert.match((await stored(page))[A].markdown, /written while storage is full/);
});

await check('full storage during import: nothing is imported', async () => {
  await toBackup(page);
  const before = await raw(page);
  await page.locator('#import-files').setInputFiles({
    name: '2026-03-12-DEMOC-4H.md', mimeType: 'text/markdown', buffer: Buffer.from('# Minimal Structure Note\n'),
  });
  await page.locator('#apply-import').waitFor();
  await breakWrites();
  try {
    await page.locator('#apply-import').click();
    assert.match(await text(page, '#status'), /Nothing was imported/);
    assert.equal(await raw(page), before);
  } finally { await fixWrites(); }
});

await check('a damaged file is refused with a reason and changes nothing', async () => {
  const before = await raw(page);
  await page.locator('#import-files').setInputFiles({
    name: 'cut.json', mimeType: 'application/json', buffer: Buffer.from(downloads.backup.text.slice(0, 100)),
  });
  await page.getByText('not valid JSON').waitFor();
  assert.ok(await page.locator('#apply-import').isDisabled());
  assert.equal(await raw(page), before);
});

await check('typed markup stays text; a bad number is explained and not saved', async () => {
  await nav(page, 'backup');
  await open(page, A);
  const before = await raw(page);
  await page.getByRole('tab', { name: /Trade/ }).click();
  await page.locator('#f-entry').fill('1,234');
  await page.getByRole('tab', { name: 'Note' }).click();
  await page.locator('#save').click();
  assert.match(await text(page, '#err-entry'), /thousands separator or a decimal/);
  assert.ok(await page.locator('#f-entry').isVisible(), 'jumps to the field');
  assert.equal(await raw(page), before);
  await page.locator('#f-entry').fill('100');
  await page.locator('#f-tags').fill('<img src=x onerror=window.__x=1>');
  await page.locator('#save').click();
  await nav(page, 'note');
  assert.equal(await page.locator('#cards img').count(), 0);
  assert.equal(await page.evaluate(() => window.__x), undefined);
});

await check('delete asks first', async () => {
  await page.locator('#score summary').click();
  await page.locator('#score-symbol').selectOption('DEMOB');
  await open(page, B);
  await page.locator('#delete').click();
  await page.locator('#confirm-cancel').click();
  assert.ok((await stored(page))[B]);
  await page.locator('#delete').click();
  await page.locator('#confirm-ok').click();
  await page.locator('#view-list').waitFor({ state: 'visible' });
  assert.deepEqual(Object.keys(await stored(page)), [A]);
  assert.match(await text(page, '#score-output'), /No matching closed trades/);
  await page.locator('#score summary').click();
});

await check('unreadable saved data is never written over', async () => {
  await page.evaluate((k) => localStorage.setItem(k, '{"format":"msn-browser-jour'), KEY);
  await toBackup(page);
  await page.locator('#banner').waitFor({ state: 'visible' });
  assert.ok(await page.locator('#download-backup').isDisabled());
  await nav(page, 'backup');
  assert.ok(await page.locator('#new-note').isDisabled());
  assert.equal((await grab(page, '#raw-download', 'raw.txt')).text, '{"format":"msn-browser-jour');
  assert.equal(await raw(page), '{"format":"msn-browser-jour');
  await shot(page, '390-damaged.png');
  await page.locator('#set-aside').click();
  await page.locator('#confirm-ok').click();
  assert.ok(await page.locator('#new-note').isEnabled());
  const kept = await page.evaluate(() => Object.keys(localStorage).filter((k) => k.includes('.damaged-'))
    .map((k) => localStorage.getItem(k)));
  assert.deepEqual(kept, ['{"format":"msn-browser-jour']);
});

await check('the sample journal still works and saves nothing', async () => {
  await phone.setOffline(false);
  const fresh = watch(await phone.newPage());
  await fresh.goto(origin + BASE);
  assert.equal(await fresh.locator('#out-rendered h1').textContent(), 'Wyckoff Structure Note');
  assert.ok((await fresh.locator('#out-rendered').textContent()).includes('Symbol: BTC'));
  await fresh.close();
});

await check('network: only this site\'s own files, GET only, no cookies', async () => {
  assert.deepEqual(requests.filter((r) => !/^(data|blob):/.test(r.url) && !r.url.startsWith(origin + BASE)), []);
  assert.deepEqual(requests.filter((r) => r.method !== 'GET'), []);
  assert.deepEqual(await phone.cookies(), []);
});

await check('a journal whose backup file is over 5 MB still restores', async () => {
  const ctx = await browser.newContext({ ...devices['iPhone 13'] });
  const big = watch(await ctx.newPage());
  await big.goto(origin + BASE + 'journal.html');
  await ctx.setOffline(true);
  // 40 notes of non-Latin text: inside browser storage, about 7 MB as a file.
  await big.evaluate(() => {
    const additions = Array.from({ length: 40 }, (_, i) => {
      const id = `2026-01-01-BIG${i}-4H`;
      return { id, meta: MSNJournal.defaultMeta(id, {}, MSNJournal.nowStamp()), markdown: '\u5e02'.repeat(60000) };
    });
    MSNStore.create(MSNStore.browserStorage()).applyImport(additions, []);
  });
  await toBackup(big);
  const file = await grab(big, '#download-backup', 'big-backup.json');
  assert.ok(fs.statSync(file.path).size > 5 * 1024 * 1024, 'the file must be over the old limit');
  await big.evaluate(() => localStorage.clear());
  await big.locator('#import-files').setInputFiles(file.path);
  await big.locator('#apply-import').click();
  assert.match(await text(big, '#status'), /40 added, 0 replaced/);
  assert.equal((await stored(big))['2026-01-01-BIG39-4H'].markdown.length, 60000);
  fs.rmSync(file.path);
  await ctx.close();
});

// ================= from disk, fully offline =================
await check('works from file:// with no network at all', async () => {
  const ctx = await browser.newContext({ ...devices['iPhone 13'], offline: true });
  const disk = watch(await ctx.newPage());
  await disk.goto(pathToFileURL(path.join(SITE, 'journal.html')).href);
  await createNote(disk, 'demo', '2026-03-12', 'smc');
  await disk.locator('#note-h', { hasText: '2026-03-12-DEMO-4H' }).waitFor();
  await disk.reload();
  await disk.locator('#note-h', { hasText: '2026-03-12-DEMO-4H' }).waitFor();
  await ctx.close();
});

// ================= desktop =================
// Generate fictional charts in memory, with no fixture files or image requests.
async function chart(page, type, width = 1500) {
  const data = await page.evaluate(([type,width]) => {
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = 400;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0,0,width,400);
    ctx.lineWidth = 6;
    ctx.strokeStyle = type === 'png' ? '#127970' : '#942544';
    ctx.moveTo(0,300);
    ctx.lineTo(500,180);
    ctx.lineTo(900,220);
    ctx.lineTo(width,type === 'png' ? 80 : 350);
    ctx.stroke();
    return canvas.toDataURL('image/' + type).split(',')[1];
  }, [type,width]);
  return {name:'fiction.' + type, mimeType:'image/' + type, buffer:Buffer.from(data,'base64')};
}

for (const width of [390,1280]) await check('local charts and private restore at ' + width, async () => {
  const ctx = await browser.newContext({ viewport:{width,height:844} });
  const p = watch(await ctx.newPage());
  await p.goto(origin + BASE + 'journal.html');
  await createNote(p,'demoa','2026-03-10','minimal');
  await p.locator('#note-h').waitFor();
  if (width === 390) await p.click('#tab-trade');
  await p.click('#f-status [data-value="closed"]');
  const before = p.locator('#chart-before');
  const png = await chart(p,'png');
  async function attach(slot,file) {
    await p.locator('#chart-' + slot).setInputFiles(file);
    await p.getByText('Preview only.',{exact:false}).waitFor();
    if (slot === 'before' && await p.locator('#save').isEnabled()) {
      await before.setInputFiles({...png,buffer:Buffer.from('<svg/>')});
      await p.getByText(/Previous chart unchanged/).waitFor();
      assert.equal(await p.evaluate(() =>
        window.dispatchEvent(new Event('beforeunload',{cancelable:true}))),false);
    }
    await p.getByLabel(slot + ' caption').fill('fictional level');
    if (slot === 'before' && await p.locator('#save').isEnabled()) {
      await p.click('#save');
      await p.getByText(/Save pending charts separately/).waitFor();
      assert.equal(await p.getByLabel('before caption').inputValue(),'fictional level');
      await p.locator('#charts img:visible').first().waitFor();
    }
    await p.getByRole('button',{name:new RegExp('^Save ' + slot + '$','i')}).click();
    await p.locator('#status',{hasText:new RegExp(slot + ' chart saved','i')}).waitFor();
  }
  await attach('before',png);
  await attach('after',await chart(p,'jpeg'));
  await p.reload();
  await p.locator('#charts img:visible').nth(1).waitFor();
  await phoneFriendly(p,'comparison');
  assert.equal(await p.locator('#charts img').first().evaluate(i => i.naturalWidth),1280);
  await p.locator('#charts').screenshot({path:path.join(OUT,width+'-charts.png')});
  const original = await raw(p);
  assert.doesNotMatch(original,/iVBOR/);
  for (const bad of [Buffer.from('<svg/>'),Buffer.alloc(8388609), (await chart(p,'png',4097)).buffer,
    Buffer.concat([png.buffer.subarray(0,33),png.buffer.subarray(-12)])]) {
    await before.setInputFiles({...png,buffer:bad});
    await p.getByText(/Previous chart unchanged/).waitFor();
    assert.equal(await raw(p),original);
  }
  await p.evaluate(() => {
    const put = IDBObjectStore.prototype.put;
    IDBObjectStore.prototype.put = function (...args) {
      IDBObjectStore.prototype.put = put;
      this.transaction.abort();
      throw new DOMException('full','QuotaExceededError');
    };
  });
  const replacement = await chart(p,'webp');
  await before.setInputFiles(replacement);
  await p.click('#charts fieldset:first-child button');
  await p.getByText(/Chart not saved/).waitFor();
  assert.equal(await raw(p),original);
  await attach('before',replacement);
  assert.notEqual(JSON.parse(original).notes[A].charts.before.key,(await stored(p))[A].charts.before.key);
  const md = await grab(p,'#download-meta','no-charts.md');
  assert.doesNotMatch(md.text,/fictional level|iVBOR|data:image|blob:/);
  await toBackup(p);
  const redacted = execFileSync(process.env.PYTHON || 'python3', ['-c',
    'import sys; from msn.share import build_share_copy; print(build_share_copy(sys.stdin.read(), {}, "demo")[0])'],
    {cwd:REPO, input:md.text, encoding:'utf8'});
  assert.doesNotMatch(redacted,/fictional level|iVBOR|data:image|blob:/);
  const plain = await grab(p,'#download-backup','plain.json');
  assert.doesNotMatch(plain.text,/charts|fictional level|iVBOR/);
  await p.check('#private-charts');
  const backup = await grab(p,'#download-backup','private.json');
  // Finish an older read after a newer selection has reached preview.
  await p.evaluate(() => {
    const read = File.prototype.text;
    File.prototype.text = function () {
      File.prototype.text = read;
      return new Promise(resolve => {
        window.finishRead = async () => resolve(await read.call(this));
      });
    };
  });
  await p.setInputFiles('#import-files',backup.path);
  await p.setInputFiles('#import-files',{name:'later.json',mimeType:'application/json',buffer:Buffer.from('{')});
  await p.getByText(/not valid JSON/).waitFor();
  await p.evaluate(() => window.finishRead());
  await p.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.match(await text(p,'#import-preview'),/not valid JSON/);
  const invalid = JSON.parse(backup.text);
  invalid.notes[0].charts.before.png = 'https://invalid.example';
  await p.setInputFiles('#import-files',{name:'broken.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(invalid))});
  await p.locator('#status',{hasText:'Invalid private'}).waitFor();
  await nav(p,'backup');
  await open(p,A);
  await p.getByText('Remove Before').click();
  await p.locator('#status',{hasText:'chart removed'}).waitFor();
  assert.equal((await stored(p))[A].charts.before,undefined);
  await toBackup(p);
  await p.setInputFiles('#import-files',backup.path);
  await p.getByText(/replace both slots/).waitFor();
  assert.ok(await p.getByLabel('Keep mine').isChecked());
  await p.getByLabel("Use the file's version").check();
  await p.click('#apply-import');
  await p.click('#confirm-ok');
  await p.locator('#status',{hasText:'1 replaced'}).waitFor();
  await nav(p,'backup');
  await open(p,A);
  await p.locator('#charts img:visible').nth(1).waitFor();
  await p.click('#delete');
  await p.click('#confirm-ok');
  await p.locator('#view-list').waitFor();
  assert.deepEqual(await stored(p),{});
  await toBackup(p);
  await p.setInputFiles('#import-files',backup.path);
  await p.click('#apply-import');
  await p.locator('#status',{hasText:'1 added'}).waitFor();
  assert.equal((await stored(p))[A].charts.before.caption,'fictional level');
  await p.evaluate(() => new Promise((resolve,reject) => {
    const req = indexedDB.deleteDatabase('WalterMustang.market-structure-notes.journal.charts.v1');
    req.onsuccess = () => resolve();
    req.onerror = () => reject(req.error);
  }));
  await p.setInputFiles('#import-files',backup.path);
  await p.getByText(/missing image data/).waitFor();
  await p.getByLabel("Use the file's version").check();
  await p.click('#apply-import');
  await p.click('#confirm-ok');
  await p.locator('#status',{hasText:'1 replaced'}).waitFor();
  await nav(p,'backup');
  await open(p,A);
  await p.locator('#charts img:visible').nth(1).waitFor();

  // Only B is selected. A's conflicting Before image must never be staged.
  await toBackup(p);
  const mixed = JSON.parse(backup.text);
  const other = structuredClone(mixed.notes[0]);
  other.id = other.meta.id = B;
  delete other.charts.before;
  mixed.notes.push(other);
  mixed.count++;
  mixed.notes[0].markdown += ' changed';
  await p.evaluate(() => {
    window.writes = [];
    const put = IDBObjectStore.prototype.put;
    IDBObjectStore.prototype.put = function (data,key) {
      window.writes.push(key);
      return put.call(this,data,key);
    };
  });
  await p.setInputFiles('#import-files',{name:'mixed.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(mixed))});
  await p.getByLabel('Keep mine').waitFor();
  await p.click('#apply-import');
  await p.locator('#status',{hasText:'1 added'}).waitFor();
  assert.deepEqual(await p.evaluate(() => window.writes),[(await stored(p))[B].charts.after.key]);
  await ctx.close();
});

await check('desktop: note and trade side by side, create and save', async () => {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const desk = watch(await ctx.newPage());
  await desk.goto(origin + BASE + 'journal.html');
  await ctx.setOffline(true);
  await createNote(desk, 'demo', '2026-03-12', 'wyckoff');
  await desk.locator('#note-h').waitFor();
  assert.ok(await desk.getByRole('tab', { name: 'Note' }).isHidden());
  const n = await desk.locator('#pane-note').boundingBox();
  const t = await desk.locator('#pane-trade').boundingBox();
  assert.ok(n && t && t.x > n.x + n.width - 2 && Math.abs(t.y - n.y) < 40, JSON.stringify({ n, t }));
  await desk.locator('#f-status [data-value="paper"]').click();
  await desk.getByLabel('Phase', { exact: true }).fill('Re-accumulation (fictional)');
  await desk.keyboard.press('Control+s');
  assert.match(await desk.locator('#status').textContent(), /Saved in this browser/);
  assert.ok(await desk.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  await desk.screenshot({ path: path.join(OUT, 'desktop-note.png') });
  await desk.locator('.links [data-go=""]').click();
  await desk.screenshot({ path: path.join(OUT, 'desktop-list.png') });
  await ctx.close();
});

await browser.close();
server.close();
for (const [s, n] of results) console.log(`${s === 'ok' ? '✓' : '✗'} ${n}`);
const failed = results.filter(([s]) => s !== 'ok');
console.log(failed.length ? `\n${failed.length} FAILED` : `\nall ${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
