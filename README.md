# Toll plazas India

An auditable toll-plaza register with direct NHAI collection, tariff comparisons, source-quality reports, evidence-backed road/InvIT mappings and separate monthly IHMCL ETC reports.

## Open the data

- **[Latest plaza register, CSV and quality summary](data/README.md)**
- **[Expanded asset/InvIT registry, crosswalk and monthly series](data/asset-analytics/README.md)**
- [Plaza register with analytical asset associations](data/asset-analytics/plaza-register.csv)
- **[Monthly IHMCL traffic/collections files, January 2022–October 2026](data/traffic/README.md)**
- [Monthly ETC coverage and totals, CSV](data/traffic/coverage.csv)
- [Asset/InvIT mapping evidence](docs/asset-mapping.md)
- [Monthly update workflow](https://github.com/ProjectDwister/toll-plazas-india/actions/workflows/main.yml)

This is a dataset and collection pipeline. The current scope does not include a hosted dashboard or automated investment valuation.

The monthly IHMCL archive contains **58 consecutive report months and 57,440 plaza-month rows**, with original PDFs and checksums. There are no missing months between January 2022 and October 2026. Some source values are missing: 26 monthly collection totals remain unknown, with known subtotals and missing-row counts retained in each report's metadata. This history covers ETC transactions and collections; it does not fill gaps in the separate historical tariff snapshots.

The analytical registry covers **119 distinct concession assets, 94 SPVs and seven researched InvITs**. It adds a corroborated IHMCL-to-NHAI identity crosswalk, canonical entity IDs, dated ownership and toll rights, and separate monthly asset/InvIT series. The fixed [SPV identity registry](config/spv-identities.json) preserves assigned IDs through future legal name changes; canonical names and aliases can be updated after evidence review without creating new identities. [Coverage](data/asset-analytics/coverage.csv) and the [mapping review queue](data/asset-analytics/mapping-review.csv) show what has been resolved and what remains uncertain. The scope does not represent every Indian road InvIT, and matched collections are not automatically complete portfolio totals.

## Sources and what is verified

| Dataset | Source | Meaning |
|---|---|---|
| NHAI plaza details and rates | Public Rajmargyatra APIs: [plaza master](https://rajmargyatra.nhai.gov.in/nhai/api/getTollplazaName), [plaza details](https://rajmargyatra.nhai.gov.in/nhai/api/getTollplazaDetails) | Master and each plaza's details are fetched directly. Source retrieval time is preserved; the API currently supplies no publisher last-updated timestamp. |
| State-plaza register | [ForceGT/india-toll-plazas](https://github.com/ForceGT/india-toll-plazas) | Third-party records remain clearly labelled as unverified against individual state authorities. A new download does not refresh their underlying processing dates. |
| Monthly ETC transactions and collections | [IHMCL vehicle-class reports](https://ihmcl.co.in/etc-transaction-reports/) | Six vehicle-class count/amount pairs per source row, with printed totals where supplied. All 58 linked months from January 2022–October 2026 are imported; missing values, source discrepancies, original PDFs and archive provenance are retained. |
| Road assets, SPVs and InvIT interests | Official portfolios, annual reports, closing disclosures and traffic studies retained in [the compiled registry](config/asset-registry.json) and [research inputs](config/research/) | Seven researched trusts with separate entity identities, ownership periods, toll rights and observation limits. Pending transactions, uncertain dates and incomplete plaza inventories remain qualified. |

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

### Build the asset and InvIT series

After the plaza register and monthly traffic bundles are present:

```bash
python scripts/compile-asset-registry.py
python scripts/build-asset-analytics.py
python scripts/validate-asset-analytics.py
```

These commands compile the research registry, build the derived outputs in `data/asset-analytics`, and independently reconcile source rows, entity references, monthly attribution and totals. They leave imported traffic files and archived plaza snapshots unchanged. The builder and validator also accept `--register <path>` when using an explicit captured-register projection; use the same input for both.

| Output | Start here |
|---|---|
| Stable plaza identities | [Plaza crosswalk](data/asset-analytics/plaza-crosswalk.csv) and [all enriched source rows](data/asset-analytics/plaza-month.csv) |
| Asset/SPV/trust relationships | [Asset master](data/asset-analytics/asset-master.csv), [SPV master](data/asset-analytics/spv-master.csv), [InvIT master](data/asset-analytics/invit-master.csv), [plaza-to-asset links](data/asset-analytics/plaza-asset-links.csv) |
| Historical ownership and toll entitlement | [Ownership periods](data/asset-analytics/ownership-periods.csv) |
| Monthly activity and qualified attribution | [Asset series](data/asset-analytics/asset-month.csv), [InvIT series](data/asset-analytics/invit-month.csv), [coverage and provenance](data/asset-analytics/coverage.json), [validation](data/asset-analytics/validation.json) |

InvIT allocation requires verified ownership and toll entitlement throughout the calendar month. Acquisition, disposal, commencement and handback months are not prorated. HAM/annuity interests receive no toll-income allocation. Uncertain names or office changes remain unresolved until corroborated; a present-day contractor match does not establish historical ownership.

The operating IRB toll portfolios are observed through October 2026; Cube, NHIT, Capital and all seven Oriental assets are bounded by **30 September 2026** evidence. Indus/Bharat retains one trust identity across its rename, with HAM holdings and a separately evidenced October acquisition. Later filing or retrieval dates do not extend those observations. Complete portfolio totals require independently evidenced portfolio and plaza coverage, every required source total, and valid monthly rights; **blank complete totals mean unknown, not zero**. Amounts retain the original unscaled source units. See [the mapping methodology](docs/asset-mapping.md) for the precise limits and maintenance rules. Source values remain untouched; new [INR / ₹ crore InvIT exports](data/asset-analytics/invit-month-inr.csv) and [asset exports](data/asset-analytics/asset-month-inr.csv) are clearly labelled as owner-confirmed analytical conversions.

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

The earlier published snapshot retains the seven seed asset annotations available when it was built. The broader [analytical plaza register](data/asset-analytics/plaza-register.csv) and dated monthly series are derived separately; they do not rewrite historical snapshot labels. Their own [coverage metadata](data/asset-analytics/coverage.json) identifies the captured register and research inputs used.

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
- IHMCL ETC counts are transactions, not unique vehicles, total road traffic or PCUs. All 58 imported reports retain unscaled values and their original `amount_unit: "unspecified"` metadata. The repository owner has confirmed INR for derived analytics, recorded in `config/analysis-currency.json`; ₹ crore = INR / 10,000,000. They do not populate cumulative-revenue fields.
- IHMCL printed row totals take precedence where supplied; complete class sums and any disagreement are recorded separately. Source dashes/blanks remain unknown, and a missing row total makes the corresponding monthly total unknown. Known subtotals and missing-row counts remain available. Source names and repeated rows do not establish stable plaza identities or ownership.
- IHMCL warns that settlement, reconciliation and allocation adjustments can revise reported figures. Annual-pass and MLFF series are separate; this importer selects the vehicle-class ETC report.
- Analytical ownership uses explicit effective periods, separate toll rights and `verified_through` observation limits. Missing later evidence leaves attribution unknown; it does not establish a disposal. Known matched subtotals remain distinct from complete asset/portfolio totals.
- The original [seven-plaza seed registry](config/asset-mappings.csv) still governs legacy snapshot annotations. Its code/contractor mismatch, absent-master and 180-day review checks are distinct from the broader analytical registry's dated evidence.

The historical scraper originated with [geohacker/toll-plazas-india](https://github.com/geohacker/toll-plazas-india). Historical archives and the state source are preserved with attribution; the README's earlier claim of 468 current plazas and direct legacy TIS scraping no longer describes this pipeline.



### Static InvIT toll intelligence dashboard and review

[Dashboard](dashboard/index.html) · [Asset/InvIT summary data](data/asset-analytics/README.md) · [Priority mapping queue](data/asset-analytics/priority-review.csv) · [Missing-amount and discrepancy report](data/asset-analytics/source-financial-quality.csv).

To preview this private-repository dashboard locally, run `python -m http.server 8000` at the repository root and open `http://localhost:8000/dashboard/`. The original imports remain unscaled with their source-PDF unit labels unspecified; the dashboard now displays **owner-confirmed ₹ crore** from derived INR fields. Matched observations and partial portfolio subtotals are not audited road-InvIT toll revenue. NETC codes are not interchangeably treated as NHAI plaza IDs.


## Hosted India Toll Intelligence dashboards

**[Dashboard suite (GitHub Pages)](https://projectdwister.github.io/toll-plazas-india/)** · [Interactive frontend in this repository](dashboard/index.html) · [Hosting setup / publication status](docs/dashboard-hosting.md).

Six interactive views cover: national monthly ETC and FASTag collections; InvIT-level history and attribution; **Performance lab with MoM/YoY and same-plaza comparisons**; road concession asset drill-down; linked NHAI toll plazas and their collections; and source-quality/mapping exceptions. Deep links can directly reopen an InvIT, road asset or toll plaza. The Performance lab separates full reported-network growth from source-qualified same-plaza cohorts, and annotates missing or noncomparable periods. Monetary values are **₹ crore based on the owner's INR confirmation**, not audited InvIT revenues. Coverage and missing amounts stay visible throughout.

Deployment is configured with [`.github/workflows/deploy-pages.yml`](.github/workflows/deploy-pages.yml) and the existing monthly refresh workflow. **GitHub Pages must be enabled once** under Settings → Pages → Source: GitHub Actions before the website can publish. This project repository is private; don't change its visibility just to host the dashboard without an explicit decision. The Pages publication contains only curated static assets and JSON—not raw PDFs or the entire repository. See [hosting instructions](docs/dashboard-hosting.md) for details.

## Toll Collection Alerts and expanded analytics

**[Toll Collection Alerts](https://projectdwister.github.io/toll-plazas-india/#alerts)** automatically flags ETC collection changes **strictly greater than 10% upward or downward** for each accepted physical plaza, eligible road asset, InvIT and the complete reported national network. It defaults to year-on-year comparison but offers month-on-month, source-quality, direction, materiality, entity and month filters. Flags include the baseline, ₹ crore change, percentage deviation and an investigation link. No unknown source amount is treated as zero, and trust-level flags only compare independently verified like-for-like toll-right panels.

Further dashboards: [InvIT benchmarking](https://projectdwister.github.io/toll-plazas-india/#benchmark), [Vehicle-class composition](https://projectdwister.github.io/toll-plazas-india/#vehicles) and [State-level collections](https://projectdwister.github.io/toll-plazas-india/#geography). The geographic map uses approximate **state reference markers, not individual toll plaza GPS positions**. The class mix retains all six original source categories and incomplete-cell indicators. The full rulebook is [here](docs/toll-alerts-methodology.md). Outputs refresh as part of the existing monthly workflow.


## Automatic report-availability retries and notifications

The [monthly GitHub Actions importer](.github/workflows/main.yml) runs on the **1st of each month at nominally 06:00 IST**, and **retries on the 5th, 10th, 15th, 20th, 25th and 28th at nominally 07:15 IST** if IHMCL publishes late. Successful imports automatically rebuild, independently validate and publish every dashboard through GitHub Pages. The source freshness banner shows the last successful report month, last check and any overdue or import-failure warning; it also checks calendar age in the browser if scheduled Actions stop.

The [notifications job](.github/workflows/main.yml) creates and assigns deduplicated [GitHub issues](https://github.com/ProjectDwister/toll-plazas-india/issues) for a **new monthly >10% collection digest**, **report overdue** or **pipeline failure**, even when the import job fails. GitHub email notifications depend on the repository owner's account notification preferences. Optional **direct SMTP email** requires repository Actions secrets and is **not configured automatically**. See [complete notification and setup instructions](docs/automated-monitoring.md) and [freshness JSON](dashboard/data/freshness.json).
