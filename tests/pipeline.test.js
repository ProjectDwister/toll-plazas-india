'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { update, mergeOfficial, findBaseline, validateCaptureTimes, stateRecords, checkRateCoverage, previousRecords } = require('../scripts/update-data');
const { normalizeRecords, applyMappings } = require('../scripts/lib/dataset');
const { compareRecords, contentHash } = require('../scripts/lib/reports');
const { DETAIL_URL } = require('../scripts/lib/nhai');

const NOW = '2026-11-29T10:00:00.000Z';
const row = (id, extra = {}) => ({ tollplaza_id: id, tollplaza_name: `Plaza ${id}`, data_source: 'nhai', car_single: 100,
  source_url: DETAIL_URL, source_retrieved_at: NOW, ...extra });
const capture = (ids, extra = {}) => ({ masterIds: ids, requestedCount: ids.length, fetchedCount: ids.length, records: ids.map(id => row(id)), failures: [], retrievedAt: NOW, sourceUrl: DETAIL_URL, ...extra });
const write = (file, data) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, JSON.stringify(data)); };

test('partial captures and catastrophic shrinkage cannot replace the register', () => {
  assert.throws(() => mergeOfficial([], capture([1, 2], { requestedCount: 1 })), /Partial/);
  assert.throws(() => mergeOfficial(Array.from({ length: 10 }, (_, i) => row(i + 1)), capture([1])), /shrank/);
  assert.throws(() => mergeOfficial([], capture([1, 2], { fetchedCount: 1, records: [row(1)], failures: [{ tollplaza_id: 2 }] })), /failures exceed/);
});

test('small detail failures retain old values with honest labels; missing master IDs are not assumed closed', () => {
  const ids = Array.from({ length: 20 }, (_, i) => i + 1);
  const previous = ids.map(id => row(id, { car_single: 80 }));
  previous.push(row(21, { active: true }));
  const result = mergeOfficial(previous, capture(ids, { fetchedCount: 19, records: ids.slice(0, 19).map(id => row(id)), failures: [{ tollplaza_id: 20 }] }));
  assert.equal(result.find(r => r.tollplaza_id === 20).car_single, 80);
  assert.equal(result.find(r => r.tollplaza_id === 20).verification_status, 'carried_forward_fetch_failed');
  assert.equal(result.find(r => r.tollplaza_id === 21).verification_status, 'not_in_current_official_master');
  assert.equal(result.find(r => r.tollplaza_id === 21).active, true);
});

test('a replayed old official capture cannot be relabelled as a current live check', () => {
  assert.throws(() => validateCaptureTimes(capture([1], { records: [row(1, { source_retrieved_at: '2026-07-07T00:00:00Z' })] }), NOW), /past 24 hours/);
  assert.throws(() => validateCaptureTimes(capture([1], { records: [row(1, { source_url: 'https://example.com' })] }), NOW), /official endpoint/);
});

test('a failed third-party state download preserves previous state data as unverified', async () => {
  const result = await stateRecords([row(3001, { data_source: 'state' })], NOW, { fetchImpl: async () => ({ ok: false, status: 503 }) });
  assert.equal(result.status, 'carried_forward');
  assert.equal(result.records[0].verification_status, 'state_carried_forward');
  assert.match(result.warning, /503/);
});

