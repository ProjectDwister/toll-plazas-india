'use strict';

// Public, read-only endpoints used by NHAI's Rajmargyatra toll-information page.
// No authentication tokens, payment endpoints or personal vehicle lookups are used.
const API_BASE = 'https://rajmargyatra.nhai.gov.in/nhai/api';
const MASTER_URL = `${API_BASE}/getTollplazaName`;
const DETAIL_URL = `${API_BASE}/getTollplazaDetails`;

const TEXT_FIELDS = {
  tollplaza_name: 'tollplaza_name', tollplaza_code: 'tollplaza_code',
  state_name: 'state_name', nh_no: 'nh_no', Location: 'location', Chainage: 'chainage',
  TypeOfProject: 'project_type', Project_Lane: 'project_lanes', Toll_Lane: 'toll_lanes',
  DtEffectiveRates: 'rate_effective_date', DtRateRevision: 'rate_revision_date',
  concessions: 'concessions_info', omtcontractorname: 'contractor_name',
  inchargename: 'incharge_name', inchargecontactdetail: 'incharge_contact',
  helplinenumber_crane: 'helpline_crane', helplinenumber_ambulance: 'helpline_ambulance',
  helplinenumber_routepetrol: 'helpline_patrol', Emergency_Services: 'emergency_services',
  NearestPoliceStationName: 'nearest_police_station', NearestPoliceStationNo: 'police_station_contact',
  NearestHospitals: 'nearest_hospitals', upc: 'project_upc',
  rate_revision_order: 'rate_revision_order_path', gazette_notification: 'gazette_notification_path'
};

const RATE_FIELDS = {
  CarRate_single: 'car_single', CarRate_multi: 'car_return', CarRate_mth: 'car_monthly', CarRate_comm_reg: 'car_commercial',
  LCVRate_single: 'lcv_single', LCVRate_multi: 'lcv_return', LCVRate_Mth: 'lcv_monthly', LCVRate_comm_reg: 'lcv_commercial',
  BusRate_single: 'bus_single', BusRate_multi: 'bus_return', BusRate_Mth: 'bus_monthly', BusRate_comm_reg: 'bus_commercial',
  MultiAxleRate_single: 'multiaxle_single', MultiAxleRate_multi: 'multiaxle_return',
  MultiAxleRate_Mth: 'multiaxle_monthly', MultiAxleRate_comm_reg: 'multiaxle_commercial',
  FourToSixExel_Single: 'axle_4_6_single', FourToSixExel_Return: 'axle_4_6_return',
  FourToSixExel_Monthly: 'axle_4_6_monthly', FourToSixExel_comm_reg: 'axle_4_6_commercial',
  SevenOrmoreExel_Single: 'axle_7_plus_single', SevenOrmoreExel_Return: 'axle_7_plus_return',
  SevenOrmoreExel_Monthly: 'axle_7_plus_monthly', SevenOrmoreExel_comm_reg: 'axle_7_plus_commercial',
  HCM_EME_Single: 'hcm_single', HCM_EME_Return: 'hcm_return',
  hcm_eme_monthly: 'hcm_monthly', hcm_eme_comm_reg: 'hcm_commercial'
};

function text(value) {
  if (value === undefined || value === null) return null;
  if (!['string', 'number'].includes(typeof value)) return null;
  return String(value).trim() || null;
}

function number(value) {
  if (value === undefined || value === null || typeof value === 'boolean') return null;
  if (!['string', 'number'].includes(typeof value)) return null;
  const normalized = String(value).trim().replace(/,/g, '');
  if (!normalized || !/^-?(?:\d+(?:\.\d+)?|\.\d+)$/.test(normalized)) return null;
  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : null;
}

function boolean(value) {
  if (value === true || value === 1 || value === '1' || value === 'true') return true;
  if (value === false || value === 0 || value === '0' || value === 'false') return false;
  return null;
}

function error(message, code, retryable = false) {
  return Object.assign(new Error(message), { code, retryable });
}

function plazaId(value) {
  const id = number(value);
  if (!Number.isSafeInteger(id) || id <= 0) throw error('Invalid NHAI tollplaza_id', 'SCHEMA');
  return id;
}

function timestamp(now) {
  const value = typeof now === 'function' ? now() : (now === undefined ? new Date() : now);
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) throw new TypeError('now must produce a valid date');
  return date.toISOString();
}

