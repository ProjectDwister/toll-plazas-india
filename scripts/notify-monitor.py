#!/usr/bin/env python3
"""Idempotent GitHub issue notifications and optional direct SMTP email.

Designed for scheduled GitHub Actions runs. The primary route creates/assigns
GitHub Issues (normal GitHub email notifications depend on user preferences).
When SMTP repository secrets are supplied, one direct email is sent only for
a NEW incident, RECOVERY event, or NEW imported report month.
No per-plaza email storm: one digest per imported monthly report.
"""
from __future__ import annotations

import argparse
import json
import os
import smtplib
import ssl
import sys
from collections import Counter
from decimal import Decimal
from email.message import EmailMessage
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

FAILURE_TITLE = "[Toll Monitor] Data refresh pipeline failure"
STALE_TITLE = "[Toll Monitor] Latest IHMCL report overdue"
REPO_PREFIX = "https://github.com/"


def api_json(url, token, method="GET", payload=None):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "toll-intelligence-monitor/1.0",
    })
    with urlopen(req, timeout=25) as response:
        body = response.read().decode("utf-8")
    return json.loads(body) if body else {}


class IssueClient:
    def __init__(self, repo, token, api_base="https://api.github.com"):
        if len(repo.split("/")) != 2 or any(not c or ".." in c for c in repo.split("/")):
            raise ValueError("GITHUB_REPOSITORY must be owner/repo")
        if not token:
            raise ValueError("GITHUB_TOKEN must be available for issue notifications")
        self.repo = repo
        self.owner = repo.split("/")[0]
        self.token = token
        self.base = api_base.rstrip("/") + "/repos/" + repo
        self._issues = None

    def request(self, method, path, data=None):
        return api_json(self.base + path, self.token, method, data)

    def all_issues(self):
        if self._issues is not None:
            return self._issues
        found = []
        for page in range(1, 11):
            batch = self.request("GET", f"/issues?state=all&per_page=100&page={page}")
            if not isinstance(batch, list):
                raise ValueError("Unexpected GitHub issue list payload")
            found.extend(x for x in batch if "pull_request" not in x)
            if len(batch) < 100:
                break
        self._issues = found
        return found

    def by_title(self, title):
        return next((x for x in self.all_issues() if x.get("title") == title), None)

    def open_or_reopen(self, title, body):
        old = self.by_title(title)
        if old and old.get("state") == "open":
            return False, old, "already_open"
        if old:
            issue = self.request("PATCH", f"/issues/{old['number']}", {
                "state": "open", "body": body,
            })
            old.update(issue)
            return True, issue, "reopened"
        payload = {"title": title, "body": body, "assignees": [self.owner]}
        try:
            issue = self.request("POST", "/issues", payload)
        except HTTPError as exc:
            if exc.code != 422:
                raise
            # A permission restriction may prevent assignment. The issue must
            # still be visible; owner can watch/subscribe to the repository.
            payload.pop("assignees")
            issue = self.request("POST", "/issues", payload)
        self.all_issues().append(issue)
        return True, issue, "created"

    def close_if_open(self, title):
        old = self.by_title(title)
        if not old or old.get("state") != "open":
            return False
        updated = self.request("PATCH", f"/issues/{old['number']}", {
            "state": "closed", "state_reason": "completed",
        })
        old.update(updated)
        return True


def email_config(environ):
    names=("SMTP_HOST","SMTP_USER","SMTP_PASSWORD","ALERT_EMAIL_FROM","ALERT_EMAIL_TO")
    filled={n: (environ.get(n) or "").strip() for n in names}
    complete=all(filled.values())
    if not complete:
        if any(filled.values()):
            print("::warning::SMTP secrets are only partly configured; skipping direct SMTP. "
                  "Set SMTP_HOST, SMTP_USER, SMTP_PASSWORD, ALERT_EMAIL_FROM and ALERT_EMAIL_TO.")
        return None
    from_addr=filled["ALERT_EMAIL_FROM"]
    targets=[x.strip() for x in filled["ALERT_EMAIL_TO"].split(",") if x.strip()]
    if not targets or any("\r" in x or "\n" in x for x in targets+[from_addr]):
        raise ValueError("Invalid email destination or sender")
    return {"host":filled["SMTP_HOST"],"username":filled["SMTP_USER"],
            "password":filled["SMTP_PASSWORD"],"sender":from_addr,
            "recipients":targets,"port":int(environ.get("SMTP_PORT") or "587")}


