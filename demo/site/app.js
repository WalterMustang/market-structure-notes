/*
 * Market Structure Notes demo: DOM glue.
 * State lives only in this page's memory. No fetch, no storage, no cookies,
 * no analytics. The only output is a file you download.
 */
(function () {
  'use strict';
  var core = window.MSNCore, TEMPLATES = window.MSN_TEMPLATES, SAMPLE = window.MSN_SAMPLE;
  var $ = function (id) { return document.getElementById(id); };

  if (!core || !TEMPLATES || !SAMPLE) {
    $('status').textContent = 'The demo could not load its template data. If you are running it locally, run: python demo/build.py';
    $('status').className = 'status warn';
    return;
  }

  var LABELS = { 'wyckoff': 'Wyckoff', 'price-action': 'Price Action', 'minimal': 'Minimal' };
  var keys = Object.keys(SAMPLE.values).filter(function (k) { return TEMPLATES[k]; });
  var parsed = {};
  keys.forEach(function (k) { parsed[k] = core.parseTemplate(TEMPLATES[k]); });

  var state;
  function freshState(current) {
    var s = { current: current || keys[0], meta: Object.assign({}, SAMPLE.meta), values: {}, view: 'preview', mode: 'rendered' };
    keys.forEach(function (k) {
      s.values[k] = Object.assign(core.templateDefaults(parsed[k]), SAMPLE.values[k]);
    });
    return s;
  }
  state = freshState();

  // --- dirty tracking (so we never drop edits silently) ---------------------
  function templateDirty(k) {
    var base = Object.assign(core.templateDefaults(parsed[k]), SAMPLE.values[k]);
    return parsed[k].fields.some(function (f) { return state.values[k][f.id] !== base[f.id]; });
  }
  function metaDirty() {
    return ['symbol', 'timeframe', 'date'].some(function (p) { return state.meta[p] !== SAMPLE.meta[p]; });
  }
  function anyDirty() { return metaDirty() || keys.some(templateDirty); }

  // --- status line -----------------------------------------------------------
  function say(msg, warn) {
    var el = $('status');
    el.textContent = msg || '';
    el.className = 'status' + (warn ? ' warn' : '');
  }

  // --- template picker -------------------------------------------------------
  function renderTemplates() {
    var box = $('templates');
    box.textContent = '';
    keys.forEach(function (k) {
      var b = document.createElement('button');
      b.type = 'button'; b.className = 'tpl'; b.dataset.template = k;
      b.setAttribute('aria-pressed', String(k === state.current));
      b.appendChild(document.createTextNode(LABELS[k] || k));
      if (templateDirty(k)) {
        var d = document.createElement('span');
        d.className = 'dot'; d.setAttribute('aria-hidden', 'true');
        b.appendChild(d);
        var s = document.createElement('span');
        s.className = 'sr'; s.textContent = ' (edited)';
        b.appendChild(s);
      }
      b.addEventListener('click', function () { selectTemplate(k); });
      box.appendChild(b);
    });
  }

  function selectTemplate(k) {
    if (k === state.current) return;
    var from = state.current, wasEdited = templateDirty(from);
    state.current = k;
    renderTemplates(); renderFields(); renderPreview();
    if (wasEdited) {
      say('Your ' + (LABELS[from] || from) + ' edits are kept while you try ' + (LABELS[k] || k) +
        '. Switch back any time; Reset sample clears all of them.', true);
    } else {
      say('');
    }
  }

  // --- editor ----------------------------------------------------------------
  function autosize(ta) { ta.style.height = 'auto'; ta.style.height = (ta.scrollHeight + 2) + 'px'; }
  function autosizeAll() { document.querySelectorAll('#fields textarea').forEach(autosize); }

  function renderFields() {
    var box = $('fields'), p = parsed[state.current], vals = state.values[state.current];
    box.textContent = '';
    p.sections.forEach(function (sec, si) {
      var fs = document.createElement('fieldset');
      var lg = document.createElement('legend');
      lg.textContent = sec.name;
      fs.appendChild(lg);
      sec.fields.forEach(function (f, fi) {
        var wrap = document.createElement('div'); wrap.className = 'field';
        var id = 'f-' + si + '-' + fi;
        var lab = document.createElement('label');
        lab.htmlFor = id; lab.textContent = f.label || sec.name;
        if (f.bare) lab.className = 'sr';
        var ta = document.createElement('textarea');
        ta.id = id; ta.rows = 1; ta.value = vals[f.id];
        ta.setAttribute('autocomplete', 'off');
        ta.addEventListener('input', function () {
          state.values[state.current][f.id] = ta.value;
          autosize(ta); renderPreview(); renderTemplatesDot();
        });
        wrap.appendChild(lab); wrap.appendChild(ta); fs.appendChild(wrap);
      });
      box.appendChild(fs);
    });
    autosizeAll();
  }

  // Cheap refresh of the "edited" dots while typing, without rebuilding focus.
  function renderTemplatesDot() {
    document.querySelectorAll('#templates .tpl').forEach(function (b) {
      var has = b.querySelector('.dot'), dirty = templateDirty(b.dataset.template);
      if (dirty !== !!has) { renderTemplates(); }
    });
  }

  function syncMetaInputs() {
    $('in-symbol').value = state.meta.symbol;
    $('in-timeframe').value = state.meta.timeframe;
    $('in-date').value = state.meta.date;
  }

  function validateAndShow() {
    var errs = core.validateMeta(state.meta);
    [['symbol', 'in-symbol'], ['timeframe', 'in-timeframe'], ['date', 'in-date']].forEach(function (pair) {
      var el = $('err-' + pair[0]), input = $(pair[1]);
      el.hidden = !errs[pair[0]];
      el.textContent = errs[pair[0]] || '';
      input.setAttribute('aria-invalid', errs[pair[0]] ? 'true' : 'false');
    });
    return !errs.symbol && !errs.timeframe && !errs.date;
  }

  ['symbol', 'timeframe', 'date'].forEach(function (prop) {
    $('in-' + prop).addEventListener('input', function (e) {
      state.meta[prop] = e.target.value.trim();
      renderPreview(); renderTemplatesDot();
    });
  });

  // --- preview ---------------------------------------------------------------
  function currentMarkdown() {
    return core.buildMarkdown(parsed[state.current], state.meta, state.values[state.current]);
  }

  function renderPreview() {
    var ok = validateAndShow();
    var md = currentMarkdown();
    $('out-markdown').textContent = md;

    var box = $('out-rendered'), ul = null;
    box.textContent = '';
    core.renderBlocks(md).forEach(function (b) {
      if (b.type !== 'li') ul = null;
      var el;
      if (b.type === 'h1' || b.type === 'h2') {
        el = document.createElement(b.type); el.textContent = b.text; box.appendChild(el);
      } else if (b.type === 'p') {
        el = document.createElement('p');
        b.lines.forEach(function (l, i) {
          if (i) el.appendChild(document.createElement('br'));
          el.appendChild(document.createTextNode(l));
        });
        box.appendChild(el);
      } else {
        if (!ul) { ul = document.createElement('ul'); box.appendChild(ul); }
        var li = document.createElement('li');
        if (b.label) { var s = document.createElement('strong'); s.textContent = b.label + ': '; li.appendChild(s); }
        li.appendChild(document.createTextNode(b.lines.join(' ')));
        ul.appendChild(li);
      }
    });

    $('filename').textContent = ok ? core.noteFilename(state.meta) : 'fix the highlighted field first';
    $('download').disabled = !ok;
  }

  // --- view switching (phone tabs, preview mode) ------------------------------
  function setView(v) {
    state.view = v;
    ['edit', 'preview'].forEach(function (name) {
      var active = name === v;
      $('pane-' + name).classList.toggle('is-active', active);
      $('tab-' + name).setAttribute('aria-selected', String(active));
      $('tab-' + name).tabIndex = active ? 0 : -1;
    });
    if (v === 'edit') autosizeAll();
  }
  document.querySelectorAll('#viewtabs button').forEach(function (b) {
    b.addEventListener('click', function () { setView(b.dataset.view); });
    b.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        var next = b.dataset.view === 'edit' ? 'preview' : 'edit';
        setView(next); $('tab-' + next).focus();
      }
    });
  });

  function setMode(m) {
    state.mode = m;
    $('out-rendered').hidden = m !== 'rendered';
    $('out-markdown').hidden = m !== 'markdown';
    document.querySelectorAll('.seg button').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.dataset.mode === m));
    });
  }
  document.querySelectorAll('.seg button').forEach(function (b) {
    b.addEventListener('click', function () { setMode(b.dataset.mode); });
  });

  // --- download --------------------------------------------------------------
  $('download').addEventListener('click', function () {
    if (!validateAndShow()) { say('Fix the highlighted field, then download.', true); return; }
    var name = core.noteFilename(state.meta);
    var blob = new Blob([currentMarkdown()], { type: 'text/markdown;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url; a.download = name; a.rel = 'noopener';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 4000);
    say('Downloaded ' + name + ' to your device. Nothing was uploaded.');
  });

  // --- reset (asks first when there is anything to lose) ----------------------
  function doReset() {
    var keep = state.current;
    state = freshState(keep);
    setMode('rendered');
    $('confirm').hidden = true;
    syncMetaInputs(); renderTemplates(); renderFields(); renderPreview(); setView(state.view);
    say('Sample restored.');
    $('reset').focus();
  }
  $('reset').addEventListener('click', function () {
    if (!anyDirty()) { doReset(); return; }
    $('confirm').hidden = false;
    $('confirm-keep').focus();
  });
  $('confirm-keep').addEventListener('click', function () {
    $('confirm').hidden = true; $('reset').focus();
  });
  $('confirm-reset').addEventListener('click', doReset);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !$('confirm').hidden) { $('confirm').hidden = true; $('reset').focus(); }
  });

  window.addEventListener('beforeunload', function (e) {
    if (anyDirty()) { e.preventDefault(); e.returnValue = ''; }
  });

  // --- boot ------------------------------------------------------------------
  syncMetaInputs(); renderTemplates(); renderFields(); renderPreview();
  setMode('rendered'); setView('preview');
})();