function normalizeNhaiRecord(raw, retrievedAt, expectedId) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) throw error('Invalid NHAI detail record', 'SCHEMA');
  const id = plazaId(raw.tollplaza_id);
  if (expectedId !== undefined && id !== expectedId) throw error('NHAI returned a different plaza ID', 'SCHEMA');
  if (!text(raw.tollplaza_name)) throw error('NHAI detail record has no plaza name', 'SCHEMA');
  if (!['CarRate_single', 'DtEffectiveRates', 'TypeOfProject'].some(key => Object.hasOwn(raw, key))) {
    throw error('NHAI detail response is missing the expected rate/project schema', 'SCHEMA');
  }

  const record = { tollplaza_id: id };
  const warnings = [];
  for (const [from, to] of Object.entries(TEXT_FIELDS)) record[to] = text(raw[from]);
  for (const [from, to] of Object.entries(RATE_FIELDS)) {
    const value = number(raw[from]);
    record[to] = value !== null && value >= 0 ? value : null;
    if (text(raw[from]) !== null && record[to] === null) warnings.push(`Invalid rate: ${from}`);
  }
  for (const [key, bound] of [['latitude', 90], ['longitude', 180]]) {
    const value = number(raw[key]);
    record[key] = value !== null && Math.abs(value) <= bound ? value : null;
    if (text(raw[key]) !== null && record[key] === null) warnings.push(`Invalid coordinate: ${key}`);
  }
  record.tollable_length = number(raw.TollableLength);
  if (record.tollable_length !== null && record.tollable_length < 0) {
    warnings.push('Invalid tollable length');
    record.tollable_length = null;
  }
  record.active = boolean(raw.active);
  record.entry_exit_toll = boolean(raw.entry_exit_toll);
  record.local_pass_enabled = boolean(raw.local_pass_enabled);
  record.local_pass_rate = number(raw.local_pass_rate);
  record.local_annual_pass_rate = number(raw.local_annual_pass_rate);
  record.piu_name = Array.isArray(raw.piu) ? text(raw.piu[0]?.piu) : null;
  record.ro_name = Array.isArray(raw.ro) ? text(raw.ro[0]?.ro) : null;
  record.data_source = 'nhai';
  record.data_confidence = record.car_single === null ? 'partial' : 'official';
  record.source_url = DETAIL_URL;
  record.source_retrieved_at = retrievedAt;
  // entry_date is a creation timestamp; tariff effective dates are not update
  // timestamps either. Only an explicitly supplied last-update field qualifies.
  record.source_last_updated = text(raw.last_updated ?? raw.updated_at ?? raw.last_modified);
  record.last_updated = record.source_last_updated;
  record.source_warnings = warnings;
  return record;
}

function retryAfter(response) {
  const header = response.headers?.get?.('retry-after');
  if (!header) return null;
  if (/^\d+$/.test(header)) return Number(header) * 1000;
  const date = Date.parse(header);
  return Number.isFinite(date) ? Math.max(0, date - Date.now()) : null;
}

async function requestJson(url, body, { fetchImpl, timeoutMs, retries }) {
  for (let attempt = 0; ; attempt++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    let delay;
    try {
      const response = await fetchImpl(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json', Accept: 'application/json',
          'User-Agent': 'toll-plazas-india/2.0 (+https://github.com/ProjectDwister/toll-plazas-india)',
          Referer: 'https://rajmargyatra.nhai.gov.in/ataglance'
        },
        body: JSON.stringify(body), signal: controller.signal
      });
      if (!response.ok) {
        const retryable = response.status === 429 || response.status >= 500;
        const e = error(`NHAI HTTP ${response.status}`, `HTTP_${response.status}`, retryable);
        e.retryAfterMs = retryAfter(response);
        // Release the response rather than retaining an unread error body.
        await response.body?.cancel?.();
        throw e;
      }
      let envelope;
      try { envelope = await response.json(); }
      catch (e) {
        if (controller.signal.aborted) throw e;
        if (e instanceof SyntaxError) throw error('NHAI returned invalid JSON', 'SCHEMA');
        // A reset while streaming a large attached document is a network error,
        // not evidence that NHAI changed the JSON schema.
        throw e;
      }
      if (!envelope || typeof envelope !== 'object' || Number(envelope.resultCode) !== 200 || !Array.isArray(envelope.payload)) {
        throw error('NHAI returned an unsuccessful or invalid response envelope', 'SCHEMA');
      }
      return envelope.payload;
    } catch (caught) {
      let e = caught;
      if (controller.signal.aborted) e = error(`NHAI request timed out after ${timeoutMs} ms`, 'TIMEOUT', true);
      else if (typeof e.retryable !== 'boolean') e = error('NHAI network request failed', 'NETWORK', true);
      if (!e.retryable || attempt >= retries || e.retryAfterMs > 30000) throw e;
      delay = Math.max(e.retryAfterMs || 0, 300 * (2 ** attempt));
    } finally {
      clearTimeout(timer);
    }
    await new Promise(resolve => setTimeout(resolve, delay));
  }
}

