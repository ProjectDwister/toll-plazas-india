# Official monthly ETC traffic and collections

`scripts/import-ihmcl.py` imports the vehicle-class monthly ETC FASTag reports
linked on [IHMCL's official report page](https://ihmcl.co.in/etc-transaction-reports/).
This is a separate dataset from the plaza/tariff register: reporting months,
metrics and source identities must remain explicit.

## Coverage

The repository contains **all 58 monthly reports from January 2022 through
October 2026**, with **57,440 plaza-month rows across 528 PDF pages**. There
are no missing report months within that interval. The backfill added 57
months; the previously imported October 2026 CSV, JSON, metadata and original
PDF were retained unchanged.

Start with the [monthly file directory](../data/traffic/README.md), which links
each month's CSV, JSON, original PDF and validation metadata. The
[machine-readable inventory](../data/traffic/index.json) records expected,
available, imported and missing months; [coverage.csv](../data/traffic/coverage.csv)
provides monthly row counts, totals, source links and quality flags.

January 2022–December 2024 comes from the three year ZIPs linked in IHMCL's
vehicle-class report section. January 2025–October 2026 comes from its
individual PDF links. Coverage starts at the oldest month in those linked
archives; it is not a claim that IHMCL never published earlier reports. The
reporting month comes from the source filename and printed report, not the
date in the upload URL.

Complete month coverage does not mean every cell or plaza is present in every
month. In this import, **172 rows across 26 months have no usable collection
total**. Those monthly collection totals remain unknown, with known subtotals
and missing-row counts recorded separately. All monthly transaction totals
are available. Plaza coverage and source labels also change over time. This
backfill adds monthly ETC observations; it does not reconstruct missing
historical tariff-register snapshots.

## Run

Use Python 3.10 or later. The PDF parser is an optional dependency; it is not
needed for the Node.js toll-register pipeline.

```bash
python -m pip install -r requirements-traffic.txt
python scripts/import-ihmcl.py --missing --output-root data/traffic
```

`--missing` reads actual PDF and year-ZIP links from the **VC Wise Monthly ETC
FASTag Report** section, imports absent months and checks existing reports
without replacing them. Its default interval starts at January 2022 and ends
at the latest linked report. Every calendar month in that interval appears
in the coverage inventory, including any unlinked or failed report. An
incomplete run returns a failure status and retains successfully imported
months. If a year ZIP cannot be downloaded or its inventory is malformed,
the affected months are recorded as requiring attention while independent
reports continue. A malformed archive never contributes a partial inventory.
The importer ignores the separate annual-pass and MLFF series and does not
construct or probe guessed future URLs.

Use `--start-month YYYY-MM --end-month YYYY-MM` to select an inclusive interval.
An optional `--cache-dir /path/to/cache` reuses checksum-checked downloads;
omit it for a fresh temporary cache. A reused cache is not a fresh check for
a source revision. `--latest` remains available for a single newest-report
check; `--missing` is the routine workflow because it also fills older gaps
and rebuilds the coverage inventory.

To import a file already downloaded from IHMCL:

```bash
python scripts/import-ihmcl.py \
  --pdf /path/to/VC-wise-ETC-Data-Oct-2026.pdf \
  --source-url https://ihmcl.co.in/wp-content/uploads/2026/11/VC-wise-ETC-Data-Oct-2026.pdf \
  --month 2026-10 \
  --output-root data/traffic
```

Alternatively, omit `--pdf` to download an explicit `--source-url` directly.
Downloads use a transparent project user agent, a 30-second timeout and a
20 MB limit. Source PDFs and redirects must stay on the official HTTPS domain.
If access fails, download the public PDF normally and use the local-file form.

For an individual PDF extracted from an official ZIP, use `--pdf`, `--month`
and the ZIP's `--source-url`, together with `--archive-member` for the exact
member filename and `--archive-sha256` for the original ZIP's SHA-256. Both
archive-provenance fields are required together. The bulk command records
these automatically.

## Outputs

Each report is stored under `data/traffic/YYYY-MM/`:

| File | Contents |
| --- | --- |
| `etc-traffic.csv` | One row per source table row, with vehicle classes, totals, reporting month, source labels, units and provenance. Missing numeric values are empty cells. |
| `etc-traffic.json` | The same records with source metadata; source labels are preserved apart from PDF whitespace. Missing numeric values are `null`. |
| `source-metadata.json` | PDF SHA-256, timestamps, reporting month, page and row counts, layout, units, totals, missing-value counts and validation results. ZIP imports also retain the archive URL, member filename and archive SHA-256. |
| `source.pdf` | The original downloaded report, preserved byte for byte so the import can be reproduced. |

The current reports contain six vehicle classes: `CAR_JEEP`, `LCV`,
`BUS_TRUCK`, `3_AXLE`, `4_6_AXLE` (also printed `4-6_AXLE`) and `OSV`.
Schema-2 metadata identifies the layout and source vehicle classes. Numeric
fields use the suffixes
`_etc_transaction_count` and `_collection_amount_reported`. Amounts are decimal
strings in JSON to preserve precision; CSV values remain numeric text. The
57 new imports use metadata schema version 2. October 2026 retains its original
schema version 1 and class-derived totals because that source has no printed
total columns. Consumers should inspect each month's schema and layout instead
of assuming identical columns across the entire archive.

### Row totals and missing values

The source reports through September 2026 supply `TOTAL_CNT` and `TOTAL_AMT`.
Their values are preserved as `source_total_etc_transaction_count` and
`source_total_collection_amount_reported`. Common `total_*` fields prefer
those printed totals. They are not silently replaced when a class sum differs.

`calculated_total_*` contains the sum of a row's six classes only when every
component for that metric is present. If a printed total is missing, a complete
class sum can supply the common total; if both are unavailable, it remains
`null`. The row's `total_count_basis`, `total_amount_basis` and calculation
status explain the result. Where supplied, `observed_class_*` sums the known
class cells even when other cells are missing; it is a partial subtotal and
must not substitute for a complete total.

Source dashes and blank cells both remain unknown. Their distinct origins are
recorded in `source_dash_numeric_fields` and `source_blank_numeric_fields`;
literal zero remains zero. A missing PIU or regional office also remains
`null`, with the affected fields in `source_blank_identity_fields`.

Disagreements between complete class sums and printed totals are retained in
the row's `source_total_mismatch` and `source_total_discrepancy_fields`, with
the source and calculated values in metadata's `validation.total_discrepancies`.
The current archive has 86 such rows, all with collection differences of one
or two raw source units. The parser flags the difference without assuming its
cause or adjusting either value.

### Monthly totals

Metadata's `total_etc_transaction_count` and
`total_collection_amount_reported` aggregate the common row totals only if
every row has that metric. Otherwise the monthly total is `null`, and
`*_known_subtotal` plus `missing_*_rows` report the usable portion explicitly.
For example, [May 2022](../data/traffic/2022-05/source-metadata.json) includes
three Karman Toll Plaza transactions but dashes for every amount, including
its printed total. Its monthly collection total is therefore unknown rather
than a sum that silently excludes that plaza. The coverage CSV leaves an
unknown total empty and includes its known subtotal and missing-row count.
The same qualifications are retained in the linked monthly metadata.

### Source identities

No approximate name matching is performed. Two similarly named plazas can be
different assets; a name in this PDF is not automatically assigned an NHAI ID,
operator, road asset or InvIT. Use an independently verified mapping and keep
the reported name, PIU, RO and reporting month for traceability.

Schema-2 rows have a page/row-based `source_row_id`. Repeated source identities
are preserved and flagged in metadata instead of being merged or discarded.
For example, the September 2024 source has two Phulwaria Toll Plaza rows, one
with blank PIU/RO and one with Motihari/Patna. Neither row establishes the
other's identity. A count of report rows is not a count of distinct physical
toll locations or stable assets.

## Units and financial interpretation

The imported PDFs' columns say `*_CNT` and `*_AMT`, without explicitly
labelling the monetary scale. All 58 reports therefore record
`amount_unit: "unspecified"` and preserve all amounts **without scaling**.
The importer does not infer rupees from the magnitudes or apply the crore unit
from the different aggregate table on the report landing page.

If an independent primary source confirms that a particular report uses INR,
an operator can supply `--amount-unit INR --unit-source-url https://...`.
This declaration and its evidence URL are recorded; the importer does not
claim to verify that evidence automatically. No conversion or scale factor is
applied. Existing output requires `--overwrite` to change this declaration.

### Unit review: 29 November 2026

**The project owner explicitly confirmed on 29 November 2026 that the
source amounts are in Indian rupees (INR), and has directed the project to use
that unit for analytical reporting. Thus 1 imported amount unit = ₹1.**
This is an owner-confirmed analytical assumption, not an explicit INR label in
each source vehicle-class PDF. The raw source files remain unchanged.

[IHMCL's Corrigendum 10, dated 11 November 2020](https://ihmcl.co.in/wp-content/uploads/2020/11/Corrigendum10.pdf),
page 3, describes monthly ETC value/amount for each fee plaza as "in Rs." and
refers to CCH/NPCI reports. Page 4 gives unscaled monthly ETC amounts for its
operating zones. This is primary evidence for the historical convention, not
a unit declaration for the October 2026 report.

As a numerical check, the
[October 2026 vehicle-class report](https://ihmcl.co.in/wp-content/uploads/2026/11/VC-wise-ETC-Data-Oct-2026.pdf),
page 1, records 372,452 car/jeep transactions and a raw collection amount of
21,052,610 for Charoti Toll Plaza. Interpreting that amount as INR gives
Rs. 56.52 per reported transaction and Rs. 2.105261 crore for the month.
The average is a plausibility check, not an advertised toll tariff or
independent proof of the unit.

The original imports therefore retain `amount_unit: "unspecified"` and their
numeric values exactly. The **analytical** unit, stored separately in
[`config/analysis-currency.json`](../config/analysis-currency.json), is now
`INR` with provenance `project_owner_explicit_confirmation`. Derived columns
in [asset-month-inr.csv](../data/asset-analytics/asset-month-inr.csv),
[invit-month-inr.csv](../data/asset-analytics/invit-month-inr.csv) and
[source-financial-quality.csv](../data/asset-analytics/source-financial-quality.csv)
show both rupees and ₹ crore. Exact conversion is
`₹ crore = INR / 10,000,000` (₹1 crore = ₹1,00,00,000).
[Independent currency validation](../data/asset-analytics/currency-validation.json)
reconciles every conversion to unchanged source totals. Missing collection
values remain missing, not zero. A source-PDF currency label is **still not
claimed** by the import metadata; a future conflicting report unit requires
manual review rather than automatic reinterpretation.

### Scope of the reported metrics

- Counts are monthly ETC/FASTag transactions, not distinct vehicles, PCU,
  average daily traffic or all traffic crossing the road.
- The amounts cover reported ETC collections, not every payment mode or total
  concessionaire revenue. They must not populate the old `cumulative_revenue`
  field, which has a different meaning and time basis.
- Annual-pass and MLFF reports are separate source series. This importer does
  not add them to the main ETC report or assume they are mutually exclusive.
- IHMCL notes that settlement, reconciliation and revenue allocation can
  revise the figures. An investment model should retain the source vintage
  and independently establish accounting scope and asset ownership.

## Validation and revisions

The parsers reject shifted headers, unexpected column counts, malformed
numbers, fractional/negative transaction counts, conflicting reporting months
and unreadable pages. They preserve explicit source dashes and blanks as
unknowns. Supported source layouts are checked against their printed titles
or per-row reporting months. Unsupported layouts fail before output is written.

For schema-2 imports, table rows are extracted from the PDF's drawn grid.
Independent numeric text baselines must give the same row count and every
numeric cell must agree, including dashes and blanks. Page metadata records
those checks and accounts for table words. The original October 2026 import
used an independent count of month tokens for its 1,274 rows on 27 pages.
Its four archived files remain unchanged; the source was also successfully
parsed by the new extractor during the backfill audit.

Representative source rows were rendered and checked visually, and separately
extracted with pdfplumber to check a printed-total discrepancy, missing amounts
and missing identity fields. For example, January 2022's Fekari row prints an
amount total of 7,739,695 while its six printed amounts sum to 7,739,696. Both
values are retained, with the disagreement flagged.

The output validator independently checks CSV/JSON agreement, numeric types,
class sums, source-total discrepancies, monthly totals and known subtotals,
row counts, source PDF hashes and page numbers. It also checks every calendar
month in the requested interval and can protect prior files with a checksum
baseline.

Validation is strict by default: a missing report, unavailable source month
or recorded inventory error fails the check. Omitted `--start` and `--end`
bounds are inferred from `index.json`; explicit bounds remain available for
targeted checks. `npm run validate:traffic` runs this strict saved-data check,
and complete backfills must pass it before publication.

The scheduled workflow uses `--allow-missing` so an explicitly recorded IHMCL
outage or missing report can coexist with a successful NHAI register refresh.
This mode validates every existing monthly bundle, the coverage inventory
and the prior-file checksum baseline. It can return success for qualified
source gaps while retaining `needs_attention`, the missing-month list and
source errors in its result. It still fails on corrupt or partial bundles,
inconsistent inventory, numerical or CSV/JSON disagreements, changed baseline
files, and unclassified source errors. It does not turn incomplete coverage
into a claim of completeness.

A downloaded PDF with the same checksum and unit declaration leaves an
existing month's files untouched. With an individual report check, if its
original `source.pdf` archive is
missing, that same-checksum recheck restores the PDF without rewriting the
CSV, JSON or metadata. A conflicting archived PDF is never silently replaced.
A different PDF for an existing month is treated as a possible source revision
and requires an individual import with `--overwrite` after review; Git then
retains the previous version. Bulk `--missing` never overwrites history,
including when a newly downloaded source differs. To compare a revision before
replacing anything, use the individual `--source-url`/`--pdf` command with
`--output-dir /tmp/ihmcl-revision`. Rerun the coverage workflow after an accepted
revision so its inventory reflects the reviewed files.

In GitHub Actions, the bulk importer appends month coverage, imported and
unchanged counts, and reports requiring attention to the job's step summary.
Individual checks record the reporting month, row count, source link and
monetary-unit qualification. An unchanged-source check is identified as
unchanged; checking a file does not advance the reporting period or imply new
observations.

Run the parser and validation regression tests, followed by the full saved-data
check, with:

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
python scripts/validate-traffic.py --root data/traffic
```

For an isolated output without an index, supply an explicit interval, for
example `--start 2026-10 --end 2026-10`.

## Financial quality follow-up, November 29, 2026

The additional [source financial QA index](../data/asset-analytics/source-financial-quality.csv) tracks, for every imported month, the number of missing collection totals, known subtotal, total-versus-vehicle-class disagreements, original report URL and its stated amount unit. The [quality summary](../data/asset-analytics/data-quality-summary.json) aggregates exceptions and input checksums. Neither process edits original PDFs or historical CSV/JSON amounts; missing values remain unknown rather than zero. Raw IHMCL files retain unscaled amounts with original report label `unspecified`; **derived** financial QA and dashboard now use owner-confirmed INR and ₹ crore as separate analytical fields. Neither analysis changes source metadata or asserts the PDFs printed INR.
