# Toll plazas India

An auditable toll-plaza register with direct NHAI collection, tariff comparisons, source-quality reports, evidence-backed road/InvIT mappings and separate monthly IHMCL ETC reports.

## Open the data

- **[Latest plaza register, CSV and quality summary](data/README.md)**
- **[Monthly IHMCL traffic/collections files, January 2022–October 2026](data/traffic/README.md)**
- [Monthly ETC coverage and totals, CSV](data/traffic/coverage.csv)
- [Asset/InvIT mapping evidence](docs/asset-mapping.md)
- [Monthly update workflow](https://github.com/ProjectDwister/toll-plazas-india/actions/workflows/main.yml)

This is a dataset and collection pipeline. The current scope does not include a hosted dashboard or automated investment valuation.

The monthly IHMCL archive contains **58 consecutive report months and 57,440 plaza-month rows**, with original PDFs and checksums. There are no missing months between January 2022 and October 2026. Some source values are missing: 26 monthly collection totals remain unknown, with known subtotals and missing-row counts retained in each report's metadata. This history covers ETC transactions and collections; it does not fill gaps in the separate historical tariff snapshots.

## Sources and what is verified

| Dataset | Source | Meaning |
|---|---|---|
| NHAI plaza details and rates | Public Rajmargyatra APIs: [plaza master](https://rajmargyatra.nhai.gov.in/nhai/api/getTollplazaName), [plaza details](https://rajmargyatra.nhai.gov.in/nhai/api/getTollplazaDetails) | Master and each plaza's details are fetched directly. Source retrieval time is preserved; the API currently supplies no publisher last-updated timestamp. |
| State-plaza register | [ForceGT/india-toll-plazas](https://github.com/ForceGT/india-toll-plazas) | Third-party records remain clearly labelled as unverified against individual state authorities. A new download does not refresh their underlying processing dates. |
| Monthly ETC transactions and collections | [IHMCL vehicle-class reports](https://ihmcl.co.in/etc-transaction-reports/) | Six vehicle-class count/amount pairs per source row, with printed totals where supplied. All 58 linked months from January 2022–October 2026 are imported; missing values, source discrepancies, original PDFs and archive provenance are retained. |
| Selected road/InvIT ownership | Official disclosures recorded in [the mapping registry](config/asset-mappings.csv) | Manual, dated evidence. Seven initial plaza mappings cover four operational IRB InvIT Fund assets. Unknown ownership stays blank. |

A source-specific ID is the register key (`nhai:223`, for example). Record totals are not guaranteed counts of distinct physical toll locations: the legacy NHAI/state sources can overlap.

## Monthly automation

GitHub Actions runs on the **1st of every month, nominally at 06:00 IST**, and can also be run manually from Actions. Actual scheduled starts can be delayed.

The workflow runs the tests, collects the NHAI master and detail records, checks data quality, writes a new snapshot, fills missing linked IHMCL report months, and commits validated data. Its job summary shows coverage, failed requests and tariff changes. IHMCL discovery includes the official year ZIPs and individual monthly PDFs. A download, parsing or report-revision failure produces a warning and retains previously imported traffic files; it does not discard a successful plaza refresh.

Before publication, traffic validation checks every existing monthly bundle and protects prior files with a checksum baseline. The scheduled workflow's `--allow-missing` mode permits explicitly recorded source outages or absent reports while retaining `needs_attention` and gap details. Corrupt or partial bundles, inconsistent inventories and changed prior files still fail validation. Local validation and completed-backfill publication use the strict default, which also fails on source errors or coverage gaps.

Requests use bounded concurrency (three workers), timeouts, transient-error retries and a circuit breaker. Authentication denials and persistent rate limits are not bypassed.

### Publication checks

A new live register is not published when:

- The official master is empty, duplicated or more than 20% smaller than the previously listed official register.
- More than 5% of official detail requests fail, capture counts do not reconcile, or a sampled capture is supplied as a full update.
- An established rate column loses more than 20% of its previous coverage among at least 20 comparable records.
- IDs/names/source labels are invalid, or an archived output path would be overwritten.

Small numbers of failed detail requests retain their earlier records with explicit failure labels. Records absent from a new official master or state upstream file are retained with a missing-from-source label; their absence alone does not establish closure.

## Run locally

The plaza pipeline requires **Node.js 22 or newer**, using built-in modules. Its active path needs no npm package installation.

```bash
git clone https://github.com/ProjectDwister/toll-plazas-india.git
cd toll-plazas-india
npm test
bash fetch-and-process.sh
```

A full official refresh makes a request for every plaza and can take several minutes. The older dependencies in `package.json` are retained for the historical scraper scripts; the new collector does not use them.

For IHMCL reports, use Python 3.10 or newer:

```bash
python -m pip install -r requirements-traffic.txt
python scripts/import-ihmcl.py --missing --output-root data/traffic
npm run test:traffic
npm run validate:traffic
```

`--missing` imports absent months from January 2022 through the latest linked report and writes [index.json](data/traffic/index.json), [coverage.csv](data/traffic/coverage.csv) and the per-month [file directory](data/traffic/README.md). It flags unlinked or failed months and leaves existing reports unchanged when their PDF checksum matches. Use `--start-month` and `--end-month` to limit the interval; `--latest` remains available for a single newest-report check.

`npm run validate:traffic` infers the expected interval from the index and checks saved data and coverage strictly. The Python validator also accepts explicit `--start` and `--end` bounds.

See [traffic/revenue documentation](docs/traffic-revenue.md) for local PDF/ZIP-member imports, source and calculated totals, missing-value rules, the unit interpretation and validation. A revised source PDF requires individual review and explicit `--overwrite`; bulk imports never replace history. The original October 2026 import remains unchanged alongside the 57 added months.

### Reprocess an old source without contacting NHAI

Offline conversions require an explicit destination so they cannot accidentally replace the main live pointer.

```bash
node scripts/update-data.js \
  --input data/01-11-2026/current-source.json \
  --data-dir /tmp/toll-replay
```

Offline output is labelled `unverified_import`. The lower-level `scripts/process-current-tolls.js <input-json> <output-dir>` remains available for compatibility.

## Output and history

New plaza runs are immutable directories under `data/snapshots/<UTC timestamp>/`. The older `data/DD-MM-YYYY/` archives are preserved. `data/latest.json` points to the latest completed register; it is updated only after validation and all snapshot files have been written.

| File | Contents |
|---|---|
| `current-source.json` | Source records used in the run, with retrieval/fallback provenance. Large base64 notification documents returned by the API are excluded; their reference paths are retained. |
| `tolls-with-metadata.csv` | Excel-ready register, including rates, source verification and mapping fields. Blank rates remain blank, numeric zero remains zero, and source text cannot execute spreadsheet formulas. |
| `tolls-with-metadata.json`, `tolls-basic.json` | The structured register, retaining historical output names. |
| `tolls-with-metadata.geojson` | The register as map points; missing/invalid coordinates are excluded. |
| `metadata.json` | Endpoints, capture counts, failed IDs, previous snapshot and business-data checksum. |
| `quality.json` | Coverage, missing fields, invalid values, old observations and mapping review flags. |
| `changes.csv`, `changes.json` | Added/removed records, numeric tariff changes, newly available/missing rates and metadata changes. |
| `summary.md` | A readable result and selected car-rate changes. |

Rate-change percentages are calculated only when both values are present and the prior rate is positive. A new timestamp alone does not count as a business-data change. Source timestamps representing midnight in India are converted using **Asia/Kolkata**; legacy source files are re-normalized consistently for comparisons so the old one-day date error does not create false tariff changes.

## Interpret the fields correctly

- `source_retrieved_at` means when a source response was obtained. It is not a promise that every published value changed or was recently revised.
- The inherited upstream `last_updated` value is a processor timestamp, retained as `upstream_processed_at`. It is not a NHAI publisher update timestamp.
- `source_last_updated` stays blank when the publisher provides none.
- State records are labelled `state_upstream_only`, `state_carried_forward` or `state_missing_from_upstream`. Their available old processing timestamp remains visible even after a new download.
- NHAI supplies published tariff/effective-date information; check the stated effective date and concessions for applicability. Structured local-pass charges and source concession prose are preserved separately and can disagree.
- PCU traffic, target traffic, design capacity, cumulative toll revenue and project capital cost are **not supplied by the active API**. Their legacy fields stay blank.
- IHMCL ETC counts are transactions, not unique vehicles, total road traffic or PCUs. All 58 imported reports retain unscaled amounts and `amount_unit: "unspecified"`; the working INR interpretation is provisional. They do not populate cumulative-revenue fields.
- IHMCL printed row totals take precedence where supplied; complete class sums and any disagreement are recorded separately. Source dashes/blanks remain unknown, and a missing row total makes the corresponding monthly total unknown. Known subtotals and missing-row counts remain available. Source names and repeated rows do not establish stable plaza identities or ownership.
- IHMCL warns that settlement, reconciliation and allocation adjustments can revise reported figures. Annual-pass and MLFF series are separate; this importer selects the vehicle-class ETC report.
- Asset mappings retain their verification date. Code/contractor mismatches, absence from the official master, or evidence older than 180 days require review and leave ownership fields blank.

The historical scraper originated with [geohacker/toll-plazas-india](https://github.com/geohacker/toll-plazas-india). Historical archives and the state source are preserved with attribution; the README's earlier claim of 468 current plazas and direct legacy TIS scraping no longer describes this pipeline.

