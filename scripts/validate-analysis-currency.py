#!/usr/bin/env python3
"""Independent audit of owner-confirmed INR normalization and crore conversions.

Raw imported PDF/CSV/JSON and the original registry are never changed.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path


def csv_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def as_decimal(raw):
    if raw is None or raw == "":
        return None
    try:
        return Decimal(str(raw))
    except InvalidOperation as error:
        raise ValueError("Invalid source numeric amount: " + str(raw)) from error


def plain(value):
    return format(value, "f") if value is not None else ""


def check(cond, message):
    if not cond:
        raise AssertionError(message)


def check_money(raw, converted, prefix, factor, per_crore, *, missing_allowed=False):
    amount = as_decimal(raw)
    expected_inr = amount * factor if amount is not None else None
    expected_crore = amount * factor / per_crore if amount is not None else None
    name_inr, name_crore = prefix + "_inr", prefix + "_crore"
    # Exact numeric equality, not string equality: 1.0000000 and 1 are
    # equal INR crore values, even though Decimal preserves differing scales.
    check(as_decimal(converted.get(name_inr, "")) == expected_inr, "Invalid INR conversion: " + prefix)
    check(as_decimal(converted.get(name_crore, "")) == expected_crore, "Invalid crore conversion: " + prefix)
    if missing_allowed:
        check(raw == "" or raw is None, "Missingness inconsistency: " + prefix)


def keyed(rows, names):
    entries = {}
    for row in rows:
        key = tuple(row[k] for k in names)
        check(key not in entries, "Duplicate entity/month " + str(key))
        entries[key] = row
    return entries


def validate(root):
    root = Path(root)
    out = root / "data/asset-analytics"
    config_file = root / "config/analysis-currency.json"
    cfg = json.loads(config_file.read_text(encoding="utf-8"))
    check(cfg["analysis_currency"] == "INR", "Analytical currency must be INR")
    check(cfg["confirmation"]["basis"] == "project_owner_explicit_confirmation", "Currency provenance changed")
    check(cfg["raw_report_heading_explicit_currency"] is False, "Source PDF labeling incorrectly asserted")
    check(cfg["raw_source_amount_unit"] == "unspecified", "Raw source unit must remain unaltered")
    factor = Decimal(cfg["one_source_amount_unit_equals_inr"])
    per_crore = Decimal(cfg["inr_per_crore"])
    check(factor == 1 and per_crore == 10000000, "Currency divisor or raw multiplier altered")

    qa = json.loads((out / "data-quality-summary.json").read_text(encoding="utf-8"))
    check(qa["analysis_currency"] == "INR", "QA summary disagrees on INR")
    check(qa["analysis_currency_basis"] == cfg["confirmation"]["basis"], "QA provenance mismatch")
    check(qa["analysis_inr_per_crore"] == "10000000", "QA INR crore divisor mismatch")
    check(qa["source_units_proven"] is False, "Original PDF label falsely shown as proven")
    expected_config_hash = hashlib.sha256(config_file.read_bytes()).hexdigest()
    check(qa["source_sha256"].get("config/analysis-currency.json") == expected_config_hash,
          "Analytic currency config checksum mismatch")

    raw_traffic = keyed(csv_rows(root / "data/traffic/coverage.csv"), ["month"])
    finance = keyed(csv_rows(out / "source-financial-quality.csv"), ["month"])
    check(set(raw_traffic) == set(finance), "Financial QA does not cover every report month")
    missing_total = 0
    discrepant_total = 0
    for k, original in raw_traffic.items():
        row = finance[k]
        label = k[0]
        missing = int(original.get("missing_total_collection_amount_reported_rows") or "0")
        disputed = int(original.get("source_total_discrepancy_rows") or "0")
        check(row["analysis_currency"] == "INR", label + " currency mismatch")
        check(row["analysis_currency_basis"] == cfg["confirmation"]["basis"], label + " basis mismatch")
        check(row["amount_unit"] == original["amount_unit"], label + " source unit was overwritten")
        check(row["known_collection_subtotal_unscaled"] ==
              original["total_collection_amount_reported_known_subtotal"], label + " changed raw total")
        check(int(row["missing_collection_rows"]) == missing, label + " missing rows changed")
        check(int(row["source_total_disagreement_rows"]) == disputed, label + " differences changed")
        check(row["collection_total_complete"] == ("yes" if missing == 0 else "no"),
              label + " completeness changed")
        check_money(row["known_collection_subtotal_unscaled"], row, "known_collection_subtotal",
                    factor, per_crore)
        full_source = row["known_collection_subtotal_unscaled"] if missing == 0 else ""
        check_money(full_source, row, "complete_month_collection_total", factor, per_crore)
        missing_total += missing
        discrepant_total += disputed
    check(qa["missing_source_collection_total_rows"] == missing_total, "Missing total reconciliation")
    check(qa["source_total_class_sum_disagreement_rows"] == discrepant_total, "Source disagreements reconciliation")

    dashboard = json.loads((root / "dashboard/data.json").read_text(encoding="utf-8"))
    check(dashboard["unit"] == "INR", "Dashboard currency not updated")
    check(dashboard["display_currency"] == "INR crore", "Dashboard display currency not ₹ crore")
    check(dashboard["currency_basis"] == cfg["confirmation"]["basis"], "Dashboard currency provenance lost")
    check(dashboard["inr_per_crore"] == cfg["inr_per_crore"], "Dashboard conversion factor mismatch")
    check(dashboard["raw_source_pdf_unit_label"] == "unspecified", "Dashboard source label overstated")

    validated_counts = {}
    for name, key, completion_key in [
        ("invit", ["month", "invit_id"], "complete_portfolio_etc_collection_total"),
        ("asset", ["month", "asset_id"], "complete_asset_collection_total")
    ]:
        raw_path = out / (name + "-month.csv")
        converted_path = out / (name + "-month-inr.csv")
        originals = keyed(csv_rows(raw_path), key)
        derived = keyed(csv_rows(converted_path), key)
        rendered = keyed(dashboard["portfolio" if name == "invit" else "assets"], key)
        check(set(originals) == set(derived) == set(rendered),
              name + " count mismatch or missing dashboard observation")
        for id_, original in originals.items():
            row = derived[id_]
            dash = rendered[id_]
            for field in original:
                check(row.get(field) == original[field],
                      name + " original field overwritten: " + field + ", " + str(id_))
            check(row["analysis_currency"] == cfg["analysis_currency"], name + " analysis currency")
            check(row["analysis_currency_basis"] == cfg["confirmation"]["basis"], name + " basis")
            check(original["amount_unit"] in ("unspecified", "INR"), "Unexpected source unit")
            amount = original["collection_amount_known_subtotal"]
            if int(original["matched_source_rows"]) == 0:
                amount = ""  # Never treat an unmatched zero subtotal as revenue zero
            for field, v in [
                ("collection_amount_known_subtotal", amount),
                ("matched_collection_total", original["matched_collection_total"]),
                (completion_key, original[completion_key])
            ]:
                check_money(v, row, field, factor, per_crore)
                check(dash[field + "_inr"] == row[field + "_inr"],
                      name + " dashboard INR mismatch, " + str(id_))
                check(dash[field + "_crore"] == row[field + "_crore"],
                      name + " dashboard crore mismatch, " + str(id_))
        validated_counts[name + "_months"] = len(originals)

    check(len(raw_traffic) == qa["months"], "Report-month coverage mismatch")
    result = {
        "schema_version": 1,
        "status": "passed",
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "analysis_currency": "INR",
        "currency_basis": cfg["confirmation"]["basis"],
        "source_pdf_heading_currency": "unspecified",
        "raw_to_inr_multiplier": "1",
        "inr_per_crore": "10000000",
        "months": len(raw_traffic),
        "missing_source_amount_rows": missing_total,
        "source_amount_discrepancy_rows": discrepant_total,
        **validated_counts,
        "checks": "Decimal-perfect INR and crore conversion; no source-value changes; missing amounts remain missing; dashboard, companion tables and source month checksums reconcile",
    }
    (out / "currency-validation.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    print(json.dumps(validate(args.root), indent=2))
