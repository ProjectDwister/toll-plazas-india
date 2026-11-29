#!/usr/bin/env node
'use strict';

// Compatibility command for local/offline conversion. Live updates use update-data.js.
const fs = require('node:fs');
const path = require('node:path');
const { normalizeRecords, flatRows, toCsv, toGeoJson } = require('./lib/dataset');

const [inputFile, outputDir] = process.argv.slice(2);
if (!inputFile || !outputDir) {
  console.error('Usage: node scripts/process-current-tolls.js <input-json> <output-dir>');
  process.exit(1);
}
try {
  const raw = JSON.parse(fs.readFileSync(inputFile, 'utf8'));
  const { records, problems } = normalizeRecords(raw);
  fs.mkdirSync(outputDir, { recursive: true });
  for (const name of ['tolls-basic.json', 'tolls-with-metadata.json']) {
    fs.writeFileSync(path.join(outputDir, name), JSON.stringify(records, null, 2) + '\n');
  }
  fs.writeFileSync(path.join(outputDir, 'tolls-with-metadata.geojson'), JSON.stringify(toGeoJson(records), null, 2) + '\n');
  fs.writeFileSync(path.join(outputDir, 'tolls-with-metadata.csv'), '\uFEFF' + toCsv(flatRows(records)));
  console.log('Converted ' + records.length + ' records offline; invalid values: ' + problems.length + '. No live verification performed.');
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}

