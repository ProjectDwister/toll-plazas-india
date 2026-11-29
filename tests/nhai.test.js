'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { fetchNhaiSnapshot, normalizeNhaiRecord, MASTER_URL, DETAIL_URL } = require('../scripts/lib/nhai');

const NOW = '2026-11-29T06:00:00.000Z';
const fixture = (id, extra = {}) => ({
  tollplaza_id: id, tollplaza_name: `Plaza ${id}`, tollplaza_code: String(50000 + id),
  latitude: '18.3313849', longitude: '73.8525197', state_name: 'MAHARASHTRA',
  CarRate_single: '125', CarRate_multi: '190', CarRate_mth: '4,190', CarRate_comm_reg: '0',
  LCVRate_single: '205', BusRate_single: '425', active: true,
  DtEffectiveRates: '2026-03-31T18:30:00.000Z',
  entry_date: '2023-02-06T04:53:54.585Z', TypeOfProject: 'BOT',
  ...extra
});
const response = payload => new Response(JSON.stringify({ resultCode: 200, payload }), { status: 200 });
const master = ids => ids.map(id => ({ tollplaza_id: id, tollplaza_name: `Plaza ${id}` }));

test('collects official records, keeping retrieval separate from source update dates', async () => {
  const calls = [];
  const result = await fetchNhaiSnapshot({
    now: NOW,
    fetchImpl: async (url, options) => {
      calls.push({ url, options });
      assert.equal(options.method, 'POST');
      assert.equal(options.headers['Content-Type'], 'application/json');
      assert.equal(options.headers.Authorization, undefined);
      if (url === MASTER_URL) return response(master([112, 113]));
      return response([fixture(JSON.parse(options.body).tollplaza_id), { base64RateRevisionOrder: 'ignored' }]);
    }
  });
  assert.equal(calls.length, 3);
  assert.deepEqual(result.masterIds, [112, 113]);
  assert.equal(result.requestedCount, 2);
  assert.equal(result.fetchedCount, 2);
  assert.deepEqual(result.failures, []);
  assert.equal(result.sourceUrl, DETAIL_URL);
  assert.equal(result.retrievedAt, NOW);
  const record = result.records[0];
  assert.equal(record.car_single, 125);
  assert.equal(record.car_monthly, 4190);
  assert.equal(record.car_commercial, 0);
  assert.equal(record.latitude, 18.3313849);
  assert.equal(record.source_retrieved_at, NOW);
  assert.equal(record.source_last_updated, null);
  assert.equal(record.last_updated, null);
  assert.equal(record.rate_effective_date, '2026-03-31T18:30:00.000Z');
  assert.equal(record.base64RateRevisionOrder, undefined);
});

test('coerces blank/invalid numbers safely without turning missing rates into zero', () => {
  const record = normalizeNhaiRecord(fixture(1, {
    CarRate_single: ' ', CarRate_multi: 'N/A', CarRate_mth: '-100', CarRate_comm_reg: '0',
    LCVRate_single: true, BusRate_single: '12.50', latitude: '999', longitude: '', active: 'false'
  }), NOW, 1);
  assert.equal(record.car_single, null);
  assert.equal(record.car_return, null);
  assert.equal(record.car_monthly, null);
  assert.equal(record.car_commercial, 0);
  assert.equal(record.lcv_single, null);
  assert.equal(record.bus_single, 12.5);
  assert.equal(record.latitude, null);
  assert.equal(record.longitude, null);
  assert.equal(record.active, false);
  assert.equal(record.data_confidence, 'partial');
  assert.ok(record.source_warnings.includes('Invalid rate: CarRate_multi'));
});

test('preserves publisher timestamp and document references when present', () => {
  const record = normalizeNhaiRecord(fixture(1, {
    updated_at: '2026-11-20T12:00:00Z', rate_revision_order: 'tis_orders/1/2026/rates.pdf',
    local_pass_rate: '360', local_annual_pass_rate: null, piu: [{ piu: 'PUNE' }]
  }), NOW);
  assert.equal(record.source_last_updated, '2026-11-20T12:00:00Z');
  assert.equal(record.last_updated, '2026-11-20T12:00:00Z');
  assert.equal(record.local_pass_rate, 360);
  assert.equal(record.local_annual_pass_rate, null);
  assert.equal(record.piu_name, 'PUNE');
  assert.equal(record.rate_revision_order_path, 'tis_orders/1/2026/rates.pdf');
});

test('rejects invalid master envelopes, empty masters and duplicate IDs', async () => {
  for (const payload of [[], [{ tollplaza_id: 'not-an-id' }], master([1, 1])]) {
    await assert.rejects(fetchNhaiSnapshot({ fetchImpl: async () => response(payload), now: NOW, retries: 0 }));
  }
  await assert.rejects(fetchNhaiSnapshot({
    fetchImpl: async () => new Response(JSON.stringify({ resultCode: 500, payload: [] })), retries: 0
  }), /envelope/);
});

test('records bad detail schemas as failed requests without losing successful records', async () => {
  const result = await fetchNhaiSnapshot({
    now: NOW, retries: 0,
    fetchImpl: async (url, options) => {
      if (url === MASTER_URL) return response(master([1, 2, 3]));
      const id = JSON.parse(options.body).tollplaza_id;
      if (id === 1) return response([fixture(1)]);
      if (id === 2) return response([fixture(200)]);
      return response([{ tollplaza_id: 3, tollplaza_name: 'Wrong schema' }]);
    }
  });
  assert.equal(result.fetchedCount, 1);
  assert.deepEqual(result.failures.map(f => f.tollplaza_id), [2, 3]);
  assert.ok(result.failures.every(f => f.code === 'SCHEMA'));
});