test('end-to-end publication creates linked outputs and a reproducible change report', async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'toll-test-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const dataDir = path.join(root, 'data');
  const baseline = path.join(dataDir, '01-11-2026', 'current-source.json');
  write(baseline, [row(1, { car_single: 90, rate_effective_date: '2026-03-31T18:30:00Z' }), row(3001, { data_source: 'state', last_updated: '2026-07-07T00:00:00Z' })]);
  assert.equal(findBaseline(dataDir), baseline);
  const official = capture([1]);
  official.records[0].rate_effective_date = '2026-03-31T18:30:00Z';
  const result = await update({ dataDir, now: NOW, offlineState: true, mappings: path.join(root, 'empty.csv') }, { collect: async () => official });
  assert.equal(result.pointer.record_count, 2);
  assert.equal(result.quality.official_live_records, 1);
  assert.equal(result.changes.filter(change => change.type === 'tariff_changed').length, 1);
  assert.equal(result.changes.filter(change => change.field === 'fee_effective_date').length, 0);
  const data = JSON.parse(fs.readFileSync(path.join(result.outputDir, 'tolls-with-metadata.json')));
  assert.equal(data[0].fee_effective_date, '01-04-2026');
  assert.ok(fs.existsSync(path.join(result.outputDir, 'summary.md')));
  assert.equal(findBaseline(dataDir), path.join(result.outputDir, 'current-source.json'));
  const before = fs.readFileSync(path.join(dataDir, 'latest.json'), 'utf8');
  await assert.rejects(update({ dataDir, now: NOW, offlineState: true, mappings: path.join(root, 'empty.csv') }, { collect: async () => capture([1]) }), /already exists/);
  assert.equal(fs.readFileSync(path.join(dataDir, 'latest.json'), 'utf8'), before);
});

test('failed collection leaves the last good pointer and snapshot untouched', async t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'toll-failure-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const dataDir = path.join(root, 'data');
  write(path.join(dataDir, 'snapshots', 'previous', 'current-source.json'), [row(1)]);
  const pointer = { snapshot_path: 'snapshots/previous' };
  write(path.join(dataDir, 'latest.json'), pointer);
  await assert.rejects(update({ dataDir, now: NOW }, { collect: async () => { throw new Error('Official source unavailable'); } }), /unavailable/);
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(dataDir, 'latest.json'))), pointer);
  assert.deepEqual(fs.readdirSync(path.join(dataDir, 'snapshots')), ['previous']);
});

test('latest pointer cannot escape the data directory', t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'toll-path-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  write(path.join(root, 'latest.json'), { snapshot_path: '../outside' });
  assert.throws(() => findBaseline(root), /Invalid snapshot/);
});

test('successful HTTP requests cannot publish a schema change that silently blanks most rates', () => {
  const baseline = Array.from({ length: 25 }, (_, i) => row(i + 1));
  const broken = baseline.map(record => ({ ...record, car_single: null }));
  assert.throws(() => checkRateCoverage(baseline, broken), /coverage collapsed/);
  assert.doesNotThrow(() => checkRateCoverage(baseline, baseline.map((record, i) => ({ ...record, car_single: i === 0 ? null : 100 }))));
});

test('the prior snapshot retains its own ownership evidence, preventing repeated false mapping changes', t => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'toll-mapping-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const raw = [row(1, { tollplaza_code: '100', contractor_name: 'Sample SPV' })];
  const current = normalizeRecords(raw).records;
  applyMappings(current, [{ data_source: 'nhai', tollplaza_id: 1, asset_name: 'Road', invit_name: 'Trust', expected_plaza_code: '100', expected_contractor: 'Sample SPV', evidence_url: 'https://example.com/evidence', verified_on: '2026-11-29' }], { asOf: NOW });
  write(path.join(root, 'metadata.json'), { schema_version: 2 });
  write(path.join(root, 'tolls-with-metadata.json'), current);
  const prior = previousRecords(raw, path.join(root, 'current-source.json'));
  assert.equal(compareRecords(prior, current).length, 0);
  assert.equal(contentHash(prior), contentHash(current));
});

test('offline replay needs a separate destination instead of replacing the live default', async () => {
  await assert.rejects(update({ input: 'arbitrary.json' }), /explicit --data-dir/);
});

test('a state record disappearing upstream is retained without assuming closure', async () => {
  const baseline = Array.from({ length: 5 }, (_, i) => row(3000 + i, { data_source: 'state' }));
  const result = await stateRecords(baseline, NOW, { fetchImpl: async () => ({ ok: true, json: async () => baseline.slice(0, 4) }) });
  assert.equal(result.records.length, 5);
  assert.equal(result.records.find(record => record.tollplaza_id === 3004).verification_status, 'state_missing_from_upstream');
});
