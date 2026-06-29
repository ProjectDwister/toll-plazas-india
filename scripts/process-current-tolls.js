// Convert current India toll plaza data into the old toll-plazas-india output structure.
// Source: https://raw.githubusercontent.com/ForceGT/india-toll-plazas/main/data/latest.json
// Usage: node scripts/process-current-tolls.js data/DD-MM-YYYY/current-source.json data/DD-MM-YYYY

const fs = require('fs');
const path = require('path');

const inputFile = process.argv[2];
const outputDir = process.argv[3];

if (!inputFile || !outputDir) {
  console.error('Usage: node scripts/process-current-tolls.js <input-json> <output-dir>');
  process.exit(1);
}

function asNumber(value) {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(String(value).replace(/,/g, '').trim());
  return Number.isFinite(n) ? n : null;
}

function asString(value) {
  if (value === null || value === undefined) return null;
  const s = String(value).replace(/^"|"$/g, '').trim();
  return s === '' ? null : s;
}

function dateOnly(value) {
  if (!value) return null;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return asString(value);
  const dd = String(d.getDate()).padStart(2, '0');
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const yyyy = d.getFullYear();
  return `${dd}-${mm}-${yyyy}`;
}

const raw = JSON.parse(fs.readFileSync(inputFile, 'utf8'));
if (!Array.isArray(raw)) {
  throw new Error('Expected current-source.json to contain an array of toll plazas');
}

const tolls = raw.map((r) => ({
  name: asString(r.tollplaza_name),
  id: asNumber(r.tollplaza_id),
  tollplaza_code: asString(r.tollplaza_code),
  lat: asNumber(r.latitude),
  lon: asNumber(r.longitude),
  state_name: asString(r.state_name),
  nh_no: asString(r.nh_no),
  location: asString(r.location),
  chainage: asString(r.chainage),
  tollable_length: asNumber(r.tollable_length),
  cumulative_revenue: null,
  design_capacity: null,
  traffic_per_day: null,
  target_traffic_per_day: null,
  capital_cost: null,
  project_type: asString(r.project_type),
  project_lanes: asString(r.project_lanes),
  toll_lanes: asString(r.toll_lanes),
  fee_effective_date: dateOnly(r.rate_effective_date),
  rate_revision_date: dateOnly(r.rate_revision_date),
  concessions_info: asString(r.concessions_info),
  contractor_name: asString(r.contractor_name),
  contact_details: [asString(r.incharge_name), asString(r.incharge_contact)].filter(Boolean).join(' | ') || null,
  incharge_name: asString(r.incharge_name),
  incharge_contact: asString(r.incharge_contact),
  helpline_crane: asString(r.helpline_crane),
  helpline_ambulance: asString(r.helpline_ambulance),
  helpline_patrol: asString(r.helpline_patrol),
  emergency_services: asString(r.emergency_services),
  nearest_police_station: asString(r.nearest_police_station),
  police_station_contact: asString(r.police_station_contact),
  nearest_hospitals: asString(r.nearest_hospitals),
  data_source: asString(r.data_source),
  data_confidence: asString(r.data_confidence),
  active: r.active === undefined ? null : Boolean(r.active),
  last_updated: asString(r.last_updated),
  rates: {
    car_single: asNumber(r.car_single),
    car_multi: asNumber(r.car_return),
    car_monthly: asNumber(r.car_monthly),
    car_commercial: asNumber(r.car_commercial),
    lcv_single: asNumber(r.lcv_single),
    lcv_multi: asNumber(r.lcv_return),
    lcv_monthly: asNumber(r.lcv_monthly),
    lcv_commercial: asNumber(r.lcv_commercial),
    bus_single: asNumber(r.bus_single),
    bus_multi: asNumber(r.bus_return),
    bus_monthly: asNumber(r.bus_monthly),
    bus_commercial: asNumber(r.bus_commercial),
    multiaxle_single: asNumber(r.multiaxle_single),
    multiaxle_multi: asNumber(r.multiaxle_return),
    multiaxle_monthly: asNumber(r.multiaxle_monthly),
    multiaxle_commercial: asNumber(r.multiaxle_commercial),
    hcm_single: asNumber(r.hcm_single),
    hcm_multi: asNumber(r.hcm_return),
    hcm_monthly: asNumber(r.hcm_monthly),
    hcm_commercial: asNumber(r.hcm_commercial),
    four_six_axle_single: asNumber(r.axle_4_6_single),
    four_six_axle_multi: asNumber(r.axle_4_6_return),
    four_six_axle_monthly: asNumber(r.axle_4_6_monthly),
    four_six_axle_commercial: asNumber(r.axle_4_6_commercial),
    seven_plus_axle_single: asNumber(r.axle_7_plus_single),
    seven_plus_axle_multi: asNumber(r.axle_7_plus_return),
    seven_plus_axle_monthly: asNumber(r.axle_7_plus_monthly),
    seven_plus_axle_commercial: asNumber(r.axle_7_plus_commercial)
  }
}));

const geojson = {
  type: 'FeatureCollection',
  features: tolls
    .filter(t => Number.isFinite(t.lat) && Number.isFinite(t.lon))
    .map(t => ({
      type: 'Feature',
      geometry: { type: 'Point', coordinates: [t.lon, t.lat] },
      properties: { ...t, lat: undefined, lon: undefined }
    }))
};

fs.writeFileSync(path.join(outputDir, 'tolls-basic.json'), JSON.stringify(tolls, null, 2));
fs.writeFileSync(path.join(outputDir, 'tolls-with-metadata.json'), JSON.stringify(tolls, null, 2));
fs.writeFileSync(path.join(outputDir, 'tolls-with-metadata.geojson'), JSON.stringify(geojson, null, 2));

console.error(`Converted ${tolls.length} toll plazas`);
