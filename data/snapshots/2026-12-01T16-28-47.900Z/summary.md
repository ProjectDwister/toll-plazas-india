# Toll plaza data update

Snapshot: **2026-12-01T16:28:47.900Z**

Records: **1708** · Fresh official checks: **1241** · Evidence-backed InvIT mappings: **5**

| Check | Result |
|---|---:|
| Car single-journey rates present | 1353 / 1708 |
| Map coordinates present | 1705 / 1708 |
| Official detail requests failed | 0 |
| Plazas with numeric tariff changes | 3 |
| New plaza records | 1 |
| Rate values becoming unavailable | 0 |

Compared with: `snapshots/2026-11-29T04-04-33.163Z/current-source.json`.

## Data qualifications

- 467 records were not freshly checked against the official NHAI detail API in this run.
- 467 records have retrieval/legacy processing timestamps older than 45 days; these are not publisher update dates.
- 355 records have no car single-journey rate. Missing values are not zero tolls.
- 2 asset mappings need review because the plaza code/contractor changed, the plaza is absent from the official master, or evidence is older than 180 days; ownership fields have been left blank.
- 3 source values were rejected by the official collector; see source_warnings for the affected plazas and fields.
- The official API does not provide a publisher last-updated timestamp, PCU traffic, cumulative revenue or project cost.

## Tariff changes

Rates below compare available numeric values only. A newly available rate is reported separately; a blank is never treated as zero. Differences are between saved source values and do not establish the month in which a rate was revised. The first direct-source run compares with July-dated upstream records saved in November 2026.

| Plaza | Previous car rate (INR) | Current car rate (INR) | Change |
|---|---:|---:|---:|
| Velanchettiyur | 115 | 140 | 21.74% |
| Bandalo (Manguli )Toll Plaza | 150 | 155 | 3.33% |
| Sergarh | 100 | 105 | 5% |

See `changes.csv` and `changes.json` for all vehicle classes, added/missing rates and metadata changes.

## Files

- `tolls-with-metadata.csv` — spreadsheet-ready plaza register with source and mapping columns.
- `tolls-with-metadata.json` and `tolls-basic.json` — structured register.
- `tolls-with-metadata.geojson` — coordinates and the same record properties.
- `current-source.json` — inputs retained for reproducibility.
- `metadata.json` — collection status and source endpoints.
- `quality.json` — coverage, provenance, warnings and invalid values.

This register does not convert IHMCL ETC transactions into PCU traffic or use monthly FASTag collections as cumulative toll revenue.
