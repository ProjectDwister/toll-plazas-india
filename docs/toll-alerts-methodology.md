# Toll Collection Alerts: strict ±10% screening and data interpretation

The [Toll Collection Alerts dashboard](https://projectdwister.github.io/toll-plazas-india/#alerts) flags a toll collection **deviation greater than 10% in either direction** (positive or negative). **Exactly +10.0% or -10.0% is not flagged.**

## Calculation

For an observed current month and a comparator month:

\`\`\`text
Change (%) = 100 × (reported current month ETC collection / reported comparator month ETC collection − 1)
Collection change (₹ crore) = (current INR − comparator INR) ÷ 10,000,000
\`\`\`

- **YoY (default):** compares a plaza/entity against the same calendar month one year earlier.
- **MoM:** compares the immediately preceding month. Month length, seasonality, annual-pass initiatives and holiday timing can produce large changes; **flag ≠ diversion evidence**.
- Require a strictly **positive** prior collection and known collection amounts in both months. Missing, zero or negative earlier values do not produce percentages. A valid current source value of zero can be a real -100% change.
- Source amount unit is owner-confirmed **INR**. Original source reports and their amount units remain unmodified.
- The dashboard allows higher screening cutoffs (>15%, >20%, >30%, >50%) without changing the published >10% source ledger.

## Three different evidential scopes

1. **Physical plaza alert**: A single, non-duplicate NHAI identity accepted for both calendar months. The source amount is compared even when the concession owner is unknown or changed. Such records are labelled **Physical plaza only**; trust ownership is **not** imputed. When both months carry the exact same full-month trust and asset entitlement, the alert is labelled **Verified same-owner rights**.
2. **Provisional IHMCL source-identity alert**: At least one month has no verified NHAI physical plaza identity, but the exact normalized IHMCL *reported plaza name + PIU + RO* identifier appears **once in each period**. The same source label across time is not proof that a physical plaza was unchanged. Such flags are marked **Provisional IHMCL name / PIU / RO** and never assigned an InvIT or asset. Duplicate source labels within either month are excluded from these comparisons. Provisional flags allow monitoring of previously unmatched source data while preserving the mapping review requirement.
3. **Road asset or InvIT alert**: Comes directly from the independently checked **like-for-like performance engine**. Only the same accepted physical toll plaza, identical researched concession asset and identical legal InvIT with verified *full-month toll collection rights in both periods* enter the denominator; the panel must have both amount and transaction count available in both months. A result on a strict subset is labelled **partial matched panel**, with the paired-plaza count; it is not a total-portfolio collection change.
4. **National ETC alert**: Compares **complete** reported IHMCL monthly network collection totals. Because the reporting plaza universe may change, this is **reported-network movement**, not constant-plaza growth.

**Never rank a partial panel as complete revenue.** A reported ±10% threshold is a preliminary screening rule, not a statistically established anomaly, tariff-adjusted growth rate or causal diagnosis.

## Source exclusions and investigations

The [alert ledger](../dashboard/data/alerts.json) stores all historical >10% alerts from both horizons; the dashboard defaults to the latest monthly report and YoY view. [Excluded-comparison counts](../dashboard/data/alerts.json) explain missing physical baselines, incomplete amount cells and nonpositive reference amounts. Unverified monthly InvIT ownership is not treated as an observed zero.

Use the **Investigate →** link to inspect accepted plaza, road-asset or trust history. For unusual movements, verify source PDFs and investigate:

- Toll tariff revisions / toll-per-vehicle trends (and class mix)
- Seasonal holidays, available trading days, monsoons, traffic restrictions or closure
- Route diversions, new competing roads, construction and bypass openings
- Legal toll-right changes, transactions that are not equivalent to distinct vehicles
- Source gaps, split records and identity aliases

The dashboard is **not** an email/SMS alerting service. It refreshes whenever the repository's monthly import successfully generates and publishes checked data.

## Independent validation

\`scripts/build-monitor-analytics.py\` regenerates the alerts from the original imported monthly source records plus independently accepted plaza identities and full-month toll rights. \`scripts/validate-monitor-analytics.py\` separately recomputes **every flagged plaza/source comparator** and validates each higher-level alert against \`performance.json\`. Exact threshold comparisons and source amounts are checked with Python \`Decimal\`; missing and duplicate observations are never zero-filled or double counted.

## Geographic and vehicle-class additions

The [vehicle-class dashboard](https://projectdwister.github.io/toll-plazas-india/#vehicles) follows the six IHMCL PDF classes: car/jeep, LCV, bus/truck, 3-axle, 4–6-axle and oversized. Class-specific amount/count missingness is reported independently of the PDF grand totals, which occasionally differ from vehicle-class sums. Source class totals can be known subtotals rather than complete totals.

The [state geography dashboard](https://projectdwister.github.io/toll-plazas-india/#geography) groups only accepted, nonduplicate NHAI source rows by the **state/UT field of the official NHAI master**. Unresolved national source rows are outside the geographic total. The display map uses **approximate state/UT reference markers**, not actual toll-plaza GPS coordinates; no individual plaza location is inferred. An interactive map may depend on OpenStreetMap tiles and Leaflet assets; the state directory, numeric totals and historical charts still work without tile access.
