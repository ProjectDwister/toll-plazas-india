'use strict';

const { createHash } = require('node:crypto');
const { identity, RATE_FIELDS, FINANCIAL_FIELDS } = require('./dataset');

const BUSINESS_FIELDS = ['name', 'state_name', 'nh_no', 'location', 'chainage', 'tollable_length', 'project_type',
  'project_lanes', 'toll_lanes', 'contractor_name', 'fee_effective_date', 'rate_revision_date', 'concessions_info',
  'local_pass_rate', 'active', 'lat', 'lon', 'asset_name', 'invit_name'];
const STALE_AFTER_DAYS = 45;
const dayAge = (timestamp, now) => {
  if (!timestamp || !Number.isFinite(Date.parse(timestamp))) return null;
  return Math.max(0, Math.floor((Date.parse(now) - Date.parse(timestamp)) / 86400000));
};

function contentHash(records) {
  const material = [...records].sort((a, b) => identity(a).localeCompare(identity(b))).map(record => ({
    plaza_key: identity(record), ...Object.fromEntries(BUSINESS_FIELDS.map(field => [field, record[field] ?? null])),
    rates: Object.fromEntries(RATE_FIELDS.map(field => [field, record.rates[field] ?? null]))
  }));
  return createHash('sha256').update(JSON.stringify(material)).digest('hex');
}

function compareRecords(previous, current) {
  const before = new Map(previous.map(record => [identity(record), record]));
  const after = new Map(current.map(record => [identity(record), record]));
  const changes = [];
  for (const record of current) {
    const old = before.get(identity(record));
    const base = { plaza_key: identity(record), name: record.name, data_source: record.data_source, invit_name: record.invit_name ?? null };
    if (!old) {
      changes.push({ ...base, type: 'plaza_added', field: null, previous: null, current: record.name, change_percent: null });
      continue;
    }
    for (const field of RATE_FIELDS) {
      const prior = old.rates[field] ?? null, next = record.rates[field] ?? null;
      if (prior === next) continue;
      const type = prior === null ? 'rate_added' : next === null ? 'rate_unavailable' : 'tariff_changed';
      changes.push({ ...base, type, field: `rates.${field}`, previous: prior, current: next,
        change_percent: type === 'tariff_changed' && prior > 0 ? Math.round(((next - prior) / prior) * 10000) / 100 : null });
    }
    for (const field of BUSINESS_FIELDS) {
      const prior = old[field] ?? null, next = record[field] ?? null;
      if (prior !== next) changes.push({ ...base, type: 'metadata_changed', field, previous: prior, current: next, change_percent: null });
    }
  }
  for (const record of previous) {
    if (!after.has(identity(record))) changes.push({ plaza_key: identity(record), name: record.name, data_source: record.data_source,
      invit_name: record.invit_name ?? null, type: 'plaza_removed', field: null, previous: record.name, current: null, change_percent: null });
  }
  return changes;
}

function tally(rows, key) {
  const result = {};
  for (const row of rows) result[String(row[key] ?? 'unknown')] = (result[String(row[key] ?? 'unknown')] || 0) + 1;
  return result;
}

function buildQuality(records, { now, problems = [], collection = {}, previous = [] } = {}) {
  const verified = records.filter(record => record.verification_status === 'official_live');
  const warnings = [];
  const unverified = records.length - verified.length;
  if (unverified) warnings.push(`${unverified} records were not freshly checked against the official NHAI detail API in this run.`);
  if (collection.failures?.length) warnings.push(`${collection.failures.length} official detail requests failed; available older records were retained with a failure label.`);
  const observationDate = record => record.data_source === 'state' ? (record.upstream_processed_at || record.source_retrieved_at) : (record.source_retrieved_at || record.upstream_processed_at);
  const observedAges = records.map(record => dayAge(observationDate(record), now)).filter(age => age !== null);
  const stale = records.filter(record => {
    const age = dayAge(observationDate(record), now);
    return age !== null && age > STALE_AFTER_DAYS;
  });
  if (stale.length) warnings.push(`${stale.length} records have retrieval/legacy processing timestamps older than ${STALE_AFTER_DAYS} days; these are not publisher update dates.`);
  const carFilled = records.filter(record => record.rates.car_single !== null).length;
  if (carFilled < records.length) warnings.push(`${records.length - carFilled} records have no car single-journey rate. Missing values are not zero tolls.`);
  if (problems.length) warnings.push(`${problems.length} invalid source values were left blank and recorded in quality issues.`);
  const mappingReview = records.filter(record => record.mapping_status === 'needs_review').length;
  if (mappingReview) warnings.push(`${mappingReview} asset mappings need review because the plaza code/contractor changed, the plaza is absent from the official master, or evidence is older than 180 days; ownership fields have been left blank.`);
  const sourceWarnings = records.flatMap(record => (record.source_warnings || []).map(issue => ({ plaza_key: identity(record), name: record.name, issue })));
  if (sourceWarnings.length) warnings.push(`${sourceWarnings.length} source values were rejected by the official collector; see source_warnings for the affected plazas and fields.`);
  const unchanged = previous.length > 0 && contentHash(previous) === contentHash(records);
  if (unchanged) warnings.push('Business data is unchanged from the previous snapshot; retrieval time is tracked separately.');
  warnings.push('The official API does not provide a publisher last-updated timestamp, PCU traffic, cumulative revenue or project cost.');
  return {
    generated_at: now, status: warnings.length ? 'warnings' : 'pass', total_records: records.length,
    by_source: tally(records, 'data_source'), by_verification: tally(records, 'verification_status'),
    official_live_records: verified.length, records_not_freshly_verified: unverified,
    rate_coverage: Object.fromEntries(RATE_FIELDS.map(field => [field, records.filter(record => record.rates[field] !== null).length])),
    coordinate_coverage: records.filter(record => Number.isFinite(record.lat) && Number.isFinite(record.lon)).length,
    mapped_records: records.filter(record => record.mapping_status === 'evidence_recorded').length,
    mappings_needing_review: mappingReview,
    stale_after_days: STALE_AFTER_DAYS, old_observation_records: stale.length,
    oldest_observation_age_days: observedAges.length ? Math.max(...observedAges) : null,
    unavailable_financial_fields: FINANCIAL_FIELDS, content_sha256: contentHash(records),
    unchanged_business_data: unchanged, warnings, issues: problems, source_warnings: sourceWarnings
  };
}

