#!/usr/bin/env node
'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { parseArgs } = require('node:util');
const { fetchNhaiSnapshot, DETAIL_URL } = require('./lib/nhai');
const { normalizeRecords, identity, RATE_FIELDS, loadMappings, applyMappings, flatRows, toCsv, toGeoJson } = require('./lib/dataset');
const { compareRecords, buildQuality, summaryMarkdown, tally } = require('./lib/reports');

const ROOT = path.resolve(__dirname, '..');
const STATE_SOURCE_URL = 'https://raw.githubusercontent.com/ForceGT/india-toll-plazas/main/data/latest.json';
const json = filename => JSON.parse(fs.readFileSync(filename, 'utf8'));
const writeJson = (filename, value) => fs.writeFileSync(filename, JSON.stringify(value, null, 2) + '\n');

function findBaseline(dataDir) {
  const latestFile = path.join(dataDir, 'latest.json');
  if (fs.existsSync(latestFile)) {
    const latest = json(latestFile);
    const directory = path.resolve(dataDir, latest.snapshot_path);
    if (!directory.startsWith(path.resolve(dataDir) + path.sep)) throw new Error('Invalid snapshot path in latest.json');
    const source = path.join(directory, 'current-source.json');
    if (!fs.existsSync(source)) throw new Error('Latest snapshot points to a missing source file');
    return source;
  }
  if (!fs.existsSync(dataDir)) return null;
  const folders = fs.readdirSync(dataDir).map(name => ({ name, match: name.match(/^(\d{2})-(\d{2})-(\d{4})$/) }))
    .filter(item => item.match).sort((a, b) => `${b.match[3]}${b.match[2]}${b.match[1]}`.localeCompare(`${a.match[3]}${a.match[2]}${a.match[1]}`));
  for (const { name } of folders) {
    const filename = path.join(dataDir, name, 'current-source.json');
    if (fs.existsSync(filename) && fs.statSync(filename).size > 0) return filename;
  }
  return null;
}

function mergeOfficial(previousRaw, capture, { maxFailureFraction = 0.05, minMasterFraction = 0.8 } = {}) {
  if (!capture || !Array.isArray(capture.records) || !Array.isArray(capture.masterIds) || !Array.isArray(capture.failures)) throw new Error('Invalid official capture envelope');
  const oldOfficial = previousRaw.filter(record => record.data_source === 'nhai');
  const master = new Set(capture.masterIds);
  if (master.size !== capture.masterIds.length || master.size === 0) throw new Error('Empty or duplicated NHAI master');
  if (capture.requestedCount !== master.size) throw new Error('Partial/sampled official captures cannot publish a full register');
  const previouslyListed = oldOfficial.filter(record => record.verification_status !== 'not_in_current_official_master').length;
  if (previouslyListed && master.size < previouslyListed * minMasterFraction) throw new Error('NHAI master unexpectedly shrank by more than 20%; preserving the previous snapshot');
  if (capture.fetchedCount !== capture.records.length || capture.records.length + capture.failures.length !== master.size) throw new Error('Official capture counts do not reconcile');
  if (!capture.records.length || capture.failures.length / master.size > maxFailureFraction) throw new Error(`Official detail failures exceed ${maxFailureFraction * 100}% (${capture.failures.length}/${master.size}); preserving the previous snapshot`);
  const returned = new Set(capture.records.map(record => Number(record.tollplaza_id)));
  const failed = new Set(capture.failures.map(failure => Number(failure.tollplaza_id)));
  if (returned.size !== capture.records.length || failed.size !== capture.failures.length || [...returned].some(id => !master.has(id) || failed.has(id)) || [...failed].some(id => !master.has(id))) throw new Error('Invalid or duplicate IDs in official capture outcomes');
  const merged = capture.records.map(record => ({ ...record, verification_status: 'official_live', verification_note: null }));
  for (const record of oldOfficial) {
    if (returned.has(Number(record.tollplaza_id))) continue;
    const inMaster = master.has(Number(record.tollplaza_id));
    merged.push({ ...record, verification_status: inMaster ? 'carried_forward_fetch_failed' : 'not_in_current_official_master',
      verification_note: inMaster ? 'Current detail request failed; older values retained.' : 'Absent from the current NHAI master; closure or transfer has not been inferred.' });
  }
  return merged;
}

