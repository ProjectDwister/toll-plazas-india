#!/usr/bin/env python3
"""Produce evidence-limited InvIT mapping triage, source finance QA and dashboard data.

No source report, raw collection value, legal ownership period or accepted
IHMCL-to-NHAI identity is modified by this reporting layer.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def integer(value):
    return int(value) if str(value or "").strip() else 0


def number_string(value):
    return "" if value is None else str(value)


def currency_value(value, multiplier):
    """Convert an observed source amount exactly; unknown remains unknown."""
    if value is None or value == "":
        return ""
    try:
        return format(Decimal(str(value)) * Decimal(str(multiplier)), "f")
    except (InvalidOperation, ValueError, TypeError) as error:
        raise ValueError("Invalid numeric source collection amount") from error


def analytical_rows(rows, completed_field, multiplier, crore_divisor, config):
    """Add rupee and crore columns without replacing any original source value."""
    output = []
    conversion = multiplier / crore_divisor
    amount_fields = (
        "collection_amount_known_subtotal", "matched_collection_total", completed_field
    )
    for row in rows:
        if row.get("amount_unit") not in ("unspecified", "INR"):
            raise ValueError("Unexpected IHMCL source amount unit: " + str(row.get("amount_unit")))
        values = dict(row)
        values["analysis_currency"] = config["analysis_currency"]
        values["analysis_currency_basis"] = config["confirmation"]["basis"]
        for field in amount_fields:
            original = row.get(field, "")
            if field == "collection_amount_known_subtotal" and not integer(row.get("matched_source_rows")):
                original = ""  # No matched observation: not a measured monetary zero
            values[field + "_inr"] = currency_value(original, multiplier)
            values[field + "_crore"] = currency_value(original, conversion)
        output.append(values)
    return output


def structured(value):
    try:
        result = json.loads(value or "[]")
        return result if isinstance(result, list) else []
    except (ValueError, TypeError):
        return []


def safe_cell(value):
    val = "" if value is None else str(value)
    return "'" + val if val.lstrip().startswith(("=", "+", "-", "@")) else val


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({name: safe_cell(row.get(name)) for name in fields})


def review_priority(row, candidate_asset_uids, latest):
    """Priority is a REVIEW instruction, never a probabilistic ID acceptance."""
    if row.get("asset_id"):
        return "P0" if row["asset_id"] in {"oriental-onbcpl", "nhit-narasannapeta-ranasthalam"} else "P1"
    ids = set(structured(row.get("candidate_uids")))
    if ids & candidate_asset_uids:
        return "P1"
    count = integer(row.get("source_rows"))
    if row.get("last_month") == latest and count >= 12:
        return "P2"
    return "P3"


def build(root):
    root = Path(root)
    out = root / "data/asset-analytics"
    dashboard = root / "dashboard"
    dashboard.mkdir(parents=True, exist_ok=True)
    review = read_csv(out / "mapping-review.csv")
    crosswalk = read_csv(out / "plaza-crosswalk.csv")
    links = read_csv(out / "plaza-asset-links.csv")
    traffic = read_csv(root / "data/traffic/coverage.csv")
    coverage = read_csv(out / "coverage.csv")
    portfolios = read_csv(out / "invit-month.csv")
    assets = read_csv(out / "asset-month.csv")
    netc = json.loads((root / "config/research/netc-plaza-identities.json").read_text(encoding="utf-8"))
    config = json.loads((root / "config/analysis-currency.json").read_text(encoding="utf-8"))
    if (config.get("analysis_currency") != "INR"
            or config.get("confirmation", {}).get("basis") != "project_owner_explicit_confirmation"
            or config.get("raw_source_amount_unit") != "unspecified"
            or config.get("raw_report_heading_explicit_currency") is not False):
        raise ValueError("Unsupported analytical currency provenance; review configuration")
    currency_multiplier = Decimal(config["one_source_amount_unit_equals_inr"])
    crore_divisor = Decimal(config["inr_per_crore"])
    if currency_multiplier != 1 or crore_divisor != 10000000:
        raise ValueError("Unsupported INR/crore scale; reject unverified currency conversion")
    base_coverage = json.loads((out / "coverage.json").read_text(encoding="utf-8"))
    latest = base_coverage["coverage_end"]

    # All observed rows retain original reports and amounts. NETC identity is
    # a separate namespace: do not silently turn a NETC code into an NHAI ID.
    candidate_assets = {l["plaza_uid"] for l in links if l.get("toll_collection_entitlement") == "True"}
    source_id_by_name = {}
    for row in crosswalk:
        name = (row.get("plaza_name_reported") or "").casefold()
        source_id_by_name.setdefault(name, []).append(row)
    evidence_by_plaza = {(e["asset_id"], e["plaza"]): e for e in netc["entries"]}
    triage = []
    for row in review:
        asset_id = row.get("asset_id") or ""
        plaza = row.get("plaza_name_reported") or ""
        lookup = evidence_by_plaza.get((asset_id, plaza))
        level = review_priority(row, candidate_assets, latest)
        triage.append({
            "priority": level,
            "issue_type": "portfolio_plaza" if asset_id else "ihmcl_identity",
            "plaza": plaza,
            "asset_id": asset_id,
            "source_identity_id": row.get("source_identity_id") or "",
            "first_month": row.get("first_month") or "",
            "last_month": row.get("last_month") or "",
            "affected_source_rows": integer(row.get("source_rows")),
            "candidate_nhai_ids": row.get("candidate_uids") or "",
            "netc_code": lookup.get("netc_code", "") if lookup else "",
            "netc_status": lookup.get("status", "") if lookup else "",
            "required_evidence": (lookup.get("next_action") if lookup else
                "Identify an exact physical plaza using primary NHAI/NETC and PIU/RO evidence; review aliases and time boundaries before promoting a match."),
            "source_url": (netc["netc_master_url"] if lookup else ""),
            "note": row.get("review_reason") or "",
        })

    # NETC code conflicts on an already mapped NHAI register identity should
    # appear as a separate review issue, not as extra monthly physical volume.
    netc_open = [e for e in netc["entries"] if e["status"] != "nhai_linked"]
    existing_portfolio = {(r["asset_id"], r["plaza"]) for r in triage if r["asset_id"]}
    for entry in netc_open:
        if (entry["asset_id"], entry["plaza"]) not in existing_portfolio:
            raise ValueError("NETC issue disappeared from primary unresolved registry: " + entry["plaza"])
    all_priorities = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    triage.sort(key=lambda r: (
        all_priorities[r["priority"]], -r["affected_source_rows"], r["asset_id"], r["plaza"].casefold()))
    review_fields = [
        "priority", "issue_type", "plaza", "asset_id", "source_identity_id",
        "first_month", "last_month", "affected_source_rows", "candidate_nhai_ids",
        "netc_code", "netc_status", "required_evidence", "source_url", "note",
    ]
    write_csv(out / "priority-review.csv", triage, review_fields)

    source_finance = []
    for month in traffic:
        missing = integer(month.get("missing_total_collection_amount_reported_rows"))
        diff = integer(month.get("source_total_discrepancy_rows"))
        source_finance.append({
            "month": month["month"],
            "plaza_rows": integer(month.get("plaza_rows")),
            "missing_collection_rows": missing,
            "source_total_disagreement_rows": diff,
            "known_collection_subtotal_unscaled": month.get("total_collection_amount_reported_known_subtotal") or "",
            "known_transaction_total": month.get("total_etc_transaction_count_known_subtotal") or "",
            "amount_unit": month.get("amount_unit") or "unspecified",
            "collection_total_complete": "yes" if missing == 0 else "no",
            "review_priority": "P1" if missing else "P2" if diff else "none",
            "source_url": month.get("source_url") or "",
            "warning": ("Missing source collection cell(s); known subtotal is not a monthly total." if missing else
                "Published amount/class-sum disagreement retained without adjustment." if diff else ""),
        })
    source_finance.sort(key=lambda r: r["month"])
    for row in source_finance:
        if row["amount_unit"] not in ("unspecified", "INR"):
            raise ValueError("An unexpected source amount unit requires re-review before INR conversion")
        amount = row["known_collection_subtotal_unscaled"]
        row["analysis_currency"] = config["analysis_currency"]
        row["analysis_currency_basis"] = config["confirmation"]["basis"]
        row["known_collection_subtotal_inr"] = currency_value(amount, currency_multiplier)
        row["known_collection_subtotal_crore"] = currency_value(amount, currency_multiplier / crore_divisor)
        complete = row["collection_total_complete"] == "yes"
        row["complete_month_collection_total_inr"] = row["known_collection_subtotal_inr"] if complete else ""
        row["complete_month_collection_total_crore"] = row["known_collection_subtotal_crore"] if complete else ""
    financial_fields = list(source_finance[0])
    write_csv(out / "source-financial-quality.csv", source_finance, financial_fields)

    total_months = len(traffic)
    expected = int(base_coverage["report_months"])
    if total_months != expected or len(coverage) != expected or not traffic or [x["month"] for x in source_finance] != sorted(x["month"] for x in traffic):
        raise ValueError("Source-month coverage mismatch; do not publish")
    missing_cells = sum(r["missing_collection_rows"] for r in source_finance)
    source_disagreements = sum(r["source_total_disagreement_rows"] for r in source_finance)
    if sum(x["plaza_rows"] for x in source_finance) != base_coverage["source_rows"]:
        raise ValueError("The financial review does not cover all imported source rows")
    if len(portfolios) != len({(r["month"], r["invit_id"]) for r in portfolios}):
        raise ValueError("Duplicate InvIT/month in dashboard source")
    if len(assets) != len({(r["month"], r["asset_id"]) for r in assets}):
        raise ValueError("Duplicate asset/month in dashboard source")

    converted_portfolios = analytical_rows(portfolios, "complete_portfolio_etc_collection_total",
                                           currency_multiplier, crore_divisor, config)
    converted_assets = analytical_rows(assets, "complete_asset_collection_total",
                                       currency_multiplier, crore_divisor, config)
    write_csv(out / "invit-month-inr.csv", converted_portfolios, list(converted_portfolios[0]))
    write_csv(out / "asset-month-inr.csv", converted_assets, list(converted_assets[0]))

    latest_portfolio = [r for r in portfolios if r["month"] == latest]
    gaps = [{
        "invit_id": r["invit_id"],
        "invit_name": r["invit_name"],
        "month": latest,
        "assets_with_unverified_ownership_observations": integer(r.get("ownership_observation_gap_assets")),
        "data_status": r["data_status"],
        "note": "Do not infer legal ownership for the whole calendar month from earlier quarter-end documents."
    } for r in latest_portfolio if integer(r.get("ownership_observation_gap_assets"))]
    gaps.sort(key=lambda r: -r["assets_with_unverified_ownership_observations"])

    inputs = [
        "data/traffic/coverage.csv", "data/asset-analytics/coverage.json",
        "data/asset-analytics/coverage.csv", "data/asset-analytics/invit-month.csv",
        "data/asset-analytics/asset-month.csv", "data/asset-analytics/mapping-review.csv",
        "data/asset-analytics/plaza-crosswalk.csv", "data/asset-analytics/plaza-asset-links.csv",
        "config/research/netc-plaza-identities.json",
        "config/analysis-currency.json",
    ]
    source_hashes = {p: hashlib.sha256((root/p).read_bytes()).hexdigest() for p in inputs}
    summary = {
        "schema_version": 1,
        "research_as_of": "2026-11-29",
        "months": total_months,
        "range": [traffic[0]["month"], traffic[-1]["month"]],
        "source_rows": base_coverage["source_rows"],
        "corroborated_nhai_source_rows": base_coverage["identity_linked_rows"],
        "asset_linked_source_rows": base_coverage["asset_linked_rows"],
        "dated_invit_attributed_source_rows": base_coverage["invit_attributed_rows"],
        "assets_researched": base_coverage["assets"],
        "spvs_researched": base_coverage["spvs"],
        "invits_researched": base_coverage["invits"],
        "unresolved_ihmcl_source_identities": sum(1 for r in triage if r["issue_type"] == "ihmcl_identity"),
        "unresolved_researched_portfolio_plazas": sum(1 for r in triage if r["issue_type"] == "portfolio_plaza"),
        "confirmed_netc_codes_in_six_priorities": len(netc["entries"]),
        "confirmed_netc_state_plazas": sum(e["netc_category"] == "STATE" for e in netc["entries"]),
        "netc_mappings_still_needing_nhai_resolution": [e["plaza"] for e in netc["entries"] if e["status"] in {"netc_verified_nhai_duplicate_id_unresolved", "netc_verified_current_nhai_code_collision"}],
        "portfolio_plazas_now_with_accepted_nhai_id": [e["plaza"] for e in netc["entries"] if e["status"] == "nhai_linked"],
        "missing_source_collection_total_rows": missing_cells,
        "source_total_class_sum_disagreement_rows": source_disagreements,
        "source_units": sorted(set(row["amount_unit"] for row in source_finance)),
        "source_units_proven": False,  # The source PDF headings do not state INR
        "analysis_currency": config["analysis_currency"],
        "analysis_currency_basis": config["confirmation"]["basis"],
        "analysis_currency_confirmed_on": config["confirmation"]["confirmed_on"],
        "analysis_currency_source_to_inr_multiplier": config["one_source_amount_unit_equals_inr"],
        "analysis_inr_per_crore": config["inr_per_crore"],
        "ownership_observation_gaps_latest_month": gaps,
        "review_priority_counts": dict(sorted(Counter(r["priority"] for r in triage).items())),
        "source_sha256": source_hashes,
        "warnings": [
            "Original IHMCL VC-wise PDF headings do not explicitly label the amount currency. INR (1 source unit = 1 rupee) is the analysis assumption explicitly confirmed by the project owner on 2026-11-29; this is not independent printed-PDF currency verification.",
            "Financial-year IHMCL all-mode ETC aggregates do not establish monthly VC-wise subtotal completeness or a legal InvIT revenue figure.",
            "NETC codes and NHAI IDs are separate namespaces; a shared or inconsistent code cannot prove one-to-one physical identity.",
            "Three N.A.M. Expressway plazas have verified STATE NETC identities, not missing NHAI IDs. Monthly VC-wise coverage and individual source links remain to be established.",
            "The source PDF's missing collection amounts are retained as unknown, never zero-filled; discrepancies are not silently corrected.",
        ],
    }
    (out/"data-quality-summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")

    # The static dashboard presents coverage-qualified figures in INR crores,
    # retaining raw amount values and the project-owner confirmation provenance.
    def slim(rows, fields):
        return [{k: r.get(k) or "" for k in fields} for r in rows]
    data = {
        "schema_version": 1,
        "research_as_of": summary["research_as_of"],
        "data_range": summary["range"],
        "unit": "INR",
        "display_currency": "INR crore",
        "currency_basis": config["confirmation"]["basis"],
        "inr_per_crore": config["inr_per_crore"],
        "raw_source_pdf_unit_label": "unspecified",
        "unit_warning": "INR is confirmed by the project owner for analytical use; source PDF headings do not explicitly state the currency. ETC collections are not audited InvIT revenue.",
        "summary": {k: summary[k] for k in [
            "months", "source_rows", "corroborated_nhai_source_rows", "asset_linked_source_rows",
            "dated_invit_attributed_source_rows", "assets_researched", "invits_researched",
            "unresolved_ihmcl_source_identities", "missing_source_collection_total_rows"]},
        "portfolio": slim(converted_portfolios, [
            "month", "invit_id", "invit_name", "data_status", "verified_full_month_toll_assets",
            "matched_plazas", "matched_source_rows", "ownership_observation_gap_assets",
            "assets_with_complete_collections", "matched_collection_total",
            "matched_transaction_total", "collection_amount_known_subtotal",
            "transaction_count_known_subtotal", "complete_portfolio_etc_collection_total",
            "complete_portfolio_etc_transaction_total",
            "collection_amount_known_subtotal_inr", "collection_amount_known_subtotal_crore",
            "matched_collection_total_inr", "matched_collection_total_crore",
            "complete_portfolio_etc_collection_total_inr", "complete_portfolio_etc_collection_total_crore",
        ]),
        "assets": slim(converted_assets, [
            "month","asset_id","asset_name","spv_name","project_mode","toll_collection_entitlement",
            "expected_toll_plazas","linked_plazas","observed_plazas","data_status",
            "matched_source_rows","matched_collection_total","matched_transaction_total",
            "collection_amount_known_subtotal","transaction_count_known_subtotal",
            "complete_asset_collection_total","complete_asset_transaction_total",
            "collection_amount_known_subtotal_inr","collection_amount_known_subtotal_crore",
            "matched_collection_total_inr","matched_collection_total_crore",
            "complete_asset_collection_total_inr","complete_asset_collection_total_crore",
        ]),
        "coverage": slim(coverage, [
            "month","source_rows","identity_linked_rows","identity_linked_percent",
            "asset_linked_rows","full_month_invit_attributed_rows",
            "source_missing_collection_rows","duplicate_plaza_month_rows",
        ]),
        "netc_research": [{"plaza": p["plaza"],"asset_id":p["asset_id"],"netc_code":p["netc_code"],
                           "status":p["status"]} for p in netc["entries"]],
        "latest_ownership_evidence_gaps": gaps,
        "caveat": "Currency is INR based on the project owner's direct confirmation; PDF headings remain unlabeled. ₹ crore values are divided by 10,000,000. Trend lines are observed matched ETC subtotals and may change solely because matching or ownership coverage changes. Only explicitly populated complete-total fields are complete portfolio/asset ETC totals. HAM/annuity assets have no InvIT toll-income allocation.",
    }
    (dashboard/"data.json").write_text(json.dumps(data,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    print(json.dumps({k: summary[k] for k in [
        "source_rows", "unresolved_ihmcl_source_identities",
        "unresolved_researched_portfolio_plazas", "missing_source_collection_total_rows",
        "source_total_class_sum_disagreement_rows"]},indent=2))
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    build(args.root)


if __name__ == "__main__":
    main()
