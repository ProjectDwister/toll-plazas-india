#!/bin/bash
set -euo pipefail

timestamp=$(date +%d-%m-%Y)
outputdir="data/$timestamp"
source_url="https://raw.githubusercontent.com/ForceGT/india-toll-plazas/main/data/latest.json"

echo '# Install packages...'
npm install

mkdir -p "$outputdir"

echo '# Downloading current toll plaza data...'
curl -L --fail --retry 3 --connect-timeout 30 "$source_url" --output "$outputdir/current-source.json"

test -s "$outputdir/current-source.json" || { echo 'Download failed: current-source.json is empty'; exit 1; }

echo '# Converting current data to old repo output format...'
node scripts/process-current-tolls.js "$outputdir/current-source.json" "$outputdir"

echo '# Convert to CSV...'
npx json2csv -i "$outputdir/tolls-with-metadata.json" -o "$outputdir/tolls-with-metadata.csv"

echo '# Done!'
echo "# Output folder: $outputdir"
