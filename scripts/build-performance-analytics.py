#!/usr/bin/env python3
"""Build conservative national and like-for-like InvIT/asset ETC comparisons.

Only source records accepted, non-duplicate, and attributed to the same verified
InvIT *and* asset under full-month toll rights may enter a like-for-like pair.
No owner is inferred from a current plaza contractor. National comparisons use
only complete reported-month collections and are *not* stable-plaza comparisons.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path


CRORE = Decimal("10000000")
EMPTY = (None, "")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return csv.DictReader(f).__iter__(), f  # intentionally not consumed


def load_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def month_shift(value, difference):
    year, month = map(int, value.split("-"))
    tick = year * 12 + month - 1 + difference
    if tick < 0:
        raise ValueError("Invalid month shift")
    return f"{tick // 12:04d}-{tick % 12 + 1:02d}"


def decimal_or_none(value):
    if value in EMPTY:
        return None
    return Decimal(str(value))


def string_decimal(value):
    return None if value is None else format(value, "f")


def pct(current, previous):
    if current is None or previous is None or previous <= 0:
        return None
    return string_decimal(((current / previous) - 1) * 100)


def ratio_rupees_per_transaction(amount_inr, transaction_count):
    if amount_inr is None or transaction_count is None or transaction_count <= 0:
        return None
    return string_decimal(amount_inr / Decimal(transaction_count))


def source_matrix(path):
    """Return date-indexed accepted records carrying dated InvIT toll-rights.

    Malformed values and double-assignment are hard errors. Never replace
    missing source amounts/transactions with zero.
    """
    by_trust = defaultdict(lambda: defaultdict(dict))
    by_asset = defaultdict(lambda: defaultdict(dict))
    for row in load_rows(path):
        if row["identity_status"] != "accepted" or row["duplicate_plaza_month"].lower() == "true":
            continue
        if row.get("attribution_status") != "full_month_toll_rights":
            continue
        uid = row["plaza_uid"]
        trust = row.get("attributed_invit_id", "")
        asset = row.get("attributed_asset_id", "")
        if not uid or not trust or not asset:
            raise ValueError("Full-month toll attribution missing physical identity or owner")
        entry = {
            "amount": decimal_or_none(row.get("total_collection_amount_reported")),
            "transactions": int(row["total_etc_transaction_count"])
            if row.get("total_etc_transaction_count") not in EMPTY else None,
            "asset": asset,
            "trust": trust,
        }
        for bucket, key in ((by_trust, trust), (by_asset, asset)):
            location = bucket[key][row["month"]]
            if uid in location:
                raise ValueError("Duplicate accepted physical toll plaza in one period: " + str((key, row["month"], uid)))
            location[uid] = entry
    return by_trust, by_asset


def compare_panel(current, previous, *, entity_type, entity_id, period, current_month, previous_month):
    """Compare same NHAI identities with full-month rights in BOTH source months.

    A valid paired plaza must report BOTH source amount and ETC transaction
    count in BOTH months, so the totals and per-transaction yield use one panel.
    """
    same_ids = sorted(set(current) & set(previous))
    if entity_type == "trust":
        # The dict key itself ensures both observations belong to the SAME InvIT.
        # The corresponding concession may have been reassigned within its trust,
        # which is why the exact asset identity is checked below as well.
        same_ids = [uid for uid in same_ids if current[uid]["asset"] == previous[uid]["asset"]]
    elif entity_type == "asset":
        # Compare physical operation under unchanged, fully verified toll
        # rights. A transfer between two InvITs is an ownership boundary, not
        # like-for-like same-owner growth for an underlying road concession.
        same_ids = [uid for uid in same_ids if current[uid]["trust"] == previous[uid]["trust"]]
    valid = [uid for uid in same_ids
             if all(current[uid][k] is not None and previous[uid][k] is not None
                    for k in ("amount", "transactions"))]
    a_now = sum((current[uid]["amount"] for uid in valid), Decimal(0))
    a_prev = sum((previous[uid]["amount"] for uid in valid), Decimal(0))
    n_now = sum(current[uid]["transactions"] for uid in valid)
    n_prev = sum(previous[uid]["transactions"] for uid in valid)
    comparable = bool(valid)
    total_current = len(current)
    total_previous = len(previous)
    return {
        "month": current_month, "previousMonth": previous_month,
        "period": period, "type": entity_type, "id": entity_id,
        "currentPlazas": total_current, "previousPlazas": total_previous,
        "sharedPhysicalPlazas": len(same_ids),
        "validPairedPlazas": len(valid),
        "panelCoverageCurrentPct": string_decimal(Decimal(len(valid)) / Decimal(total_current) * 100) if total_current else None,
        "panelCoveragePreviousPct": string_decimal(Decimal(len(valid)) / Decimal(total_previous) * 100) if total_previous else None,
        "samePanelComplete": comparable and len(valid) == total_current == total_previous,
        "collectionCurrentCr": string_decimal(a_now / CRORE) if comparable else None,
        "collectionPreviousCr": string_decimal(a_prev / CRORE) if comparable else None,
        "transactionsCurrent": n_now if comparable else None,
        "transactionsPrevious": n_prev if comparable else None,
        "collectionGrowthPct": pct(a_now, a_prev) if comparable else None,
        "transactionsGrowthPct": pct(Decimal(n_now), Decimal(n_prev)) if comparable else None,
        "revenuePerTransactionCurrent": ratio_rupees_per_transaction(a_now, n_now) if comparable else None,
        "revenuePerTransactionPrevious": ratio_rupees_per_transaction(a_prev, n_prev) if comparable else None,
        "comparisonStatus": "complete_same_plaza_panel" if comparable and len(valid) == total_current == total_previous
                            else "partial_same_plaza_panel" if comparable else "no_comparable_eligible_plazas",
    }


def national_comparisons(national, months):
    by_month = {r["month"]: r for r in national}
    answer = []
    for m in months:
        cur = by_month[m]
        for period, n in (("mom", -1), ("yoy", -12)):
            p = month_shift(m, n)
            prior = by_month.get(p)
            full_now = decimal_or_none(cur["collectionCompleteCr"])
            full_prev = decimal_or_none(prior["collectionCompleteCr"]) if prior else None
            trans_now = cur.get("transactions")
            trans_prev = prior.get("transactions") if prior else None
            amount_now_inr = full_now * CRORE if full_now is not None else None
            answer.append({
                "month": m, "previousMonth": p, "period": period, "type": "national",
                "comparisonStatus": (
                    "complete_reported_months" if full_now is not None and full_prev is not None else
                    "missing_baseline_month" if prior is None else "incomplete_reported_collection_month"
                ),
                "currentSourceRows": cur["sourceRows"],
                "previousSourceRows": prior["sourceRows"] if prior else None,
                "collectionCurrentCr": string_decimal(full_now),
                "collectionPreviousCr": string_decimal(full_prev),
                "collectionGrowthPct": pct(full_now, full_prev),
                "transactionsCurrent": trans_now,
                "transactionsPrevious": trans_prev,
                "transactionsGrowthPct": pct(Decimal(trans_now) if trans_now is not None else None,
                                              Decimal(trans_prev) if trans_prev is not None else None),
                "revenuePerTransactionCurrent": ratio_rupees_per_transaction(amount_now_inr, trans_now),
                "revenuePerTransactionPrevious": ratio_rupees_per_transaction(
                    full_prev * CRORE if full_prev is not None else None, trans_prev),
                "basis": "reported_network_not_constant_plaza_universe",
            })
    return answer


def build(root):
    root = Path(root)
    base = root / "dashboard/data"
    overview = json.loads((base / "overview.json").read_text(encoding="utf-8"))
    invits = json.loads((base / "invits.json").read_text(encoding="utf-8"))
    assets = json.loads((base / "assets.json").read_text(encoding="utf-8"))
    months = [r["month"] for r in overview["national"]]
    if len(months) != len(set(months)) or months != sorted(months):
        raise ValueError("National months are missing, repeated or not sorted")
    trust_matrix, asset_matrix = source_matrix(root / "data/asset-analytics/plaza-month.csv")
    trust_ids = sorted(t["id"] for t in invits["trusts"])
    asset_ids = sorted(a["id"] for a in assets["assets"])
    valid_trust = set(trust_ids)
    valid_assets = set(asset_ids)
    if set(trust_matrix) - valid_trust or set(asset_matrix) - valid_assets:
        raise ValueError("Source attribution resolves to unknown researched entities")
    national = national_comparisons(overview["national"], months)
    portfolio = []
    road = []
    for period, diff in (("mom", -1), ("yoy", -12)):
        for month in months:
            prior = month_shift(month, diff)
            for uid in trust_ids:
                portfolio.append(compare_panel(
                    trust_matrix[uid].get(month, {}), trust_matrix[uid].get(prior, {}),
                    entity_type="trust", entity_id=uid, period=period,
                    current_month=month, previous_month=prior))
            for uid in asset_ids:
                now = asset_matrix[uid].get(month, {})
                before = asset_matrix[uid].get(prior, {})
                # Export only comparisons with some full-month eligible data in
                # the current/baseline month; no fake zero data for HAM roads.
                if not now and not before:
                    continue
                road.append(compare_panel(
                    now, before, entity_type="asset", entity_id=uid, period=period,
                    current_month=month, previous_month=prior))
    result = {
        "schema_version": 1,
        "currency": "INR",
        "displayUnit": "INR crore",
        "asOfSourceMonth": months[-1],
        "policies": {
            "national": "Reported network totals use only months whose complete source collection totals are populated. The plaza universe can change, so national MoM/YoY is not like-for-like.",
            "plazaPanel": "Paired physical NHAI plaza IDs must have full-month eligible InvIT toll rights in both months, the same InvIT and project, an accepted unique identity, and both source amount and transaction count present in both periods.",
            "subset": "An incomplete same-plaza panel covers only listed common eligible plazas, not the entire current or historical portfolio. Common-plaza panel size and coverage are shown.",
            "zero": "Unknown amounts, no eligible plazas, missing comparison months, non-positive baseline and missing transaction counts never generate growth or a synthetic zero.",
            "averages": "₹ per ETC transaction is reported total amount divided by ETC transaction count, not the advertised toll tariff, a PCU, or audited company receipts.",
        },
        "national": national,
        "portfolios": portfolio,
        "assets": road,
    }
    (base / "performance.json").write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(json.dumps({
        "nationalComparisons": len(national), "trustComparisons": len(portfolio),
        "assetComparisons": len(road),
        "trustPanelsWithGrowth": sum(x["collectionGrowthPct"] is not None for x in portfolio),
        "assetPanelsWithGrowth": sum(x["collectionGrowthPct"] is not None for x in road),
    }, indent=2))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    build(args.root)