function md(value) { return String(value ?? '').replace(/\|/g, '\\|').replace(/[\r\n]/g, ' '); }

function summaryMarkdown({ snapshot, quality, changes, collection, previousPath }) {
  const counts = tally(changes, 'type');
  const changesByPlaza = new Set(changes.filter(c => c.type === 'tariff_changed').map(c => c.plaza_key)).size;
  const lines = ['# Toll plaza data update', '', `Snapshot: **${snapshot}**`, '',
    `Records: **${quality.total_records}** · Fresh official checks: **${quality.official_live_records}** · Evidence-backed InvIT mappings: **${quality.mapped_records}**`, '',
    '| Check | Result |', '|---|---:|',
    `| Car single-journey rates present | ${quality.rate_coverage.car_single} / ${quality.total_records} |`,
    `| Map coordinates present | ${quality.coordinate_coverage} / ${quality.total_records} |`,
    `| Official detail requests failed | ${collection.failures?.length || 0} |`,
    `| Plazas with numeric tariff changes | ${changesByPlaza} |`,
    `| New plaza records | ${counts.plaza_added || 0} |`,
    `| Rate values becoming unavailable | ${counts.rate_unavailable || 0} |`, '',
    `Compared with: ${previousPath ? '`' + previousPath + '`' : 'no previous snapshot (initial baseline)'}.`, '',
    '## Data qualifications', '', ...quality.warnings.map(warning => `- ${warning}`), '',
    '## Tariff changes', '',
    'Rates below compare available numeric values only. A newly available rate is reported separately; a blank is never treated as zero. Differences are between saved source values and do not establish the month in which a rate was revised. The first direct-source run compares with July-dated upstream records saved in November 2026.', ''];
  const tariffChanges = changes.filter(change => change.type === 'tariff_changed' && change.field === 'rates.car_single').slice(0, 25);
  if (tariffChanges.length) {
    lines.push('| Plaza | Previous car rate (INR) | Current car rate (INR) | Change |', '|---|---:|---:|---:|');
    for (const change of tariffChanges) lines.push(`| ${md(change.name)} | ${change.previous} | ${change.current} | ${change.change_percent === null ? 'n/a' : change.change_percent + '%'} |`);
  } else lines.push('No changes between available numeric car single-journey rates.');
  lines.push('', 'See `changes.csv` and `changes.json` for all vehicle classes, added/missing rates and metadata changes.', '',
    '## Files', '', '- `tolls-with-metadata.csv` — spreadsheet-ready plaza register with source and mapping columns.',
    '- `tolls-with-metadata.json` and `tolls-basic.json` — structured register.',
    '- `tolls-with-metadata.geojson` — coordinates and the same record properties.',
    '- `current-source.json` — inputs retained for reproducibility.',
    '- `metadata.json` — collection status and source endpoints.', '- `quality.json` — coverage, provenance, warnings and invalid values.', '',
    'This register does not convert IHMCL ETC transactions into PCU traffic or use monthly FASTag collections as cumulative toll revenue.', '');
  return lines.join('\n');
}

module.exports = { BUSINESS_FIELDS, STALE_AFTER_DAYS, dayAge, contentHash, compareRecords, buildQuality, summaryMarkdown, tally };
