'use strict';

const fs = require('node:fs');

const RATE_GROUPS = {
  car: 'car', lcv: 'lcv', bus: 'bus', multiaxle: 'multiaxle', hcm: 'hcm',
  four_six_axle: 'axle_4_6', seven_plus_axle: 'axle_7_plus'
};
const RATE_TYPES = { single: 'single', multi: 'return', monthly: 'monthly', commercial: 'commercial' };
const RATE_FIELDS = Object.keys(RATE_GROUPS).flatMap(group => Object.keys(RATE_TYPES).map(kind => `${group}_${kind}`));
const STRING_FIELDS = ['tollplaza_code', 'state_name', 'nh_no', 'location', 'chainage', 'project_type',
  'project_lanes', 'toll_lanes', 'concessions_info', 'contractor_name', 'incharge_name', 'incharge_contact',
  'helpline_crane', 'helpline_ambulance', 'helpline_patrol', 'emergency_services', 'nearest_police_station',
  'police_station_contact', 'nearest_hospitals', 'data_confidence', 'piu_name', 'ro_name', 'project_upc',
  'rate_revision_order_path', 'gazette_notification_path'];
const FINANCIAL_FIELDS = ['cumulative_revenue', 'design_capacity', 'traffic_per_day', 'target_traffic_per_day', 'capital_cost'];

