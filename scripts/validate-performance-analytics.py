#!/usr/bin/env python3
"""Independently reconcile performance panels to original accepted source rows."""
from __future__ import annotations
import argparse
import csv
import json
from collections import defaultdict
from decimal import Decimal
from pathlib import Path


CRORE = Decimal("10000000")


def assert_ok(value, reason):
    if not value:
        raise AssertionError(reason)


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def dec(value):
    return Decimal(value) if value not in ("", None) else None


def dec_equal(actual, expected):
    return (dec(actual) == expected)


def shifted(month, step):
    y, m = [int(part) for part in month.split("-")]
    n = y * 12 + m - 1 + step
    return f"{n//12:04d}-{n%12+1:02d}"


def percent(now, before):
    return (now / before - 1) * 100 if now is not None and before is not None and before > 0 else None


def check_panel(row, now, before, mode):
    key=(row["period"],row["month"],row["id"])
    shared = set(now) & set(before)
    if mode == "trust":
        shared = {p for p in shared if now[p]["asset"] == before[p]["asset"]}
    elif mode == "asset":
        shared = {p for p in shared if now[p]["trust"] == before[p]["trust"]}
    good = {p for p in shared if all(now[p][field] is not None and before[p][field] is not None for field in ("a","t"))}
    assert_ok(row["currentPlazas"] == len(now) and row["previousPlazas"] == len(before),f"wrong denominator {key}")
    assert_ok(row["sharedPhysicalPlazas"] == len(shared),f"wrong source intersection {key}")
    assert_ok(row["validPairedPlazas"] == len(good),f"wrong valid panel {key}")
    if not good:
        assert_ok(row["collectionGrowthPct"] is None and row["transactionsGrowthPct"] is None
                  and row["collectionCurrentCr"] is None and row["collectionPreviousCr"] is None,
                  f"synthetic zero instead of missing {key}")
        assert_ok(row["comparisonStatus"] == "no_comparable_eligible_plazas", f"wrong no-data status {key}")
        return
    a0=sum((now[p]["a"] for p in good),Decimal(0))
    a1=sum((before[p]["a"] for p in good),Decimal(0))
    t0=sum(now[p]["t"] for p in good)
    t1=sum(before[p]["t"] for p in good)
    assert_ok(dec_equal(row["collectionCurrentCr"],a0/CRORE)
              and dec_equal(row["collectionPreviousCr"],a1/CRORE), f"collection panel does not reconcile {key}")
    assert_ok(row["transactionsCurrent"] == t0 and row["transactionsPrevious"] == t1,
              f"traffic panel does not reconcile {key}")
    assert_ok(dec_equal(row["collectionGrowthPct"],percent(a0,a1)),f"wrong collection growth {key}")
    assert_ok(dec_equal(row["transactionsGrowthPct"],percent(Decimal(t0),Decimal(t1))),
              f"wrong transactions growth {key}")
    assert_ok(dec_equal(row["revenuePerTransactionCurrent"],a0/Decimal(t0) if t0>0 else None),
              f"wrong ₹ per ETC transaction {key}")
    assert_ok(dec_equal(row["revenuePerTransactionPrevious"],a1/Decimal(t1) if t1>0 else None),
              f"wrong previous ₹ per ETC transaction {key}")
    complete=len(good)==len(now)==len(before)
    assert_ok(row["samePanelComplete"]==complete, f"wrong completeness {key}")
    assert_ok(row["comparisonStatus"] == ("complete_same_plaza_panel" if complete else "partial_same_plaza_panel"),
              f"wrong panel-status {key}")
    assert_ok(dec_equal(row["panelCoverageCurrentPct"],Decimal(len(good))/Decimal(len(now))*100),
              f"wrong current panel coverage {key}")
    assert_ok(dec_equal(row["panelCoveragePreviousPct"],Decimal(len(good))/Decimal(len(before))*100),
              f"wrong previous panel coverage {key}")


