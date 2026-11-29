# Official monthly ETC traffic and collections

`scripts/import-ihmcl.py` imports the vehicle-class monthly ETC FASTag reports
linked on [IHMCL's official report page](https://ihmcl.co.in/etc-transaction-reports/).
This is a separate dataset from the plaza/tariff register: reporting months,
metrics and source identities must remain explicit.

## Run

Use Python 3.10 or later. The PDF parser is an optional dependency; it is not
needed for the Node.js toll-register pipeline.

```bash
python -m pip install 'pdfplumber>=0.11,<0.12'
python scripts/import-ihmcl.py --latest --output-root data/traffic
```

`--latest` reads actual links from the **VC Wise Monthly ETC FASTag Report**
section. It ignores the separate annual-pass and MLFF reports, determines the
reporting month from the linked filename, then checks every PDF row against
that month. It does not construct or probe guessed future URLs.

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

## Outputs

Each report is stored under `data/traffic/YYYY-MM/`:

| File | Contents |
| --- | --- |
| `etc-traffic.csv` | One row per reported plaza, PIU and regional office, with six vehicle classes, totals, reporting month, units, source page and source URL. |
| `etc-traffic.json` | The same records with source metadata; exact text labels are preserved apart from PDF line-wrap whitespace. |
| `source-metadata.json` | Original PDF SHA-256, import/download timestamps, month, page and row counts, totals, unit evidence and interpretation warnings. |
| `source.pdf` | The original downloaded report, preserved byte for byte so the import can be reproduced. |

The six source vehicle classes are `CAR_JEEP`, `LCV`, `BUS_TRUCK`, `3_AXLE`,
`4-6_AXLE` and `OSV`. Numeric fields use the suffixes
`_etc_transaction_count` and `_collection_amount_reported`. Amounts are decimal
strings in JSON to preserve precision; CSV values remain numeric text. The
`total_*` columns are sums of the six reported classes for that row, not extra
source observations.

No approximate name matching is performed. Two similarly named plazas can be
different assets; a name in this PDF is not automatically assigned an NHAI ID,
operator, road asset or InvIT. Use an independently verified mapping and keep
the reported name, PIU, RO and reporting month for traceability.

## Units and financial interpretation

The October 2026 PDF's columns say `*_CNT` and `*_AMT`, without explicitly
labelling the monetary scale. The importer therefore records
`amount_unit: "unspecified"` and preserves all amounts **without scaling**.
It does not infer rupees from the magnitudes or apply the crore unit from the
different aggregate table on the report landing page.

If an independent primary source confirms that a particular report uses INR,
an operator can supply `--amount-unit INR --unit-source-url https://...`.
This declaration and its evidence URL are recorded; the importer does not
claim to verify that evidence automatically. No conversion or scale factor is
applied. Existing output requires `--overwrite` to change this declaration.

### Unit review: 29 November 2026

**Working interpretation: the raw amounts are Indian rupees (INR). This is
corroborated by IHMCL's historical reporting convention, but the October 2026
vehicle-class PDF does not explicitly confirm its scale.**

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

The imported files therefore retain `amount_unit: "unspecified"` and the
original amounts. Any calculation using the working INR interpretation must
be identified as provisional; conversion to crore is
`raw_amount / 10,000,000`. This review does not label the October dataset, or
future reports, as having a verified monetary unit.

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

The importer rejects missing numeric values, shifted headers, unexpected
column counts, fractional/negative transaction counts, duplicate
month/name/PIU/RO rows, mixed reporting months and unreadable pages. Blank
cells are never converted into zero. Per-page extracted row counts must match
an independent count of month tokens in the PDF text, helping detect silently
dropped table rows. Unsupported layouts fail before output is written.

A downloaded PDF with the same checksum and unit declaration leaves an
existing month's files untouched. If its original `source.pdf` archive is
missing, that same-checksum recheck restores the PDF without rewriting the
CSV, JSON or metadata. A conflicting archived PDF is never silently replaced.
A different PDF for an existing month is
treated as a possible source revision and requires `--overwrite` after review;
Git then retains the previous version. To compare a revision before replacing
anything, use `--output-dir /tmp/ihmcl-revision`.

In GitHub Actions, the importer appends the import/check status, reporting
month, row count, source link and monetary-unit qualification to the job's
step summary. An unchanged-source check is identified as unchanged; checking
a file does not advance the reporting period or imply new observations.

## Verified example in this repository

The [October 2026 report](https://ihmcl.co.in/wp-content/uploads/2026/11/VC-wise-ETC-Data-Oct-2026.pdf)
was downloaded and imported in this change. It contains **1,274 plaza rows on
27 pages**, each with six count/amount pairs. All table rows passed the
per-page text coverage check. Page 1 was rendered and visually checked against
the extracted headers and first records. The records are stored in
`data/traffic/2026-10/`; the original report's checksum is in their metadata.

Run the focused parser tests with:

```bash
python -m unittest discover -s tests -p 'test_ihmcl.py' -v
```
