#!/bin/bash
set -e

echo "# Install packages..."
npm install

DATE=$(date +"%d-%m-%Y")
OUTDIR="data/$DATE"
SOURCE_URL="https://raw.githubusercontent.com/ForceGT/india-toll-plazas/main/data/latest.json"

mkdir -p "$OUTDIR"

echo "# Downloading latest toll plaza data..."
curl -L --fail --retry 3 --retry-delay 10 "$SOURCE_URL" --output "$OUTDIR/current-source.json"

test -s "$OUTDIR/current-source.json" || {
  echo "current-source.json was not downloaded or is empty. Stopping."
  exit 1
}

echo "# Processing toll plaza data..."
node scripts/process-current-tolls.js "$OUTDIR/current-source.json" "$OUTDIR"

test -s "$OUTDIR/tolls-with-metadata.json" || {
  echo "tolls-with-metadata.json was not created. Stopping."
  exit 1
}

test -s "$OUTDIR/tolls-with-metadata.csv" || {
  echo "tolls-with-metadata.csv was not created. Stopping."
  exit 1
}

echo "# Done!"
echo "Output folder: $OUTDIR"
ls -lh "$OUTDIR"
