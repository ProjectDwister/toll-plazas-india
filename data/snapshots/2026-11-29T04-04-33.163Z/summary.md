# Toll plaza data update

Snapshot: **2026-11-29T04:04:33.163Z**

Records: **1707** · Fresh official checks: **1240** · Evidence-backed InvIT mappings: **7**

| Check | Result |
|---|---:|
| Car single-journey rates present | 1352 / 1707 |
| Map coordinates present | 1705 / 1707 |
| Official detail requests failed | 0 |
| Plazas with numeric tariff changes | 359 |
| New plaza records | 33 |
| Rate values becoming unavailable | 14 |

Compared with: `01-11-2026/current-source.json`.

## Data qualifications

- 467 records were not freshly checked against the official NHAI detail API in this run.
- 467 records have retrieval/legacy processing timestamps older than 45 days; these are not publisher update dates.
- 355 records have no car single-journey rate. Missing values are not zero tolls.
- 1 source values were rejected by the official collector; see source_warnings for the affected plazas and fields.
- The official API does not provide a publisher last-updated timestamp, PCU traffic, cumulative revenue or project cost.

## Tariff changes

Rates below compare available numeric values only. A newly available rate is reported separately; a blank is never treated as zero. Differences are between saved source values and do not establish the month in which a rate was revised. The first direct-source run compares with July-dated upstream records saved in November 2026.

| Plaza | Previous car rate (INR) | Current car rate (INR) | Change |
|---|---:|---:|---:|
| L and T Krishnagiri Thopur (Palayam) Toll Plaza | 120 | 160 | 33.33% |
| Rasampalayam | 55 | 80 | 45.45% |
| Nemili (Sriperumbudur) | 60 | 50 | -16.67% |
| Boothakudi | 105 | 110 | 4.76% |
| Chittampatti | 110 | 115 | 4.55% |
| Mundiyar Toll Plaza | 110 | 115 | 4.55% |
| Ramnagar Toll Plaza | 105 | 110 | 4.76% |
| Eliyarpathi | 115 | 120 | 4.35% |
| Jajau (Old Baretha) | 90 | 95 | 5.56% |
| Vaiguntham | 75 | 80 | 6.67% |
| Vijayamangalam Toll Plaza | 65 | 75 | 15.38% |
| Krishnagiri | 90 | 95 | 5.56% |
| Vikravandi(Villupuram) | 105 | 110 | 4.76% |
| Valavanthankottai | 90 | 95 | 5.56% |
| Pudukottai (Vagaikulam) | 80 | 85 | 6.25% |
| Khalghat Toll Plaza | 70 | 100 | 42.86% |
| Kishangarh (Badgaon) | 55 | 60 | 9.09% |
| Ghoti | 140 | 70 | -50% |
| Chandwad | 170 | 95 | -44.12% |
| Panipat Elevated | 40 | 45 | 12.5% |
| Gharaunda (Karnal) | 190 | 200 | 5.26% |
| Ghaggar (Sambhu) | 120 | 125 | 4.17% |
| Karanja (Ghadge) | 45 | 70 | 55.56% |
| Gurapalli | 105 | 110 | 4.76% |
| Thikariya (Jaipur) | 95 | 100 | 5.26% |

See `changes.csv` and `changes.json` for all vehicle classes, added/missing rates and metadata changes.

## Files

- `tolls-with-metadata.csv` — spreadsheet-ready plaza register with source and mapping columns.
- `tolls-with-metadata.json` and `tolls-basic.json` — structured register.
- `tolls-with-metadata.geojson` — coordinates and the same record properties.
- `current-source.json` — inputs retained for reproducibility.
- `metadata.json` — collection status and source endpoints.
- `quality.json` — coverage, provenance, warnings and invalid values.

This register does not convert IHMCL ETC transactions into PCU traffic or use monthly FASTag collections as cumulative toll revenue.
