# India Toll Intelligence — hosted dashboard suite

This repository contains a static, interactive, **source-qualified** dashboard at [dashboard/](../dashboard/). The publishing workflow packages only its curated HTML, CSS, JavaScript and ten JSON bundles.

## Pages site

When GitHub Pages is enabled, the project-site address is:

**https://projectdwister.github.io/toll-plazas-india/**

This is the expected conventional address, not proof that hosting is currently active.

**One-time repository setup (owner action):** Open [Settings → Pages](https://github.com/ProjectDwister/toll-plazas-india/settings/pages). Under **Build and deployment**, set **Source: GitHub Actions**. Then rerun [Publish Toll Intelligence on GitHub Pages](https://github.com/ProjectDwister/toll-plazas-india/actions/workflows/deploy-pages.yml) from the Actions tab (or push to main). Standard \`GITHUB_TOKEN\` cannot enable an unconfigured Pages site through \`actions/configure-pages@v5\` on its own. GitHub Pages on a **private repository** also requires an eligible GitHub plan. Do **not** change repository visibility without the owner's explicit decision.

**Visibility:** A conventional GitHub Pages site is typically publicly viewable even when its source repository is private. This workflow publishes **only curated derived dashboard JSON**—not the repository's original PDFs, original CSVs, source ZIP archives, tokens or all research evidence. Do not put confidential information in the public bundles. A restricted-visibility Pages site requires the appropriate Enterprise organization configuration.

## Ten connected dashboards

| Section | Purpose | Source / qualification |
| --- | --- | --- |
| National overview | 58-month ETC transaction and collections series, monthly completeness, latest trust comparison | \`source-financial-quality.csv\`, \`coverage.csv\`; total is only complete when no source collection cells are missing |
| Performance lab | National complete-source MoM/YoY, same-NHAI-plaza trust/asset comparisons, changing panel coverage, ₹ per ETC transaction, collection seasonality | `performance.json`; comparisons require matching verified owner/asset and both amount + transaction observations |
| Toll Collection Alerts | Strictly > ±10% source collection changes, with YoY/MoM, direction, entity and source-status filters | `alerts.json`; accepted plaza comparisons, verified like-for-like assets/trusts, complete reported national months |
| InvIT benchmarking | Peer scorecard for comparable plaza cohorts, transaction changes and ₹ per ETC transaction | `performance.json` and `invits.json`; changing panel coverage is shown |
| Vehicle-class analysis | Six source vehicle classes across national, trust, asset and state panels | `vehicles.json`; missing class values remain incomplete |
| State geography | Known collections by NHAI-registered state/UT and historical state-level charts | `geography.json`; approximate state reference pins, NOT plaza GPS |
| InvIT portfolios | Seven researched trusts, dated toll-right scope and complete-versus-partial collection history | \`invit-month-inr.csv\`; HAM/annuity toll income excluded |
| Road assets | 119 researched concession assets, project modes, historical trust association, source-qualified road activity | \`asset-month-inr.csv\`; physical traffic before InvIT acquisition is not trust revenue |
| Toll plazas | Search accepted NHAI identities by name, NHAI ID, NETC code and state, monthly histories, attribution statuses | \`plaza-month.csv\` and \`plaza-register.csv\`; unresolved and duplicate rows are excluded |
| Data quality | Source missing amounts, total-class differences, ownership observation gaps, prioritized mapping-review queue and NETC/NHAI distinctions | Independent QA outputs; missing values never zero-filled |

The currency has been explicitly confirmed by the repository owner on 29 November 2026 as **INR**, and displayed collections are **₹ crore = source INR / 10,000,000**. The raw source PDF headings do not print a currency; \`amount_unit: unspecified\` remains on the original imported files. A matched subtotal is not audited company revenue or a complete portfolio total.

## Rebuild and test locally

Run from repository root after installing dependencies required by the existing IHMCL/asset analytical pipeline:

\`\`\`bash
python scripts/compile-asset-registry.py
python scripts/build-asset-analytics.py
python scripts/validate-asset-analytics.py
python scripts/build-quality-dashboard.py
python scripts/validate-analysis-currency.py
python scripts/build-dashboard-site.py
python scripts/validate-dashboard-site.py
python scripts/build-performance-analytics.py
python scripts/validate-performance-analytics.py
python scripts/build-monitor-analytics.py
python scripts/validate-monitor-analytics.py
node --check dashboard/app.js
node --check dashboard/alerts.js
node --check dashboard/benchmark.js
node --check dashboard/vehicles.js
node --check dashboard/geography.js
node --check dashboard/performance.js
python -m http.server 8000
\`\`\`

Open **http://localhost:8000/dashboard/**, not the \`file://\` URL. JSON is loaded with relative paths, so the same app works from the repository folder locally and as a Pages project site.

The site generator writes these **curated** files to \`dashboard/data/\`:

- \`overview.json\`: national monthly ETC and completeness, unit provenance and source input checksums
- \`invits.json\`: monthly trust observations and validated complete totals
- \`assets.json\`: researched road/SPV identity and monthly observations
- \`plazas.json\`: *accepted and non-duplicate* physical plaza identities and monthly figures (loads only when visiting Toll plazas)
- \`quality.json\`: exceptions, ownership gaps and review queue (loads only when visiting Data quality)

\`dashboard/data.json\` is retained for backwards compatibility but is **not included** in the Pages artifact. That older file is not an additional exported source of truth.

## Freshness and automatic notifications

The site now publishes an independently validated **`freshness.json`** bundle and a persistent browser-side freshness banner. It tracks the source check date, expected previous IHMCL reporting month and any import delay. Monthly import on the 1st is supplemented by retries on the **5th, 10th, 15th, 20th, 25th and 28th**. A separate post-run monitor creates one issue per newly imported report with significant ±10% collection movements, plus persistent overdue/failure issues that automatically close when recovered. Optional direct SMTP email requires repository secrets; otherwise enable **GitHub issue notifications by email** in account settings. See [automated-monitoring.md](automated-monitoring.md).

## Automatic refresh

1. The existing scheduled \`.github/workflows/main.yml\` updates official NHAI and IHMCL source data, validates imported bundles, rebuilds InvIT analytics, produces the INR / crore exports and regenerates the curated static-site JSON. It commits only checked outputs.
2. A separate \`publish-site\` job in the same monthly workflow calls \`.github/workflows/deploy-pages.yml\` using a fresh checkout of \`main\`. This explicit call is important: **a push made by \`GITHUB_TOKEN\` does not trigger a second \`push\` workflow**.
3. Commits by a human to \`dashboard/**\` or \`data/asset-analytics/**\` on \`main\` also trigger the Pages workflow. It validates the static dataset independently before publishing the exact curated assets.

GitHub Pages must be configured once under repository Settings; a failed deploy before enablement does not imply the source-data imports failed. Publishing can be retried independently from Actions after enabling Pages. Never treat blank complete totals as zero or infer InvIT ownership beyond the dated verification limit.

## Data integrity and interpretation

- Original monthly reports, imported amounts and their SHA-256 checksums are **not modified** by the dashboard.
- Crosswalk acceptance and ownership eligibility are inherited from the validated mapping engine; the site never makes extra fuzzy plaza matches or overrides current owner proof.
- All public data files are reconciled to independently validated source CSVs by \`scripts/validate-dashboard-site.py\`, including every displayed source-month, InvIT-month, asset-month and accepted plaza-month figure.
- Currency conversion uses exact Decimal arithmetic in the source pipeline and the public dashboard reads the checked values.
- Source transaction counts are ETC/FASTag transactions, not unique vehicles or PCUs.
- Only complete-total fields are eligible for “complete” badges. Unknown is not zero.

## Performance analytics rules (November 2026)

The [Performance lab](https://projectdwister.github.io/toll-plazas-india/#performance) distinguishes national **reported network** growth from like-for-like **verified plaza panels**. National collection growth requires a complete collection total in both calendar months; its changing source row count is shown, so it is **not** a constant-plaza index. Paired InvIT and asset comparisons use the intersection of corroborated NHAI plaza identities, source amounts and ETC transaction counts in both months, with full-month toll rights verified to the **same trust and underlying asset** on both sides. Missing values and transferred toll rights never become zero or enter operational growth. A paired subset is labelled partial even if it has a positive growth rate; a complete panel is complete among *eligible linked plazas*, not necessarily the entire portfolio. ₹ per transaction is a derived ETC average, **not** a posted toll tariff. An independent [performance validator](../scripts/validate-performance-analytics.py) checks every comparison against the original source-row records.

Share links with an entity ID in the fragment, such as `#invits?id=irb-invit-fund`, to reopen the selected entity. The Performance lab's downloaded CSV retains the panel size and comparison status.

## Automated collection exception monitor and additional data products

[Toll Collection Alerts](https://projectdwister.github.io/toll-plazas-india/#alerts) defaults to YoY and flags **strictly greater than 10%** deviation of collections in both directions; monthly comparison is also selectable. It checks the same accepted physical plaza identity across periods, or the same verified InvIT/concession like-for-like source panel. National alerts use complete reported-source months but represent a changing network. Unknown source amounts or non-positive baselines never generate artificial growth rates. See [the detailed rulebook](toll-alerts-methodology.md).

Three additional curated JSON bundles are auto-generated and independently audited: `alerts.json`, `vehicles.json`, `geography.json`. The first contains all historical flags and exception counts; the second contains six original IHMCL vehicle classes and qualified slices; the third contains state/UT matched observation totals. Original source files and historical ownership records remain unchanged. The state map uses **approximate state reference anchors, NOT GPS coordinates of individual toll plazas**. Tiles are served via OpenStreetMap with credit; when blocked, the state data directory remains accessible.

The hosted [benchmark](https://projectdwister.github.io/toll-plazas-india/#benchmark), [vehicle-class](https://projectdwister.github.io/toll-plazas-india/#vehicles), and [state geography](https://projectdwister.github.io/toll-plazas-india/#geography) views add transparent comparisons and filters. The site remains public and automatically updated through the same repo's monthly pipeline.