async function stateRecords(previousRaw, now, { fetchImpl = globalThis.fetch, offline = false } = {}) {
  const previous = previousRaw.filter(record => record.data_source === 'state');
  const fallback = error => ({ records: previous.map(record => ({ ...record, source_url: record.source_url || STATE_SOURCE_URL,
    verification_status: 'state_carried_forward', verification_note: 'State rates have not been checked against individual state authorities.' })),
    status: 'carried_forward', source_url: STATE_SOURCE_URL, warning: error });
  if (offline) return fallback('State source was not requested in offline mode.');
  try {
    const response = await fetchImpl(STATE_SOURCE_URL, { signal: AbortSignal.timeout(30000), headers: { Accept: 'application/json' } });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const all = await response.json();
    normalizeRecords(all); // Validate identities before selecting only the state subset.
    const rows = all.filter(record => record.data_source === 'state');
    if (!rows.length || rows.length < previous.length * 0.8) throw new Error('State source is empty or unexpectedly smaller');
    const returnedIds = new Set(rows.map(record => Number(record.tollplaza_id)));
    const absent = previous.filter(record => !returnedIds.has(Number(record.tollplaza_id))).map(record => ({ ...record,
      verification_status: 'state_missing_from_upstream', verification_note: 'Absent from the latest third-party dataset; older values retained without inferring closure.' }));
    return { records: rows.map(record => ({ ...record, source_url: STATE_SOURCE_URL, source_retrieved_at: now,
      upstream_processed_at: record.last_updated, source_last_updated: null, verification_status: 'state_upstream_only',
      verification_note: 'Downloaded from a third-party dataset; not independently checked against state authorities.' })).concat(absent),
      status: 'downloaded_unverified', source_url: STATE_SOURCE_URL, warning: absent.length ? `${absent.length} state records disappeared from the upstream file and were retained with a missing-from-source label.` : null };
  } catch (error) { return fallback(`State source could not be refreshed: ${error.message}`); }
}

function validateCaptureTimes(capture, now) {
  const maxAge = 86400000;
  for (const record of capture.records) {
    const retrieved = Date.parse(record.source_retrieved_at);
    const age = Date.parse(now) - retrieved;
    if (record.source_url !== DETAIL_URL || !Number.isFinite(retrieved) || age > maxAge || age < -300000) {
      throw new Error('Official capture must include the official endpoint and a retrieval time within the past 24 hours');
    }
  }
}

function checkRateCoverage(previousRaw, freshRaw) {
  if (!previousRaw.length) return;
  const fresh = normalizeRecords(freshRaw).records;
  const byId = new Map(fresh.map(record => [identity(record), record]));
  const previous = normalizeRecords(previousRaw).records.filter(record => record.data_source === 'nhai' && byId.has(identity(record)));
  for (const field of RATE_FIELDS) {
    const comparable = previous.filter(record => record.rates[field] !== null && byId.get(identity(record)).active !== false);
    const stillPresent = comparable.filter(record => byId.get(identity(record)).rates[field] !== null).length;
    if (comparable.length >= 20 && stillPresent < comparable.length * 0.8) {
      throw new Error(`Official ${field} coverage collapsed (${stillPresent}/${comparable.length}); preserving the previous snapshot for review`);
    }
  }
}

function previousRecords(previousRaw, baselinePath) {
  if (!previousRaw.length) return [];
  const records = normalizeRecords(previousRaw).records;
  const directory = path.dirname(baselinePath);
  const metadata = path.join(directory, 'metadata.json');
  if (fs.existsSync(metadata) && json(metadata).schema_version >= 2) {
    const canonical = json(path.join(directory, 'tolls-with-metadata.json'));
    const byId = new Map(canonical.map(record => [identity(record), record]));
    for (const record of records) {
      const old = byId.get(identity(record));
      if (!old) throw new Error('Previous canonical register does not match its saved source');
      for (const field of ['asset_name', 'invit_name', 'mapping_status', 'mapping_evidence_url', 'mapping_verified_on']) record[field] = old[field] ?? null;
    }
  }
  return records;
}

