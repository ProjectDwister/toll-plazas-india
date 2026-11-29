# Road asset and InvIT mappings

`config/asset-mappings.csv` is a manually verified registry. There is no inferred ownership from a fuzzy name match. Records without evidence remain unmapped.

## Seed evidence, checked 29 November 2026

The [IRB InvIT Fund project portfolio](https://www.irbinvit.co.in/projects/), dated 13 October 2026, lists these four assets under **Operational Concessions**. Live NHAI detail responses on 29 November 2026 corroborated the plaza IDs, codes, stretches and concessionaire SPVs below.

| NHAI ID | Plaza | Asset | Code |
|---|---|---|---|
| 223 | Guilalu Toll Plaza | Tumkur–Chitradurga | 17002 |
| 224 | Karjeevanhally Toll Plaza | Tumkur–Chitradurga | 17001 |
| 50 | Nandgaon Peth | Talegaon–Amravati | 23001 |
| 302 | Ladpalwan | Pathankot–Amritsar | 30001 |
| 303 | Waryam Nangal | Pathankot–Amritsar | 30002 |
| 150 | Barkheda (Chandlai) | Jaipur–Deoli | 31001 |
| 151 | Sonwa (Sonva) | Jaipur–Deoli | 31002 |

NHAI corroboration endpoint: POST `https://rajmargyatra.nhai.gov.in/nhai/api/getTollplazaDetails` with body `{"tollplaza_id":223}` (substitute each ID). The captured source records retain the relevant names, codes, contractors and retrieval timestamps.

These mappings refer to **IRB InvIT Fund**, the public trust. They do not imply ownership by the separate IRB Infrastructure Trust. Ownership is recorded as of the verification date and can change.

The current IRB InvIT portfolio categorises Bharuch–Surat, Surat–Dahisar and Omalur–Salem–Namakkal as completed concessions. Historical contractor names alone are insufficient to map them as current operating assets.

## Adding and maintaining evidence

Add source, toll-plaza ID, asset, InvIT, expected plaza code, expected contractor, official HTTPS evidence URL and verification date. Check an official portfolio/disclosure and the matching road stretch/SPV before adding a row. The data refresh compares the expected code and contractor with the new source. A mismatch, absence from the current official master, or evidence older than 180 days marks `mapping_status=needs_review` and leaves ownership blank. Minor punctuation/case differences are ignored. This check does not prove unchanged ownership: recheck dated evidence before investment analysis.

Monthly IHMCL reports identify plazas by name, PIU and RO rather than NHAI ID. They are stored as a separate dataset. No automatic name-only join is performed.