test('retries transient HTTP errors but never retries access denial', async () => {
  let attempts = 0;
  const result = await fetchNhaiSnapshot({
    now: NOW, retries: 1,
    fetchImpl: async url => {
      if (url === MASTER_URL) return response(master([1]));
      attempts++;
      if (attempts === 1) return new Response('Unavailable', { status: 503 });
      return response([fixture(1)]);
    }
  });
  assert.equal(attempts, 2);
  assert.equal(result.fetchedCount, 1);
  attempts = 0;
  await assert.rejects(fetchNhaiSnapshot({
    fetchImpl: async () => { attempts++; return new Response('Forbidden', { status: 403 }); }, retries: 2
  }), /HTTP 403/);
  assert.equal(attempts, 1);
});

test('times out and retries a stalled request using an abort signal', async () => {
  let attempts = 0;
  const result = await fetchNhaiSnapshot({
    now: NOW, retries: 1, timeoutMs: 5,
    fetchImpl: async (url, options) => {
      if (url === MASTER_URL) return response(master([1]));
      attempts++;
      if (attempts === 1) return new Promise((resolve, reject) => {
        options.signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), { once: true });
      });
      return response([fixture(1)]);
    }
  });
  assert.equal(attempts, 2);
  assert.equal(result.fetchedCount, 1);
});

test('retries a connection failure with a native network error code', async () => {
  let attempts = 0;
  const result = await fetchNhaiSnapshot({
    now: NOW, retries: 1,
    fetchImpl: async url => {
      if (url === MASTER_URL) return response(master([1]));
      attempts++;
      if (attempts === 1) throw Object.assign(new Error('Connection reset'), { code: 'ECONNRESET' });
      return response([fixture(1)]);
    }
  });
  assert.equal(attempts, 2);
  assert.equal(result.fetchedCount, 1);
});

test('retries a response-body network reset while keeping malformed JSON a schema error', async () => {
  let attempts = 0;
  const result = await fetchNhaiSnapshot({
    now: NOW, retries: 1,
    fetchImpl: async url => {
      if (url === MASTER_URL) return response(master([1]));
      attempts++;
      if (attempts === 1) return { ok: true, json: async () => { throw new TypeError('Body stream terminated'); } };
      return response([fixture(1)]);
    }
  });
  assert.equal(attempts, 2);
  assert.equal(result.fetchedCount, 1);
  await assert.rejects(fetchNhaiSnapshot({ fetchImpl: async () => new Response('<html>Error</html>') }), /invalid JSON/);
});

test('bounds concurrency and preserves master order despite completion order', async () => {
  let active = 0;
  let peak = 0;
  const result = await fetchNhaiSnapshot({
    now: NOW, concurrency: 2, retries: 0,
    fetchImpl: async (url, options) => {
      if (url === MASTER_URL) return response(master([1, 2, 3, 4]));
      const id = JSON.parse(options.body).tollplaza_id;
      active++;
      peak = Math.max(peak, active);
      await new Promise(resolve => setTimeout(resolve, id === 1 ? 15 : 1));
      active--;
      return response([fixture(id)]);
    }
  });
  assert.equal(peak, 2);
  assert.deepEqual(result.records.map(r => r.tollplaza_id), [1, 2, 3, 4]);
});

test('limited runs keep the full master count distinguishable from requested IDs', async () => {
  const progress = [];
  const result = await fetchNhaiSnapshot({
    ids: [2], now: NOW,
    onProgress: entry => progress.push(entry),
    fetchImpl: async url => url === MASTER_URL ? response(master([1, 2])) : response([fixture(2)])
  });
  assert.deepEqual(result.masterIds, [1, 2]);
  assert.equal(result.requestedCount, 1);
  assert.equal(result.fetchedCount, 1);
  assert.equal(progress.length, 1);
  assert.equal(progress[0].completed, 1);
  assert.equal(progress[0].record.tollplaza_id, 2);
  await assert.rejects(fetchNhaiSnapshot({ ids: [], fetchImpl: async () => response(master([1])) }), /nonempty/);
});

test('stops after repeated source failures and explicitly lists unrequested plazas', async () => {
  let details = 0;
  const result = await fetchNhaiSnapshot({
    now: NOW, retries: 0, concurrency: 1, maxConsecutiveFailures: 2,
    fetchImpl: async url => {
      if (url === MASTER_URL) return response(master([1, 2, 3, 4]));
      details++;
      return new Response('Unavailable', { status: 503 });
    }
  });
  assert.equal(details, 2);
  assert.equal(result.failures.length, 4);
  assert.deepEqual(result.failures.map(f => f.code), ['HTTP_503', 'HTTP_503', 'CIRCUIT_OPEN', 'CIRCUIT_OPEN']);
});

test('respects a long Retry-After by stopping instead of retrying too early', async () => {
  let details = 0;
  const result = await fetchNhaiSnapshot({
    now: NOW, retries: 2, concurrency: 1,
    fetchImpl: async url => {
      if (url === MASTER_URL) return response(master([1, 2]));
      details++;
      return new Response('Rate limited', { status: 429, headers: { 'Retry-After': '120' } });
    }
  });
  assert.equal(details, 1);
  assert.equal(result.failures[0].code, 'HTTP_429');
  assert.equal(result.failures[1].code, 'CIRCUIT_OPEN');
});
