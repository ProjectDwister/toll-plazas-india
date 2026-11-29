# Road asset, SPV and InvIT mapping

The asset pipeline connects imported IHMCL observations to corroborated plaza identities, researched road concessions and dated InvIT interests. Its outputs are in **[data/asset-analytics](../data/asset-analytics/README.md)**. Original monthly traffic files and archived plaza snapshots remain unchanged.

The compiled registry contains **119 distinct concession assets, 94 SPVs and seven InvITs**. These are the researched portfolios, not a complete inventory of every Indian road InvIT. An unmapped plaza is not thereby classified as non-InvIT. The generated [coverage report](../data/asset-analytics/coverage.json) records exact input versions and matching results for the 58 report months from January 2022 through October 2026.

## The four outputs

| Layer | Main files | What it establishes |
|---|---|---|
| Plaza identity crosswalk | [plaza-crosswalk.csv](../data/asset-analytics/plaza-crosswalk.csv), [plaza-month.csv](../data/asset-analytics/plaza-month.csv) | Links an IHMCL name/PIU/RO identity to corroborated NHAI records. Every source row remains traceable, including unresolved observations. |
| Asset, SPV and trust master | [asset-master.csv](../data/asset-analytics/asset-master.csv), [spv-master.csv](../data/asset-analytics/spv-master.csv), [invit-master.csv](../data/asset-analytics/invit-master.csv), [plaza-asset-links.csv](../data/asset-analytics/plaza-asset-links.csv) | Separates road concessions, legal SPVs and trusts, with canonical IDs, aliases, project modes and evidence. |
| Ownership and toll rights history | [ownership-periods.csv](../data/asset-analytics/ownership-periods.csv) | Records supported ownership periods, observation limits, toll commencement and actual handback. Corporate ownership and toll entitlement are assessed separately. |
| Monthly asset and InvIT series | [asset-month.csv](../data/asset-analytics/asset-month.csv), [invit-month.csv](../data/asset-analytics/invit-month.csv), [coverage.csv](../data/asset-analytics/coverage.csv) | Reports observed ETC activity, known subtotals, missing values and conditional complete totals. InvIT attribution requires verified toll rights throughout the month. |

The [analytical plaza register](../data/asset-analytics/plaza-register.csv) adds the broader asset associations to the captured register without replacing its archived snapshot. [asset-master.json](../data/asset-analytics/asset-master.json) retains the structured registry and evidence. [mapping-review.csv](../data/asset-analytics/mapping-review.csv) identifies unresolved source identities and portfolio plazas needing corroborated NHAI IDs; row-level attribution reasons remain in `plaza-month.csv`.

## Research coverage and observation dates

The research inputs are [IRB public/private portfolios](../config/research/irb-assets.json), [NHIT and Indus](../config/research/nhit-indus-assets.json), and [Cube, Oriental and Capital](../config/research/cube-oriental-capital-assets.json). The compiler combines them in [config/asset-registry.json](../config/asset-registry.json).

| Trust | Researched asset records associated with the trust | Latest supported observation relevant to attribution |
|---|---:|---|
| IRB InvIT Fund | 14 historical assets: 11 operating, including two HAM assets, and three completed concessions | The nine operating BOT assets are verified through **31 October 2026**. HAM and completed-concession SPVs retain separate earlier observation limits. |
| IRB Infrastructure Trust | 18 historical assets, including five transferred to IRB InvIT Fund | The 13 remaining operating toll SPVs are verified through **31 October 2026**. |
| National Highways Infra Trust | 28 road concessions | **30 September 2026**. Toll-concession effective dates are supported; they are not represented as independently proved legal SPV share-transfer dates. |
| Indus Infra Trust, formerly Bharat Highways InvIT | 18 HAM assets | Seventeen holdings are observed at **30 September 2026**; a subsequent completed acquisition is evidenced on **5 October 2026**. HAM is excluded from toll-income attribution. |
| Cube Highways Trust | 27 assets | **30 September 2026**. Proposed acquisitions without completed-transfer evidence remain outside owned-asset attribution. |
| Oriental InfraTrust | 7 assets | **30 September 2026**, supported for all seven assets by the operations report. Later ownership requires an additional dated observation. |
| Capital Infra Trust | 12 HAM assets | **30 September 2026**. Six proposed additional HAM acquisitions are not treated as completed holdings. |

