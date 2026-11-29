#!/usr/bin/env python3
"""Build a curated, static GitHub Pages dataset from independently validated toll records.

This presentation layer never changes raw PDFs, import files, plaza identity
decisions or dated toll rights. Unmatched / incomplete values remain unknown.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path


CR = Decimal("10000000")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def as_int(value):
    return int(value) if value not in ("", None) else None


def is_true(value):
    return str(value).lower() in ("true", "1", "yes")


def as_rupee_crore(value):
    """Never turn an absent amount into an observed zero."""
    if value is None or value == "":
        return None
    return format(Decimal(str(value)) / CR, "f")


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def parse_list(value):
    if not value:
        return []
    out = json.loads(value)
    if not isinstance(out, list):
        raise ValueError("Expected JSON list, not untrusted text")
    return out


def manifest_for(root, source_months, summary):
    input_names = [
        "config/analysis-currency.json",
        "data/asset-analytics/coverage.csv",
        "data/asset-analytics/invit-month-inr.csv",
        "data/asset-analytics/asset-month-inr.csv",
        "data/asset-analytics/plaza-month.csv",
        "data/asset-analytics/plaza-register.csv",
        "data/asset-analytics/source-financial-quality.csv",
        "data/asset-analytics/priority-review.csv",
        "data/asset-analytics/data-quality-summary.json",
        "data/asset-analytics/currency-validation.json",
        "data/asset-analytics/validation.json",
    ]
    return {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "currency": "INR",
        "display_unit": "INR crore",
        "unit_basis": "project_owner_explicit_confirmation",
        "currency_conversion": "INR / 10000000",
        "source_pdf_unit_label": "unspecified",
        "start": source_months[0],
        "end": source_months[-1],
        "months": len(source_months),
        "source_rows": int(summary["source_rows"]),
        "assets": int(summary["assets_researched"]),
        "invits": int(summary["invits_researched"]),
        "verified_nhai_rows": int(summary["corroborated_nhai_source_rows"]),
        "asset_linked_rows": int(summary["asset_linked_source_rows"]),
        "invit_attributed_rows": int(summary["dated_invit_attributed_source_rows"]),
        "unresolved_source_identities": int(summary["unresolved_ihmcl_source_identities"]),
        "source_missing_collection_rows": int(summary["missing_source_collection_total_rows"]),
        "source_total_disagreements": int(summary["source_total_class_sum_disagreement_rows"]),
        "input_sha256": {name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in input_names},
        "limitations": [
            "Amounts are source ETC/FASTag observations in owner-confirmed INR, not audited concessionaire revenue or distributions.",
            "Known subtotals can be incomplete; a complete total is available only when the verified completeness field is populated.",
            "InvIT observations require corroborated dated ownership and toll rights. Historical affiliations are not current holdings.",
            "Missing observations and amounts are never zero-filled; source PDFs remain unmodified.",
        ],
    }


def build(root):
    root = Path(root)
    derived = root / "data/asset-analytics"
    out = root / "dashboard/data"
    if json.loads((derived / "validation.json").read_text())["status"] != "passed":
        raise ValueError("Run independent asset/InvIT validation before site export")
    audit = json.loads((derived / "currency-validation.json").read_text())
    if audit["status"] != "passed" or audit["analysis_currency"] != "INR":
        raise ValueError("Run independent INR audit before publishing dashboard")
    summary = json.loads((derived / "data-quality-summary.json").read_text())
    currency = json.loads((root / "config/analysis-currency.json").read_text())
    if currency["analysis_currency"] != "INR" or currency["confirmation"]["basis"] != "project_owner_explicit_confirmation":
        raise ValueError("INR analysis provenance changed")
    financial = read_csv(derived / "source-financial-quality.csv")
    coverage = {r["month"]: r for r in read_csv(derived / "coverage.csv")}
    months = [r["month"] for r in financial]
    if months != sorted(set(months)) or len(months) != summary["months"] or set(months) != set(coverage):
        raise ValueError("Missing or duplicated monthly observations")
    manifest = manifest_for(root, months, summary)

    national = []
    for row in financial:
        month = row["month"]
        cov = coverage[month]
        n = int(row["missing_collection_rows"])
        complete = row["collection_total_complete"] == "yes"
        if complete != (n == 0) or row["analysis_currency"] != "INR":
            raise ValueError("Reported collection completeness or INR mismatch " + month)
        national.append({
            "month": month,
            "sourceRows": int(row["plaza_rows"]),
            "transactions": as_int(row["known_transaction_total"]),
            "collectionKnownCr": as_rupee_crore(row["known_collection_subtotal_inr"]),
            "collectionCompleteCr": as_rupee_crore(row["complete_month_collection_total_inr"]) if complete else None,
            "missingAmountRows": n,
            "sourceAmountDisagreements": int(row["source_total_disagreement_rows"]),
            "linkedRows": int(cov["identity_linked_rows"]),
            "linkedPct": float(cov["identity_linked_percent"]),
            "assetLinkedRows": int(cov["asset_linked_rows"]),
            "invitAttributedRows": int(cov["full_month_invit_attributed_rows"]),
            "pdf": row.get("source_url") or "",
        })
    write_json(out / "overview.json", {"manifest": manifest, "national": national})

    trusts = read_csv(derived / "invit-month-inr.csv")
    trust_records = []
    trust_master = {}
    for r in trusts:
        uid = r["invit_id"]
        trust_master[uid] = r["invit_name"]
        scope = int(r["matched_source_rows"])
        known = as_rupee_crore(r["collection_amount_known_subtotal_inr"]) if scope else None
        total = as_rupee_crore(r["complete_portfolio_etc_collection_total_inr"])
        trust_records.append({
            "month": r["month"], "id": uid, "name": r["invit_name"],
            "status": r["data_status"],
            "assetsEligible": int(r["verified_full_month_toll_assets"]),
            "matchedAssets": int(r["assets_with_observed_rows"]),
            "assetsComplete": int(r["assets_with_complete_collections"]),
            "ownershipGapAssets": int(r["ownership_observation_gap_assets"]),
            "partialMonthAssets": int(r["partial_month_assets_excluded"]),
            "plazas": int(r["matched_plazas"]), "rows": scope,
            "collectionKnownCr": known, "collectionCompleteCr": total,
            "matchedCollectionCr": as_rupee_crore(r["matched_collection_total_inr"]),
            "transactionsKnown": as_int(r["transaction_count_known_subtotal"]) if scope else None,
            "transactionsComplete": as_int(r["complete_portfolio_etc_transaction_total"]),
            "expectedTollAssets": as_int(r["expected_operating_toll_asset_count"]),
        })
    if len(trust_records) != len(months) * len(trust_master):
        raise ValueError("Incomplete InvIT/month matrix")
    write_json(out / "invits.json", {"trusts": [{"id": k, "name": v} for k, v in sorted(trust_master.items(), key=lambda kv: kv[1])], "records": trust_records})

    assets = read_csv(derived / "asset-month-inr.csv")
    asset_master = {}
    asset_records = []
    for r in assets:
        uid = r["asset_id"]
        owners = parse_list(r.get("ownership_states"))
        affiliations = sorted({p["invit_id"] for p in owners})
        meta = asset_master.setdefault(uid, {
            "id": uid, "name": r["asset_name"], "spv": r["spv_name"],
            "mode": r["project_mode"], "hasTollRights": is_true(r["toll_collection_entitlement"]),
            "historicalTrustIds": [],
        })
        meta["historicalTrustIds"] = sorted(set(meta["historicalTrustIds"]) | set(affiliations))
        scope = int(r["matched_source_rows"])
        asset_records.append({
            "month": r["month"], "id": uid,
            "status": r["data_status"],
            "expectedPlazas": as_int(r["expected_toll_plazas"]),
            "linkedPlazas": int(r["linked_plazas"]),
            "observedPlazas": int(r["observed_plazas"]),
            "inventoryVerified": is_true(r["plaza_inventory_complete"]),
            "assetCovered": is_true(r["observed_plaza_coverage_complete"]),
            "rows": scope,
            "collectionKnownCr": as_rupee_crore(r["collection_amount_known_subtotal_inr"]) if scope else None,
            "collectionCompleteCr": as_rupee_crore(r["complete_asset_collection_total_inr"]),
            "matchedCollectionCr": as_rupee_crore(r["matched_collection_total_inr"]),
            "transactionsKnown": as_int(r["transaction_count_known_subtotal"]) if scope else None,
            "transactionsComplete": as_int(r["complete_asset_transaction_total"]),
        })
    if len(asset_records) != len(asset_master) * len(months):
        raise ValueError("Incomplete asset/month matrix")
    write_json(out / "assets.json", {
        "assets": sorted(asset_master.values(), key=lambda x: x["name"].casefold()),
        "records": asset_records,
    })

    registers = read_csv(derived / "plaza-register.csv")
    by_uid = {}
    for r in registers:
        uid = r.get("plaza_uid")
        if uid and r.get("data_source") == "nhai":
            by_uid[uid] = {
                "id": uid, "nhaiId": r.get("id") or "",
                "name": r.get("name") or "",
                "state": r.get("state_name") or "",
                "code": r.get("tollplaza_code") or "",
                "road": r.get("nh_no") or "",
                "assetIds": parse_list(r.get("asset_ids") or "[]"),
            }
    plaza_summary = {}
    plaza_records = []
    duplicates = 0
    source_rows_accepted = 0
    for r in read_csv(derived / "plaza-month.csv"):
        if r["identity_status"] != "accepted":
            continue
        source_rows_accepted += 1
        if is_true(r.get("duplicate_plaza_month")):
            duplicates += 1
            continue
        uid = r.get("plaza_uid")
        if not uid:
            raise ValueError("Accepted source row without plaza identity")
        base = by_uid.get(uid) or {
            "id": uid, "nhaiId": "", "name": r["plaza_name_reported"],
            "state": "", "code": "", "road": "", "assetIds": [],
        }
        plaza_summary[uid] = base
        month = r["month"]
        # Monthly source cells remain absent where missing; never infer zero.
        total = r.get("total_collection_amount_reported")
        amount = as_rupee_crore(total)
        plaza_records.append({
            "month": month, "id": uid,
            "transactions": as_int(r.get("total_etc_transaction_count")),
            "collectionCr": amount,
            "attribution": r["attribution_status"],
            "assetId": r.get("attributed_asset_id") or "",
            "invitId": r.get("attributed_invit_id") or "",
            "relatedAssetIds": parse_list(r.get("related_asset_ids") or "[]"),
        })
    seen = set()
    for r in plaza_records:
        key = (r["id"], r["month"])
        if key in seen:
            raise ValueError("Duplicate physical plaza/month escaped exclusion: " + str(key))
        seen.add(key)
    if source_rows_accepted != summary["corroborated_nhai_source_rows"]:
        raise ValueError("Accepted source identity coverage changed")
    plaza_records.sort(key=lambda r: (r["id"], r["month"]))
    write_json(out / "plazas.json", {
        "scope": "accepted_NHAI_identity_only; duplicated physical plaza-months excluded",
        "records": plaza_records,
        "plazas": sorted(plaza_summary.values(), key=lambda r: r["name"].casefold()),
        "acceptedSourceRows": source_rows_accepted,
        "excludedDuplicateRows": duplicates,
        "unresolvedSourceRowsNotInThisView": summary["source_rows"] - source_rows_accepted,
    })

    research = json.loads((root / "config/research/netc-plaza-identities.json").read_text())
    priorities = read_csv(derived / "priority-review.csv")
    review = []
    for r in priorities:
        review.append({
            "priority": r["priority"], "type": r["issue_type"],
            "name": r["plaza"], "assetId": r["asset_id"],
            "sourceIdentity": r["source_identity_id"],
            "months": [r["first_month"], r["last_month"]],
            "rows": int(r["affected_source_rows"]),
            "candidateNhaiIds": r["candidate_nhai_ids"],
            "netc": r.get("netc_code") or "", "netcStatus": r.get("netc_status") or "",
            "action": r.get("required_evidence") or "",
        })
    write_json(out / "quality.json", {
        "researchAsOf": summary["research_as_of"],
        "missingAmountRows": summary["missing_source_collection_total_rows"],
        "amountDisagreementRows": summary["source_total_class_sum_disagreement_rows"],
        "unresolvedIdentities": summary["unresolved_ihmcl_source_identities"],
        "ownershipGaps": summary["ownership_observation_gaps_latest_month"],
        "review": review,
        "netc": [{
            "name": e["plaza"], "code": e["netc_code"], "stateType": e["netc_category"],
            "status": e["status"], "assetId": e["asset_id"],
            "next": e.get("next_action") or "",
        } for e in research["entries"]],
        "sources": {
            "method": "owner-confirmed INR, raw IHMCL headings unspecified",
            "currencyRule": "config/analysis-currency.json",
            "traffic": "data/traffic/README.md",
            "mapping": "docs/asset-mapping.md",
        },
    })

    print(json.dumps({
        "months": len(months), "trusts": len(trust_master), "assets": len(asset_master),
        "accepted_plaza_rows": len(plaza_records),
        "distinct_plazas": len(plaza_summary),
        "unresolved_review_items": len(review),
        "duplicate_rows_excluded": duplicates,
        "outputs": ["overview.json","invits.json","assets.json","plazas.json","quality.json"],
    }, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    build(args.root)
