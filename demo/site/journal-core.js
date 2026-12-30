/*
 * Market Structure Notes journal: pure logic. No DOM, no network, no storage.
 *
 * Mirrors the parts of the Python tool a browser journal needs, so a record
 * means the same thing in both places:
 *   - note ID rule             msn/cli.py  _valid_note_id
 *   - metadata shape           msn/store.py _default_meta, _default_pnl
 *   - planned and realized R   msn/store.py _derive_r, set_note_meta
 *   - Markdown + frontmatter   msn/cli.py  _build_yaml_frontmatter, _parse_frontmatter
 * tests/test_browser_journal.py checks these against the real Python code.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) { module.exports = factory(require('./core.js')); }
  else { root.MSNJournal = factory(root.MSNCore); }
})(typeof self !== 'undefined' ? self : globalThis, function (core) {
  'use strict';

  var ID_RE = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/;
  var STATUSES = ['idea', 'paper', 'closed'];
  var DIRECTIONS = ['long', 'short'];
  var RESULTS = ['win', 'loss', 'breakeven'];
  var PRICE_KEYS = ['entry', 'stop', 'target', 'exit'];
  var R_KEYS = ['rr', 'realized_r'];
  // Same order as the frontmatter `msn export --format markdown` writes.
  var PNL_KEYS = ['direction', 'entry', 'stop', 'target', 'exit', 'rr', 'rr_source',
    'realized_r', 'realized_r_source', 'result'];
  var TEXT_KEYS = ['symbol', 'timeframe', 'template', 'template_hash'];
  var TIME_KEYS = ['created_at', 'updated_at', 'closed_at'];

  var BACKUP_FORMAT = 'msn-browser-backup';
  var BACKUP_VERSION = 1;
  var STRUCTURED_VERSION = '0.2';   // msn export --format structured
  // A backup must always restore, so .json is allowed far more than browser
  // storage holds (about 5 million characters, larger again as indented UTF-8).
  var LIMITS = { fileBytes: 5 * 1024 * 1024, jsonBytes: 32 * 1024 * 1024, markdown: 200000, notes: 20000 };

  function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
  function isObject(v) { return v !== null && typeof v === 'object' && !Array.isArray(v); }
  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function oneLine(v, max) { return typeof v === 'string' && v.length <= max && !/[\r\n\u2028\u2029]/.test(v); }

  function validNoteId(id) {
    return typeof id === 'string' && ID_RE.test(id) && id.indexOf('..') === -1;
  }

  // Same shape as Python's datetime.utcnow().isoformat() + "Z" (microseconds),
  // because `msn import` compares updated_at as text.
  function nowStamp(date) { return (date || new Date()).toISOString().replace(/Z$/, '000Z'); }

  function normalizeText(text) {
    return String(text).replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
  }

  function defaultPnl() {
    var p = {};
    PNL_KEYS.forEach(function (k) { p[k] = null; });
    return p;
  }

  function defaultMeta(id, fields, now) {
    var f = fields || {};
    return {
      id: id, status: 'idea',
      symbol: String(f.symbol || '').toUpperCase(),
      timeframe: String(f.timeframe || '').toUpperCase(),
      template: f.template || '', template_hash: f.template_hash || '',
      pnl: defaultPnl(), tags: [],
      created_at: now, updated_at: now, closed_at: null
    };
  }

  // Metadata for a plain .md file, detected the way msn migrates one.
  function metaFromMarkdown(id, markdown, now) {
    var lines = markdown.split('\n'), first = (lines[0] || '').toLowerCase();
    var found = [['wyckoff', 'wyckoff'], ['smc', 'smc'], ['ict', 'smc'], ['price action', 'price-action'],
      ['volume', 'volume-profile'], ['macro', 'macro'], ['session', 'session']]
      .filter(function (p) { return first.indexOf(p[0]) !== -1; })[0];
    var fields = { template: found ? found[1] : 'minimal' };
    lines.forEach(function (line) {
      var m = /^(symbol|timeframe):(.*)$/i.exec(line);
      if (m && oneLine(m[2].trim(), 200)) fields[m[1].toLowerCase()] = m[2].trim();
    });
    return defaultMeta(id, fields, now);
  }

  // --- R values ---------------------------------------------------------------
  // Python's round(x, 2): nearest, with exact ties going to the even digit.
  // Only odd multiples of 1/8 can be an exact tie at two decimals.
  function round2(x) {
    var eighths = x * 8;
    if (Number.isInteger(eighths) && Math.abs(eighths % 2) === 1) {
      var low = Math.floor(x * 100);
      return (low % 2 === 0 ? low : low + 1) / 100;
    }
    return Number(x.toFixed(2));
  }

  // Keep calculated R in step with the prices; never replace a typed override.
  function deriveR(pnl) {
    function num(x) { return typeof x === 'number' && isFinite(x) ? x : null; }
    var entry = num(pnl.entry), stop = num(pnl.stop), exit = num(pnl.exit), target = num(pnl.target);
    var risk = entry !== null && stop !== null ? Math.abs(entry - stop) : 0;
    var sign = pnl.direction === 'long' ? 1 : (pnl.direction === 'short' ? -1 : null);
    var calculated = {
      rr: risk && target !== null ? round2(Math.abs(target - entry) / risk) : null,
      realized_r: risk && exit !== null && sign !== null ? round2(sign * (exit - entry) / risk) : null
    };
    R_KEYS.forEach(function (metric) {
      var source = metric + '_source';
      var value = num(calculated[metric]);
      var empty = pnl[metric] === null || pnl[metric] === undefined;
      if (pnl[source] === 'derived' || (empty && value !== null)) {
        pnl[metric] = value;
        pnl[source] = 'derived';
      }
    });
    return pnl;
  }

  // --- the trade form ----------------------------------------------------------
  // A typed price or R value: {value} (null when blank) or {error}.
  function parseNumber(text) {
    var t = String(text === null || text === undefined ? '' : text).trim().replace(/^\u2212/, '-');
    if (t === '') return { value: null };
    if (/^[+-]?[1-9]\d{0,2},\d{3}$/.test(t)) {
      return { error: 'Is "' + t + '" a thousands separator or a decimal? Remove the comma, or use a dot.' };
    }
    // A single comma is read as a decimal point (phone keypads in many regions).
    if (/^[+-]?(\d+([.,]\d*)?|[.,]\d+)$/.test(t)) {
      var v = Number(t.replace(',', '.'));
      if (isFinite(v) && Math.abs(v) <= 1e15) return { value: v };
    }
    return { error: 'Enter a plain number without separators, like 105000 or 0.5.' };
  }

  function parseTags(text) {
    var out = [];
    String(text || '').split(/[,\n]/).forEach(function (t) {
      t = t.trim();
      if (t && out.indexOf(t) === -1) out.push(t);
    });
    return out;
  }

  function formFromMeta(meta) {
    var p = meta.pnl || {};
    function s(v) { return v === null || v === undefined ? '' : String(v); }
    return {
      status: meta.status || 'idea', direction: s(p.direction), result: s(p.result),
      entry: s(p.entry), stop: s(p.stop), target: s(p.target), exit: s(p.exit),
      // A calculated R is shown as the placeholder, not as a typed override.
      rr: p.rr_source === 'derived' ? '' : s(p.rr),
      realized_r: p.realized_r_source === 'derived' ? '' : s(p.realized_r),
      tags: (meta.tags || []).join(', ')
    };
  }

  // Apply only the form values the person changed (before -> after), so anything
  // the form cannot show exactly is left as stored.
  function applyForm(meta, before, after, now) {
    var next = clone(meta), errors = {};
    var pnl = next.pnl = Object.assign(defaultPnl(), next.pnl);
    function changed(k) { return after[k] !== before[k]; }

    if (changed('status') && STATUSES.indexOf(after.status) !== -1) {
      next.status = after.status;
      // Stamped once, when the note is first closed (msn set_status).
      if (after.status === 'closed' && !next.closed_at) next.closed_at = now;
    }
    if (changed('direction')) pnl.direction = DIRECTIONS.indexOf(after.direction) !== -1 ? after.direction : null;
    if (changed('result')) pnl.result = RESULTS.indexOf(after.result) !== -1 ? after.result : null;
    PRICE_KEYS.concat(R_KEYS).forEach(function (k) {
      if (!changed(k)) return;
      var parsed = parseNumber(after[k]);
      if (parsed.error) { errors[k] = parsed.error; return; }
      pnl[k] = parsed.value;
      // Clearing an override returns the value to "calculated" (msn set_note_meta).
      if (R_KEYS.indexOf(k) !== -1) pnl[k + '_source'] = parsed.value === null ? 'derived' : 'manual';
    });
    if (changed('tags')) next.tags = parseTags(after.tags);
    deriveR(pnl);
    next.updated_at = now;
    return { meta: next, errors: errors };
  }

  // --- new notes ----------------------------------------------------------------
  // The same file and record `msn new` creates. templates: {name: {text, hash}}.
  function newNote(templates, name, input, now) {
    var meta = {
      symbol: String(input.symbol || '').trim(),
      timeframe: String(input.timeframe || '').trim(),
      date: String(input.date || '').trim()
    };
    var found = core.validateMeta(meta), errors = {};
    Object.keys(found).forEach(function (k) { if (found[k]) errors[k] = found[k]; });
    if (!has(templates, name)) errors.template = 'Choose a template.';
    if (Object.keys(errors).length) return { errors: errors };
    var markdown = core.buildMarkdown(core.parseTemplate(templates[name].text), meta, {});
    var id = core.noteFilename(meta).slice(0, -3);
    return {
      id: id,
      markdown: markdown,
      meta: defaultMeta(id, {
        symbol: meta.symbol, timeframe: meta.timeframe,
        template: name, template_hash: templates[name].hash
      }, now)
    };
  }

  // --- field view of a note's own text ----------------------------------------
  // Split a note into verbatim text and editable bullet fields. A field owns its
  // bullet line plus the indented lines under it. joinNote(splitNote(x)) === x.
  // With the note's template, "- Label: value" is a label only if the template
  // has that label, so typed text such as "Note: ..." in a plain bullet stays
  // editable text. Without one, every such bullet counts as labelled.
  function splitNote(markdown, templateText) {
    var lines = markdown.split('\n'), segments = [], section = '', labels = null;
    if (templateText !== undefined) {
      labels = {};
      core.parseTemplate(templateText).fields.forEach(function (f) { if (!f.bare) labels['$' + f.label] = true; });
    }
    for (var i = 0; i < lines.length; i++) {
      var raw = lines[i];
      var h = /^##[ \t]+(.*)$/.exec(raw);
      if (h) section = h[1].trim();
      var m = /^(- ([^:]+?):)(?:([ \t]+)(.*))?$/.exec(raw), f = null;
      if (m && (!labels || labels['$' + m[2].trim()])) {
        f = { label: m[2].trim(), prefix: m[1], sep: m[3] || '', value: m[4] || '' };
      } else {
        m = /^(-)(?:([ \t]+)(.*))?$/.exec(raw);
        if (m) f = { label: '', prefix: m[1], sep: m[2] || '', value: m[3] || '' };
      }
      if (!f) { segments.push({ field: false, raw: [raw] }); continue; }
      f.field = true;
      f.section = section;
      f.raw = [raw];
      var parts = [f.value];
      while (i + 1 < lines.length && /^[ \t]{2,}\S/.test(lines[i + 1])) {
        f.raw.push(lines[++i]);
        parts.push(lines[i].replace(/^[ \t]{2}/, ''));
      }
      f.value = parts.join('\n');
      segments.push(f);
    }
    return segments;
  }

  // Rewrite one field's lines. Typed text cannot add a heading or bullet line:
  // every line after the first is indented. Its own indentation is kept, so
  // nested lists stay nested, and a value that starts below the label stays there.
  function setField(segment, value) {
    var lines = String(value).replace(/\r\n?/g, '\n').split('\n');
    var first = lines.shift().trim();
    var rest = lines.filter(function (l) { return l.trim() !== ''; })
      .map(function (l) { return '  ' + l.replace(/\s+$/, ''); });
    var head = segment.prefix + (first === '' ? segment.sep : (segment.sep || ' ') + first);
    segment.value = value;
    segment.raw = [head].concat(rest);
  }

  function joinNote(segments) {
    return segments.map(function (s) { return s.raw.join('\n'); }).join('\n');
  }

  // --- Markdown with msn frontmatter -------------------------------------------
  // How Python prints a float, so prices and R read back as the CLI wrote them.
  function pyFloat(x) {
    if (x === 0) return Object.is(x, -0) ? '-0.0' : '0.0';
    if (Math.abs(x) >= 1e16 || Math.abs(x) < 1e-4) {
      return x.toExponential().replace(/e([+-])(\d)$/, 'e$10$2');
    }
    var t = String(x);
    return t.indexOf('.') === -1 ? t + '.0' : t;
  }

  function buildFrontmatterFile(meta, markdown) {
    var lines = ['---', 'id: ' + (meta.id || ''), 'status: ' + (meta.status || 'idea')];
    ['symbol', 'timeframe', 'template'].forEach(function (k) { if (meta[k]) lines.push(k + ': ' + meta[k]); });
    var pnl = meta.pnl || {};
    var present = PNL_KEYS.filter(function (k) { return pnl[k] !== null && pnl[k] !== undefined; });
    if (present.length) {
      lines.push('pnl:');
      present.forEach(function (k) {
        lines.push('  ' + k + ': ' + (typeof pnl[k] === 'number' ? pyFloat(pnl[k]) : pnl[k]));
      });
    }
    if (meta.tags && meta.tags.length) {
      lines.push('tags:');
      meta.tags.forEach(function (t) { lines.push('  - ' + t); });
    }
    TIME_KEYS.forEach(function (k) { if (meta[k]) lines.push(k + ': ' + meta[k]); });
    lines.push('---');
    return lines.join('\n') + '\n' + markdown;
  }

  // {meta, body} for a file with an msn frontmatter block, {error} for a broken
  // one, or null for plain Markdown (including other tools' frontmatter).
  function parseFrontmatterFile(text) {
    var lines = text.split('\n');
    if (lines[0].trim() !== '---') return null;
    var meta = {}, section = null, end = -1;
    for (var i = 1; i < lines.length; i++) {
      var stripped = lines[i].trim();
      if (stripped === '---') { end = i; break; }
      if (!stripped) continue;
      var colon = stripped.indexOf(':');
      var key = stripped.slice(0, colon).trim(), value = stripped.slice(colon + 1).trim();
      if (!/^[ \t]/.test(lines[i])) {
        section = null;
        if (stripped === 'pnl:') { meta.pnl = {}; section = 'pnl'; }
        else if (stripped === 'tags:') { meta.tags = []; section = 'tags'; }
        else if (colon !== -1 && key !== '__proto__') meta[key] = value;
      } else if (section === 'tags' && stripped.charAt(0) === '-') {
        meta.tags.push(stripped.slice(1).trim());
      } else if (section === 'pnl' && colon !== -1 && key !== '__proto__') {
        var numeric = PRICE_KEYS.concat(R_KEYS).indexOf(key) !== -1 &&
          /^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$/.test(value);
        meta.pnl[key] = numeric ? Number(value) : value;
      }
    }
    if (!has(meta, 'id') || !has(meta, 'status')) return null;
    if (end === -1) return { error: 'the metadata block at the top is not closed' };
    return { meta: meta, body: lines.slice(end + 1).join('\n') };
  }

  // --- validation --------------------------------------------------------------
  // Check one incoming note. Returns {id, meta, markdown, hasMeta} or {error}.
  // Unknown metadata keys are kept.
  function normalizeNote(raw, now) {
    if (!isObject(raw)) return { error: 'not a note record' };
    var id = raw.id;
    if (!validNoteId(id)) {
      return { error: 'unsupported note ID ' + JSON.stringify(String(id).slice(0, 80)) +
        ' (letters, digits, "_", "." and "-" only)' };
    }
    if (typeof raw.markdown !== 'string') return { error: 'no note text' };
    var markdown = normalizeText(raw.markdown);
    if (markdown.length > LIMITS.markdown) return { error: 'note text is too long' };

    var given = raw.meta;
    if (given === undefined || given === null || (isObject(given) && !Object.keys(given).length)) {
      return { id: id, markdown: markdown, meta: metaFromMarkdown(id, markdown, now), hasMeta: false };
    }
    if (!isObject(given)) return { error: 'metadata is not an object' };
    var meta = clone(given);
    if (meta.id && meta.id !== id) return { error: 'metadata belongs to a different note ID' };
    meta.id = id;
    if (meta.status === undefined || meta.status === null) meta.status = 'idea';
    if (STATUSES.indexOf(meta.status) === -1) return { error: 'status must be idea, paper or closed' };

    var bad = null;
    TEXT_KEYS.concat(TIME_KEYS).forEach(function (k) {
      var v = meta[k];
      if (typeof v === 'number') v = String(v);
      if (v === undefined || v === null || v === '') v = TIME_KEYS.indexOf(k) !== -1 ? null : '';
      else if (!oneLine(v, 200)) bad = k + ' is not a single line of text';
      meta[k] = v;
    });
    if (bad) return { error: bad };

    var tags = meta.tags;
    if (tags === undefined || tags === null || tags === '') tags = [];
    if (!Array.isArray(tags)) tags = [tags];
    tags = tags.map(function (t) { return typeof t === 'number' ? String(t) : t; });
    if (!tags.every(function (t) { return oneLine(t, 200); })) return { error: 'tags must be short lines of text' };
    meta.tags = tags;

    if (meta.pnl !== undefined && meta.pnl !== null && !isObject(meta.pnl)) return { error: 'pnl is not an object' };
    var pnl = meta.pnl = Object.assign(defaultPnl(), meta.pnl);
    PNL_KEYS.forEach(function (k) { if (pnl[k] === '' || pnl[k] === undefined) pnl[k] = null; });
    PRICE_KEYS.concat(R_KEYS).forEach(function (k) {
      if (pnl[k] !== null && !(typeof pnl[k] === 'number' && isFinite(pnl[k]))) bad = k + ' is not a number';
    });
    if (pnl.direction !== null && DIRECTIONS.indexOf(pnl.direction) === -1) bad = 'direction must be long or short';
    if (pnl.result !== null && RESULTS.indexOf(pnl.result) === -1) bad = 'result must be win, loss or breakeven';
    R_KEYS.forEach(function (k) {
      if (pnl[k + '_source'] !== null && !oneLine(pnl[k + '_source'], 20)) bad = k + '_source is not text';
    });
    if (bad) return { error: bad };
    return { id: id, markdown: markdown, meta: meta, hasMeta: true };
  }

  // --- import and backup --------------------------------------------------------
  // files: [{name, text}] -> {entries, rejected: [{name, reason}]}. Changes nothing.
  function readImport(files, now) {
    var entries = [], rejected = [];
    function take(raw, name, source) {
      var note = normalizeNote(raw, now);
      if (note.error) { rejected.push({ name: name, reason: note.error }); return; }
      // `msn import` recalculates R from frontmatter, so do the same here.
      if (source === 'frontmatter') deriveR(note.meta.pnl);
      if (source === 'private') note.charts = raw.charts;
      note.source = source;
      note.name = name;
      entries.push(note);
    }

    files.forEach(function (file) {
      var name = String(file.name), text = normalizeText(file.text);
      function reject(reason) { rejected.push({ name: name, reason: reason }); }

      if (/\.json$/i.test(name) || text.trim().charAt(0) === '{') {
        var data;
        try { data = JSON.parse(text); } catch (e) { return reject('not valid JSON (damaged or cut off)'); }
        var backup = isObject(data) && data.format === BACKUP_FORMAT;
        var privateFile = backup && data.version === 2 && data.private === true;
        if (backup && !privateFile && data.version !== BACKUP_VERSION) return reject('backup version ' + data.version + ' is not supported');
        var structured = isObject(data) && !data.format && data.version === STRUCTURED_VERSION;
        if ((!backup && !structured) || !Array.isArray(data.notes)) {
          return reject('not a journal backup or an `msn export --format structured` file');
        }
        if (data.notes.length > LIMITS.notes) return reject('too many notes');
        if (privateFile && (data.count !== data.notes.length || data.notes.some(n =>
          !isObject(n) || !isObject(n.charts) || !isObject(n.meta) || n.meta.id !== n.id || normalizeNote(n, now).error))) {
          return reject('invalid private backup');
        }
        data.notes.forEach(function (n, i) {
          take(n, name + ' #' + (i + 1) + (n && n.id ? ' (' + String(n.id).slice(0, 80) + ')' : ''),
            privateFile ? 'private' : backup ? 'backup' : 'structured');
        });
      } else if (/\.(md|markdown|txt)$/i.test(name)) {
        var stem = name.replace(/\.(md|markdown|txt)$/i, '');
        var fm = parseFrontmatterFile(text);
        if (fm && fm.error) return reject(fm.error);
        if (fm) take({ id: fm.meta.id || stem, meta: fm.meta, markdown: fm.body }, name, 'frontmatter');
        else take({ id: stem, markdown: text }, name, 'markdown');
      } else {
        reject('only .json and .md files can be imported');
      }
    });

    // Two files for one note: there is no safe way to pick, so take neither.
    var seen = {};
    entries.forEach(function (e) { var k = '$' + e.id.toLowerCase(); seen[k] = (seen[k] || 0) + 1; });
    entries = entries.filter(function (e) {
      if (seen['$' + e.id.toLowerCase()] === 1) return true;
      rejected.push({ name: e.name, reason: 'note ' + e.id + ' appears more than once in this selection' });
      return false;
    });
    return { entries: entries, rejected: rejected };
  }

  // What the stored note would become if the incoming one replaced it.
  function mergeOver(current, entry) {
    if (!entry.hasMeta) return { meta: clone(current.meta), markdown: entry.markdown };
    var incoming = clone(entry.meta);
    if (entry.source === 'frontmatter') {
      // Frontmatter never carries these, so keep what is stored.
      delete incoming.template_hash;
      if (!incoming.created_at) delete incoming.created_at;
    }
    var meta = Object.assign(clone(current.meta), incoming);
    meta.pnl = Object.assign({}, current.meta.pnl, incoming.pnl);
    return { meta: meta, markdown: entry.markdown };
  }

  // Stable text form of a value, for comparing records.
  function canonical(v) {
    if (Array.isArray(v)) return '[' + v.map(canonical).join(',') + ']';
    if (isObject(v)) {
      return '{' + Object.keys(v).sort().filter(function (k) { return v[k] !== null && v[k] !== undefined && v[k] !== ''; })
        .map(function (k) { return JSON.stringify(k) + ':' + canonical(v[k]); }).join(',') + '}';
    }
    return JSON.stringify(v === undefined ? null : v);
  }

  function describeChanges(mine, theirs) {
    var out = [];
    function show(v) {
      if (Array.isArray(v)) return v.join(', ') || '(none)';
      return v === null || v === undefined || v === '' ? '(empty)' : String(v);
    }
    function add(field, a, b) { if (canonical(a) !== canonical(b)) out.push({ field: field, mine: show(a), theirs: show(b) }); }
    var a = mine.meta, b = theirs.meta;
    ['status'].concat(TEXT_KEYS, ['closed_at']).forEach(function (k) { add(k, a[k] || null, b[k] || null); });
    add('tags', a.tags || [], b.tags || []);
    PNL_KEYS.forEach(function (k) { add(k, (a.pnl || {})[k], (b.pnl || {})[k]); });
    var known = ['id', 'status', 'pnl', 'tags'].concat(TEXT_KEYS, TIME_KEYS);
    function rest(m) {
      var o = {};
      Object.keys(m).forEach(function (k) { if (known.indexOf(k) === -1) o[k] = m[k]; });
      Object.keys(m.pnl || {}).forEach(function (k) { if (PNL_KEYS.indexOf(k) === -1) o['pnl.' + k] = m.pnl[k]; });
      return o;
    }
    if (canonical(rest(a)) !== canonical(rest(b))) out.push({ field: 'other metadata', mine: 'kept in this browser', theirs: 'differs' });
    return out;
  }

  // notes: {id: {rev, meta, markdown}}. Sorts incoming notes into new, identical,
  // conflicting and unusable. Changes nothing.
  function planImport(notes, entries) {
    var plan = { add: [], same: [], conflicts: [], rejected: [] };
    var lower = {};
    Object.keys(notes).forEach(function (id) { lower['$' + id.toLowerCase()] = id; });
    entries.forEach(function (entry) {
      if (!has(notes, entry.id)) {
        var other = lower['$' + entry.id.toLowerCase()];
        if (other) {
          plan.rejected.push({ name: entry.name, reason: 'ID differs only by letter case from ' + other });
          return;
        }
        plan.add.push({ id: entry.id, meta: Object.assign(defaultMeta(entry.id, {}, entry.meta.updated_at), entry.meta),
          markdown: entry.markdown, charts: entry.charts });
        return;
      }
      var current = notes[entry.id], merged = mergeOver(current, entry);
      var changes = describeChanges(current, merged);
      var charts = entry.charts || current.charts;
      function summary(map) {
        return ['before','after'].map(k => map && map[k] ? [map[k].key,map[k].caption] : null);
      }
      if (entry.repair || JSON.stringify(summary(charts)) !== JSON.stringify(summary(current.charts))) {
        changes.push({field:'Charts (replace both slots)', mine:entry.repair ? 'missing image data' : Object.keys(current.charts || {}).join(', ') || 'none',
          theirs:Object.keys(charts).join(', ') || 'none'});
      }
      var textChanged = current.markdown !== merged.markdown;
      if (!changes.length && !textChanged) { plan.same.push({ id: entry.id }); return; }
      plan.conflicts.push({
        id: entry.id, rev: current.rev, charts: charts, meta: merged.meta, markdown: merged.markdown,
        textOnly: !entry.hasMeta, changes: changes, textChanged: textChanged,
        mineUpdated: current.meta.updated_at || null, theirsUpdated: entry.hasMeta ? entry.meta.updated_at || null : null
      });
    });
    return plan;
  }

  // Lines only in one of two texts, for the conflict preview.
  function lineDiff(mine, theirs) {
    var a = mine.split('\n'), b = theirs.split('\n'), head = 0, out = [];
    while (head < a.length && head < b.length && a[head] === b[head]) head++;
    var endA = a.length, endB = b.length;
    while (endA > head && endB > head && a[endA - 1] === b[endB - 1]) { endA--; endB--; }
    a = a.slice(head, endA); b = b.slice(head, endB);
    if (a.length * b.length > 250000) {
      return a.map(function (l) { return { op: '-', line: l }; })
        .concat(b.map(function (l) { return { op: '+', line: l }; }));
    }
    var lcs = [], i, j;
    for (i = a.length; i >= 0; i--) {
      lcs[i] = [];
      for (j = b.length; j >= 0; j--) {
        lcs[i][j] = i === a.length || j === b.length ? 0
          : (a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]));
      }
    }
    i = 0; j = 0;
    while (i < a.length || j < b.length) {
      if (i < a.length && j < b.length && a[i] === b[j]) { i++; j++; }
      else if (j >= b.length || (i < a.length && lcs[i + 1][j] >= lcs[i][j + 1])) out.push({ op: '-', line: a[i++] });
      else out.push({ op: '+', line: b[j++] });
    }
    return out;
  }

  // The browser backup: its own format. The msn CLI does not read it.
  function buildBackup(notes, now) {
    var list = Object.keys(notes).sort().map(function (id) {
      return { id: id, meta: notes[id].meta, markdown: notes[id].markdown };
    });
    return JSON.stringify({
      format: BACKUP_FORMAT, version: BACKUP_VERSION, exported_at: now, count: list.length, notes: list
    }, null, 2) + '\n';
  }

  // Compare the recorded close in UTC, including offset-free CLI timestamps.
  function closeDay(value) {
    var parts = /^(\d{4}-\d\d-\d\d)(?:[T ]([01]\d|2[0-3]):(\d\d)(?::(\d\d)(?:\.\d+)?)?(Z|[+-]\d\d:?\d\d)?)?$/i.exec((value || '').trim());
    if (!parts) return null;
    var day = new Date(parts[1]);
    // Date.parse silently rolls dates such as February 30 into March.
    if (!Number.isFinite(+day) || day.toISOString().slice(0, 10) !== parts[1]) return null;
    var stamp = parts[2] ? new Date(parts[0].replace(' ', 'T') + (parts[5] ? '' : 'Z')) : day;
    if (!(stamp.getUTCFullYear() >= 1 && stamp.getUTCFullYear() <= 9999)) return null;
    return stamp.toISOString().slice(0, 10);
  }

  function scorecard(notes, filters) {
    var score = { ids: [], undated: [], invalid: [], results: 0, wins: 0, countR: 0, derived: 0, total: null };
    Object.keys(notes).sort().reverse().forEach(function (id) {
      var m = notes[id].meta, p = m.pnl;
      if (m.status !== 'closed' || (filters.tag && !m.tags.includes(filters.tag))) return;
      if (['symbol', 'timeframe', 'template'].some(function (k) {
        return filters[k] && filters[k] !== m[k];
      })) return;
      if (filters.from || filters.to) {
        var day = closeDay(m.closed_at);
        if (!day) { score.undated.push(id); return; }
        if ((filters.from && day < filters.from) || (filters.to && day > filters.to)) return;
      }
      score.ids.push(id);
      if (RESULTS.includes(p.result)) score.results++;
      if (p.result === 'win') score.wins++;

      // Never fill a missing return or mutate an imported record. Check only
      // values labelled derived against the same calculation as the editor.
      var r = p.realized_r;
      if (r == null) {
        if (Number.isFinite(p.entry) && p.entry === p.stop) score.invalid.push(id);
        return;
      }
      var derived = p.realized_r_source === 'derived';
      if (!Number.isFinite(r) || (derived && deriveR(Object.assign({}, p)).realized_r !== r)) {
        score.invalid.push(id);
        return;
      }
      if (derived) score.derived++;
      score.countR++;
      score.total = score.total === null ? r : score.total + r;
    });
    return score;
  }

  // Ids of notes matching a search and status, newest edit first.
  function searchNotes(notes, query, status) {
    var q = String(query || '').trim().toLowerCase();
    return Object.keys(notes).filter(function (id) {
      var n = notes[id], m = n.meta;
      if (status && m.status !== status) return false;
      if (!q) return true;
      return [id, m.symbol, m.timeframe, m.template, m.status, (m.tags || []).join(' '),
        (m.pnl || {}).result || '', n.markdown].join(' ').toLowerCase().indexOf(q) !== -1;
    }).sort(function (x, y) {
      var a = String(notes[x].meta.updated_at || ''), b = String(notes[y].meta.updated_at || '');
      return a === b ? (x < y ? 1 : -1) : (a < b ? 1 : -1);
    });
  }

  return {
    LIMITS: LIMITS, STATUSES: STATUSES, DIRECTIONS: DIRECTIONS, RESULTS: RESULTS,
    PRICE_KEYS: PRICE_KEYS, R_KEYS: R_KEYS,
    validNoteId: validNoteId, nowStamp: nowStamp, defaultMeta: defaultMeta,
    round2: round2, deriveR: deriveR, parseNumber: parseNumber, formFromMeta: formFromMeta,
    applyForm: applyForm, newNote: newNote, splitNote: splitNote, setField: setField, joinNote: joinNote,
    buildFrontmatterFile: buildFrontmatterFile, parseFrontmatterFile: parseFrontmatterFile,
    normalizeNote: normalizeNote, readImport: readImport, planImport: planImport, lineDiff: lineDiff,
    buildBackup: buildBackup, searchNotes: searchNotes, scorecard: scorecard
  };
});
