/*
 * Market Structure Notes journal: DOM glue.
 * No fetch, no cookies, no analytics. Notes are kept in this browser through
 * journal-store.js and leave it only as a file you download.
 */
(function () {
  'use strict';
  var core = window.MSNCore, journal = window.MSNJournal, storeLib = window.MSNStore;
  var TEMPLATES = window.MSN_JOURNAL_TEMPLATES;
  var $ = function (id) { return document.getElementById(id); };

  if (!core || !journal || !storeLib || !TEMPLATES) {
    $('status').textContent = 'The journal could not load its files. Check the connection and reload. (Running it locally? Run: python demo/build.py)';
    $('status').className = 'status warn';
    return;
  }

  var store = storeLib.create(storeLib.browserStorage());

  var LABELS = {
    'wyckoff': 'Wyckoff', 'price-action': 'Price Action', 'minimal': 'Minimal', 'smc': 'SMC / ICT',
    'volume-profile': 'Volume Profile', 'macro': 'Macro', 'session': 'Session'
  };

  var ws = null;          // last store.read()
  var view = 'list';
  var filter = '';
  var ed = null;          // the open note
  var conflict = null;    // {reason, rev} while a save is blocked
  var preview = null;     // import being reviewed
  var flash = '';         // message to show after navigating

  // --- small helpers ------------------------------------------------------------
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }
  function button(text, cls, onClick) {
    var b = el('button', cls, text);
    b.type = 'button';
    b.addEventListener('click', onClick);
    return b;
  }
  function say(message, warn) {
    var box = $('status');
    box.textContent = message || '';
    box.className = 'status' + (warn ? ' warn' : '');
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function today() {
    var d = new Date();   // local date, like `msn new`
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }
  function when(stamp) {
    var d = new Date(stamp);
    return isNaN(d.getTime()) ? String(stamp) : d.toLocaleString();
  }
  function own(map, key) { return Object.prototype.hasOwnProperty.call(map, key) ? map[key] : undefined; }
  function splitFor(markdown, template) {
    var known = own(TEMPLATES, template);
    return journal.splitNote(markdown, known && known.text);
  }
  function plural(n, word) { return n + ' ' + word + (n === 1 ? '' : 's'); }
  function fmtR(x) { return (x > 0 ? '+' : '') + x + 'R'; }
  function notes() { return ws && ws.ok ? ws.data.notes : {}; }

  function download(name, text, type) {
    var url = URL.createObjectURL(new Blob([text], { type: type + ';charset=utf-8' }));
    var a = document.createElement('a');
    a.href = url; a.download = name; a.rel = 'noopener';
    document.body.appendChild(a); a.click(); a.remove();
    // iOS asks before saving, so the file has to stay readable for a while.
    setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
  }

  function failureText(result) {
    if (result.reason === 'write') {
      return 'Not saved (' + result.error + '): this browser\'s storage is full or blocked. ' +
        'What was saved before is unchanged.';
    }
    if (result.reason === 'invalid') return 'Not saved (' + result.error + '). What was saved before is unchanged.';
    return 'Not saved: the journal in this browser cannot be read. Nothing was changed.';
  }

  // --- confirm panel ------------------------------------------------------------
  var pending = null;
  function ask(options) {
    pending = options;
    $('confirm-text').textContent = options.text;
    $('confirm-ok').textContent = options.ok;
    $('confirm-extra').textContent = options.extra || '';
    $('confirm-extra').hidden = !options.extra;
    $('confirm').hidden = false;
    $('confirm-cancel').focus();
  }
  function closeConfirm() { pending = null; $('confirm').hidden = true; }
  $('confirm-cancel').addEventListener('click', closeConfirm);
  $('confirm-extra').addEventListener('click', function () { if (pending) pending.onExtra(); });
  $('confirm-ok').addEventListener('click', function () {
    var action = pending && pending.onOk;
    closeConfirm();
    if (action) action();
  });

  // --- workspace state ----------------------------------------------------------
  function load() {
    ws = store.read();
    var text = '';
    if (!ws.ok) {
      text = {
        unavailable: 'This browser is not letting the page read or save data (blocked storage or a restricted private window), so the journal cannot be used here.',
        damaged: 'The saved journal could not be read. Nothing has been changed or overwritten. Download the raw data before doing anything else.',
        newer: 'This journal was saved by a newer version of this page. Reload the page. Nothing has been changed.'
      }[ws.reason];
    }
    $('banner').hidden = ws.ok;
    $('banner-text').textContent = text;
    $('banner-actions').hidden = ws.ok || ws.reason !== 'damaged';
    ['new-note', 'create', 'import-files'].forEach(function (id) { $(id).disabled = !ws.ok; });
  }

  $('raw-download').addEventListener('click', function () {
    var current = store.read();
    if (current.raw !== undefined) download('msn-journal-raw-' + today() + '.txt', current.raw, 'text/plain');
  });
  $('set-aside').addEventListener('click', function () {
    ask({
      text: 'Keep a copy of the unreadable data in this browser and start an empty journal?',
      ok: 'Start empty',
      onOk: function () {
        var r = store.setAside();
        if (r.ok) { flash = 'Started an empty journal. The old data is kept under ' + r.key + '.'; route(); }
        else say('There was no room to keep a copy, so nothing was changed. Download the raw data.', true);
      }
    });
  });

  // --- navigation ----------------------------------------------------------------
  function setView(name) {
    view = name;
    document.body.setAttribute('data-view', name);
    ['list', 'new', 'note', 'backup'].forEach(function (v) { $('view-' + v).hidden = v !== name; });
    document.querySelectorAll('.dock .actions').forEach(function (row) {
      row.hidden = row.getAttribute('data-for') !== name;
    });
  }

  function go(hash, message) {
    flash = message || '';
    if (location.hash.slice(1) === hash) route();
    else location.hash = hash;
  }

  function route() {
    var hash = location.hash.slice(1), id = null;
    if (hash.indexOf('note/') === 0) {
      try { id = decodeURIComponent(hash.slice(5)); } catch (e) { id = ''; }
    }
    closeConfirm();
    say(flash);
    flash = '';
    load();
    if (hash !== 'backup') clearPreview();   // leaving the page drops an unapplied import
    $('charts').replaceChildren();
    ed = null; conflict = null;
    if (hash === 'new') showNew();
    else if (id !== null) showNote(id);
    else if (hash === 'backup') showBackup();
    else showList();
    window.scrollTo(0, 0);
  }

  document.querySelectorAll('[data-go]').forEach(function (b) {
    b.addEventListener('click', function () { go(b.getAttribute('data-go')); });
  });
  window.addEventListener('hashchange', function () {
    route();
    var heading = document.querySelector('main section:not([hidden]) h2');
    if (heading) heading.focus({ preventScroll: true });
  });

  // --- list ------------------------------------------------------------------------
  function changedSinceBackup() {
    var last = ws.ok ? ws.data.last_backup_at : null;
    return Object.keys(notes()).filter(function (id) { return !last || String(notes()[id].saved_at) > last; }).length;
  }

  function card(id) {
    var n = notes()[id], m = n.meta, pnl = m.pnl;
    var b = button(undefined, '', function () { go('note/' + encodeURIComponent(id)); });
    b.textContent = '';
    b.appendChild(el('span', 'id', id));
    var first = el('span', 'line');
    first.appendChild(el('span', 'badge state ' + m.status, m.status));
    first.appendChild(el('span', '', [m.symbol, m.timeframe, own(LABELS, m.template) || m.template].filter(Boolean).join(' · ')));
    b.appendChild(first);
    var second = el('span', 'line');
    if (pnl.result) second.appendChild(el('strong', '', pnl.result.toUpperCase()));
    if (pnl.realized_r !== null) second.appendChild(el('span', '', 'Realized ' + fmtR(pnl.realized_r)));
    else if (pnl.rr !== null) second.appendChild(el('span', '', 'Planned R:R ' + pnl.rr));
    m.tags.forEach(function (t) { second.appendChild(el('span', 'tag', '#' + t)); });
    if (store.getDraft(id)) second.appendChild(el('strong', '', 'Unsaved changes'));
    if (second.firstChild) b.appendChild(second);
    var li = el('li');
    li.appendChild(b);
    return li;
  }

  var savedScore = storeLib.scoreFilters();
  var scoreKeys = ['tag', 'template', 'symbol', 'timeframe', 'from', 'to'];
  $('score').open = !!savedScore;
  $('score').addEventListener('toggle', renderList);
  $('score').addEventListener('change', renderList);
  $('score-clear').addEventListener('click', function () {
    scoreKeys.forEach(function (key) { $('score-' + key).value = ''; });
    renderList();
  });

  function renderScore() {
    var filters = {};
    scoreKeys.forEach(function (key) {
      var field = $('score-' + key);
      var value = savedScore && typeof savedScore[key] === 'string' ? savedScore[key] : field.value;
      if (field.tagName === 'SELECT') {
        var choices = new Set();
        Object.values(notes()).forEach(function (note) {
          var m = note.meta;
          if (key === 'tag') m.tags.forEach(function (tag) { if (tag) choices.add(tag); });
          else if (m[key]) choices.add(m[key]);
        });
        // Keep an active filter even if the last match was edited or deleted.
        if (value) choices.add(value);
        field.replaceChildren(new Option('All', ''));
        Array.from(choices).sort().forEach(function (v) { field.add(new Option(v, v)); });
      }
      field.value = value;
      filters[key] = field.value;
    });
    savedScore = null;
    storeLib.scoreFilters(filters);
    var out = $('score-output');
    out.textContent = '';
    function line(text, cls) { out.appendChild(el('p', cls, text)); }
    if (filters.to && filters.from > filters.to) {
      line('From must be on or before Through.', 'err');
      return [];
    }
    var s = journal.scorecard(notes(), filters);
    var n = s.ids.length;
    var rate = s.results ? (100 * s.wins / s.results).toFixed(1) + '%' : 'Unknown';
    function display(r) { return Number.isFinite(r) ? fmtR(r.toFixed(2)) : 'Unknown'; }
    line(n ? n + ' closed · ' + s.results + ' with result · ' + s.countR + ' with valid R' : 'No matching closed trades.');
    line('Win rate ' + rate + ' (' + s.wins + '/' + s.results + ')', 'readout');
    line('Average ' + display(s.countR ? s.total / s.countR : null) + ' · Total ' + display(s.total) + ' (n=' + s.countR + ')', 'readout');
    var missing = n - s.countR - s.invalid.length;
    if (missing || n > s.results) line((n - s.results) + ' without result · ' + missing + ' missing R', 'hint');
    if (n && Math.min(s.results, s.countR) < 10) line('Small sample · fewer than 10 results or returns.', 'hint');
    line(s.derived + ' price-based (before fees) · ' + (s.countR - s.derived) +
      ' manual or unspecified (fees unknown). Compare only like R definitions.', 'hint');
    if (s.invalid.length) line('Zero risk or inconsistent derived R, excluded from returns: ' + s.invalid.join(', '), 'err');
    if (s.undated.length) line('Missing or invalid close date, excluded: ' + s.undated.join(', '), 'err');
    return s.ids;
  }

  function renderList() {
    var total = Object.keys(notes()).length;
    $('score').hidden = !ws.ok;
    var scoring = ws.ok && $('score').open;
    var ids = scoring ? renderScore() : journal.searchNotes(notes(), $('search').value, filter);
    $('empty').hidden = scoring || !ws.ok || total > 0;
    $('search').parentNode.hidden = $('status-filter').hidden = scoring || total === 0;
    if (!scoring && ws.ok) storeLib.scoreFilters(null);
    $('count').textContent = scoring ? 'Matching closed notes (' + ids.length + ')' : total === 0 ? ''
      : (ids.length === total ? plural(total, 'note') : ids.length + ' of ' + plural(total, 'note'));
    var list = $('cards');
    list.textContent = '';
    ids.forEach(function (id) { list.appendChild(card(id)); });
    var unsaved = changedSinceBackup();
    $('reminder').hidden = unsaved === 0;
    $('reminder').textContent = unsaved
      ? plural(unsaved, 'note') + ' not in a backup yet. Open Backup & restore to download one.' : '';
  }

  function showList() { setView('list'); renderList(); }

  $('search').addEventListener('input', renderList);
  document.querySelectorAll('#status-filter button').forEach(function (b) {
    b.addEventListener('click', function () {
      filter = b.getAttribute('data-status');
      document.querySelectorAll('#status-filter button').forEach(function (other) {
        other.setAttribute('aria-pressed', String(other === b));
      });
      renderList();
    });
  });
  $('new-note').addEventListener('click', function () { go('new'); });

  // --- new note --------------------------------------------------------------------
  Object.keys(TEMPLATES).forEach(function (name) {
    var option = el('option', '', LABELS[name] || name);
    option.value = name;
    $('new-template').appendChild(option);
  });
  if (TEMPLATES.minimal) $('new-template').value = 'minimal';

  function showNewErrors(errors) {
    ['symbol', 'timeframe', 'date'].forEach(function (k) {
      var box = $('new-err-' + k);
      box.hidden = !errors[k];
      box.textContent = errors[k] || '';
      $('new-' + k).setAttribute('aria-invalid', errors[k] ? 'true' : 'false');
    });
  }

  var existingId = null;
  function showNew() {
    setView('new');
    $('new-symbol').value = '';
    $('new-timeframe').value = '';
    $('new-date').value = today();
    $('new-exists').hidden = true;
    showNewErrors({});
  }

  $('create').addEventListener('click', function () {
    say('');
    $('new-exists').hidden = true;
    var made = journal.newNote(TEMPLATES, $('new-template').value, {
      symbol: $('new-symbol').value, timeframe: $('new-timeframe').value, date: $('new-date').value
    }, journal.nowStamp());
    showNewErrors(made.errors || {});
    if (made.errors) { say('Fix the highlighted field.', true); return; }
    var r = store.add(made.id, made.meta, made.markdown);
    if (r.ok) {
      store.clearDraft(made.id);
      go('note/' + encodeURIComponent(made.id), 'Created ' + made.id + '.');
    } else if (r.reason === 'exists') {
      existingId = r.id;
      $('new-exists-text').textContent = 'A note called ' + r.id + ' already exists. Nothing was created or changed.';
      $('new-exists').hidden = false;
      $('new-open').focus();
    } else {
      load();
      say(failureText(r), true);
    }
  });
  $('new-open').addEventListener('click', function () { go('note/' + encodeURIComponent(existingId)); });

  // --- one note --------------------------------------------------------------------
  function fromRecord(id, record) {
    return {
      id: id, baseRev: record.rev, baseMeta: record.meta, baseMarkdown: record.markdown,
      form: journal.formFromMeta(record.meta), markdown: record.markdown, restored: false
    };
  }

  function isDirty() {
    if (!ed) return false;
    var base = journal.formFromMeta(ed.baseMeta);
    return ed.markdown !== ed.baseMarkdown || Object.keys(base).some(function (k) { return base[k] !== ed.form[k]; });
  }

  // The record as it would be saved now.
  function edited() {
    return journal.applyForm(ed.baseMeta, journal.formFromMeta(ed.baseMeta), ed.form, journal.nowStamp());
  }

  // Keep unsaved edits, so leaving the page does not lose them.
  function keepDraft() {
    return store.setDraft(ed.id, {
      baseRev: ed.baseRev, baseMeta: ed.baseMeta, baseMarkdown: ed.baseMarkdown, form: ed.form, markdown: ed.markdown
    });
  }

  function touched() {
    if (isDirty()) {
      if (keepDraft()) say('');
      else say('Storage is full or blocked: these unsaved edits exist only on this screen.', true);
    } else {
      store.clearDraft(ed.id);
    }
    renderEditorState();
  }

  function renderEditorState() {
    var result = edited(), pnl = result.meta.pnl;
    ['entry', 'stop', 'target', 'exit', 'rr', 'realized_r'].forEach(function (k) {
      var box = $('err-' + k);
      box.hidden = !result.errors[k];
      box.textContent = result.errors[k] ? k.replace('_', ' ') + ': ' + result.errors[k] : '';
      $('f-' + k).setAttribute('aria-invalid', result.errors[k] ? 'true' : 'false');
    });
    function shown(metric, format) {
      if (pnl[metric] === null) return '—';
      return format(pnl[metric]) + (pnl[metric + '_source'] === 'derived' ? '' : ' (typed)');
    }
    $('readout').textContent = 'Planned R:R ' + shown('rr', String) + ' · Realized R ' + shown('realized_r', fmtR);
    ['rr', 'realized_r'].forEach(function (k) {
      $('f-' + k).placeholder = !ed.form[k] && pnl[k] !== null ? String(pnl[k]) : 'calculated';
    });
    document.querySelectorAll('#f-status button').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-value') === ed.form.status));
    });
    $('tab-status').textContent = ed.form.status.charAt(0).toUpperCase() + ed.form.status.slice(1);
    var dirty = isDirty();
    $('save').disabled = !dirty || !ws.ok;
    $('save').textContent = dirty ? 'Save' : 'Saved';
    $('draft-banner').hidden = !(ed.restored && dirty);
  }

  function autosize(area) { area.style.height = 'auto'; area.style.height = (area.scrollHeight + 2) + 'px'; }
  function autosizeAll() { $('note-fields').querySelectorAll('textarea').forEach(autosize); }

  // Phones show one pane at a time; wide screens show both.
  function setTab(name) {
    ['note', 'trade'].forEach(function (t) {
      $('pane-' + t).classList.toggle('is-active', t === name);
      $('tab-' + t).setAttribute('aria-selected', String(t === name));
      $('tab-' + t).tabIndex = t === name ? 0 : -1;
    });
    if (name === 'note') autosizeAll();   // hidden text areas cannot be measured
  }
  document.querySelectorAll('[data-tab]').forEach(function (b) {
    b.addEventListener('click', function () { setTab(b.getAttribute('data-tab')); });
    b.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      var next = b.getAttribute('data-tab') === 'note' ? 'trade' : 'note';
      setTab(next); $('tab-' + next).focus();
    });
  });

  function renderNoteBody() {
    var fields = $('note-fields'), raw = $('note-raw');
    document.querySelectorAll('[data-mode]').forEach(function (b) {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-mode') === ed.mode));
    });
    fields.hidden = ed.mode !== 'fields';
    raw.hidden = ed.mode !== 'markdown';
    fields.textContent = '';
    if (ed.mode === 'markdown') { $('note-markdown').value = ed.markdown; return; }

    var segments = splitFor(ed.markdown, ed.baseMeta.template), section = null, count = 0;
    segments.forEach(function (seg) {
      if (!seg.field) return;
      if (seg.section !== section) {
        section = seg.section;
        if (section) fields.appendChild(el('h4', '', section));
      }
      var id = 'note-field-' + (count++);
      var wrap = el('div', 'field');
      var label = el('label', seg.label ? '' : 'sr', seg.label || seg.section || 'Note');
      label.htmlFor = id;
      var area = el('textarea');
      area.id = id; area.rows = 1; area.value = seg.value;
      area.setAttribute('autocomplete', 'off');
      area.addEventListener('input', function () {
        journal.setField(seg, area.value);
        ed.markdown = journal.joinNote(segments);
        autosize(area);
        touched();
      });
      wrap.appendChild(label); wrap.appendChild(area); fields.appendChild(wrap);
    });
    if (!count) fields.appendChild(el('p', 'hint', 'This note has no bullet fields. Use Markdown to edit it.'));
    autosizeAll();
  }

  function fillForm() {
    document.querySelectorAll('[data-key]').forEach(function (input) {
      input.value = ed.form[input.getAttribute('data-key')];
    });
    $('overrides').open = !!(ed.form.rr || ed.form.realized_r);
  }

  function renderCharts() {
    const editor = ed, record = notes()[ed.id];
    const charts = record.charts || {};
    editor.chartRev = record.rev;
    const pending = {};
    editor.pendingCharts = () => Object.values(pending).some(check => check());
    $('charts').replaceChildren();
    ['before','after'].forEach(renderSlot);
    function renderSlot(slot) {
      const title = slot === 'before' ? 'Before' : 'After';
      const group = el('fieldset'), img = el('img'), file = el('input'), caption = el('input');
      const status = el('p','hint'), ref = charts[slot];
      let pendingImage, generation = 0;
      status.role = 'status';
      img.hidden = true;
      file.type = 'file';
      file.accept = 'image/png,image/jpeg,image/webp';
      file.id = 'chart-' + slot;
      caption.maxLength = 120;
      caption.type = 'text';
      caption.value = ref ? ref.caption : '';
      pending[slot] = () => group.disabled || pendingImage || file.files.length ||
        caption.value !== (ref ? ref.caption : '');
      function labeled(text, input) {
        const label = el('label','field',title + ' ' + text);
        label.append(input);
        return label;
      }
      function display(png) {
        img.alt = title + ' chart ' + caption.value;
        img.src = 'data:image/png;base64,' + png;
        img.hidden = false;
      }
      const saveChart = button('Save ' + title, 'btn', () => commit(false));
      const remove = button('Remove ' + title, 'btn danger-text', () => commit(true));
      remove.hidden = !ref;
      saveChart.disabled = !ref;
      group.append(el('legend','',title), img, labeled(ref ? 'replacement' : 'image',file),
        labeled('caption (optional)',caption), saveChart, remove, status);
      const previous = $('charts').querySelector('#' + file.id);
      if (previous) previous.closest('fieldset').replaceWith(group);
      else $('charts').append(group);
      if (ref) store.pixels(ref).then(png => {
        if (!pendingImage) display(png);
      }).catch(() => { status.textContent = 'Saved chart unavailable.'; });

      file.onchange = async () => {
        const selected = file.files[0];
        if (!selected) return;
        const ticket = ++generation;
        saveChart.disabled = true;
        status.textContent = 'Checking image…';
        try {
          const image = await window.MSNCharts.prepare(selected);
          if (ticket !== generation) return;
          pendingImage = image;
          display(image.png);
          status.textContent = 'Preview only. Save to keep this chart.';
        } catch (e) {
          if (ticket !== generation) return;
          file.value = '';
          status.textContent = e.message + ' Previous chart unchanged.';
        } finally {
          if (ticket === generation) saveChart.disabled = !pendingImage && !ref;
        }
      };

      async function commit(deleting) {
        const rev = editor.chartRev;
        const next = {...charts}, images = new Map();
        if (deleting) delete next[slot];
        else {
          if (pendingImage) images.set(pendingImage.key,pendingImage.png);
          next[slot] = pendingImage
            ? {key:pendingImage.key, size:pendingImage.png.length, caption:caption.value}
            : {...ref, caption:caption.value};
        }
        group.disabled = true;
        try {
          const result = await store.publish(images, () => store.setCharts(editor.id, rev, next));
          load();
          if (ed !== editor) return;
          if (!result.ok) {
            if (['changed','deleted'].includes(result.reason)) showConflict(result.reason);
            else status.textContent = failureText(result);
            return;
          }
          if (editor.baseRev === rev) {
            editor.baseRev = result.record.rev;
            if (isDirty()) keepDraft();
          }
          // Refresh only this slot so the other preview survives.
          editor.chartRev = result.record.rev;
          if (deleting) delete charts[slot];
          else charts[slot] = next[slot];
          renderSlot(slot);
          say(title + (deleting ? ' chart removed.' : ' chart saved.'));
        } catch {
          status.textContent = 'Chart not saved. Browser storage full or unavailable.';
        } finally { group.disabled = false; }
      }
    }
  }

  function renderNote(keepCharts) {
    if (!keepCharts) renderCharts();
    $('conflict').hidden = true;
    conflict = null;
    fillForm();
    renderNoteBody();
    renderEditorState();
  }

  function showNote(id) {
    var record = own(notes(), id);
    if (!record) {
      flash = ws.ok ? 'That note is not in this browser.' : '';
      history.replaceState(null, '', location.pathname + location.search);
      say(flash);
      flash = '';
      showList();
      return;
    }
    var draft = store.getDraft(id);
    ed = fromRecord(id, record);
    if (draft) {
      ed = {
        id: id, baseRev: draft.baseRev, baseMeta: draft.baseMeta, baseMarkdown: draft.baseMarkdown,
        form: Object.assign({}, draft.form), markdown: draft.markdown, restored: true
      };
    }
    ed.mode = splitFor(ed.markdown, ed.baseMeta.template).some(function (s) { return s.field; }) ? 'fields' : 'markdown';
    setView('note');
    $('note-h').textContent = id;
    setTab('note');
    renderNote();
    if (ed.baseRev !== record.rev) showConflict('changed');
  }

  function showConflict(reason) {
    var current = own(notes(), ed.id);
    conflict = { reason: reason, rev: current ? current.rev : null };
    // Saving in the other tab cleared the shared draft slot: put the refused edits back.
    if (reason === 'changed' && isDirty()) keepDraft();
    $('conflict-text').textContent = reason === 'deleted'
      ? 'This note was deleted in another tab. Nothing has been written. Your version is still on screen.'
      : 'This note was changed elsewhere (another tab or an import) after you opened it. Nothing was overwritten. Your version is still on screen.';
    $('conflict-load').hidden = reason === 'deleted';
    $('conflict-overwrite').textContent = reason === 'deleted' ? 'Save it again' : 'Replace it with mine';
    $('conflict').hidden = false;
    $('conflict').scrollIntoView({ block: 'nearest' });
  }

  // Show a stored record in the editor. Leaves drafts alone.
  function showRecord(record, message) {
    var mode = ed.mode;
    ed = fromRecord(ed.id, record);
    ed.mode = mode;
    renderNote();
    say(message);
  }

  function saved(record, message) {
    store.clearDraft(ed.id);
    if (conflict) { showRecord(record, message); return; }
    // A normal text save leaves chart slots unchanged. Keep the live file
    // inputs, caption edits and decode callbacks bound to the same editor.
    Object.assign(ed, fromRecord(ed.id, record), {chartRev:record.rev});
    renderNote(true);
    say(message + (ed.pendingCharts() ? ' Save pending charts separately.' : ''));
  }

  function save() {
    if (!ed || !isDirty()) return;
    var result = edited(), bad = Object.keys(result.errors);
    renderEditorState();
    if (bad.length) {
      setTab('trade');
      if (bad[0] === 'rr' || bad[0] === 'realized_r') $('overrides').open = true;
      $('f-' + bad[0]).focus();
      say('Nothing was saved. Fix the highlighted value first.', true);
      return;
    }
    var r = store.save(ed.id, ed.baseRev, result.meta, ed.markdown);
    load();
    if (r.ok) saved(r.record, 'Saved in this browser.');
    else if (r.reason === 'changed' || r.reason === 'deleted') showConflict(r.reason);
    else say(failureText(r) + ' Your edits are still on screen; use Download .md to keep the text.', true);
  }

  $('save').addEventListener('click', save);
  $('conflict-overwrite').addEventListener('click', function () {
    var result = edited();
    if (Object.keys(result.errors).length) { say('Fix the highlighted value first.', true); return; }
    var r = conflict.reason === 'deleted'
      ? store.add(ed.id, result.meta, ed.markdown)
      : store.save(ed.id, conflict.rev, result.meta, ed.markdown);
    load();
    if (r.ok) saved(r.record, 'Saved your version.');
    else if (r.reason === 'changed' || r.reason === 'deleted') showConflict(r.reason);
    else say(failureText(r), true);
  });

  function discard() {
    ask({
      text: 'Discard your unsaved changes to ' + ed.id + '?',
      ok: 'Discard',
      onOk: function () {
        store.clearDraft(ed.id);
        go('note/' + encodeURIComponent(ed.id), 'Showing the saved version.');
      }
    });
  }
  $('conflict-load').addEventListener('click', discard);
  $('draft-discard').addEventListener('click', discard);

  function downloadMarkdown() {
    download(ed.id + '.md', ed.markdown, 'text/markdown');
    say('Downloaded ' + ed.id + '.md' + (isDirty() ? ' including unsaved changes.' : '.'));
  }
  function downloadWithMetadata() {
    var result = edited();
    if (Object.keys(result.errors).length) { say('Fix the highlighted value, then download.', true); return; }
    var meta = isDirty() ? result.meta : ed.baseMeta;
    download(ed.id + '.msn.md', journal.buildFrontmatterFile(meta, ed.markdown), 'text/markdown');
    say('Downloaded ' + ed.id + '.msn.md' + (isDirty() ? ' including unsaved changes.' : '.'));
  }
  $('download-md').addEventListener('click', downloadMarkdown);
  $('conflict-mine').addEventListener('click', downloadWithMetadata);
  $('download-meta').addEventListener('click', downloadWithMetadata);

  $('delete').addEventListener('click', function () {
    ask({
      text: 'Delete ' + ed.id + ' from this browser? This cannot be undone here.',
      ok: 'Delete note',
      extra: 'Download first',
      onExtra: downloadWithMetadata,
      onOk: async function () {
        const editor = ed, id = ed.id, rev = ed.baseRev;
        const commit = () => store.remove(id, rev);
        let r;
        try { r = notes()[id]?.charts ? await store.publish(new Map(), commit) : commit(); }
        catch { say('Cannot delete while chart storage is unavailable.', true); return; }
        if (ed !== editor) return;
        load();
        if (r.ok) { store.clearDraft(id); ed = null; go('', 'Deleted ' + id + '.'); }
        else if (r.reason === 'changed' || r.reason === 'deleted') showConflict(r.reason);
        else say(failureText(r), true);
      }
    });
  });

  document.querySelectorAll('[data-key]').forEach(function (input) {
    function update() {
      if (!ed) return;
      ed.form[input.getAttribute('data-key')] = input.value;
      touched();
    }
    input.addEventListener('input', update);
    input.addEventListener('change', update);
  });
  document.querySelectorAll('#f-status button').forEach(function (b) {
    b.addEventListener('click', function () { ed.form.status = b.getAttribute('data-value'); touched(); });
  });
  document.querySelectorAll('[data-mode]').forEach(function (b) {
    b.addEventListener('click', function () { ed.mode = b.getAttribute('data-mode'); renderNoteBody(); });
  });
  $('note-markdown').addEventListener('input', function () {
    ed.markdown = $('note-markdown').value.replace(/\r\n?/g, '\n');
    touched();
  });

  // --- backup and import -------------------------------------------------------------
  function renderBackupStatus() {
    var total = Object.keys(notes()).length, last = ws.ok ? ws.data.last_backup_at : null;
    var text = plural(total, 'note') + ' in this browser. ';
    if (last) {
      var changed = changedSinceBackup();
      text += 'Last backup file created ' + when(last) + '; ' +
        (changed ? plural(changed, 'note') + ' changed since.' : 'no notes changed since.');
    } else if (total) {
      text += 'No backup downloaded yet.';
    }
    $('backup-status').textContent = text;
    $('download-backup').disabled = !ws.ok || total === 0;
  }

  function showBackup() { $('private-charts').checked = false; setView('backup'); renderBackupStatus(); }

  async function downloadBackup() {
    load();
    if (!ws.ok) return;
    var now = journal.nowStamp(), total = Object.keys(notes()).length;
    var drafts = Object.keys(notes()).filter(function (id) { return store.getDraft(id); }).length;
    const snapshot = notes(), include = $('private-charts').checked;
    const omitted = !include && Object.values(snapshot).some(n => Object.keys(n.charts || {}).length);
    let text = journal.buildBackup(snapshot, now);
    if (include) {
      const data = JSON.parse(text);
      data.version = 2;
      data.private = true;
      try {
        for (const note of data.notes) {
          note.charts = {};
          for (const [slot,ref] of Object.entries(snapshot[note.id].charts || {})) {
            note.charts[slot] = {caption:ref.caption, png:await store.pixels(ref)};
          }
        }
      } catch { say('Private backup stopped. Could not read every chart.', true); return; }
      text = JSON.stringify(data);
      if (new Blob([text]).size > journal.LIMITS.jsonBytes) {
        say('Private backup exceeds 32 MiB. Download notes separately.', true);
        return;
      }
      $('private-charts').checked = false;
    }
    download('msn-journal-backup-' + (include ? 'private-' : '') + today() + '.json', text, 'application/json');
    if (!omitted) store.markBackup(now);
    load();
    if (view === 'backup') renderBackupStatus();
    say((omitted ? 'Charts omitted. ' : '') + 'Backup file created with ' + plural(total, 'note') + '. Check that it is in your downloads before relying on it.' +
      (drafts ? ' Unsaved changes are not included.' : ''), drafts > 0);
  }
  $('download-backup').addEventListener('click', downloadBackup);

  // A slow file read or image decode must never replace a newer selection.
  let importGeneration = 0;
  function clearPreview() {
    importGeneration++;
    closeConfirm();
    preview = null;
    $('import-preview').textContent = '';
    $('import-files').value = '';
  }

  function buildPreview(parsed, choices) {
    load();
    if (!ws.ok) { clearPreview(); return; }
    closeConfirm();
    preview = { parsed: parsed, plan: journal.planImport(notes(), parsed.entries), choices: choices || {} };
    renderPreview();
  }

  function chosen() {
    return preview.plan.conflicts.filter(function (c) { return preview.choices['$' + c.id] === 'replace'; });
  }

  function bulletList(items) {
    var ul = el('ul');
    items.forEach(function (t) { ul.appendChild(el('li', '', t)); });
    return ul;
  }

  function conflictItem(c, index) {
    var box = el('div', 'conflict-item');
    box.setAttribute('data-id', c.id);
    box.appendChild(el('h4', '', c.id));
    if (c.textOnly) box.appendChild(el('p', 'hint', 'This file has no msn metadata. Using it changes only the note text; status and trade fields stay.'));
    if (c.changes.length) {
      box.appendChild(bulletList(c.changes.map(function (d) { return d.field + ': yours ' + d.mine + ' → file ' + d.theirs; })));
    }
    if (c.mineUpdated && c.theirsUpdated) {
      box.appendChild(el('p', 'hint', 'Yours was edited ' + when(c.mineUpdated) + '; the file\'s ' + when(c.theirsUpdated) + '.'));
    }
    if (c.textChanged) {
      var details = el('details');
      details.appendChild(el('summary', '', 'Text differences (− yours, + file)'));
      var lines = journal.lineDiff(notes()[c.id].markdown, c.markdown).map(function (d) {
        return (d.op === '-' ? '− ' : '+ ') + d.line;
      });
      details.appendChild(el('pre', 'diff', lines.join('\n')));
      box.appendChild(details);
    }
    [['keep', 'Keep mine'], ['replace', 'Use the file\'s version']].forEach(function (option) {
      var label = el('label', 'choice');
      var radio = el('input');
      radio.type = 'radio'; radio.name = 'choice-' + index; radio.value = option[0];
      radio.checked = (preview.choices['$' + c.id] || 'keep') === option[0];
      radio.addEventListener('change', function () {
        closeConfirm();
        preview.choices['$' + c.id] = option[0];
        updateApply();
      });
      label.appendChild(radio);
      label.appendChild(document.createTextNode(option[1]));
      box.appendChild(label);
    });
    return box;
  }

  function updateApply() {
    var add = preview.plan.add.length, replace = chosen().length, b = $('apply-import');
    b.disabled = add + replace === 0;
    b.textContent = add + replace === 0 ? 'Nothing to import' : 'Import: add ' + add + ', replace ' + replace;
  }

  function renderPreview() {
    var box = $('import-preview'), plan = preview.plan;
    var rejected = preview.parsed.rejected.concat(plan.rejected);
    box.textContent = '';
    box.appendChild(el('h3', '', 'Preview: nothing has changed yet'));
    box.appendChild(bulletList([
      plural(plan.add.length, 'new note'),
      plan.same.length + ' already here and identical',
      plan.conflicts.length + ' different from a note you have',
      rejected.length + ' cannot be imported'
    ]));
    if (plan.add.length) {
      box.appendChild(el('p', 'label', 'New'));
      box.appendChild(bulletList(plan.add.map(function (n) { return n.id; })));
    }
    if (rejected.length) {
      box.appendChild(el('p', 'label', 'Cannot be imported'));
      box.appendChild(bulletList(rejected.map(function (r) { return r.name + ': ' + r.reason; })));
    }
    plan.conflicts.forEach(function (c, i) { box.appendChild(conflictItem(c, i)); });

    var row = el('div', 'row wrap');
    var apply = button('', 'btn primary', applyPreview);
    apply.id = 'apply-import';
    row.appendChild(button('Cancel import', 'btn', function () { clearPreview(); say('Import cancelled. Nothing changed.'); }));
    row.appendChild(apply);
    box.appendChild(row);
    updateApply();
  }

  function applyPreview() {
    var plan = preview.plan, replacements = chosen();
    async function run() {
      var kept = plan.conflicts.length - replacements.length;
      const selected = preview;
      const commit = () => selected === preview
        ? store.applyImport(plan.add, replacements) : {ok:false, reason:'changed'};
      let r;
      try {
        // Never stage pixels from skipped conflicts or identical notes.
        const images = new Map();
        const changes = plan.add.concat(replacements);
        for (const change of changes) {
          for (const ref of Object.values(change.charts || {})) {
            const png = selected.parsed.images.get(ref.key);
            if (png) images.set(ref.key, png);
          }
        }
        r = changes.some(n => n.charts || notes()[n.id]?.charts)
          ? await store.publish(images, commit) : commit();
      } catch { say('Nothing imported. Chart storage is full or unavailable.', true); return; }
      if (selected !== preview) return;
      load();
      if (r.ok) {
        clearPreview();
        renderBackupStatus();
        say('Imported: ' + r.added + ' added, ' + r.replaced + ' replaced' + (kept ? ', ' + kept + ' of yours kept.' : '.'));
      } else if (r.reason === 'changed') {
        buildPreview(preview.parsed, preview.choices);
        say('Your notes changed while you were reviewing, so nothing was imported. Check the new preview.', true);
      } else {
        say('Nothing was imported. ' + failureText(r), true);
      }
    }
    if (!replacements.length) { run(); return; }
    ask({
      text: 'Replace ' + plural(replacements.length, 'note') + ' with the file\'s version? The current ' +
        (replacements.length === 1 ? 'version' : 'versions') + ' in this browser will be overwritten.',
      ok: 'Replace',
      extra: 'Back up first',
      onExtra: downloadBackup,
      onOk: run
    });
  }

  $('import-files').addEventListener('change', function () {
    var files = Array.prototype.slice.call($('import-files').files || []);
    if (!files.length) return;
    say('');
    clearPreview();
    const generation = importGeneration;
    if (files.reduce((n,f) => n + f.size,0) > journal.LIMITS.jsonBytes) {
      say('Select at most 32 MiB at once.',true);
      return;
    }
    var refused = [];
    var reading = files.filter(function (f) {
      var limit = /\.json$/i.test(f.name) ? journal.LIMITS.jsonBytes : journal.LIMITS.fileBytes;
      if (f.size <= limit) return true;
      refused.push({ name: f.name, reason: 'file is larger than ' + (limit / 1024 / 1024) + ' MB' });
      return false;
    }).map(function (f) {
      return f.text().then(
        function (text) { return { name: f.name, text: text }; },
        function () { refused.push({ name: f.name, reason: 'the file could not be read' }); return null; });
    });
    Promise.all(reading).then(async function (contents) {
      if (generation !== importGeneration) return;
      var parsed = journal.readImport(contents.filter(Boolean), journal.nowStamp());
      parsed.rejected = refused.concat(parsed.rejected);
      $('import-files').value = '';
      try {
        parsed.images = await window.MSNCharts.unpack(parsed.entries);
        // A browser can lose the pixel database independently of the manifest.
        // Offer repair through the usual conflict confirmation, even if IDs match.
        for (const entry of parsed.entries) {
          if (generation !== importGeneration) return;
          if (entry.source !== 'private') continue;
          for (const ref of Object.values(notes()[entry.id]?.charts || {})) {
            try { await store.pixels(ref); }
            catch { entry.repair = true; }
          }
        }
      } catch {
        if (generation !== importGeneration) return;
        say('Invalid private chart backup. Nothing imported.', true);
        return;
      }
      if (generation !== importGeneration) return;
      buildPreview(parsed);
      $('import-preview').scrollIntoView({ block: 'start' });
    });
  });

  // --- outside events ------------------------------------------------------------------
  window.addEventListener('storage', function (e) {   // another tab wrote
    if (e.key !== null && e.key !== storeLib.KEY) return;
    load();
    if (view === 'list') renderList();
    else if (view === 'backup') {
      renderBackupStatus();
      if (preview) buildPreview(preview.parsed, preview.choices);
    } else if (view === 'note' && ed && ws.ok) {
      var record = own(notes(), ed.id);
      if (!record) { closeConfirm(); showConflict('deleted'); }
      else if (record.rev !== ed.baseRev) {
        closeConfirm();
        if (isDirty() || ed.pendingCharts?.()) showConflict('changed');
        // A draft here belongs to another tab, so it is not cleared.
        else showRecord(record, 'Updated from another tab.');
      }
    }
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !$('confirm').hidden) closeConfirm();
    if ((e.ctrlKey || e.metaKey) && e.key === 's' && view === 'note') { e.preventDefault(); save(); }
  });

  // Chart previews and drafts held in memory will be lost on reload.
  window.addEventListener('beforeunload', function (e) {
    if (store.hasHeldDrafts() || ed?.pendingCharts?.()) { e.preventDefault(); e.returnValue = ''; }
  });

  route();
})();
