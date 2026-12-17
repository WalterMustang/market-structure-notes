// Prints the demo's exports as JSON, using the same core.js the page runs.
// Used by tests/test_demo.py. Usage: node demo/e2e/export.mjs
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const require = createRequire(import.meta.url);
const site = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'site');
require(path.join(site, 'templates.js'));
require(path.join(site, 'sample.js'));
const core = require(path.join(site, 'core.js'));
const T = globalThis.MSN_TEMPLATES, S = globalThis.MSN_SAMPLE;

const out = { sample: {}, blank: {}, fieldIds: {}, sampleIds: {}, edge: {} };
const meta = S.meta;
for (const k of Object.keys(T)) {
  const p = core.parseTemplate(T[k]);
  out.fieldIds[k] = p.fields.map((f) => f.id);
  out.sampleIds[k] = Object.keys(S.values[k] || {});
  out.sample[k] = { filename: core.noteFilename(meta), markdown: core.buildMarkdown(p, meta, { ...core.templateDefaults(p), ...S.values[k] }) };
  // Template left exactly as shipped, lower-case symbol/timeframe to check upper-casing.
  out.blank[k] = core.buildMarkdown(p, { date: '2026-03-02', symbol: 'sol', timeframe: '15m' }, core.templateDefaults(p));
}
// Hostile input must not be able to add headings, bullets or placeholders.
const p = core.parseTemplate(T.minimal);
const vals = core.templateDefaults(p);
vals['Observation::'] = 'line one\n\n## Injected heading\n- injected bullet\n{{symbol}}';
out.edge.minimal = core.buildMarkdown(p, meta, vals);
console.log(JSON.stringify(out));