async function update(options = {}, dependencies = {}) {
  if (options.input && !options.dataDir) throw new Error('Offline conversion requires an explicit --data-dir so it cannot replace the main live register accidentally');
  let now = new Date(options.now || new Date()).toISOString();
  const dataDir = path.resolve(options.dataDir || path.join(ROOT, 'data'));
  const baselinePath = options.baseline ? path.resolve(options.baseline) : findBaseline(dataDir);
  const previousRaw = baselinePath ? json(baselinePath) : [];
  if (previousRaw.length) normalizeRecords(previousRaw);
  let raw, collection, state;
  if (options.input) {
    const input = json(path.resolve(options.input));
    normalizeRecords(input);
    raw = input.map(record => ({ ...record, verification_status: 'unverified_import', verification_note: 'Offline conversion; no source verification performed.' }));
    collection = { mode: 'offline', records: undefined, masterIds: [], failures: [], retrievedAt: null, sourceUrl: options.input };
    state = { status: 'offline', warning: 'Offline conversion is not a live data refresh.' };
  } else {
    collection = options.nhaiSnapshot ? json(path.resolve(options.nhaiSnapshot)) : await (dependencies.collect || fetchNhaiSnapshot)({
      concurrency: 3, timeoutMs: 20000, retries: 2,
      onProgress: progress => { if (progress.completed % 100 === 0) console.log(`NHAI details: ${progress.completed}/${progress.requestedCount}`); }
    });
    if (!options.now) now = new Date().toISOString();
    validateCaptureTimes(collection, now);
    const official = mergeOfficial(previousRaw, collection);
    checkRateCoverage(previousRaw, collection.records);
    state = await stateRecords(previousRaw, now, { fetchImpl: dependencies.fetchImpl, offline: options.offlineState });
    raw = official.concat(state.records);
    collection.mode = options.nhaiSnapshot ? 'official_api_capture' : 'official_api_live';
  }
  raw.sort((a, b) => `${a.data_source}:${String(a.tollplaza_id).padStart(10, '0')}`.localeCompare(`${b.data_source}:${String(b.tollplaza_id).padStart(10, '0')}`));
  const { records, problems } = normalizeRecords(raw);
  const mappings = loadMappings(options.mappings || path.join(ROOT, 'config/asset-mappings.csv'));
  applyMappings(records, mappings, { asOf: now });
  const previous = previousRecords(previousRaw, baselinePath);
  const changes = previous.length ? compareRecords(previous, records) : [];
  const quality = buildQuality(records, { now, problems, collection, previous });
  if (state.warning) quality.warnings.push(state.warning);
  const snapshotName = now.replace(/:/g, '-');
  const snapshotPath = path.posix.join('snapshots', snapshotName);
  const outputDir = path.join(dataDir, snapshotPath);
  if (fs.existsSync(outputDir)) throw new Error('Snapshot already exists; refusing to overwrite an archived run');
  const metadata = { schema_version: 2, snapshot_created_at: now, snapshot_path: snapshotPath,
    previous_source: baselinePath ? path.relative(dataDir, baselinePath).split(path.sep).join('/') : null,
    source: { mode: collection.mode, url: collection.sourceUrl, retrieved_at: collection.retrievedAt,
      master_count: collection.masterIds.length, requested_count: collection.requestedCount ?? 0,
      fetched_count: collection.fetchedCount ?? 0, failed_count: collection.failures.length, failures: collection.failures,
      master_ids_missing_from_register: collection.masterIds.filter(id => !records.some(record => record.data_source === 'nhai' && record.id === id)) },
    state_source: { status: state.status, url: state.source_url ?? null, warning: state.warning },
    record_count: records.length, content_sha256: quality.content_sha256, change_counts: tally(changes, 'type'),
    date_timezone: 'Asia/Kolkata', publisher_last_updated_available: false };
  const summary = summaryMarkdown({ snapshot: now, quality, changes, collection, previousPath: metadata.previous_source });
  fs.mkdirSync(path.join(dataDir, 'snapshots'), { recursive: true });
  const staging = fs.mkdtempSync(path.join(dataDir, '.staging-'));
  try {
    writeJson(path.join(staging, 'current-source.json'), raw);
    writeJson(path.join(staging, 'tolls-basic.json'), records);
    writeJson(path.join(staging, 'tolls-with-metadata.json'), records);
    writeJson(path.join(staging, 'tolls-with-metadata.geojson'), toGeoJson(records));
    fs.writeFileSync(path.join(staging, 'tolls-with-metadata.csv'), '\uFEFF' + toCsv(flatRows(records)));
    writeJson(path.join(staging, 'metadata.json'), metadata);
    writeJson(path.join(staging, 'quality.json'), quality);
    writeJson(path.join(staging, 'changes.json'), changes);
    fs.writeFileSync(path.join(staging, 'changes.csv'), '\uFEFF' + toCsv(changes, ['plaza_key', 'name', 'data_source', 'invit_name', 'type', 'field', 'previous', 'current', 'change_percent']));
    fs.writeFileSync(path.join(staging, 'summary.md'), summary);
    fs.renameSync(staging, outputDir);
  } catch (error) { fs.rmSync(staging, { recursive: true, force: true }); throw error; }
  const pointer = { schema_version: 2, generated_at: now, snapshot_path: snapshotPath, record_count: records.length,
    quality_status: quality.status, official_live_records: quality.official_live_records, content_sha256: quality.content_sha256 };
  const pointerTemp = path.join(dataDir, `.latest-${process.pid}.json`);
  writeJson(pointerTemp, pointer);
  fs.renameSync(pointerTemp, path.join(dataDir, 'latest.json'));
  fs.writeFileSync(path.join(dataDir, 'README.md'), `# Latest toll plaza register\n\nSnapshot: **${now}**.\n\n- [Summary](${snapshotPath}/summary.md)\n- [Excel-ready CSV](${snapshotPath}/tolls-with-metadata.csv)\n- [JSON](${snapshotPath}/tolls-with-metadata.json)\n- [Map GeoJSON](${snapshotPath}/tolls-with-metadata.geojson)\n- [Changes CSV](${snapshotPath}/changes.csv)\n- [Quality report](${snapshotPath}/quality.json)\n- [Source metadata](${snapshotPath}/metadata.json)\n\nOfficial checks: **${quality.official_live_records}** of **${records.length}** stored records. See the summary for carried-forward records, unverified state data and missing fields.\n`);
  if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, summary + '\n');
  if (process.env.GITHUB_OUTPUT) fs.appendFileSync(process.env.GITHUB_OUTPUT, `snapshot_path=${path.relative(ROOT, outputDir).split(path.sep).join('/')}\n`);
  console.log(`Saved ${records.length} records to ${path.relative(ROOT, outputDir)}; official checks=${quality.official_live_records}; warnings=${quality.warnings.length}`);
  return { outputDir, pointer, metadata, quality, changes };
}

async function main() {
  const { values } = parseArgs({ options: { input: { type: 'string' }, baseline: { type: 'string' },
    'data-dir': { type: 'string' }, 'nhai-snapshot': { type: 'string' }, 'offline-state': { type: 'boolean', default: false },
    mappings: { type: 'string' }, help: { type: 'boolean', short: 'h' } } });
  if (values.help) { console.log('Usage: node scripts/update-data.js [--input raw.json] [--baseline raw.json] [--data-dir data] [--nhai-snapshot captured.json] [--offline-state] [--mappings registry.csv]'); return; }
  if (values.input && values['nhai-snapshot']) throw new Error('Choose either --input (offline) or --nhai-snapshot, not both');
  await update({ input: values.input, baseline: values.baseline, dataDir: values['data-dir'], nhaiSnapshot: values['nhai-snapshot'], offlineState: values['offline-state'], mappings: values.mappings });
}

if (require.main === module) main().catch(error => { console.error(`Data refresh failed: ${error.message}`); process.exitCode = 1; });
module.exports = { update, findBaseline, mergeOfficial, stateRecords, validateCaptureTimes, checkRateCoverage, previousRecords, STATE_SOURCE_URL };