def send_email(config, subject, message):
    if config is None:
        print("SMTP not configured; relying on GitHub issue assignment and account notification preferences.")
        return False
    mail=EmailMessage()
    mail["Subject"]=subject[:180]
    mail["From"]=config["sender"]
    mail["To"]=", ".join(config["recipients"])
    mail.set_content(message)
    context=ssl.create_default_context()
    if config["port"]==465:
        with smtplib.SMTP_SSL(config["host"],465,timeout=25,context=context) as conn:
            conn.login(config["username"],config["password"])
            conn.send_message(mail)
    else:
        with smtplib.SMTP(config["host"],config["port"],timeout=25) as conn:
            conn.ehlo()
            conn.starttls(context=context)
            conn.ehlo()
            conn.login(config["username"],config["password"])
            conn.send_message(mail)
    print("Sent one notification by SMTP (recipient address withheld from action logs).")
    return True


def report_digest(repo, month, alerts, *, run_url):
    rows=[r for r in alerts if r["month"]==month and r["period"]=="yoy"]
    types=Counter(r["entityType"] for r in rows)
    classes=("national","invit","asset","plaza","source")
    lines=[
        f"## Toll collection exception digest — {month}",
        "",
        "Official IHMCL/FASTag reports, owner-confirmed INR amounts. "
        "All changes are strictly greater than ±10%, comparing to the same month last year.",
        "",
        f"**Year-on-year alerts: {len(rows)}** "
        f"({sum(r['direction']=='down' for r in rows)} declines / "
        f"{sum(r['direction']=='up' for r in rows)} increases).",
        "",
        "Counts by evidential scope: " + ", ".join(f"{key}: {types[key]}" for key in classes),
        "",
        "A provisional source-name/PIU/RO alert is **not a verified physical plaza or InvIT ownership match**. "
        "InvIT/asset totals use only source-qualified, unchanged-owner same-plaza comparison panels.",
        "",
    ]
    # A human-sized digest, not hundreds of messages.
    def rank(direction, provisional=False, limit=8):
        permitted={"source"} if provisional else {"national","invit","asset","plaza"}
        selected=[r for r in rows if r["direction"]==direction and r["entityType"] in permitted]
        return sorted(selected,key=lambda r:abs(Decimal(str(r["changeCr"]))),reverse=True)[:limit]

    def compact(lines, subset):
        if not subset:
            lines.append("_No qualifying events in this scope._")
            return
        for r in subset:
            code=r["entityType"]
            full_name=str(r["name"]).replace("\n"," ").replace("\r"," ").replace("|","/")
            change=Decimal(r["changePct"])
            amount=Decimal(r["changeCr"])
            qualified=r.get("qualification","unknown").replace("_"," ")
            lines.append(
                f"- **{full_name[:75]}** ({code}) · {change:+.1f}% · "
                f"Δ ₹{amount:+,.2f} cr · {qualified} "
                f"([Investigate](https://projectdwister.github.io/toll-plazas-india/#alerts?month={month}))"
            )

    for direction, heading in (("down","Largest verified/qualified declines"),
                               ("up","Largest verified/qualified increases")):
        lines.append(f"### {heading}")
        compact(lines,rank(direction))
        lines.append("")
    lines.append("### Provisional IHMCL source-identity signals (not physically verified)")
    compact(lines,rank("down",provisional=True,limit=5))
    lines += [
        "", f"[Open filtered dashboard](https://projectdwister.github.io/toll-plazas-india/#alerts?month={month})",
        f"[Monthly workflow run]({run_url})",
        "",
        "Interpretation: a >10% flag is a screening threshold, not evidence of actual "
        "traffic diversion. Seasonal dates, tariff revisions, vehicle class mix and reporting changes need investigation.",
    ]
    return "\n".join(lines)


