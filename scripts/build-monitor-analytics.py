#!/usr/bin/env python3
"""Build toll change alerts, six-class traffic mix and state-level source aggregates.

Identifiers and legal toll entitlements are reused from the independently
verified plaza-month data. All original numeric source cells are preserved.
Only comparisons with BOTH known amount cells and a strictly positive
reference amount can trigger a >10 percent alert.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict, Counter
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

CR = Decimal("10000000")
THRESHOLD = Decimal("10")
CLASSES = (
    ("car_jeep", "Car / Jeep"),
    ("lcv", "Light commercial"),
    ("bus_truck", "Bus / Truck"),
    ("3_axle", "3-axle"),
    ("4_6_axle", "4–6-axle"),
    ("osv", "Oversized"),
)

# Reference locations near state/UT capitals. NOT individual plaza coordinates.
# These are illustrative geographic anchors used only to position *state groups*.
ANCHORS = {
 "ANDHRA PRADESH":(16.51,80.52),"ARUNACHAL PRADESH":(27.09,93.62),
 "ASSAM":(26.14,91.74),"BIHAR":(25.61,85.14),"CHHATTISGARH":(21.25,81.63),
 "GOA":(15.49,73.83),"GUJARAT":(23.22,72.64),"HARYANA":(30.74,76.78),
 "HIMACHAL PRADESH":(31.10,77.17),"JHARKHAND":(23.34,85.31),
 "KARNATAKA":(12.97,77.59),"KERALA":(8.52,76.94),"MADHYA PRADESH":(23.26,77.41),
 "MAHARASHTRA":(18.52,73.86),"MANIPUR":(24.82,93.94),
 "MEGHALAYA":(25.58,91.89),"MIZORAM":(23.73,92.72),
 "NAGALAND":(25.67,94.11),"ODISHA":(20.30,85.82),"PUNJAB":(30.73,76.78),
 "RAJASTHAN":(26.91,75.78),"SIKKIM":(27.34,88.61),"TAMIL NADU":(13.08,80.27),
 "TELANGANA":(17.38,78.49),"TRIPURA":(23.83,91.29),
 "UTTAR PRADESH":(26.85,80.95),"UTTARAKHAND":(30.32,78.03),
 "WEST BENGAL":(22.57,88.36),
 "ANDAMAN AND NICOBAR ISLANDS":(11.67,92.75),
 "CHANDIGARH":(30.73,76.78),
 "DADRA AND NAGAR HAVELI AND DAMAN AND DIU":(20.40,72.84),
 "DELHI":(28.61,77.21),
 "JAMMU AND KASHMIR":(34.08,74.83),"LADAKH":(34.15,77.58),
 "LAKSHADWEEP":(10.56,72.64),"PUDUCHERRY":(11.93,79.84),
}
ALIASES={
 "ORISSA":"ODISHA","PONDICHERRY":"PUDUCHERRY",
 "NCT OF DELHI":"DELHI","NEW DELHI":"DELHI",
 "DADRA & NAGAR HAVELI":"DADRA AND NAGAR HAVELI AND DAMAN AND DIU",
 "DAMAN AND DIU":"DADRA AND NAGAR HAVELI AND DAMAN AND DIU",
 "JAMMU & KASHMIR":"JAMMU AND KASHMIR",
 "ANDAMAN & NICOBAR ISLANDS":"ANDAMAN AND NICOBAR ISLANDS",
 "UTTARANCHAL":"UTTARAKHAND",
}


def load_csv(path):
    with path.open(encoding="utf-8-sig",newline="") as file:
        return list(csv.DictReader(file))


def money(x):
    return Decimal(str(x)) if x not in ("",None) else None


def amount_cr(x):
    return None if x is None else format(x / CR,"f")


def format_d(x):
    return None if x is None else format(x,"f")


def pct(current, earlier):
    if current is None or earlier is None or earlier <= 0:
        return None
    return ((current / earlier)-1)*100


def shift_month(month, shift):
    y,m=map(int,month.split("-"))
    n=y*12+m-1+shift
    return f"{n//12:04d}-{n%12+1:02d}"


def normal_state(state):
    key=str(state or "").strip().upper().replace("  "," ")
    return ALIASES.get(key,key) if key else "UNKNOWN"


def persist(root,name,result):
    path=root/"dashboard/data"/name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")


def update_aggregate(aggregate, amount, count):
    aggregate["rows"]+=1
    if amount is None:
        aggregate["missingAmounts"]+=1
    else:
        aggregate["knownINR"]+=amount
    if count is None:
        aggregate["missingCounts"]+=1
    else:
        aggregate["knownCount"]+=count


def aggregate_default():
    return {"rows":0,"knownINR":Decimal(0),"knownCount":0,"missingAmounts":0,"missingCounts":0}


def aggregate_public(a):
    return {
        "rows":a["rows"],
        "transactionsKnown":a["knownCount"] if a["rows"]!=a["missingCounts"] else None,
        "collectionKnownCr":amount_cr(a["knownINR"]) if a["rows"]!=a["missingAmounts"] else None,
        "collectionCompleteCr":amount_cr(a["knownINR"]) if a["missingAmounts"]==0 and a["rows"] else None,
        "missingAmountRows":a["missingAmounts"],
        "missingTransactionRows":a["missingCounts"],
    }


def class_summary(acc):
    return {
        "observedRows":acc["rows"],
        "transactionsKnown":acc["count"] if acc["rows"]!=acc["missingCounts"] else None,
        "transactionsComplete":acc["count"] if acc["missingCounts"]==0 and acc["rows"] else None,
        "collectionKnownCr":amount_cr(acc["amount"]) if acc["rows"]!=acc["missingAmounts"] else None,
        "collectionCompleteCr":amount_cr(acc["amount"]) if acc["missingAmounts"]==0 and acc["rows"] else None,
        "missingCollectionRows":acc["missingAmounts"],
        "missingTransactionRows":acc["missingCounts"],
    }


def new_class_agg():
    return {"rows":0,"count":0,"amount":Decimal(0),"missingAmounts":0,"missingCounts":0}


def update_class(agg, source, key):
    cnt=source.get(key+"_etc_transaction_count")
    amount=source.get(key+"_collection_amount_reported")
    agg["rows"]+=1
    if cnt in ("",None):
        agg["missingCounts"]+=1
    else:
        agg["count"]+=int(cnt)
    if amount in ("",None):
        agg["missingAmounts"]+=1
    else:
        agg["amount"]+=money(amount)


def make_alert(period,kind,uid,label,now,prior,month,baseline,*,metadata=None):
    change=pct(now,prior)
    if change is None or abs(change)<=THRESHOLD:
        return None
    meta=metadata or {}
    return {
        "month":month, "baselineMonth":baseline, "period":period, "entityType":kind,
        "id":uid, "name":label, "changePct":format_d(change),
        "direction":"up" if change>0 else "down",
        "currentCr":amount_cr(now), "baselineCr":amount_cr(prior),
        "changeCr":amount_cr(now-prior),"absChangeCr":amount_cr(abs(now-prior)),
        **meta,
    }


def run(root):
    root=Path(root)
    folder=root/"data/asset-analytics"
    overview=json.loads((root/"dashboard/data/overview.json").read_text())
    perf=json.loads((root/"dashboard/data/performance.json").read_text())
    trusts=json.loads((root/"dashboard/data/invits.json").read_text())
    assets=json.loads((root/"dashboard/data/assets.json").read_text())
    months=[r["month"] for r in overview["national"]]
    if len(months)!=len(set(months)):
        raise ValueError("Duplicate source months")
    source_count=overview["manifest"]["source_rows"]
    links={}
    for row in load_csv(folder/"plaza-register.csv"):
        if row["data_source"]=="nhai" and row["plaza_uid"]:
            links[row["plaza_uid"]]={
                "name":row["name"],"state":normal_state(row["state_name"]),
                "nhaiId":row["id"],"netcCode":row["tollplaza_code"] or "",
                "road":row["nh_no"] or "",
            }

    accepted={}
    by_month=defaultdict(dict)
    # Source-reported identity survives even when the crosswalk cannot assert
    # an official physical NHAI ID. Duplicate source labels per month are
    # excluded from provisional comparisons.
    by_reported_identity=defaultdict(lambda:defaultdict(list))
    agg_state=defaultdict(aggregate_default)
    class_national=defaultdict(new_class_agg)
    class_state=defaultdict(new_class_agg)
    class_trust=defaultdict(new_class_agg)
    class_asset=defaultdict(new_class_agg)
    raw_months={}
    original_count=0
    # Read all official monthly vehicle-class records exactly as archived.
    for m in months:
        raw=json.loads((root/"data/traffic"/m/"etc-traffic.json").read_text())
        if raw["source"]["month"]!=m:
            raise ValueError("Incorrect source month metadata "+m)
        raw_months[m]=raw["records"]
        original_count+=len(raw["records"])
    if original_count!=source_count:
        raise ValueError("Official row coverage changed before class analysis")

    total_rows=0
    duplicate_rows=0
    accepted_rows=0
    for r in load_csv(folder/"plaza-month.csv"):
        m=r["month"]
        total_rows+=1
        idx=int(r["source_record_index"])-1
        if idx<0 or idx>=len(raw_months[m]):
            raise ValueError("Invalid raw IHMCL source record index")
        source=raw_months[m][idx]
        expected_id=source.get("source_row_id") or f"{m}:record:{idx+1}"
        if r["input_row_id"]!=expected_id:
            raise ValueError("Raw input row ID changed / ordering mismatch")
        for name in ("plaza_name_reported","piu_reported","ro_reported"):
            # CSV serializes JSON null as blank AND the original exporter safely
            # prefixes spreadsheet formulas / leading '-' or '@' with apostrophe.
            original_value=source.get(name) or ""
            expected_csv=("'"+original_value
                          if isinstance(original_value,str) and
                          original_value.lstrip().startswith(("=","+","-","@"))
                          else original_value)
            if expected_csv!=(r.get(name) or ""):
                raise ValueError(
                    f"Source identity unexpectedly changed: {name} at {m} row {idx+1}; "
                    f"source={original_value!r} csv={r.get(name)!r}")
        if money(source.get("total_collection_amount_reported"))!=money(r["total_collection_amount_reported"]):
            raise ValueError("Source amount changed before segmentation")
        if source.get("amount_unit") not in ("unspecified","INR"):
            raise ValueError("Source monetary unit requires further review")
        for key,_ in CLASSES:
            update_class(class_national[(m,key)],source,key)

        reported_uid=r.get("source_identity_id")
        if not reported_uid:
            raise ValueError("Source row missing stable reported identity")
        by_reported_identity[m][reported_uid].append((r,source))
        uid=r.get("plaza_uid") or ""
        if r["identity_status"]!="accepted":
            continue
        if str(r["duplicate_plaza_month"]).lower()=="true":
            duplicate_rows+=1
            continue
        accepted_rows+=1
        if not uid:
            raise ValueError("Accepted physical source plaza with missing NHAI UID")
        if uid in by_month[m]:
            raise ValueError("Accepted duplicate physical toll plaza-month: "+m+" "+uid)
        if uid not in links:
            raise ValueError("Accepted physical toll plaza missing current NHAI metadata: "+uid)
        info=links[uid]
        state=info["state"]
        amount=money(source["total_collection_amount_reported"])
        count=int(source["total_etc_transaction_count"]) if source.get("total_etc_transaction_count") not in ("",None) else None
        e={"month":m,"id":uid,"state":state,"amount":amount,"transactions":count,
           "assetId":r.get("attributed_asset_id") or "","trustId":r.get("attributed_invit_id") or "",
           "attribution":r.get("attribution_status") or "unmapped"}
        by_month[m][uid]=e
        update_aggregate(agg_state[(m,state)],amount,count)
        for key,_ in CLASSES:
            update_class(class_state[(m,state,key)],source,key)
        if e["attribution"]=="full_month_toll_rights" and e["trustId"] and e["assetId"]:
            for key,_ in CLASSES:
                update_class(class_trust[(m,e["trustId"],key)],source,key)
                update_class(class_asset[(m,e["assetId"],key)],source,key)
    if total_rows!=source_count:
        raise ValueError("Plaza-month enriched row count differs from archived source")
    if accepted_rows+duplicate_rows!=overview["manifest"]["verified_nhai_rows"]:
        raise ValueError("Plaza identity acceptance count changed")

    state_summary=[]
    for (m,state),a in sorted(agg_state.items()):
        uids=sorted(uid for uid,e in by_month[m].items() if e["state"]==state)
        item={"month":m,"state":state,"plazas":len(uids),**aggregate_public(a)}
        if state in ANCHORS:
            item["anchorLat"],item["anchorLng"]=ANCHORS[state]
        state_summary.append(item)
    national_class=[]
    trust_class=[]
    asset_class=[]
    for (m,key),acc in sorted(class_national.items()):
        national_class.append({"month":m,"class":key,"label":dict(CLASSES)[key],**class_summary(acc)})
    for (m,uid,key),acc in sorted(class_trust.items()):
        trust_class.append({"month":m,"invitId":uid,"class":key,**class_summary(acc)})
    for (m,uid,key),acc in sorted(class_asset.items()):
        asset_class.append({"month":m,"assetId":uid,"class":key,**class_summary(acc)})
    state_class=[]
    for (m,state,key),acc in sorted(class_state.items()):
        state_class.append({"month":m,"state":state,"class":key,**class_summary(acc)})

    # Alerts. Physical plaza changes do not assert concessionaire ownership.
    alerts=[]
    excluded=Counter()
    for m in months:
        for period,months_back in (("mom",-1),("yoy",-12)):
            previous=shift_month(m,months_back)
            today=by_month[m]
            past=by_month.get(previous,{})
            for uid,e in today.items():
                if uid not in past:
                    excluded[(m,period,"missing_physical_baseline")]+=1
                    continue
                old=past[uid]
                if e["amount"] is None or old["amount"] is None:
                    excluded[(m,period,"missing_reported_amount")]+=1
                    continue
                if old["amount"]<=0:
                    excluded[(m,period,"nonpositive_baseline")]+=1
                    continue
                legal=(e["attribution"]=="full_month_toll_rights" and
                       old["attribution"]=="full_month_toll_rights" and
                       e["trustId"]==old["trustId"] and e["assetId"]==old["assetId"])
                extra={"state":e["state"],"invitId":e["trustId"] if legal else None,
                       "assetId":e["assetId"] if legal else None,
                       "qualification":"verified_same_owner_rights" if legal else "physical_plaza_only",
                       "comparisonPlazas":1,"matchedPanelComplete":True}
                out=make_alert(period,"plaza",uid,links[uid]["name"],e["amount"],old["amount"],
                               m,previous,metadata=extra)
                if out is not None:
                    alerts.append(out)


    # Catch threshold deviations at IHMCL names not independently resolved to
    # a physical NHAI UID. This DOES NOT assert that similar source names are
    # the same toll plaza if a duplicate exists within either month.
    source_only_alerts=0
    for m in months:
        for period,months_back in (("mom",-1),("yoy",-12)):
            previous=shift_month(m,months_back)
            now_by_name=by_reported_identity[m]
            past_by_name=by_reported_identity.get(previous,{})
            for reported_uid,items in now_by_name.items():
                past_items=past_by_name.get(reported_uid,[])
                if len(items)!=1 or len(past_items)!=1:
                    if len(items)>1 or len(past_items)>1:
                        excluded[(m,period,"ambiguous_reported_source_identity")]+=1
                    continue
                r_now,s_now=items[0]
                r_old,s_old=past_items[0]
                both_physical=(r_now["identity_status"]=="accepted"
                    and r_old["identity_status"]=="accepted"
                    and str(r_now["duplicate_plaza_month"]).lower()!="true"
                    and str(r_old["duplicate_plaza_month"]).lower()!="true"
                    and r_now.get("plaza_uid")==r_old.get("plaza_uid")
                    and r_now.get("plaza_uid"))
                if both_physical:
                    continue # Already checked using a verified physical plaza UID
                current_amount=money(s_now["total_collection_amount_reported"])
                prior_amount=money(s_old["total_collection_amount_reported"])
                if current_amount is None or prior_amount is None:
                    excluded[(m,period,"unresolved_source_missing_amount")]+=1
                    continue
                if prior_amount<=0:
                    excluded[(m,period,"unresolved_source_nonpositive_baseline")]+=1
                    continue
                label=(r_now.get("plaza_name_reported") or "Unidentified source plaza").lstrip("'")
                office=(r_now.get("piu_reported") or "").lstrip("'")
                ro=(r_now.get("ro_reported") or "").lstrip("'")
                out=make_alert(period,"source",reported_uid,label,
                    current_amount,prior_amount,m,previous,
                    metadata={"state":None,"invitId":None,"assetId":None,
                              "sourcePiu":office,"sourceRo":ro,
                              "qualification":"unverified_ihmcl_reported_identity",
                              "comparisonPlazas":None,"matchedPanelComplete":False})
                if out is not None:
                    alerts.append(out)
                    source_only_alerts+=1
    entity_names={
        "invit":{t["id"]:t["name"] for t in trusts["trusts"]},
        "asset":{a["id"]:a["name"] for a in assets["assets"]},
    }
    for source,kind in ((perf["portfolios"],"invit"),(perf["assets"],"asset")):
        for r in source:
            if r["collectionGrowthPct"] is None:
                continue
            delta=Decimal(r["collectionGrowthPct"])
            if abs(delta)<=THRESHOLD:
                continue
            current=money(r["collectionCurrentCr"])
            previous=money(r["collectionPreviousCr"])
            out=make_alert(r["period"],kind,r["id"],entity_names[kind][r["id"]],
                           current*CR if current is not None else None,
                           previous*CR if previous is not None else None,
                           r["month"],r["previousMonth"],
                           metadata={
                             "state":None,"invitId":r["id"] if kind=="invit" else None,
                             "assetId":r["id"] if kind=="asset" else None,
                             "qualification":r["comparisonStatus"],
                             "comparisonPlazas":r["validPairedPlazas"],
                             "matchedPanelComplete":r["samePanelComplete"],
                             "panelCoverageCurrentPct":r["panelCoverageCurrentPct"],
                           })
            if out is not None:
                alerts.append(out)
    for row in perf["national"]:
        if row["collectionGrowthPct"] is None:
            continue
        cur=money(row["collectionCurrentCr"])
        prev=money(row["collectionPreviousCr"])
        out=make_alert(row["period"],"national","national-ihmcl","India · reported ETC network",
                       cur*CR if cur is not None else None,prev*CR if prev is not None else None,
                       row["month"],row["previousMonth"],
                       metadata={"state":None,"invitId":None,"assetId":None,
                                 "qualification":"complete_reported_network_not_like_for_like",
                                 "comparisonPlazas":row["currentSourceRows"],
                                 "matchedPanelComplete":False})
        if out is not None:
            alerts.append(out)
    alerts.sort(key=lambda r:(r["month"],r["period"],r["entityType"],r["id"]))
    # Never output default low-amplitude changes. 10% EXACT is not an alert.
    if any(abs(Decimal(r["changePct"]))<=THRESHOLD for r in alerts):
        raise ValueError("A <=10% change incorrectly entered the alert ledger")

    review=[{"month":m,"period":period,"reason":reason,"excludedSourceRows":count}
            for (m,period,reason),count in sorted(excluded.items())]
    as_of=overview["manifest"]["end"]
    latest=[r for r in alerts if r["month"]==as_of]
    by_type=Counter(r["entityType"] for r in latest)
    counts=Counter((r["month"],r["period"],r["direction"]) for r in alerts)
    persist(root,"alert-timeline.json",{
        "schemaVersion":1,
        "asOfMonth":as_of,
        "months":[{
            "month":m,
            **{period:{direction:counts[m,period,direction] for direction in ("up","down")}
               for period in ("mom","yoy")},
        } for m in months],
    })
    persist(root,"alerts.json",{
        "schemaVersion":1, "thresholdPct":"10", "strictGreaterThan":True,
        "currency":"INR","displayUnit":"INR crore",
        "asOfMonth":as_of,"availableMonths":months,"alerts":alerts,"reviewExclusions":review,
        "provisionalSourceOnlyAlertCount":source_only_alerts,
        "latestTotals":{"count":len(latest),"byEntityType":dict(by_type),
                        "yoy":sum(r["period"]=="yoy" for r in latest),
                        "mom":sum(r["period"]=="mom" for r in latest)},
        "policy":{
         "plaza":"Same corroborated physical NHAI UID in both months, non-duplicate accepted source rows and known collection amounts. Toll ownership is NOT inferred when legal status differs or is unknown.",
         "source":"A separately marked provisional comparison of the same IHMCL source-reported plaza name plus PIU/RO identifier across both months when at least one month lacks corroborated matching physical NHAI identity. Duplicate source labels within either month are excluded. It is NOT a verified physical plaza identity or owner.",
         "asset_invit":"Same verified physical plaza panel under unchanged asset/InvIT toll rights in both periods, inherited from independent performance audit. Partial panels are separately labelled.",
         "national":"Only source-complete monthly network totals; network membership can vary.",
         "threshold":"Only deviations with |(current/prior - 1)*100| strictly GREATER THAN 10% are stored. Exact 10% is not an alert.",
         "baseline":"Earlier source amount must be strictly positive; missing or zero baseline is unclassifiable, not zero growth.",
         "seasonality":"Year-on-year is preferred to month-on-month. Day counts, holidays, toll tariffs, closures and diversions can move the signal; flags are not causal findings.",
        }
    })
    persist(root,"vehicles.json",{
        "schemaVersion":1,"currency":"INR","asOfMonth":as_of,
        "classes":[{"id":c,"label":n} for c,n in CLASSES],
        "national":national_class,"invits":trust_class,"assets":asset_class,"states":state_class,
        "limitations":[
         "Class totals aggregate original reported vehicle-class amount and transaction cells; where a row contains a blank, known subtotal is not complete.",
         "Reported class totals may differ from overall source totals; no forced reconciliation or source rewriting is applied.",
         "The trust/asset segments contain only source rows with independently verified full-month toll rights; they are NOT the entire IHMCL network.",
         "Class labels reproduce six PDF classes. Transaction counts are ETC transactions, not distinct vehicles or PCUs."
        ]
    })
    states=set(item["state"] for item in state_summary)
    unknown_states=sorted(states-set(ANCHORS))
    persist(root,"geography.json",{
      "schemaVersion":1,"asOfMonth":as_of,
      "currency":"INR","amountUnit":"INR crore",
      "level":"state_or_UT_of_corroborated_NHAI_plaza",
      "geoPointInterpretation":"Approximate state or UT capital-area reference anchor ONLY. NOT GPS coordinates of individual toll plazas.",
      "records":state_summary,
      "unpositionedStates":unknown_states,
      "verifiedSourceRows":accepted_rows,
      "excludedDuplicatePhysicalRows":duplicate_rows,
      "unlinkedSourceRows":total_rows-(accepted_rows+duplicate_rows),
      "limitations":[
       "Only accepted, non-duplicate NHAI plaza identities are geoclassified; unmatched national ETC collections are excluded rather than misassigned.",
       "Aggregates use raw recorded plaza-level collections; some physical plazas have no valid InvIT toll-right attribution.",
       "Individual road-plaza coordinates are unavailable in the imported NHAI master. Reference markers are illustrative state locations, never plaza GPS pins.",
       "A state with missing collection cells shows a known subtotal; a complete amount exists only when every included plaza has a source amount."
      ],
      "anchorsSource":"Approximate state/UT capital-area display anchors. Non-survey reference coordinates, not IHMCL or NHAI toll-plaza coordinates."
    })
    result={"status":"built","sourceRows":total_rows,"acceptedRows":accepted_rows,"excludedDuplicates":duplicate_rows,
            "alerts":len(alerts),"latestAlerts":len(latest),
            "provisionalSourceOnlyAlerts":source_only_alerts,
            "nationalVehicleRows":len(national_class),"invitVehicleRows":len(trust_class),
            "assetVehicleRows":len(asset_class),"stateVehicleRows":len(state_class),
            "stateMonthRows":len(state_summary),"unpositionedStates":unknown_states}
    print(json.dumps(result,indent=2))
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",default=".")
    args=parser.parse_args()
    run(args.root)


if __name__=="__main__":
    main()
