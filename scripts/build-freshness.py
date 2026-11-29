#!/usr/bin/env python3
"""Build source-check heartbeat and reporting-lag status without changing source data.

Uses Asia/Kolkata calendar dates and the archived imported-month inventory.
Never assumes a newly published IHMCL report exists just because a month ended.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from datetime import datetime, timezone, timedelta
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
DELAY_WARNING_DAY = 15


def previous_month(now):
    year, month = now.year, now.month
    return f"{year - (month == 1):04d}-{(month - 2) % 12 + 1:02d}"


def month_distance(newer, older):
    y1, m1 = map(int, newer.split("-"))
    y0, m0 = map(int, older.split("-"))
    return (y1 - y0) * 12 + m1 - m0


def checked_at(index):
    val = index.get("checked_at")
    if not val:
        return None
    try:
        return datetime.fromisoformat(val.replace("Z", "+00:00")).astimezone(timezone.utc).isoformat()
    except ValueError:
        return None


def read_previous(root, explicit=None):
    if explicit:
        return json.loads(Path(explicit).read_text(encoding="utf-8"))
    result = subprocess.run(
        ["git", "show", "HEAD:data/traffic/index.json"], cwd=root,
        capture_output=True, text=True, check=False, timeout=15,
    )
    return json.loads(result.stdout) if result.returncode == 0 else {}


def status_for(now_ist, current, previous=None, import_outcome="success"):
    """Pure, deterministic status calculation for tests and scheduled Actions."""
    imported = sorted(set(current.get("imported_months") or []))
    expected = previous_month(now_ist)
    latest = imported[-1] if imported else None
    old = set((previous or {}).get("imported_months") or [])
    newly = [m for m in imported if m not in old]
    lag = max(0, month_distance(expected, latest)) if latest else None
    errors = current.get("errors") or []
    missing = current.get("missing_months") or []
    if import_outcome != "success" or errors:
        state = "import_failed"
    elif latest is None:
        state = "no_valid_reports"
    elif lag == 0:
        state = "current"
    elif now_ist.day >= DELAY_WARNING_DAY or lag >= 2:
        state = "overdue"
    else:
        state = "awaiting_publication"
    return {
        "schemaVersion": 1,
        "timezone": "Asia/Kolkata",
        "expectedReportMonth": expected,
        "latestImportedMonth": latest,
        "reportingLagMonths": lag,
        "status": state,
        "importOutcome": import_outcome,
        "sourceCatalogCheckedAt": checked_at(current),
        "sourceInventoryStatus": current.get("status") or "unknown",
        "importedMonthCount": len(imported),
        "newlyImportedMonths": newly,
        "missingMonths": missing[:30],
        "sourceErrorCount": len(errors),
        "sourceErrors": [
            {"month": e.get("month", ""), "stage": e.get("stage", ""), "message": str(e.get("error", ""))[:300]}
            for e in errors[:12] if isinstance(e, dict)
        ],
        "policy": {
            "expected": "Previous calendar month relative to Asia/Kolkata, not a claim that its IHMCL report has been published.",
            "overdue": "If the prior-month source is absent on/after the 15th IST, or the archive lags by at least two months.",
            "import_failure": "An import error is retained as a warning even when previously imported valid months remain intact.",
            "staleness": "The browser also checks live calendar age and last source-check age, so an inactive scheduler does not look healthy indefinitely.",
        },
    }


def build(root, *, now=None, import_outcome="success", previous_index=None):
    root = Path(root)
    now = now or datetime.now(timezone.utc)
    now_ist = now.astimezone(IST)
    current = json.loads((root / "data/traffic/index.json").read_text(encoding="utf-8"))
    old = read_previous(root, previous_index)
    state = status_for(now_ist, current, old, import_outcome)
    state["checkedAt"] = now.astimezone(timezone.utc).isoformat()
    path = root / "dashboard/data/freshness.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": state["status"],
        "expectedReportMonth": state["expectedReportMonth"],
        "latestImportedMonth": state["latestImportedMonth"],
        "newlyImportedMonths": state["newlyImportedMonths"],
        "sourceErrorCount": state["sourceErrorCount"],
        "checkedAt": state["checkedAt"],
    }, indent=2))
    return state


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    parser.add_argument("--import-outcome", choices=["success", "failure"], default="success")
    parser.add_argument("--now", help="ISO 8601 instant for repeatable tests, e.g. 2026-12-16T03:00:00+00:00")
    parser.add_argument("--previous-index", help="Optional previous inventory path for independent fixture tests")
    args = parser.parse_args()
    build(args.root,
          now=datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else None,
          import_outcome=args.import_outcome, previous_index=args.previous_index)