def incident_body(kind, freshness, run_url):
    if kind=="failure":
        reason=("Data refresh job failed before publishing checked data, or "
                "source ingestion reported an error. Previously validated data remains intact.")
    else:
        reason=("The prior month's IHMCL report is not imported by the 15th IST "
                "or the latest imported month lags the expected period by at least two months.")
    details=[
        f"## {kind.title()} · Toll Intelligence source monitoring",
        "", reason, "",
        f"- Reporting month expected: **{freshness.get('expectedReportMonth','unknown')}**",
        f"- Latest imported: **{freshness.get('latestImportedMonth','unknown')}**",
        f"- Last source check: **{freshness.get('checkedAt','unavailable')}**",
        f"- IHMCL import status: **{freshness.get('importOutcome','unknown')}**",
        f"- Freshness status: **{freshness.get('status','unknown')}**",
        f"- [Check workflow logs]({run_url})",
        f"- [Open dashboard](https://projectdwister.github.io/toll-plazas-india/)",
        "",
        "The scheduled source availability retries will continue. This issue closes automatically "
        "when the data is current and the import succeeds.",
    ]
    if freshness.get("sourceErrors"):
        details.extend(["", "### Reported IHMCL source errors"])
        for row in freshness["sourceErrors"][:8]:
            details.append(f"- {row.get('month','')}: {row.get('message','')}")
    return "\n".join(details)


def notify(root, repo, token, workflow_result, run_url, *, issue_client=None, smtp=None):
    """Public entrypoint; dependencies may be injected for offline unit tests."""
    if workflow_result not in ("success","failure","cancelled","skipped"):
        raise ValueError("Invalid refresh job result")
    root=Path(root)
    client=issue_client or IssueClient(repo,token)
    result={"workflowResult":workflow_result,"events":[],"directEmailConfigured":smtp is not None}
    file=root/"dashboard/data/freshness.json"
    freshness=json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
    failed=(workflow_result!="success" or freshness.get("status")=="import_failed")
    if failed:
        body=incident_body("failure",freshness,run_url)
        new,issue,action=client.open_or_reopen(FAILURE_TITLE,body)
        result["events"].append({"name":"refresh_failure","action":action,"issue":issue.get("html_url")})
        if new:send_email(smtp,"[Toll Monitor] Refresh failed",body)
    else:
        if client.close_if_open(FAILURE_TITLE):
            result["events"].append({"name":"refresh_recovered","action":"closed"})
        stale=freshness.get("status") in ("overdue","no_valid_reports")
        if stale:
            body=incident_body("overdue",freshness,run_url)
            new,issue,action=client.open_or_reopen(STALE_TITLE,body)
            result["events"].append({"name":"source_overdue","action":action,"issue":issue.get("html_url")})
            if new:send_email(smtp,"[Toll Monitor] Source report overdue",body)
        elif freshness.get("status")=="current":
            if client.close_if_open(STALE_TITLE):
                result["events"].append({"name":"source_recovered","action":"closed"})
        # Publish only one digest when a new source month arrives. Issue title
        # deduplicates it across retries, Actions re-runs and manual dispatch.
        new_months=freshness.get("newlyImportedMonths") or []
        latest=freshness.get("latestImportedMonth")
        if latest and latest in new_months:
            alert_path=root/"dashboard/data/alerts.json"
            alerts=json.loads(alert_path.read_text(encoding="utf-8"))["alerts"]
            summary=report_digest(repo,latest,alerts,run_url=run_url)
            title=f"[Toll Monitor] Monthly collection alerts: {latest}"
            existed=client.by_title(title)
            if not existed:
                new,issue,action=client.open_or_reopen(title,summary)
                result["events"].append({"name":"monthly_alert_digest","action":action,"issue":issue.get("html_url"),"month":latest})
                if new:send_email(smtp,f"[Toll Monitor] {latest} collection alerts (>10%)",summary)
    print(json.dumps(result,indent=2,ensure_ascii=False))
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",default=".")
    parser.add_argument("--workflow-result",default=os.environ.get("FETCH_STATUS","success"))
    args=parser.parse_args()
    repo=os.environ.get("GITHUB_REPOSITORY") or os.environ.get("GH_REPOSITORY")
    token=os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not repo or not token:
        raise SystemExit("GITHUB_REPOSITORY and GH_TOKEN are required inside Actions.")
    run_url=os.environ.get("RUN_URL") or REPO_PREFIX+repo+"/actions"
    smtp=email_config(os.environ)
    notify(args.root,repo,token,args.workflow_result,run_url,smtp=smtp)


if __name__=="__main__":
    try:
        main()
    except (OSError,HTTPError,ValueError,KeyError) as exc:
        print("::error::Toll monitoring notification failed: "+str(exc),file=sys.stderr)
        sys.exit(1)