function stringOrNull(value) {
  if (value === null || value === undefined) return null;
  if (typeof value === 'object') return null;
  const text = String(value).replace(/^"|"$/g, '').trim()
    .replace(/&amp;/gi, '&').replace(/&quot;/gi, '"').replace(/&#39;|&apos;/gi, "'")
    .replace(/&lt;/gi, '<').replace(/&gt;/gi, '>').replace(/&nbsp;/gi, ' ');
  return text || null;
}

function numberOrNull(value) {
  if (value === null || value === undefined || typeof value === 'boolean') return null;
  if (!['string', 'number'].includes(typeof value)) return null;
  const text = String(value).trim().replace(/,/g, '').replace(/^₹\s*/, '');
  if (!text || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(text)) return null;
  const n = Number(text);
  return Number.isFinite(n) ? n : null;
}

function booleanOrNull(value) {
  if (value === true || value === 1 || value === '1' || /^true$/i.test(String(value))) return true;
  if (value === false || value === 0 || value === '0' || /^false$/i.test(String(value))) return false;
  return null;
}

function dateOnly(value) {
  const text = stringOrNull(value);
  if (!text) return null;
  let match = text.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (match) {
    const date = new Date(`${text}T00:00:00Z`);
    return Number.isFinite(date.getTime()) && date.toISOString().startsWith(text) ? `${match[3]}-${match[2]}-${match[1]}` : null;
  }
  match = text.match(/^(\d{2})-(\d{2})-(\d{4})$/);
  if (match) return dateOnly(`${match[3]}-${match[2]}-${match[1]}`);
  // NHAI uses UTC instants corresponding to midnight in India. Preserve the Indian calendar date.
  if (!/^\d{4}-\d{2}-\d{2}T.*(?:Z|[+-]\d{2}:?\d{2})$/i.test(text)) return null;
  if (!dateOnly(text.slice(0, 10))) return null;
  const date = new Date(text);
  if (!Number.isFinite(date.getTime())) return null;
  const parts = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Kolkata', day: '2-digit', month: '2-digit', year: 'numeric' }).formatToParts(date);
  const get = type => parts.find(part => part.type === type).value;
  return `${get('day')}-${get('month')}-${get('year')}`;
}

function identity(row) {
  return `${row.data_source}:${row.id ?? row.tollplaza_id}`;
}

function normalizeRecords(raw) {
  if (!Array.isArray(raw) || raw.length === 0) throw new Error('Source must be a non-empty array of toll plazas');
  const seen = new Set();
  const problems = [];
  const records = raw.map((r, index) => {
    if (!r || typeof r !== 'object' || Array.isArray(r)) throw new Error(`Invalid source record at row ${index + 1}`);
    const id = numberOrNull(r.tollplaza_id ?? r.id);
    const name = stringOrNull(r.tollplaza_name ?? r.name);
    const source = stringOrNull(r.data_source)?.toLowerCase();
    if (!Number.isSafeInteger(id) || id <= 0 || !name || !['nhai', 'state'].includes(source)) {
      throw new Error(`Missing/invalid ID, plaza name or data source at row ${index + 1}`);
    }
    const key = `${source}:${id}`;
    if (seen.has(key)) throw new Error(`Duplicate toll plaza identity: ${key}`);
    seen.add(key);
    const issue = (field, kind) => problems.push({ plaza_key: key, name, field, issue: kind });
    let lat = numberOrNull(r.latitude ?? r.lat);
    let lon = numberOrNull(r.longitude ?? r.lon);
    if (lat !== null && (lat < -90 || lat > 90)) { issue('lat', 'out_of_range'); lat = null; }
    if (lon !== null && (lon < -180 || lon > 180)) { issue('lon', 'out_of_range'); lon = null; }
    // (0,0) is a common missing-location sentinel and is not a usable Indian toll-plaza position.
    if (lat === 0 && lon === 0) { issue('coordinates', 'zero_location'); lat = null; lon = null; }
    const record = { name, id, data_source: source, plaza_key: key, lat, lon };
    for (const field of STRING_FIELDS) record[field] = stringOrNull(r[field]);
    record.tollable_length = numberOrNull(r.tollable_length);
    for (const field of FINANCIAL_FIELDS) record[field] = null;
    record.financial_data_status = 'not_provided_by_current_source';
    for (const [output, input] of [['fee_effective_date', 'rate_effective_date'], ['rate_revision_date', 'rate_revision_date']]) {
      record[output] = dateOnly(r[input] ?? r[output]);
      if (stringOrNull(r[input] ?? r[output]) && !record[output]) issue(output, 'invalid_date');
    }
    record.active = booleanOrNull(r.active);
    record.contact_details = [record.incharge_name, record.incharge_contact].filter(Boolean).join(' | ') || null;
    record.local_pass_rate = numberOrNull(r.local_pass_rate);
    record.local_annual_pass_rate = numberOrNull(r.local_annual_pass_rate);
    record.entry_exit_toll = booleanOrNull(r.entry_exit_toll);
    record.local_pass_enabled = booleanOrNull(r.local_pass_enabled);
    record.rate_revision_order = stringOrNull(r.rate_revision_order);
    record.source_url = stringOrNull(r.source_url);
    record.source_retrieved_at = stringOrNull(r.source_retrieved_at);
    record.source_last_updated = stringOrNull(r.source_last_updated);
    // Legacy last_updated is the upstream processor's timestamp, not NHAI's last modification date.
    record.last_updated = stringOrNull(r.last_updated);
    record.upstream_processed_at = stringOrNull(r.upstream_processed_at ?? r.last_updated);
    record.verification_status = stringOrNull(r.verification_status) || 'unverified_import';
    record.verification_note = stringOrNull(r.verification_note);
    record.source_warnings = Array.isArray(r.source_warnings) ? r.source_warnings.map(stringOrNull).filter(Boolean) : [];
    record.rates = {};
    for (const [group, inputGroup] of Object.entries(RATE_GROUPS)) {
      for (const [kind, inputKind] of Object.entries(RATE_TYPES)) {
        const field = `${group}_${kind}`;
        const value = r[`${inputGroup}_${inputKind}`] ?? r.rates?.[field];
        let number = numberOrNull(value);
        if (number !== null && number < 0) { issue(`rates.${field}`, 'negative_rate'); number = null; }
        else if (number === null && stringOrNull(value) && !/^(n\/?a|null|none|nil|-)$/i.test(String(value).trim())) issue(`rates.${field}`, 'invalid_number');
        record.rates[field] = number;
      }
    }
    return record;
  });
  return { records, problems };
}

// Minimal RFC4180 reader for the small, evidence-backed mapping registry (also handles quoted newlines).
function parseCsv(text) {
  const rows = []; let row = [], field = '', quoted = false;
  text = text.replace(/^\uFEFF/, '');
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') {
      if (quoted && text[i + 1] === '"') { field += '"'; i++; }
      else if (quoted || field === '') quoted = !quoted;
      else throw new Error('Malformed CSV quote');
    } else if (c === ',' && !quoted) { row.push(field); field = ''; }
    else if ((c === '\n' || c === '\r') && !quoted) {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(field); if (row.some(cell => cell.trim())) rows.push(row); row = []; field = '';
    } else field += c;
  }
  if (quoted) throw new Error('Unclosed CSV quote');
  row.push(field); if (row.some(cell => cell.trim())) rows.push(row);
  if (!rows.length) return [];
  const headers = rows.shift();
  if (new Set(headers).size !== headers.length) throw new Error('Duplicate CSV headers');
  return rows.map(values => {
    if (values.length !== headers.length) throw new Error('CSV row has an incorrect number of fields');
    return Object.fromEntries(headers.map((header, i) => [header, values[i]]));
  });
}

