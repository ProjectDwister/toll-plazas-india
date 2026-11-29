# Asset and InvIT traffic history

Reporting period: **2022-01–2026-10**. Registry evidence checked through **2026-11-29**.

| Measure | Count |
| --- | ---: |
| Source plaza-month rows | 57,440 |
| Rows linked to a corroborated NHAI identity | 32,372 |
| Rows linked to a researched concession asset | 7,106 |
| Rows attributed to verified full-month InvIT toll rights | 4,551 |
| Concession assets / SPVs / InvITs | 119 / 94 / 7 |

## Data

- [Asset master](asset-master.csv), [SPV master](spv-master.csv), [InvIT master](invit-master.csv)
- [Dated ownership and toll rights](ownership-periods.csv)
- [Plaza register with researched asset associations](plaza-register.csv)
- [Plaza identity crosswalk](plaza-crosswalk.csv), [plaza-to-asset evidence](plaza-asset-links.csv)
- [All enriched source rows](plaza-month.csv)
- [Asset monthly observations](asset-month.csv), [InvIT monthly attribution](invit-month.csv)
- [Asset monthly figures in INR and ₹ crore](asset-month-inr.csv), [InvIT monthly figures in INR and ₹ crore](invit-month-inr.csv)
- [Independent INR conversion audit](currency-validation.json)
- [Monthly coverage](coverage.csv), [unresolved mapping review](mapping-review.csv)
- [Full registry and evidence](asset-master.json), [validation](validation.json)

## Interpretation

Original source records retain `amount_unit: unspecified` because the PDF headings do not state the currency. For **analysis**, the repository owner has confirmed that 1 source amount unit = ₹1 (INR). The new INR companion exports include unrounded rupee and ₹ crore columns, calculated using exact decimal arithmetic (₹1 crore = ₹1,00,00,000). This distinction and its provenance are recorded in [analysis-currency.json](../../config/analysis-currency.json). ETC figures are not audited revenue, all-mode toll income, distributable cash flow or equity-share allocations.

Known subtotals include only accepted source rows. Complete asset totals require an evidenced complete plaza inventory, every expected plaza observed and no missing source totals. Complete portfolio totals additionally require an evidenced complete historical portfolio. Empty complete-total cells mean unknown, not zero.

InvIT attribution requires a verified owner and toll entitlement throughout the whole calendar month. Acquisition, disposal and concession-expiry months are not prorated. HAM and annuity interests receive no toll-income allocation. An asset's observed traffic can exist before an InvIT acquired it.

Exact source names must be corroborated by PIU and RO. Reviewed aliases retain explicit evidence and applicability periods. Ambiguous identities, duplicate plaza-months, conflicting toll rights and ownership gaps are listed for review and excluded from InvIT totals.

End dates in ownership-periods.csv are exclusive. Current ownership is never projected backward before its supported start. Trust name changes use one stable InvIT ID.

See [methodology and limitations](../../docs/asset-mapping.md) for research scope and maintenance.
