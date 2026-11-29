#!/usr/bin/env python3
"""Independent source-freshness and monthly heartbeat validation."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path


def checked(condition,message):
    if not condition:
        raise AssertionError(message)


def validate(root):
    root=Path(root)
    data=json.loads((root/"dashboard/data/freshness.json").read_text(encoding="utf-8"))
    source=json.loads((root/"data/traffic/index.json").read_text(encoding="utf-8"))
    overview=json.loads((root/"dashboard/data/overview.json").read_text(encoding="utf-8"))
    accepted={"current","awaiting_publication","overdue","import_failed","no_valid_reports"}
    checked(data["status"] in accepted,"Invalid source freshness classification")
    checked(data["timezone"]=="Asia/Kolkata","Freshness must use India reporting date")
    checked(data["importOutcome"] in ("success","failure"),"Import outcome missing")
    months=sorted(set(source.get("imported_months") or []))
    latest=months[-1] if months else None
    checked(data["latestImportedMonth"]==latest,"Freshness source month differs from original archive")
    checked(data["importedMonthCount"]==len(months),"Source record count was rewritten")
    checked(data["latestImportedMonth"]==overview["manifest"]["end"],"Site report month differs from source")
    checked(all(m in months for m in data["newlyImportedMonths"]),"Newly imported months absent from source")
    checked(data["sourceErrorCount"]==len(source.get("errors") or []),"Source errors were hidden")
    checked(data["sourceCatalogCheckedAt"]==(
        datetime.fromisoformat(source["checked_at"].replace("Z","+00:00"))
        .astimezone(timezone.utc).isoformat() if source.get("checked_at") else None),
        "IHMCL checked-at provenance not preserved")
    when=datetime.fromisoformat(data["checkedAt"].replace("Z","+00:00"))
    checked(when.tzinfo is not None,"Missing timezone in last-check timestamp")
    ist=when.astimezone(timezone(timedelta(hours=5,minutes=30)))
    expected=f"{ist.year - (ist.month == 1):04d}-{(ist.month - 2) % 12 + 1:02d}"
    checked(data["expectedReportMonth"]==expected,"Expected period not calculated in IST")
    if latest:
        y1,m1=map(int,expected.split("-"))
        y0,m0=map(int,latest.split("-"))
        lag=max(0,(y1-y0)*12+m1-m0)
        checked(data["reportingLagMonths"]==lag,"False months-late dashboard status")
    if data["importOutcome"]=="failure" or data["sourceErrorCount"]:
        checked(data["status"]=="import_failed","Import failure hidden by a valid older month")
    if data["status"]=="current":
        checked(data["reportingLagMonths"]==0 and data["importOutcome"]=="success",
                "An outdated or failed source check was marked current")
    if data["status"]=="overdue":
        checked(data["reportingLagMonths"]>0 and (ist.day>=15 or data["reportingLagMonths"]>=2),
                "A just-ended month cannot be marked overdue before publication")
    return {"status":"passed","lastImported":latest,"expected":expected,
            "sourceStatus":data["status"],"imported":len(months),
            "newlyImported":data["newlyImportedMonths"]}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",default=".")
    args=parser.parse_args()
    print(json.dumps(validate(args.root),indent=2))