function loadMappings(filename) {
  if (!filename || !fs.existsSync(filename)) return [];
  return parseCsv(fs.readFileSync(filename, 'utf8'));
}

function applyMappings(records, mappings, { asOf = new Date().toISOString() } = {}) {
  const index = new Map(records.map(record => [identity(record), record]));
  const seen = new Set();
  for (const record of records) Object.assign(record, { asset_name: null, invit_name: null, mapping_status: 'unmapped', mapping_evidence_url: null, mapping_verified_on: null });
  for (const mapping of mappings) {
    const key = `${mapping.data_source}:${numberOrNull(mapping.tollplaza_id)}`;
    if (seen.has(key)) throw new Error(`Duplicate mapping: ${key}`);
    seen.add(key);
    const record = index.get(key);
    if (!record) throw new Error(`Mapping refers to an unknown toll plaza: ${key}`);
    if (!stringOrNull(mapping.asset_name) || !stringOrNull(mapping.invit_name) || !stringOrNull(mapping.expected_plaza_code) || !stringOrNull(mapping.expected_contractor) || !/^https:\/\//.test(mapping.evidence_url || '') || !/^\d{4}-\d{2}-\d{2}$/.test(mapping.verified_on || '') || !dateOnly(mapping.verified_on)) {
      throw new Error(`Mapping requires asset, InvIT, plaza code, contractor, HTTPS evidence and a valid verification date: ${key}`);
    }
    const comparable = value => String(value || '').normalize('NFKC').toUpperCase().replace(/[^A-Z0-9]/g, '');
    const evidenceAge = (Date.parse(asOf) - Date.parse(mapping.verified_on + 'T00:00:00Z')) / 86400000;
    if (evidenceAge > 180 || evidenceAge < -1 || record.verification_status === 'not_in_current_official_master' || comparable(record.tollplaza_code) !== comparable(mapping.expected_plaza_code) || comparable(record.contractor_name) !== comparable(mapping.expected_contractor)) {
      Object.assign(record, { mapping_status: 'needs_review', mapping_evidence_url: mapping.evidence_url, mapping_verified_on: mapping.verified_on });
      continue;
    }
    Object.assign(record, { asset_name: mapping.asset_name, invit_name: mapping.invit_name, mapping_status: 'evidence_recorded', mapping_evidence_url: mapping.evidence_url, mapping_verified_on: mapping.verified_on });
  }
  return records;
}

function csvCell(value) {
  if (value === null || value === undefined) return '""';
  // Spreadsheet exports must not interpret source-provided text as formulas.
  let text = String(value);
  if (typeof value === 'string' && /^[\s\uFEFF]*[=+\-@\t\r]/.test(text)) text = "'" + text;
  return '"' + text.replace(/"/g, '""') + '"';
}

function toCsv(rows, headers) {
  headers = headers || [...new Set(rows.flatMap(row => Object.keys(row)))];
  return [headers.map(csvCell).join(','), ...rows.map(row => headers.map(header => csvCell(row[header])).join(','))].join('\r\n') + '\r\n';
}

function flatRows(records) {
  return records.map(({ rates, ...record }) => ({ ...record, ...Object.fromEntries(RATE_FIELDS.map(field => [`rates.${field}`, rates[field]])) }));
}

function toGeoJson(records) {
  return { type: 'FeatureCollection', features: records.filter(r => Number.isFinite(r.lat) && Number.isFinite(r.lon)).map(({ lat, lon, ...properties }) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties })) };
}

module.exports = { RATE_FIELDS, FINANCIAL_FIELDS, stringOrNull, numberOrNull, booleanOrNull, dateOnly, identity, normalizeRecords, parseCsv, loadMappings, applyMappings, csvCell, toCsv, flatRows, toGeoJson };
