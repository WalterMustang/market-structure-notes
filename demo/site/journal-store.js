/*
 * Market Structure Notes journal: the only file that touches browser storage.
 *
 * The note manifest is one localStorage value, so a write either replaces it
 * completely or throws and leaves the previous value. Every change re-reads that
 * value first and checks the note's revision, so a stale tab cannot silently
 * overwrite newer work. A change that could not be read back is refused, and
 * data that cannot be read is never written over.
 *
 * Unsaved edits are kept under a second key, so switching apps on a phone (which
 * can reload the page) does not lose them. A draft that cannot be written is
 * held in memory until the page is closed.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) { module.exports = factory(require('./journal-core.js')); }
  else { root.MSNStore = factory(root.MSNJournal); }
})(typeof self !== 'undefined' ? self : globalThis, function (journal) {
  'use strict';

  var KEY = 'msn.journal.v1';
  var DRAFTS_KEY = 'msn.journal.v1.drafts';
  var FORMAT = 'msn-browser-journal';
  var VERSION = 1;

  function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
  function isObject(v) { return v !== null && typeof v === 'object' && !Array.isArray(v); }
  function why(e) { return (e && (e.name || e.message)) || 'unknown error'; }

  // Immutable pixels first, then a single revision-checked manifest write.
  // Serialize staging and collection across tabs. A crash can leave unused
  // pixels, never an early deletion. Sweep again before the next write.
  var DB = 'WalterMustang.market-structure-notes.journal.charts.v1';
  async function transaction(mode, work) {
    const db = await new Promise((resolve, reject) => {
      const req = indexedDB.open(DB, 1);
      req.onupgradeneeded = () => req.result.createObjectStore('png');
      req.onerror = () => reject(req.error);
      req.onsuccess = () => resolve(req.result);
    });
    try {
      return await new Promise((resolve, reject) => {
        const tx = db.transaction('png', mode);
        tx.onabort = () => reject(tx.error);
        let request;
        try { request = work(tx.objectStore('png')); }
        catch (e) {
          reject(e);
          tx.abort();
          return;
        }
        tx.oncomplete = () => resolve(request && request.result);
      });
    } finally { db.close(); }
  }

  async function pixels(ref) {
    const png = await transaction('readonly', s => s.get(ref.key));
    if (typeof png !== 'string' || png.length !== ref.size ||
        await window.MSNCharts.fingerprint(png) !== ref.key) throw Error('Missing or damaged chart data.');
    return png;
  }

  function chartKeys(notes) {
    const keys = new Set();
    let count = 0, size = 0;
    for (const note of Object.values(notes)) {
      if (!has(note,'charts')) continue;
      if (!isObject(note.charts)) throw Error('Invalid charts');
      for (const [slot,ref] of Object.entries(note.charts)) {
        if (!['before','after'].includes(slot) || !isObject(ref) ||
            typeof ref.key !== 'string' || !/^[a-f0-9]{64}$/.test(ref.key) ||
            typeof ref.caption !== 'string' || ref.caption.length > 120 ||
            !Number.isInteger(ref.size) || ref.size <= 0 || ref.size > 1398100 ||
            ++count > 100 || (size += ref.size) > 16*1024*1024) throw Error('Invalid charts or chart storage limit reached');
        keys.add(ref.key);
      }
    }
    return keys;
  }

  async function collect(read) {
    const current = read();
    if (!current.ok) return;
    const live = chartKeys(current.data.notes);
    await transaction('readwrite', s => {
      const cursor = s.openKeyCursor();
      cursor.onsuccess = () => {
        const row = cursor.result;
        if (row) {
          if (!live.has(row.key)) s.delete(row.key);
          row.continue();
        }
      };
    });
  }

  async function publish(read, images, commit) {
    return navigator.locks.request(DB, async () => {
      await collect(read);
      if (images.size) await transaction('readwrite', s => {
        for (const [key,png] of images) s.put(png,key);
      });
      try { return commit(); }
      finally {
        // A failed cleanup cannot undo a committed note.
        await collect(read).catch(() => {});
      }
    });
  }

  function empty() { return { format: FORMAT, version: VERSION, last_backup_at: null, notes: {} }; }

  // Why a record cannot be kept, or null. The same rule guards reading and
  // writing, so one bad value can never make the whole journal unreadable.
  function flaw(id, r) {
    if (!isObject(r) || !Number.isInteger(r.rev) || !isObject(r.meta) || typeof r.markdown !== 'string' ||
        !Array.isArray(r.meta.tags) || !isObject(r.meta.pnl)) return 'not a note record';
    return journal.normalizeNote({ id: id, meta: r.meta, markdown: r.markdown }).error || null;
  }
  function firstFlaw(notes) {
    try { chartKeys(notes); } catch (e) { return e.message; }
    var ids = Object.keys(notes);
    for (var i = 0; i < ids.length; i++) {
      var problem = flaw(ids[i], notes[ids[i]]);
      if (problem) return ids[i] + ': ' + problem;
    }
    return null;
  }

  // storage: anything with getItem / setItem / removeItem. It may be null when
  // the browser refuses access altogether.
  function create(storage, clock) {
    var now = clock || function () { return journal.nowStamp(); };
    var lastRev = 0;
    var held = {};   // drafts that could not be written, kept while the page is open

    function read() {
      var raw;
      try { raw = storage.getItem(KEY); } catch (e) { return { ok: false, reason: 'unavailable', error: why(e) }; }
      if (raw === null || raw === undefined) return { ok: true, data: empty() };
      var data;
      try { data = JSON.parse(raw); } catch (e) { return { ok: false, reason: 'damaged', raw: raw }; }
      if (!isObject(data) || data.format !== FORMAT) return { ok: false, reason: 'damaged', raw: raw };
      if (data.version > VERSION) return { ok: false, reason: 'newer', raw: raw };
      if (data.version !== VERSION || !isObject(data.notes) || firstFlaw(data.notes)) {
        return { ok: false, reason: 'damaged', raw: raw };
      }
      return { ok: true, data: data };
    }

    // Read fresh, let fn check and edit, then write once. If fn refuses or the
    // write fails, what was stored before stays exactly as it was.
    function change(fn) {
      var current = read();
      if (!current.ok) return current;
      var result = fn(current.data);
      if (!result.ok) return result;
      var problem = firstFlaw(current.data.notes);
      if (problem) return { ok: false, reason: 'invalid', error: problem };
      try { storage.setItem(KEY, JSON.stringify(current.data)); }
      catch (e) { return { ok: false, reason: 'write', error: why(e) }; }
      return result;
    }

    // Revisions only go up, even across delete and re-create, so a stale tab
    // cannot mistake a newer note for the one it opened.
    function record(previous, meta, markdown, charts) {
      lastRev = Math.max(Date.now(), lastRev + 1, previous + 1);
      return { ...(charts && Object.keys(charts).length ? {charts} : {}), rev: lastRev, saved_at: now(), meta: meta, markdown: markdown };
    }

    function sameIdIgnoringCase(notes, id) {
      return Object.keys(notes).filter(function (k) { return k.toLowerCase() === id.toLowerCase(); })[0];
    }

    // Check that a note is still the revision the person was looking at.
    function stale(notes, id, baseRev) {
      if (!has(notes, id)) return { ok: false, reason: 'deleted' };
      if (notes[id].rev !== baseRev) return { ok: false, reason: 'changed', current: notes[id] };
      return null;
    }

    function add(id, meta, markdown) {
      return change(function (data) {
        var taken = sameIdIgnoringCase(data.notes, id);
        if (taken) return { ok: false, reason: 'exists', id: taken };
        if (!journal.validNoteId(id)) return { ok: false, reason: 'invalid', error: 'unsupported note ID' };
        data.notes[id] = record(0, meta, markdown);
        return { ok: true, record: data.notes[id] };
      });
    }

    function save(id, baseRev, meta, markdown) {
      return change(function (data) {
        var problem = stale(data.notes, id, baseRev);
        if (problem) return problem;
        data.notes[id] = record(baseRev, meta, markdown, data.notes[id].charts);
        return { ok: true, record: data.notes[id] };
      });
    }

    function setCharts(id, rev, charts) {
      return change(function (data) {
        var problem = stale(data.notes, id, rev);
        if (problem) return problem;
        var old = data.notes[id];
        data.notes[id] = record(rev, old.meta, old.markdown, charts);
        return { ok:true, record:data.notes[id] };
      });
    }

    function remove(id, baseRev) {
      return change(function (data) {
        var problem = stale(data.notes, id, baseRev);
        if (problem) return problem;
        delete data.notes[id];
        return { ok: true };
      });
    }

    // add: [{id, meta, markdown}], replace: [{id, rev, meta, markdown}].
    // All of it is applied in one write, or none of it.
    function applyImport(additions, replacements) {
      return change(function (data) {
        var moved = additions.filter(function (n) { return sameIdIgnoringCase(data.notes, n.id); })
          .concat(replacements.filter(function (n) { return stale(data.notes, n.id, n.rev); }))
          .map(function (n) { return n.id; });
        if (moved.length) return { ok: false, reason: 'changed', ids: moved };
        additions.forEach(function (n) { data.notes[n.id] = record(0, n.meta, n.markdown, n.charts); });
        replacements.forEach(function (n) { data.notes[n.id] = record(n.rev, n.meta, n.markdown, n.charts); });
        return { ok: true, added: additions.length, replaced: replacements.length };
      });
    }

    function markBackup(stamp) {
      return change(function (data) { data.last_backup_at = stamp; return { ok: true }; });
    }

    // Keep a copy of unreadable data under another key, then start empty.
    function setAside() {
      var current = read();
      if (current.ok || current.reason !== 'damaged') return { ok: false, reason: 'not-damaged' };
      var copy = KEY + '.damaged-' + now();
      try {
        storage.setItem(copy, current.raw);
        storage.removeItem(KEY);
      } catch (e) { return { ok: false, reason: 'write', error: why(e) }; }
      return { ok: true, key: copy };
    }

    function drafts() {
      try {
        var all = JSON.parse(storage.getItem(DRAFTS_KEY) || '{}');
        return isObject(all) ? all : {};
      } catch (e) { return {}; }
    }
    function writeDrafts(all) {
      try {
        if (Object.keys(all).length) storage.setItem(DRAFTS_KEY, JSON.stringify(all));
        else storage.removeItem(DRAFTS_KEY);
        return true;
      } catch (e) { return false; }
    }
    // Before writing over a drafts value that cannot be read, keep a copy of it.
    function keepUnreadableDrafts() {
      try {
        var raw = storage.getItem(DRAFTS_KEY);
        if (raw === null || raw === undefined) return true;
        try { if (isObject(JSON.parse(raw))) return true; } catch (e) { /* copied below */ }
        storage.setItem(DRAFTS_KEY + '.damaged-' + now(), raw);
        return true;
      } catch (e) { return false; }
    }
    function getDraft(id) {
      var all = drafts(), d = has(held, id) ? held[id] : (has(all, id) ? all[id] : null);
      return isObject(d) && isObject(d.form) && isObject(d.baseMeta) &&
        typeof d.markdown === 'string' && typeof d.baseMarkdown === 'string' && Number.isInteger(d.baseRev) ? d : null;
    }
    function setDraft(id, draft) {
      var all = drafts();
      all[id] = draft;
      var written = keepUnreadableDrafts() && writeDrafts(all);
      if (written) delete held[id];
      else held[id] = draft;
      return written;
    }
    function hasHeldDrafts() { return Object.keys(held).length > 0; }
    function clearDraft(id) {
      delete held[id];
      var all = drafts();
      if (!has(all, id)) return true;
      delete all[id];
      return writeDrafts(all);
    }

    return {
      pixels: pixels, setCharts: setCharts,
      publish: (images, commit) => publish(read, images, commit),
      read: read, add: add, save: save, remove: remove, applyImport: applyImport,
      markBackup: markBackup, setAside: setAside, getDraft: getDraft, setDraft: setDraft, clearDraft: clearDraft,
      hasHeldDrafts: hasHeldDrafts
    };
  }

  // This browser's storage, or null when it is blocked (read() then reports it).
  function browserStorage() {
    try { return window.localStorage; } catch (e) { return null; }
  }

  // Optional per-tab view preferences, separate from notes and backups.
  function scoreFilters(filters) {
    var key = KEY + '.score';
    try {
      if (filters === undefined) return JSON.parse(window.sessionStorage.getItem(key));
      if (filters) window.sessionStorage.setItem(key, JSON.stringify(filters));
      else window.sessionStorage.removeItem(key);
    } catch (e) { return null; }
  }

  return { scoreFilters: scoreFilters, create: create, browserStorage: browserStorage, KEY: KEY, DRAFTS_KEY: DRAFTS_KEY };
});
