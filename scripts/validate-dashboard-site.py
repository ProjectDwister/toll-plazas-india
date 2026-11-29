#!/usr/bin/env python3
"""Audit the static public-site payload against independently validated CSVs."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path


CR = Decimal("10000000")


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def checked(statement, message):
    if not statement:
        raise AssertionError(message)


def money(raw):
    return Decimal(raw) / CR if raw not in (None, "") else None


def displayed(raw):
    return Decimal(raw) if raw is not None else None


def audit(root):
    root = Path(root)
    folder = root / "dashboard/data"
    required = ["overview", "invits", "assets", "plazas", "quality"]
    bundles = {name: json.loads((folder / (name + ".json")).read_text(encoding="utf-8")) for name in required}
    overview, trust, asset, plaza, quality = (bundles[n] for n in required)
    manifest = overview["manifest"]
    checked(manifest["currency"] == "INR" and manifest["display_unit"] == "INR crore",
            "Site currency must be user-confirmed INR crore")
    checked(manifest["unit_basis"] == "project_owner_explicit_confirmation"
            and manifest["source_pdf_unit_label"] == "unspecified",
            "Source PDF labeling is distinct from analysis assumption")
    checked(manifest["currency_conversion"] == "INR / 10000000", "Wrong crore divisor")
    for filename, expected in manifest["input_sha256"].items():
        actual = hashlib.sha256((root / filename).read_bytes()).hexdigest()
        checked(actual == expected, "Stale or incorrect public data provenance " + filename)

    def keyed(data, keys):
        result = {}
        for row in data:
            key = tuple(row[key] for key in keys)
            checked(key not in result, "Duplicate dashboard record " + str(key))
            result[key] = row
        return result

    source_fin = keyed(rows(root / "data/asset-analytics/source-financial-quality.csv"), ["month"])
    source_coverage = keyed(rows(root / "data/asset-analytics/coverage.csv"), ["month"])
    months = sorted(source_fin)
    checked(len(months) == manifest["months"], "Missing source months")
    checked((months[0][0], months[-1][0]) == (manifest["start"], manifest["end"]), "Wrong date window")
    national = keyed(overview["national"], ["month"])
    checked(set(national) == set(source_fin), "Site national series incomplete")
    for month, r in source_fin.items():
        d = national[month]
        cov = source_coverage[month]
        checked(d["sourceRows"] == int(r["plaza_rows"]), "Wrong national source rows")
        checked(d["transactions"] == int(r["known_transaction_total"]), "Wrong national transactions")
        checked(displayed(d["collectionKnownCr"]) == money(r["known_collection_subtotal_inr"]),
                "Wrong national known subtotal")
        checked(displayed(d["collectionCompleteCr"]) == money(r["complete_month_collection_total_inr"]),
                "Wrong national complete total: unknown cannot become zero")
        checked(d["missingAmountRows"] == int(r["missing_collection_rows"]), "Wrong missing source rows")
        checked(d["sourceAmountDisagreements"] == int(r["source_total_disagreement_rows"]), "Wrong financial discrepancies")
        checked(d["linkedRows"] == int(cov["identity_linked_rows"]), "Wrong NHAI coverage")
        checked(d["invitAttributedRows"] == int(cov["full_month_invit_attributed_rows"]), "Wrong ownership coverage")

    def verify_scope(kind, exported, filename, completed, keyed_by):
        originals = keyed(rows(root / ("data/asset-analytics/" + filename)), ["month", keyed_by])
        actual = keyed(exported, ["month", "id"])
        checked(set(originals) == set(actual), "Dashboard missing " + kind + " monthly data")
        for identity, source in originals.items():
            r = actual[identity]
            scope = int(source["matched_source_rows"])
            checked(r["rows"] == scope, "Wrong matched source row count " + str(identity))
            known = money(source["collection_amount_known_subtotal_inr"]) if scope else None
            checked(displayed(r["collectionKnownCr"]) == known, "Known source subtotal mismatch " + str(identity))
            checked(displayed(r["collectionCompleteCr"]) == money(source[completed]),
                    "Incomplete source amount displayed as complete " + str(identity))
            checked(displayed(r["matchedCollectionCr"]) == money(source["matched_collection_total_inr"]),
                    "Matched source total mismatch " + str(identity))
            checked(r["transactionsKnown"] == (int(source["transaction_count_known_subtotal"]) if scope else None),
                    "Wrong matched traffic " + str(identity))
        return len(actual)
    trust_count = verify_scope("InvIT", trust["records"], "invit-month-inr.csv",
        "complete_portfolio_etc_collection_total_inr", "invit_id")
    asset_count = verify_scope("asset", asset["records"], "asset-month-inr.csv",
        "complete_asset_collection_total_inr", "asset_id")
    checked(trust_count == len(trust["trusts"]) * manifest["months"], "Missing InvIT months")
    checked(asset_count == len(asset["assets"]) * manifest["months"], "Missing asset months")

    accepted = []
    duplicate = 0
    for row in rows(root / "data/asset-analytics/plaza-month.csv"):
        if row["identity_status"] != "accepted":
            continue
        if row["duplicate_plaza_month"].lower() == "true":
            duplicate += 1
            continue
        accepted.append(row)
    expected_plazas = keyed(accepted, ["month", "plaza_uid"])
    received = keyed(plaza["records"], ["month", "id"])
    checked(set(expected_plazas) == set(received), "Plaza row lost or incorrect duplicate policy")
    checked(plaza["acceptedSourceRows"] == len(accepted) + duplicate, "Accepted source rows mismatch")
    checked(plaza["excludedDuplicateRows"] == duplicate, "Duplicate exclusions changed")
    for identity, raw in expected_plazas.items():
        r = received[identity]
        checked(r["transactions"] == (int(raw["total_etc_transaction_count"]) if raw["total_etc_transaction_count"] else None),
                "Plaza transaction mismatch " + str(identity))
        checked(displayed(r["collectionCr"]) == money(raw["total_collection_amount_reported"]),
                "Plaza missing/known collection mismatch " + str(identity))
        checked(r["attribution"] == raw["attribution_status"] and
                r["assetId"] == (raw.get("attributed_asset_id") or "") and
                r["invitId"] == (raw.get("attributed_invit_id") or ""),
                "Plaza attributed to wrong owner or asset " + str(identity))

    raw_review = rows(root / "data/asset-analytics/priority-review.csv")
    checked(len(quality["review"]) == len(raw_review), "Unresolved review queue truncated")
    checked(quality["missingAmountRows"] == manifest["source_missing_collection_rows"],
            "Missing-collection QA count changed")
    checked(quality["amountDisagreementRows"] == manifest["source_total_disagreements"],
            "Published collection source differences changed")
    checked(quality["unresolvedIdentities"] == manifest["unresolved_source_identities"],
            "Unresolved source identities changed")

    outcome = {
        "status": "passed", "months": len(months), "invit_months": trust_count,
        "asset_months": asset_count, "accepted_plaza_months": len(received),
        "excluded_duplicate_plaza_rows": duplicate, "review_items": len(raw_review),
        "currency": "INR", "collection_display_unit": "INR crore",
        "claim": "All public site records independently reconcile to original validated source, monetary completeness and dated ownership classifications.",
    }
    return outcome


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    print(json.dumps(audit(args.root), indent=2))