def audit(root):
    root=Path(root)
    perf=json.loads((root/"dashboard/data/performance.json").read_text(encoding="utf-8"))
    overview=json.loads((root/"dashboard/data/overview.json").read_text(encoding="utf-8"))
    trusts=json.loads((root/"dashboard/data/invits.json").read_text(encoding="utf-8"))
    assets=json.loads((root/"dashboard/data/assets.json").read_text(encoding="utf-8"))
    assert_ok(perf["currency"]=="INR" and perf["displayUnit"]=="INR crore","Wrong currency display")
    months=[r["month"] for r in overview["national"]]
    trust_ids={r["id"] for r in trusts["trusts"]}
    asset_ids={r["id"] for r in assets["assets"]}
    assert_ok(len(perf["national"])==len(months)*2, "Missing national MoM/YoY")
    assert_ok(len(perf["portfolios"])==len(months)*len(trust_ids)*2, "Missing dated trust MoM/YoY")
    assert_ok(perf["asOfSourceMonth"]==months[-1], "Stale performance month")
    bymonth={r["month"]:r for r in read_rows(root/"data/asset-analytics/source-financial-quality.csv")}
    assert_ok(set(months)==set(bymonth), "Source coverage mismatch")
    keys=set()
    for item in perf["national"]:
        key=(item["month"],item["period"])
        assert_ok(key not in keys, "Duplicate national comparison")
        keys.add(key)
        p=shifted(item["month"],-1 if item["period"]=="mom" else -12)
        assert_ok(item["previousMonth"]==p, "National comparison period mismatch")
        current=bymonth[item["month"]]
        previous=bymonth.get(p)
        full_current=dec(current["complete_month_collection_total_inr"])
        full_previous=dec(previous["complete_month_collection_total_inr"]) if previous else None
        expected=percent(full_current,full_previous)
        assert_ok(dec_equal(item["collectionGrowthPct"],expected),"National collections compared across missing amounts")
        assert_ok(dec_equal(item["collectionCurrentCr"],full_current/CRORE if full_current is not None else None),
                  "National current complete amount wrong")
        assert_ok(dec_equal(item["collectionPreviousCr"],full_previous/CRORE if full_previous is not None else None),
                  "National previous complete amount wrong")
        now_t=dec(current["known_transaction_total"])
        prev_t=dec(previous["known_transaction_total"]) if previous else None
        assert_ok(dec_equal(item["transactionsGrowthPct"],percent(now_t,prev_t)),
                  "National transaction growth wrong")
        assert_ok(item["currentSourceRows"]==int(current["plaza_rows"]) and
                  item["previousSourceRows"]==(int(previous["plaza_rows"]) if previous else None),
                  "National source universe changed unnoticed")
        assert_ok(item["basis"]=="reported_network_not_constant_plaza_universe",
                  "National comparison falsely advertised as like-for-like")

    pool_trust=defaultdict(lambda:defaultdict(dict))
    pool_asset=defaultdict(lambda:defaultdict(dict))
    count=0
    for row in read_rows(root/"data/asset-analytics/plaza-month.csv"):
        if row["identity_status"]!="accepted" or row["duplicate_plaza_month"].lower()=="true":
            continue
        if row["attribution_status"]!="full_month_toll_rights":
            continue
        month=row["month"]
        plaza=row["plaza_uid"]
        owner=row.get("attributed_invit_id")
        asset=row.get("attributed_asset_id")
        assert_ok(owner in trust_ids and asset in asset_ids and plaza, "Invalid verified owner/asset record")
        entry={
            "a":dec(row["total_collection_amount_reported"]),
            "t":int(row["total_etc_transaction_count"]) if row["total_etc_transaction_count"] else None,
            "asset":asset,
            "trust":owner,
        }
        for pool,key in ((pool_trust,owner),(pool_asset,asset)):
            existing=pool[key][month]
            assert_ok(plaza not in existing,"Duplicate physical observation in source panel")
            existing[plaza]=entry
        count+=1

    observed=set()
    for mode, key, output in (("trust",pool_trust,perf["portfolios"]),("asset",pool_asset,perf["assets"])):
        for row in output:
            identity=(mode,row["id"],row["month"],row["period"])
            assert_ok(identity not in observed,"Duplicate performance entity-period")
            observed.add(identity)
            assert_ok(row["type"]==mode,"Performance mode mismatch")
            assert_ok(row["id"] in (trust_ids if mode=="trust" else asset_ids),"Unknown entity")
            p=shifted(row["month"],-1 if row["period"]=="mom" else -12)
            assert_ok(row["previousMonth"]==p,"Incorrect comparison month")
            current=key[row["id"]].get(row["month"],{})
            previous=key[row["id"]].get(p,{})
            assert_ok(mode=="trust" or current or previous,"Asset series includes an artificial zero-only month")
            check_panel(row,current,previous,mode)
    return {
        "status":"passed","months":len(months),
        "nationalPeriodPairs":len(perf["national"]),
        "invitPeriodPairs":len(perf["portfolios"]),
        "assetPeriodPairs":len(perf["assets"]),
        "verifiedOriginalSourceRows":count,
        "rules":"Exact paired NHAI physical identities, the same fully verified owner, dates and concession, unchanged raw source amounts, missingness retained, and source-complete national comparisons.",
    }


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--root",default=".")
    args=p.parse_args()
    print(json.dumps(audit(args.root),indent=2))
