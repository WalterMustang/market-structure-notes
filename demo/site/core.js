/*
 * Market Structure Notes demo: pure logic, no DOM, no network, no storage.
 *
 * Mirrors what `msn new` does (msn/cli.py: substitute() + create_note()) so a
 * downloaded file is the same Markdown the CLI writes:
 *   - {{date}} / {{symbol}} / {{timeframe}} are substituted, symbol and
 *     timeframe upper-cased
 *   - the note ID / filename is YYYY-MM-DD-SYMBOL-TIMEFRAME.md
 *   - symbol/timeframe follow the CLI's filename-safe rule (_valid_note_part)
 * With every field left at the template's own text, buildMarkdown() returns
 * the template exactly as `msn new` would write it (tests/test_demo.py).
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) { module.exports = api; }
  else { root.MSNCore = api; }
})(typeof self !== 'undefined' ? self : globalThis, function () {
  'use strict';

  // Same rule as msn/cli.py _NOTE_PART_RE / _valid_note_part.
  var PART_RE = /^[A-Za-z0-9][A-Za-z0-9_.]{0,31}$/;

  function validPart(value) {
    return PART_RE.test(value || '') && String(value).indexOf('..') === -1;
  }

  function validDate(value) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value || '')) return false;
    var d = new Date(value + 'T00:00:00Z');
    return !isNaN(d.getTime()) && d.toISOString().slice(0, 10) === value;
  }

  // Returns {symbol, timeframe, date}: an error message, or null when fine.
  function validateMeta(meta) {
    var rule = "Use letters, digits, '_' or '.' (max 32), as `msn new` does.";
    return {
      symbol: validPart(meta.symbol) ? null : 'Symbol: ' + rule,
      timeframe: validPart(meta.timeframe) ? null : 'Timeframe: ' + rule,
      date: validDate(meta.date) ? null : 'Date must be a real day, YYYY-MM-DD.'
    };
  }

  function isValid(meta) {
    var e = validateMeta(meta);
    return !e.symbol && !e.timeframe && !e.date;
  }

  function noteFilename(meta) {
    return meta.date + '-' + String(meta.symbol).toUpperCase() + '-' +
      String(meta.timeframe).toUpperCase() + '.md';
  }

  // Split a template into fixed text lines and editable fields. A field is a
  // bullet: "- Label: value" (labelled) or a bare "- value" (as in minimal).
  function parseTemplate(text) {
    var lines = [], fields = [], seen = {}, section = '';
    text.split('\n').forEach(function (raw) {
      var h = /^##[ \t]+(.*)$/.exec(raw);
      if (h) { section = h[1].trim(); lines.push({ kind: 'text', raw: raw }); return; }

      var m = /^(- ([^:]+?):)([ \t]*)(.*)$/.exec(raw), f = null;
      if (m) {
        f = { section: section, label: m[2].trim(), prefix: m[1], sep: m[3], hint: m[4], bare: false };
      } else {
        m = /^(-)(?:([ \t]+)(.*))?$/.exec(raw);
        if (m) f = { section: section, label: '', prefix: m[1], sep: m[2] || '', hint: m[3] || '', bare: true };
      }
      if (!f) { lines.push({ kind: 'text', raw: raw }); return; }

      var id = f.section + '::' + f.label;
      seen[id] = (seen[id] || 0) + 1;
      f.id = seen[id] > 1 ? id + '#' + seen[id] : id;
      fields.push(f);
      lines.push({ kind: 'field', index: fields.length - 1 });
    });

    var first = (lines[0] && lines[0].raw) || '';
    var sections = [], byName = {};
    fields.forEach(function (f) {
      if (!byName[f.section]) { byName[f.section] = { name: f.section, fields: [] }; sections.push(byName[f.section]); }
      byName[f.section].fields.push(f);
    });
    return { title: first.replace(/^#\s*/, ''), lines: lines, fields: fields, sections: sections };
  }

  // Field values as the template ships them (the hint text, often empty).
  function templateDefaults(parsed) {
    var v = {};
    parsed.fields.forEach(function (f) { v[f.id] = f.hint; });
    return v;
  }

  // One value per field. Blank lines go and continuation lines are indented, so
  // typed text can never add a heading or a new bullet to the note's structure.
  function normalizeValue(value) {
    return String(value == null ? '' : value).replace(/\r\n?/g, '\n').split('\n')
      .map(function (s) { return s.trim(); }).filter(Boolean).join('\n  ');
  }

  function emitField(f, value) {
    var v = normalizeValue(value);
    return v === '' ? f.prefix + f.sep : f.prefix + (f.sep || ' ') + v;
  }

  // Same as msn/cli.py substitute(): unknown placeholders stay as they are.
  function substitute(raw, values) {
    return raw.replace(/\{\{(\w+)\}\}/g, function (m, key) {
      return Object.prototype.hasOwnProperty.call(values, key) ? String(values[key]) : m;
    });
  }

  function buildMarkdown(parsed, meta, fieldValues) {
    var vals = {
      date: meta.date,
      symbol: String(meta.symbol).toUpperCase(),
      timeframe: String(meta.timeframe).toUpperCase()
    };
    return parsed.lines.map(function (line) {
      if (line.kind === 'text') return substitute(line.raw, vals);
      var f = parsed.fields[line.index];
      return emitField(f, fieldValues[f.id] === undefined ? f.hint : fieldValues[f.id]);
    }).join('\n');
  }

  // Tiny Markdown subset -> blocks, for the rendered preview. The page builds
  // DOM from these with textContent only, so typed text is never parsed as HTML.
  function renderBlocks(md) {
    var blocks = [], para = null, item = null;
    function endPara() { para = null; }
    md.split('\n').forEach(function (line) {
      var m;
      if ((m = /^(#{1,2})\s+(.*)$/.exec(line))) {
        endPara(); item = null; blocks.push({ type: m[1].length === 1 ? 'h1' : 'h2', text: m[2] });
      } else if ((m = /^-(?:\s+(.*))?$/.exec(line))) {
        endPara();
        var body = m[1] || '', lm = /^([^:]+):\s*(.*)$/.exec(body);
        item = { type: 'li', label: lm ? lm[1] : '', lines: [lm ? lm[2] : body] };
        blocks.push(item);
      } else if (item && /^\s{2,}\S/.test(line)) {
        item.lines.push(line.trim());
      } else if (line.trim() === '') {
        endPara(); item = null;
      } else {
        item = null;
        if (!para) { para = { type: 'p', lines: [] }; blocks.push(para); }
        para.lines.push(line);
      }
    });
    return blocks;
  }

  return {
    validPart: validPart, validDate: validDate, validateMeta: validateMeta, isValid: isValid,
    noteFilename: noteFilename, parseTemplate: parseTemplate, templateDefaults: templateDefaults,
    normalizeValue: normalizeValue, buildMarkdown: buildMarkdown, renderBlocks: renderBlocks
  };
});