async function fetchNhaiSnapshot({
  fetchImpl = globalThis.fetch, concurrency = 3, timeoutMs = 20000,
  retries = 2, ids, now, maxConsecutiveFailures = 10, onProgress
} = {}) {
  if (typeof fetchImpl !== 'function') throw new TypeError('fetchImpl must be a function');
  if (!Number.isInteger(concurrency) || concurrency < 1 || concurrency > 10) throw new RangeError('concurrency must be 1 to 10');
  if (!Number.isInteger(retries) || retries < 0 || retries > 5) throw new RangeError('retries must be 0 to 5');
  if (!Number.isInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 120000) throw new RangeError('timeoutMs must be 1 to 120000');
  if (!Number.isInteger(maxConsecutiveFailures) || maxConsecutiveFailures < 1) throw new RangeError('maxConsecutiveFailures must be positive');
  if (onProgress !== undefined && typeof onProgress !== 'function') throw new TypeError('onProgress must be a function');
  const requestOptions = { fetchImpl, timeoutMs, retries };
  const retrievedAt = timestamp(now);
  const master = await requestJson(MASTER_URL, {}, requestOptions);
  if (!master.length) throw error('NHAI returned an empty plaza master', 'SCHEMA');
  const masterIds = master.map(row => plazaId(row?.tollplaza_id));
  const masterSet = new Set(masterIds);
  if (masterSet.size !== masterIds.length) throw error('NHAI plaza master contains duplicate IDs', 'SCHEMA');
  let requestedIds = masterIds;
  if (ids !== undefined) {
    if (!Array.isArray(ids) || !ids.length) throw new TypeError('ids must be a nonempty array when supplied');
    requestedIds = ids.map(plazaId);
    if (new Set(requestedIds).size !== requestedIds.length) throw new TypeError('ids must not contain duplicates');
    if (requestedIds.some(id => !masterSet.has(id))) throw new RangeError('Requested ID is absent from the NHAI master');
  }

  const outcomes = new Array(requestedIds.length);
  let next = 0;
  let completed = 0;
  let fetched = 0;
  let consecutiveFailures = 0;
  let stopped = false;
  function progress(index) {
    completed++;
    if (outcomes[index].record) fetched++;
    onProgress?.({
      completed, requestedCount: requestedIds.length, fetchedCount: fetched,
      failedCount: completed - fetched, ...outcomes[index]
    });
  }
  async function worker() {
    while (next < requestedIds.length) {
      const index = next++;
      const id = requestedIds[index];
      if (stopped) {
        outcomes[index] = { failure: { tollplaza_id: id, code: 'CIRCUIT_OPEN', error: 'Not requested after repeated source failures' } };
        progress(index);
        continue;
      }
      try {
        const payload = await requestJson(DETAIL_URL, { tollplaza_id: id }, requestOptions);
        // payload[1] may contain large base64 documents, not a second plaza.
        // Keep document reference paths from the detail record, not binary data.
        const candidates = payload.filter(row => row && !Array.isArray(row) && number(row.tollplaza_id) === id);
        if (candidates.length !== 1) throw error('NHAI detail response does not identify one requested plaza', 'SCHEMA');
        outcomes[index] = { record: normalizeNhaiRecord(candidates[0], timestamp(now), id) };
        consecutiveFailures = 0;
      } catch (e) {
        outcomes[index] = { failure: { tollplaza_id: id, code: e.code || 'ERROR', error: e.message } };
        consecutiveFailures++;
        if (consecutiveFailures >= maxConsecutiveFailures || ['HTTP_401', 'HTTP_403', 'HTTP_429'].includes(e.code)) stopped = true;
      }
      progress(index);
    }
  }
  await Promise.all(Array.from({ length: Math.min(concurrency, requestedIds.length) }, worker));
  const records = outcomes.filter(outcome => outcome.record).map(outcome => outcome.record);
  const failures = outcomes.filter(outcome => outcome.failure).map(outcome => outcome.failure);
  return {
    records, masterIds, requestedCount: requestedIds.length, fetchedCount: records.length,
    failures, retrievedAt, sourceUrl: DETAIL_URL
  };
}

module.exports = { fetchNhaiSnapshot, normalizeNhaiRecord, MASTER_URL, DETAIL_URL };
