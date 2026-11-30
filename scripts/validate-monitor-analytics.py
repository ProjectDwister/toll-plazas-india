#!/usr/bin/env python3
"""Independently validate the anomaly ledger, vehicle classes and state totals.

The validator reads the original monthly report JSON and already-verified
plaza-month attribution, recomputes numerators/baselines and refuses any
artificially zero-filled, duplicated or unsupported alerts.
"""
from __future__ import annotations
import argparse
import csv
import json
from collections import defaultdict, Counter
from decimal import Decimal
from pathlib import Path


CR=Decimal("10000000")
CLASSES=("car_jeep","lcv","bus_truck","3_axle","4_6_axle","osv")


def okay(condition, message):
    if not condition:
        raise AssertionError(message)


def source_rows(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def dec(value):
    return Decimal(value) if value not in (None,"") else None


def shift(value,n):
    y,m=map(int,value.split("-"))
    num=y*12+m-1+n
    return f"{num//12:04d}-{num%12+1:02d}"


def same_decimal(actual,expected):
    return dec(actual)==expected


def verify(root):
    root=Path(root)
    data=root/"dashboard/data"
    alerts=json.loads((data/"alerts.json").read_text(encoding="utf-8"))
    vehicles=json.loads((data/"vehicles.json").read_text(encoding="utf-8"))
    geography=json.loads((data/"geography.json").read_text(encoding="utf-8"))
    performance=json.loads((data/"performance.json").read_text(encoding="utf-8"))
    overview=json.loads((data/"overview.json").read_text(encoding="utf-8"))
    manifest=overview["manifest"]
    months=[x["month"] for x in overview["national"]]
    okay(alerts["thresholdPct"]=="10" and alerts["strictGreaterThan"] is True,"Incorrect 10% strict threshold")
    okay(alerts["currency"]=="INR" and vehicles["currency"]=="INR" and geography["currency"]=="INR","Currency mismatch")
    okay(alerts["asOfMonth"]==vehicles["asOfMonth"]==geography["asOfMonth"]==months[-1],"Stale source month")
    okay(len(months)==manifest["months"],"Source month count changed")
    originals={}
    observed=0
    class_total=defaultdict(lambda:[Decimal(0),0,0,0,0])
    for m in months:
        src=json.loads((root/"data/traffic"/m/"etc-traffic.json").read_text(encoding="utf-8"))
        okay(src["source"]["month"]==m,"Wrong source report month")
        originals[m]=src["records"]
        observed+=len(originals[m])
        for r in originals[m]:
            for key in CLASSES:
                a=class_total[(m,key)]
                a[4]+=1
                v=dec(r.get(key+"_collection_amount_reported"))
                cnt=r.get(key+"_etc_transaction_count")
                if v is None:a[2]+=1
                else:a[0]+=v
                if cnt in ("",None):a[3]+=1
                else:a[1]+=int(cnt)
    okay(observed==manifest["source_rows"],"Original report count differs from dashboard manifest")
    ncls={(x["month"],x["class"]):x for x in vehicles["national"]}
    okay(set(ncls)==set(class_total),"Vehicle class reporting coverage wrong")
    for key,a in class_total.items():
        r=ncls[key]
        okay(r["observedRows"]==a[4] and r["missingCollectionRows"]==a[2]
             and r["missingTransactionRows"]==a[3],"Missing class cells or coverage mismatch")
        expected=a[0]/CR if a[4]>a[2] else None
        complete=a[0]/CR if a[2]==0 else None
        okay(same_decimal(r["collectionKnownCr"],expected)
             and same_decimal(r["collectionCompleteCr"],complete),"Reported vehicle class source sum wrong "+str(key))
        okay(r["transactionsKnown"]==(a[1] if a[4]>a[3] else None)
             and r["transactionsComplete"]==(a[1] if a[3]==0 else None),"Class count wrong")

    # Independent source row mapping, accepting no crosswalk replacements.
    source_plazas=defaultdict(dict)
    source_names=defaultdict(lambda:defaultdict(list))
    state_by_uid={}
    for r in source_rows(root/"data/asset-analytics/plaza-register.csv"):
        if r["data_source"]=="nhai" and r["plaza_uid"]:
            state_by_uid[r["plaza_uid"]]=r.get("state_name","").strip().upper()
    # Special spelling aliases in the presentation only, no identity decisions.
    aliases={"ORISSA":"ODISHA","PONDICHERRY":"PUDUCHERRY","NEW DELHI":"DELHI",
             "NCT OF DELHI":"DELHI","UTTARANCHAL":"UTTARAKHAND",
             "JAMMU & KASHMIR":"JAMMU AND KASHMIR","ANDAMAN & NICOBAR ISLANDS":"ANDAMAN AND NICOBAR ISLANDS",
             "DADRA & NAGAR HAVELI":"DADRA AND NAGAR HAVELI AND DAMAN AND DIU",
             "DAMAN AND DIU":"DADRA AND NAGAR HAVELI AND DAMAN AND DIU"}
    aggregates=defaultdict(lambda:[Decimal(0),0,0,0,0,0])
    classes_state=defaultdict(lambda:[Decimal(0),0,0,0,0])
    classes_trust=defaultdict(lambda:[Decimal(0),0,0,0,0])
    classes_asset=defaultdict(lambda:[Decimal(0),0,0,0,0])
    accepted=duplicates=total=0
    for row in source_rows(root/"data/asset-analytics/plaza-month.csv"):
        m=row["month"]
        idx=int(row["source_record_index"])-1
        raw=originals[m][idx]
        total+=1
        okay((raw.get("source_row_id") or f"{m}:record:{idx+1}")==row["input_row_id"],"Raw row index mismatch")
        source_names[m][row["source_identity_id"]].append(row)
        if row["identity_status"]!="accepted":continue
        if row["duplicate_plaza_month"].lower()=="true":
            duplicates+=1
            continue
        accepted+=1
        uid=row["plaza_uid"]
        okay(uid and uid in state_by_uid and uid not in source_plazas[m],"Duplicate/unknown source physical plaza")
        source_plazas[m][uid]=row
        state=aliases.get(state_by_uid[uid],state_by_uid[uid]) or "UNKNOWN"
        a=aggregates[(m,state)]
        amount=dec(raw["total_collection_amount_reported"])
        cnt=raw.get("total_etc_transaction_count")
        a[4]+=1
        a[5]+=1
        if amount is None:a[2]+=1
        else:a[0]+=amount
        if cnt in (None,""):a[3]+=1
        else:a[1]+=int(cnt)
        eligible=row["attribution_status"]=="full_month_toll_rights" and row.get("attributed_invit_id") and row.get("attributed_asset_id")
        for key in CLASSES:
            value=dec(raw.get(key+"_collection_amount_reported"))
            num=raw.get(key+"_etc_transaction_count")
            targets=[classes_state[(m,state,key)]]
            if eligible:
                targets.extend([classes_trust[(m,row["attributed_invit_id"],key)],
                                classes_asset[(m,row["attributed_asset_id"],key)]])
            for target in targets:
                target[4]+=1
                if value is None:target[2]+=1
                else:target[0]+=value
                if num in (None,""):target[3]+=1
                else:target[1]+=int(num)
    okay(total==manifest["source_rows"],"Enriched source row count incorrect")
    okay(accepted+duplicates==manifest["verified_nhai_rows"],"NHAI identity coverage incorrect")
    okay(geography["verifiedSourceRows"]==accepted and geography["excludedDuplicatePhysicalRows"]==duplicates,
         "Geography accepted/duplicate coverage incorrect")
    geo={(r["month"],r["state"]):r for r in geography["records"]}
    okay(set(geo)==set(aggregates),"Geography state-month rows omitted or created")
    for key,a in aggregates.items():
        r=geo[key]
        okay(r["plazas"]==a[5] and r["rows"]==a[4]
             and r["missingAmountRows"]==a[2] and r["missingTransactionRows"]==a[3],"Geographic source coverage mismatch")
        okay(same_decimal(r["collectionKnownCr"],a[0]/CR if a[4]>a[2] else None)
             and same_decimal(r["collectionCompleteCr"],a[0]/CR if a[2]==0 else None),"State collections misstated")
    for name, expected in (("states",classes_state),("invits",classes_trust),("assets",classes_asset)):
        key_field="state" if name=="states" else "invitId" if name=="invits" else "assetId"
        found={(r["month"],r[key_field],r["class"]):r for r in vehicles[name]}
        okay(set(found)==set(expected),"Class breakdown wrongly filtered "+name)
        for key,a in expected.items():
            r=found[key]
            okay(r["observedRows"]==a[4] and r["missingCollectionRows"]==a[2]
                 and r["missingTransactionRows"]==a[3],"Class coverage wrong "+str(key))
            okay(same_decimal(r["collectionKnownCr"],a[0]/CR if a[4]>a[2] else None)
                 and same_decimal(r["collectionCompleteCr"],a[0]/CR if a[2]==0 else None),
                 "Class amount wrong "+str(key))
            okay(r["transactionsKnown"]==(a[1] if a[4]>a[3] else None),"Class traffic wrong")

    # Independently check every alert's real numerator and baseline.
    comparisons={(r["type"],r.get("id"),r["month"],r["period"]):r
                 for name in ("national","portfolios","assets") for r in performance[name]}
    expected=set()
    for m in months:
        for period,shift_by in (("mom",-1),("yoy",-12)):
            earlier=source_plazas.get(shift(m,shift_by),{})
            for uid,r in source_plazas[m].items():
                prev=earlier.get(uid)
                if not prev:continue
                now=dec(r["total_collection_amount_reported"])
                past=dec(prev["total_collection_amount_reported"])
                if now is None or past is None or past<=0:continue
                if abs((now/past-1)*100)>Decimal(10):
                    expected.add((m,period,"plaza",uid))
    for m in months:
        for period,delta in (("mom",-1),("yoy",-12)):
            earlier=source_names.get(shift(m,delta),{})
            for sid,current in source_names[m].items():
                before=earlier.get(sid,[])
                if len(current)!=1 or len(before)!=1:
                    continue
                c,p=current[0],before[0]
                both_accepted=(c["identity_status"]==p["identity_status"]=="accepted"
                    and c["duplicate_plaza_month"].lower()!="true"
                    and p["duplicate_plaza_month"].lower()!="true"
                    and c["plaza_uid"]==p["plaza_uid"] and c["plaza_uid"])
                if both_accepted:continue
                n=dec(c["total_collection_amount_reported"])
                old=dec(p["total_collection_amount_reported"])
                if n is not None and old is not None and old>0 and abs((n/old-1)*100)>Decimal(10):
                    expected.add((m,period,"source",sid))
    for name,kind in (("portfolios","invit"),("assets","asset"),("national","national")):
        for p in performance[name]:
            if p["collectionGrowthPct"] is None or abs(Decimal(p["collectionGrowthPct"]))<=Decimal(10):continue
            id_=p.get("id","national-ihmcl")
            expected.add((p["month"],p["period"],kind,id_))
    found=set()
    for a in alerts["alerts"]:
        key=(a["month"],a["period"],a["entityType"],a["id"])
        okay(key not in found,"Duplicate alert "+str(key))
        found.add(key)
        okay(a["baselineMonth"]==shift(a["month"], -1 if a["period"]=="mom" else -12),
             "Alert baseline month does not match calendar comparison")
        now=dec(a["currentCr"])*CR
        old=dec(a["baselineCr"])*CR
        okay(now is not None and old is not None and old>0,"Invalid/unobserved alert baseline")
        delta=(now/old-1)*100
        okay(abs(delta)>Decimal(10) and dec(a["changePct"])==delta,"False or incorrect alert fluctuation "+str(key))
        okay(dec(a["changeCr"])==(now-old)/CR,"Alert rupee delta not source-aligned "+str(key))
        okay(a["direction"]==("up" if delta>0 else "down"),"Incorrect alert direction")
        if a["entityType"]=="source":
            c=source_names[a["month"]][a["id"]]
            p=source_names[shift(a["month"],-1 if a["period"]=="mom" else -12)][a["id"]]
            okay(len(c)==len(p)==1,"Ambiguous source-only identity flagged")
            okay(now==dec(c[0]["total_collection_amount_reported"])
                 and old==dec(p[0]["total_collection_amount_reported"]),
                 "Source-only alert did not come from original monthly source cells")
            okay(a["qualification"]=="unverified_ihmcl_reported_identity"
                 and a.get("invitId") is None and a.get("assetId") is None,
                 "Unverified source-only identity received a legal owner")
        elif a["entityType"]=="plaza":
            curr=source_plazas[a["month"]][a["id"]]
            prev=source_plazas[shift(a["month"],-1 if a["period"]=="mom" else -12)][a["id"]]
            okay(now==dec(curr["total_collection_amount_reported"]) and old==dec(prev["total_collection_amount_reported"]),
                 "Plaza alert source amounts do not reconcile "+str(key))
            same=(curr["attribution_status"]==prev["attribution_status"]=="full_month_toll_rights"
                  and curr["attributed_invit_id"]==prev["attributed_invit_id"]
                  and curr["attributed_asset_id"]==prev["attributed_asset_id"])
            okay(a["qualification"]==("verified_same_owner_rights" if same else "physical_plaza_only"),
                 "Unverified owner was falsely assigned to physical plaza change")
            okay(a.get("invitId")== (curr["attributed_invit_id"] if same else None)
                 and a.get("assetId")== (curr["attributed_asset_id"] if same else None),
                 "Physical plaza alert asset/InvIT differs from the dated rights mapping")
        else:
            pkey=("trust" if a["entityType"]=="invit" else "asset" if a["entityType"]=="asset" else "national",
                  None if a["entityType"]=="national" else a["id"],a["month"],a["period"])
            # National rows lack id; get('id') None is expected.
            p=comparisons[pkey]
            okay(dec(p["collectionCurrentCr"])==now/CR
                 and dec(p["collectionPreviousCr"])==old/CR,"Aggregated alert is not a comparable panel")
            if a["entityType"]!="national":
                okay(a["comparisonPlazas"]==p["validPairedPlazas"] and
                     a["matchedPanelComplete"]==p["samePanelComplete"],
                     "Comparison coverage hidden in alert")
    okay(found==expected,
         f"Missing or extra >10% alerts; expected={len(expected)} actual={len(found)} "
         f"missing_sample={list(expected-found)[:3]} extra_sample={list(found-expected)[:3]}")
    latest=months[-1]
    counted=sum(x["month"]==latest for x in alerts["alerts"])
    timeline=json.loads((data/"alert-timeline.json").read_text(encoding="utf-8"))
    okay(timeline["schemaVersion"]==1 and timeline["asOfMonth"]==latest,
         "Alert timeline has the wrong schema or latest month")
    okay([r["month"] for r in timeline["months"]]==months,"Alert timeline is missing months")
    counts=Counter((a["month"],a["period"],a["direction"]) for a in alerts["alerts"])
    for r in timeline["months"]:
        for period in ("mom","yoy"):
            for direction in ("up","down"):
                okay(r[period][direction]==counts[r["month"],period,direction],
                     "Alert timeline count differs from the validated ledger")
    source_alerts=sum(x["entityType"]=="source" for x in alerts["alerts"])
    okay(source_alerts==alerts["provisionalSourceOnlyAlertCount"],
         "Unverified IHMCL name-based alerts not explicitly counted")
    okay(counted==alerts["latestTotals"]["count"],"Latest alert count incorrect")
    return {"status":"passed","months":len(months),"sourceRows":observed,
            "acceptedPhysicalPlazaRows":accepted,"excludedDuplicates":duplicates,
            "alerts":len(found),"latestAlerts":counted,
            "provisionalSourceOnlyAlerts":source_alerts,
            "nationalVehicleCells":len(ncls),
            "stateMonthRows":len(geo),
            "invitVehicleCells":len(vehicles["invits"]),
            "assetVehicleCells":len(vehicles["assets"]),
            "geographicScope":"matched accepted NHAI plazas; approximate state anchors only",
            "claim":"All flagged >10% collection deviations and vehicle/geographic totals independently reconcile to the immutable source and verified entitlement statuses."}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",default=".")
    args=parser.parse_args()
    print(json.dumps(verify(args.root),indent=2))
