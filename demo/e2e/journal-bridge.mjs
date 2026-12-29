// Runs the journal's own modules for tests/test_browser_journal.py.
// Reads {op, ...} as JSON on stdin and prints the result as JSON.
import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const site = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'site');
require(path.join(site, 'templates.js'));
const journal = require(path.join(site, 'journal-core.js'));
const storeLib = require(path.join(site, 'journal-store.js'));
const templates = globalThis.MSN_JOURNAL_TEMPLATES;

// A localStorage stand-in. `fail` makes writes throw, as a full or blocked one does.
function fakeStorage(initial) {
  const items = new Map(Object.entries(initial || {}));
  const storage = {
    fail: false,
    getItem: (k) => (items.has(k) ? items.get(k) : null),
    setItem: (k, v) => {
      if (storage.fail) { const e = new Error('quota'); e.name = 'QuotaExceededError'; throw e; }
      items.set(k, String(v));
    },
    removeItem: (k) => { items.delete(k); },
    dump: () => Object.fromEntries(items),
  };
  return storage;
}

const ops = {
  scorecard: (q) => journal.scorecard(q.notes, q.filters),
  templates: () => templates,
  newNote: (q) => journal.newNote(templates, q.template, q.input, q.now),
  edit: (q) => {
    const before = journal.formFromMeta(q.meta);
    return journal.applyForm(q.meta, before, { ...before, ...q.changes }, q.now);
  },
  deriveR: (q) => q.pnls.map((p) => journal.deriveR(p)),
  validIds: (q) => q.ids.map((id) => journal.validNoteId(id)),
  parseNumbers: (q) => q.texts.map((t) => journal.parseNumber(t)),
  frontmatter: (q) => journal.buildFrontmatterFile(q.meta, q.markdown),
  readImport: (q) => journal.readImport(q.files, q.now),
  plan: (q) => {
    const parsed = journal.readImport(q.files, q.now);
    return { parsed, plan: journal.planImport(q.notes, parsed.entries) };
  },
  backup: (q) => journal.buildBackup(q.notes, q.now),
  search: (q) => journal.searchNotes(q.notes, q.query, q.status),
  lineDiff: (q) => journal.lineDiff(q.mine, q.theirs),
  fields: (q) => q.texts.map((text) => {
    const segments = journal.splitNote(text, q.template && templates[q.template].text);
    const unchanged = journal.joinNote(segments);
    const found = segments.filter((s) => s.field).map((s) => ({ section: s.section, label: s.label, value: s.value }));
    for (const [index, value] of q.edits || []) journal.setField(segments.filter((s) => s.field)[index], value);
    return { unchanged, fields: found, edited: journal.joinNote(segments) };
  }),
  // steps: [method, ...args], plus ['fail', bool] and ['put', key, value].
  store: (q) => {
    const storage = q.blocked ? null : fakeStorage(q.initial);
    const store = storeLib.create(storage, () => q.now || '2026-03-12T00:00:00.000000Z');
    const results = q.steps.map(([method, ...args]) => {
      if (method === 'fail') { storage.fail = args[0]; return null; }
      if (method === 'put') { storage.setItem(args[0], args[1]); return null; }
      if (method === 'dump') return storage.dump();
      return store[method](...args);
    });
    return { results, items: storage ? storage.dump() : {} };
  },
};

const request = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(ops[request.op](request) ?? null));
