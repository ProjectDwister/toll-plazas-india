# Automatic source retries, freshness monitoring, and email alerts

This repository automatically imports new monthly IHMCL FASTag reports, rebuilds all 10 curated dashboards and republishes GitHub Pages. The monitoring additions make late reporting, pipeline failures and collection exceptions visible without manually browsing GitHub Actions.

## Schedule and expected delivery

- **First attempt:** on the 1st of the month, cron \`30 0 1 * *\` = nominally **06:00 IST**.
- **Automatic retries:** the **5th, 10th, 15th, 20th, 25th and 28th**, cron \`45 1 5,10,15,20,25,28 * *\` = nominally **07:15 IST**.
- GitHub Actions schedules run in UTC and **may be delayed by GitHub**. No precise delivery time is promised.
- On each attempt, the importer checks official \`https://ihmcl.co.in/etc-transaction-reports/\`, imports any newly available month without overwriting original validated reports, and verifies checksums. If an import or source discovery fails, previously validated data remains intact.
- Every completed data run rebuilds source-qualified asset/InvIT totals, like-for-like metrics, ±10% alerts, vehicle classes, state geography and \`dashboard/data/freshness.json\`, independently validates them, commits outputs and calls the GitHub Pages deployment workflow on the latest \`main\`. The explicit call is necessary because pushes made with the default Actions \`GITHUB_TOKEN\` **do not trigger downstream push workflows**.
- If the source month has not been published yet, scheduled retries continue. The site shows **Awaiting the next published report** until the 14th IST and **Report overdue** from the 15th IST (or when the archive is two or more reporting months behind).
- A second, **browser-side freshness check** uses today's IST date and last check time, so a stopped or failing schedule cannot leave an indefinitely green “up to date” badge.

## GitHub Issues: automatic notifications, no SMTP secrets required

The dedicated \`notify-source-health\` job runs with \`if: always()\` after each scheduled/manual attempt, including when the preceding import job fails. It uses \`issues: write\` to create **public** issues assigned to the repository owner (\`ProjectDwister\`), with the following stable subjects:

1. **\`[Toll Monitor] Monthly collection alerts: YYYY-MM\`** — one digest **per newly imported reporting month**, with total YoY ±10% deviations by scope and the largest source-qualified rises/declines. Partial, ownership-unverified and provisional source-name records are explicitly qualified. A retry/Actions rerun **does not send a second issue** for the same month. Historical data does not cause a backfilled email storm.
2. **\`[Toll Monitor] Latest IHMCL report overdue\`** — one active issue when the expected report is not imported by the 15th IST or the inventory lags by two months. Automatically closed when source reporting is current.
3. **\`[Toll Monitor] Data refresh pipeline failure\`** — one active issue when any scheduled import/build fails, or when a report download/source discovery reports failure. Closed after the next healthy run.

**Important**: GitHub issue creation is automatic; GitHub's delivery of issue/assignment notifications **by email depends on your GitHub notification settings**. To receive these without SMTP:

- Open the public repository and choose **Watch → Custom → Issues** (or **All activity**).
- Open your GitHub account **Settings → Notifications**, enable email for relevant notifications and confirm the destination address.
- Repository-created issues can be seen and managed at [Issues](https://github.com/ProjectDwister/toll-plazas-india/issues). They contain only data and links already available in the public dashboards; **no personal email addresses or credentials** are committed.
- Test on the next scheduled check, or trigger **Actions → Monthly Toll Plaza Data Fetch → Run workflow**.

## Optional direct SMTP emails: one-time GitHub Secrets

To send the monthly digest and source failure/overdue notices **directly to any email inbox**, configure these repository **Actions secrets** at [Settings → Secrets and variables → Actions](https://github.com/ProjectDwister/toll-plazas-india/settings/secrets/actions):

| GitHub Actions secret | Required value |
| --- | --- |
| \`SMTP_HOST\` | Your SMTP provider hostname, e.g. \`smtp.gmail.com\` |
| \`SMTP_PORT\` | Optional, defaults to \`587\` for STARTTLS; \`465\` for implicit TLS |
| \`SMTP_USER\` | SMTP login username |
| \`SMTP_PASSWORD\` | SMTP app-specific password / provider token (not an account password) |
| \`ALERT_EMAIL_FROM\` | Permitted sender email address |
| \`ALERT_EMAIL_TO\` | Destination address, or comma-separated recipients |

The notification client uses verified TLS connections, never logs credential values, and sends one consolidated digest only when a new monthly report is imported. Direct SMTP is **disabled until all five required secrets are configured**. There is **no way to send an arbitrary external email from GitHub Actions without a provider/credentials**. GitHub's built-in issue/assignment notification remains available in the meantime. SMTP configuration is optional and does not require publishing or exposing the credentials in the repository.

For privacy, avoid creating an Issue containing a personal email address. Use GitHub encrypted Actions secrets instead.

## Source freshness data

\`dashboard/data/freshness.json\` contains:

- \`checkedAt\` — when the pipeline last evaluated source status, ISO 8601 UTC.
- \`sourceCatalogCheckedAt\` — when the imported source inventory itself was last successfully checked.
- \`latestImportedMonth\`, \`expectedReportMonth\`, \`reportingLagMonths\`.
- \`status\`: \`current\`, \`awaiting_publication\`, \`overdue\`, \`import_failed\` or \`no_valid_reports\`.
- \`newlyImportedMonths\` — source months not in the last committed report inventory; used for monthly notification deduplication.
- Source error counts, missing report months and summary rules.

The dashboard displays the source check and overdue status in a cross-page banner. The browser independently checks the current IST calendar and treats the last check as overdue if it is **more than 9 days old**, even if the static JSON was marked \`current\` at publication.

## Test locally

\`\`\`bash
python scripts/build-freshness.py --import-outcome success
python scripts/validate-freshness.py
python -m unittest tests/test_freshness_notifications.py -v
node --check dashboard/health.js
\`\`\`

The GitHub workflow revalidates all original source records, financial currency conversion, InvIT legal entitlement and alert comparisons before allowing Pages publication. If any validator fails, no new dashboard data is published; the separate monitoring job reports a failed run.

**Limitations:** The 10% alert threshold is a screening definition, not proof of traffic diversion. Delayed source publication, GitHub Actions scheduler delays, GitHub notification preferences, and optional SMTP provider availability can affect when you actually receive a message.
