'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { dateOnly, numberOrNull, normalizeRecords, applyMappings, toCsv, parseCsv, toGeoJson } = require('../scripts/lib/dataset');
const { compareRecords, buildQuality, contentHash } = require('../scripts/lib/reports');

const raw = (extra = {}) => ({ tollplaza_id: 1, tollplaza_name: 'Sample plaza', data_source: 'nhai',
  tollplaza_code: '100', contractor_name: 'M/s Sample SPV', latitude: 19, longitude: 73,
  car_single: 100, active: true, ...extra });
const normal = row => normalizeRecords([row]).records[0];

test('Indian midnight dates do not shift to the previous calendar day', () => {
  assert.equal(dateOnly('2026-03-31T18:30:00.000Z'), '01-04-2026');
  assert.equal(dateOnly('2026-04-01'), '01-04-2026');
  assert.equal(dateOnly('01-04-2026'), '01-04-2026');
  assert.equal(dateOnly('2026-02-30'), null);
  assert.equal(dateOnly('2026-02-30T18:30:00Z'), null);
  assert.equal(dateOnly('unparseable'), null);
});

test('blank, malformed and boolean numbers stay missing; genuine zero stays zero', () => {
  for (const value of ['', '  ', null, undefined, true, [50], {}, 'NaN', 'Infinity', '12 cats', '0x10']) assert.equal(numberOrNull(value), null);
  assert.equal(numberOrNull('1,234.5'), 1234.5);
  assert.equal(numberOrNull('0'), 0);
  assert.equal(normal(raw({ active: 'false' })).active, false);
  const result = normalizeRecords([raw({ car_single: -10, lcv_single: 'broken', bus_single: '0' })]);
  assert.equal(result.records[0].rates.car_single, null);
  assert.equal(result.records[0].rates.bus_single, 0);
  assert.equal(result.problems.length, 2);
});

test('invalid identities or duplicate source-specific IDs cannot publish', () => {
  assert.throws(() => normalizeRecords([]), /non-empty/);
  assert.throws(() => normalizeRecords([raw(), raw()]), /Duplicate/);
  assert.throws(() => normalizeRecords([raw({ tollplaza_id: null })]), /invalid/);
  assert.throws(() => normalizeRecords([raw({ tollplaza_name: ' ' })]), /invalid/);
  assert.equal(normalizeRecords([raw(), raw({ data_source: 'state' })]).records.length, 2);
});

test('map export omits missing and invalid coordinates; longitude comes first', () => {
  const { records } = normalizeRecords([raw(), raw({ tollplaza_id: 2, latitude: 200 }), raw({ tollplaza_id: 3, latitude: 0, longitude: 0 })]);
  const geo = toGeoJson(records);
  assert.equal(geo.features.length, 1);
  assert.deepEqual(geo.features[0].geometry.coordinates, [73, 19]);
});

test('numeric tariff changes are separated from missing/new rates', () => {
  const prior = normal(raw({ car_single: 100, lcv_single: null, bus_single: 0, car_return: 150 }));
  const next = normal(raw({ car_single: 110, lcv_single: 20, bus_single: 10, car_return: null }));
  const changes = compareRecords([prior], [next]);
  assert.equal(changes.find(c => c.field === 'rates.car_single').change_percent, 10);
  assert.equal(changes.find(c => c.field === 'rates.lcv_single').type, 'rate_added');
  assert.equal(changes.find(c => c.field === 'rates.car_multi').type, 'rate_unavailable');
  assert.equal(changes.find(c => c.field === 'rates.bus_single').change_percent, null);
});

test('a fresh download alone cannot create business-data changes or erase state staleness', () => {
  const prior = normal(raw({ data_source: 'state', last_updated: '2026-07-07T00:00:00Z', source_retrieved_at: '2026-10-01T00:00:00Z' }));
  const next = { ...prior, source_retrieved_at: '2026-11-29T00:00:00Z', verification_status: 'state_upstream_only' };
  assert.equal(compareRecords([prior], [next]).length, 0);
  assert.equal(contentHash([prior]), contentHash([next]));
  const quality = buildQuality([next], { now: '2026-11-29T00:00:00Z', previous: [prior] });
  assert.equal(quality.old_observation_records, 1);
  assert.equal(quality.official_live_records, 0);
  assert.equal(quality.unchanged_business_data, true);
});

test('CSV quotes text correctly, protects formula cells and leaves null rates blank', () => {
  const csv = toCsv([{ name: '=SUM(1,1)', blank: null, zero: 0, text: 'quoted "text"\nand comma,' }]);
  const rows = parseCsv(csv);
  assert.equal(rows[0].name, "'=SUM(1,1)");
  assert.equal(rows[0].blank, '');
  assert.equal(rows[0].zero, '0');
  assert.equal(rows[0].text, 'quoted "text"\nand comma,');
});

test('ownership requires evidence and code/SPV match; a changed SPV needs review', () => {
  const record = normal(raw());
  const mapping = { data_source: 'nhai', tollplaza_id: '1', asset_name: 'Sample road', invit_name: 'Sample trust',
    expected_plaza_code: '100', expected_contractor: 'M/s Sample SPV', evidence_url: 'https://example.com/official-report', verified_on: '2026-11-29' };
  applyMappings([record], [mapping], { asOf: '2026-11-29T12:00:00Z' });
  assert.equal(record.invit_name, 'Sample trust');
  record.contractor_name = 'Different SPV';
  applyMappings([record], [mapping], { asOf: '2026-11-29T12:00:00Z' });
  assert.equal(record.mapping_status, 'needs_review');
  assert.equal(record.invit_name, null);
  record.contractor_name = 'M/s Sample SPV';
  applyMappings([record], [mapping], { asOf: '2027-06-01T12:00:00Z' });
  assert.equal(record.mapping_status, 'needs_review');
  assert.throws(() => applyMappings([record], [{ ...mapping, evidence_url: '' }]), /requires/);
  assert.throws(() => applyMappings([record], [{ ...mapping, tollplaza_id: '999' }]), /unknown/);
});

test('legacy processing timestamps are not turned into publisher verification timestamps', () => {
  const record = normal(raw({ last_updated: '2026-07-07T00:00:00Z' }));
  assert.equal(record.upstream_processed_at, '2026-07-07T00:00:00Z');
  assert.equal(record.source_last_updated, null);
  assert.equal(record.verification_status, 'unverified_import');
  assert.equal(record.capital_cost, null);
  assert.equal(record.traffic_per_day, null);
});