These counts total 124 trust/asset associations because five IRB assets occur under both trusts at different dates. They retain one canonical record each in the **119-asset** master. One SPV can hold several road concessions, so the 94-SPV count is distinct from the asset count.

The IRB funds have explicitly verified complete **operating toll-asset universes for October 2026 only**: nine public-fund BOT assets and 13 private-trust toll SPVs. The supporting [public-fund disclosure](https://www.irbinvit.co.in/wp-content/uploads/2026/11/Update_of_IRB_InvIT-Toll-collection_Sd.pdf) and [private-trust disclosure](https://www.irbinfratrust.co.in/home/wp-content/uploads/2026/11/Update-Toll-Collection-October-2026-IRBIT_sd.pdf) were issued on 10 November 2026. Their completeness does not certify earlier portfolios or guarantee that every corresponding IHMCL row has been matched.

A report published in November with holdings measured at 30 September supports the September observation. Its publication date does not establish October ownership. Likewise, research retrieval dates and generated-file timestamps do not extend ownership evidence. An observation gap means later ownership is unverified; it does not establish a disposal or road closure.

## How plaza identities are accepted

IHMCL rows normally identify a plaza by **name, PIU and RO**, rather than NHAI ID. The pipeline preserves this source identity, assigns a deterministic `source_identity_id`, and retains each original row's `input_row_id`, source position, month and PDF checksum.

Automatic acceptance requires a normalized official plaza name plus corroboration of both administrative offices. Explicit official name variants and reviewed spelling equivalents are retained. Approved office spelling equivalents are in [plaza-identity-aliases.json](../config/plaza-identity-aliases.json). A substantive office transfer, changed name or historical identity correction requires a separately reviewed plaza-specific alias with evidence and applicable months. Date-scoped reviewed corrections are evaluated explicitly; fuzzy similarity alone never promotes a candidate into an accepted link.

The crosswalk preserves underlying `nhai_ids` alongside its `plaza_uid`. Distinct NHAI IDs are never merged automatically, even when the official code, normalized primary name and both offices match. A merge requires an explicit evidence-backed `verified_equivalent_ids` group in the [reviewed identity configuration](../config/plaza-identity-aliases.json); the current configuration contains no such groups. This preserves unresolved duplicate-ID cases such as Madapam, where matching labels do not resolve contradictory official records. Multiple source rows resolving to the same accepted physical plaza in one month are flagged and excluded from aggregation rather than arbitrarily selecting a row or adding both.

Road/SPV identification is a separate step. A named official portfolio or traffic-study inventory can be corroborated with NHAI road section, code, state and SPV details. A current contractor may be a collection agency or former concessionaire; that string does not establish historical ownership. Route similarities and third-party state records can produce review candidates without establishing accepted links. For example, the IRB evidence distinguishes Choryasi on Bharuch–Surat from Bhartana on Vadodara–Bharuch, and Dankuni on Palsit–Dankuni from Palsit on the separate Panagarh–Palsit road.

## Stable entities and dated interests

`asset_id` identifies a researched concession/economic interest, `spv_id` identifies a canonical legal SPV in the SPV master, and `invit_id` identifies the trust. Use explicit master relationships and `asset_ids` lists for joins; names and display aliases are not identifiers. A road can have a construction/annuity interest and a separate toll concession, so a shared corridor or plaza does not make those economic interests identical.

The fixed [SPV identity registry](../config/spv-identities.json) assigns each `spv_id` once and preserves it through future legal name changes. After reviewing evidence for a name change, update the existing record's canonical name and aliases while retaining its assigned ID. Do not regenerate IDs from renamed display labels or create a second SPV merely because its legal name has changed.

The two IRB trusts are separate entities. An asset transferred between them retains its asset ID and receives separate ownership periods. Indus/Bharat is the same trust across its name change and retains one InvIT ID. SPV aliases remain attached to the canonical record rather than becoming additional assets.

Ownership and toll-right starts are inclusive; fields ending in `_to_exclusive` exclude their end date. `verified_through` limits how far a supported observation can be used. An empty disposal date does not make the observation valid indefinitely. Unknown dates remain unknown. Agreement signatures, approvals, concession awards and incorporation dates are distinguished from completed investments and effective toll rights; pending offers are not completed holdings.

Monthly InvIT attribution requires:

1. An accepted, non-duplicate plaza identity and a supported plaza-to-asset association.
2. A verified InvIT interest and toll entitlement throughout the calendar month, within its observation limit.
3. No conflicting eligible toll-right assignment for that observation.

An acquisition, disposal, toll commencement or handback within a month produces a partial-month exclusion. **There is no day-count prorating.** Solapur–Yedeshi and CG Tollway moved to the public IRB fund on 30 September 2026: September's source amounts cannot be wholly assigned to either owner from monthly data, while October can be considered under the new owner's verified rights. The other three acquired BOT roads transferred effective 1 November 2025, allowing November to be considered as a full month. The dates are supported by the October disclosure's footnotes and underlying closing/annual-report evidence.

A SPV can remain owned after its road is handed back. Bharuch–Surat, Surat–Dahisar and MVR therefore retain corporate ownership records while their toll rights end at evidenced handbacks. Forecast concession expiries and unsupported extensions are not substituted for completed events. Material conflicts, including VM7's financial effective date versus closing chronology, remain visible in the evidence.

**HAM and annuity interests receive no InvIT toll-income allocation.** A proved physical plaza association can identify a road without establishing entitlement to its receipts. Project gross ETC activity is not multiplied by the trust's equity percentage or presented as a distribution to investors.

## Coverage, subtotals and complete totals

A row can have a resolved NHAI identity and researched asset association while lacking a valid full-month InvIT attribution. Coverage files distinguish these stages; `plaza-month.csv` records every row's attribution status. `asset-month.csv` can describe observed activity before acquisition; `invit-month.csv` applies the dated rights restriction.

- `transaction_count_known_subtotal` and `collection_amount_known_subtotal` add known values from qualifying matched rows. Inspect `matched_source_rows` and missing-total counts. A zero known subtotal with no matched rows is not a verified asset/fund zero.
- `matched_transaction_total` and `matched_collection_total` require the relevant total in every included row. They still describe only the matched scope.
- `complete_asset_*` fields additionally require an independently evidenced complete plaza inventory and observations for every expected eligible plaza. Inventory is not inferred by counting links found so far; recorded inventory periods also constrain applicability.
- `complete_portfolio_etc_*` fields additionally require an explicitly evidenced complete historical portfolio, complete qualifying assets and no unresolved ownership or partial-month boundary affecting that portfolio.

**An empty complete-total cell means unknown, not zero.** Coverage percentages measure resolved source rows, not the share of all Indian toll revenue captured. A listed asset may have no accepted IHMCL observations. Hyderabad ORR and Ganga retain unresolved plaza-ID coverage; ORR's dated annual report also reports 22 plazas while an undated project page reports 20, a discrepancy retained in the registry.

The 58 original vehicle-class report files retain unscaled source amounts with `amount_unit: "unspecified"` because the PDF headings do not explicitly label currency. **The project owner confirmed INR on 29 November 2026**; derived [InvIT-level](../data/asset-analytics/invit-month-inr.csv), [asset-level](../data/asset-analytics/asset-month-inr.csv) and [financial QA](../data/asset-analytics/source-financial-quality.csv) outputs now include exact ₹ and ₹ crore amounts (₹ crore = ₹ / 10,000,000). The rule and provenance are recorded in [analysis-currency.json](../config/analysis-currency.json), without changing the original reports. This does not substitute audited company revenue, fill missing collection values, or combine separate annual-pass/MLFF series. ETC transactions are not unique vehicles or PCUs; ETC collections are not all-mode toll income, audited revenue, profit or distributable cash flow. See [traffic/revenue documentation](traffic-revenue.md) for details.

## Rebuild and validate

With the plaza register and monthly bundles already present, run from the repository root:

```bash
python scripts/compile-asset-registry.py
python scripts/build-asset-analytics.py
python scripts/validate-asset-analytics.py
```

The compiler consolidates research into `config/asset-registry.json`. The builder reads that registry, the published plaza register, reviewed alias configuration and saved ETC bundles, then writes derived files under `data/asset-analytics`. The validator independently reconciles source rows and totals, entity references, dated attribution, exclusions and coverage, and writes [validation.json](../data/asset-analytics/validation.json). Successful validation does not mean every mapping or portfolio is complete: the completeness fields and review queues preserve those limits.

The builder and validator accept `--register <path>` for an explicit projection of the captured official register; use the same input for both. Coverage metadata records register provenance, the compiled registry checksum and source PDF checksums. These commands do not fetch revised reports or rewrite the raw traffic archive.

To extend coverage, add primary evidence in `config/research/`: legal SPV and asset identities, completed/effective ownership, toll rights, observation bounds, independent expected plaza counts and specific plaza links. Preserve the URL, title, document/reporting date, PDF page where available, and fact each source establishes. Resolve name/office changes through reviewed identity evidence, then rebuild and validate. Extend `verified_through` and complete-portfolio periods only when additional dated evidence supports them.

## Earlier snapshot seed mappings

[config/asset-mappings.csv](../config/asset-mappings.csv) remains the original seven-plaza, four-asset IRB seed used by the snapshot collector. Its expected-code/contractor checks and 180-day review rule concern those snapshot annotations. A mismatch or stale seed leaves the legacy ownership fields blank pending review.

Archived snapshots retain annotations available when created; the earlier 29 November 2026 snapshot therefore still contains seven seed mappings. The broader analytical register, crosswalk and dated series above are separate derived outputs. Neither that earlier seven-row view nor a current contractor match should overwrite the research registry or backfill ownership across all 58 months.

## November 29, 2026: NETC reconciliation and priority queue

The [NPCI NETC December 2024 plaza master](https://www.npci.org.in/PDF/netc/Plaza-Master-December-2024.pdf) provides a separate plaza-code namespace that cannot be substituted for NHAI IDs. A [six-plaza primary evidence sidecar](../config/research/netc-plaza-identities.json) records the code, category, confidence limits and next source required.

- **N.A.M. Expressway's Madugulapally (550023), Thummalacheruvu (552001), and Elchuru (552002)** are NPCI-classified **state-highway** NETC plazas. An NHAI ID is not required for their physical identity. Their inclusion in the national IHMCL VC-wise monthly series has not been proved; they are not silently attributed monthly observations.
- **Oriental's Nagpur Bypass Check (NBP), NETC 24003,** is corroborated as current **NHAI 1119**, already accepted across the IHMCL identity crosswalk; the researched ONBCPL asset now includes that link. This new association is distinct from its historical ownership proof.
- **KKBP, NETC 24002,** is currently named Kamptee Kanhan Bypass Check in the NPCI list but the official NHAI snapshot associates code 24002 with a Khumari record (NHAI 160). Oriental's published valuation treats KKBP and Khumari as distinct TP locations. Do not collapse the two into a single historical identity or count both without a dated official reconciliation.
- **Madapam, NETC 352030,** is a national-highway plaza with conflicting NHAI candidate IDs **196 and 627**. Resolve with direct official evidence rather than selecting one ID automatically.

The generated [priority-review.csv](../data/asset-analytics/priority-review.csv) ranks unresolved identities by researched asset relevance and monthly persistence; it does **not** automatically accept a proposed match. Historical ownership observation bounds remain unchanged until a dated holding/concession document establishes the later month. [Source financial QA](../data/asset-analytics/source-financial-quality.csv) retains incomplete amounts and disagreements without imputing values. [The dashboard](../dashboard/index.html) shows qualified matching trends, not audited revenue or complete historical portfolio income.
