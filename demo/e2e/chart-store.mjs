// Run with node --test demo/e2e/chart-store.mjs. No image data is stored here.
import test from 'node:test';
import assert from 'node:assert/strict';
import storeLib from '../site/journal-store.js';
import journal from '../site/journal-core.js';

const id = '2026-03-10-DEMOA-4H';
const charts = {before:{key:'a'.repeat(64), size:100, caption:'fictional'}};
function workspace() {
  let raw = null;
  const storage = {getItem:() => raw, setItem:(_,v) => { raw = v; }};
  const store = storeLib.create(storage);
  const {meta} = journal.normalizeNote({id,markdown:'practice'},'2026-03-10T00:00:00Z');
  const initial = store.add(id,meta,'practice').record;
  const saved = store.setCharts(id,initial.rev,charts).record;
  return {store,storage,initial,saved};
}

test('chart changes check revisions, preserve metadata and survive text saves', () => {
  const {store,initial,saved} = workspace();
  assert.deepEqual(saved.meta,initial.meta);
  assert.equal(store.setCharts(id,initial.rev,{}).reason,'changed');
  assert.equal(store.remove(id,initial.rev).reason,'changed');
  const edited = store.save(id,saved.rev,saved.meta,'updated').record;
  assert.deepEqual(edited.charts,charts);
  assert.equal(store.applyImport([], [{...saved,id,charts:{}}]).reason,'changed');
  assert.deepEqual(store.read().data.notes[id],edited);
});

test('invalid references and quota errors leave the previous chart intact', () => {
  const {store,storage,saved} = workspace();
  for (const invalid of [{extra:charts.before}, {before:{...charts.before,key:'blob:bad'}},
    {after:{...charts.before,size:2000000}}, {before:{...charts.before,caption:'x'.repeat(121)}}]) {
    assert.equal(store.setCharts(id,saved.rev,invalid).reason,'invalid');
  }
  storage.setItem = () => { throw new Error('quota'); };
  assert.equal(store.setCharts(id,saved.rev,{}).reason,'write');
  assert.deepEqual(store.read().data.notes[id],saved);
});

test('legacy backup excludes chart references and preserves charts on text replacement', () => {
  const {store,saved} = workspace();
  const backup = journal.buildBackup({[id]:{...saved,markdown:'updated'}},'2026-03-11');
  assert.doesNotMatch(backup,/charts|fictional/);
  const parsed = journal.readImport([{name:'old.json',text:backup}]);
  const plan = journal.planImport(store.read().data.notes,parsed.entries);
  assert.equal(store.applyImport([],plan.conflicts).replaced,1);
  assert.deepEqual(store.read().data.notes[id].charts,charts);
});
