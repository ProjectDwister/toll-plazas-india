#!/usr/bin/env python3
"""Independently validate archived IHMCL outputs without changing any data.

This checks the published CSV, JSON, metadata and original-PDF bundle. PDF
table extraction remains the importer's responsibility; this deliberately
does not use either parser to establish the integrity of its output.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import urlparse

MONTH = re.compile(r"20\d{2}-(?:0[1-9]|1[0-2])\Z")
MONEY = re.compile(r"-?\d+(?:\.\d+)?\Z")
COUNT_SUFFIX = "_etc_transaction_count"
AMOUNT_SUFFIX = "_collection_amount_reported"
FILES = ("etc-traffic.csv", "etc-traffic.json", "source-metadata.json", "source.pdf")


class ValidationError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def count(value, label):
    require(isinstance(value, int) and not isinstance(value, bool) and value >= 0,
            f"{label}: expected a non-negative integer, got {value!r}")
    return value


def amount(value, label):
    require(isinstance(value, str) and bool(MONEY.fullmatch(value)),
            f"{label}: expected an exact decimal string, got {value!r}")
    try:
        parsed = Decimal(value)
    except InvalidOperation as error:
        raise ValidationError(f"{label}: invalid decimal") from error
    require(parsed.is_finite(), f"{label}: non-finite amount")
    return parsed


def numeric(value, kind, label):
    return count(value, label) if kind == "count" else amount(value, label)


def scalar_csv(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    text = str(value)
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        if not MONEY.fullmatch(value):
            return "'" + value
    return text


def marked_fields(record, field):
    value = record.get(field, "")
    require(isinstance(value, str), f"{field} must be a pipe-delimited string")
    return set(filter(None, value.split("|")))


def class_fields(record):
    def aggregate(prefix):
        return prefix == "total" or prefix.startswith(("source_", "calculated_", "observed_"))
    counts = {key[:-len(COUNT_SUFFIX)] for key in record if key.endswith(COUNT_SUFFIX)}
    amounts = {key[:-len(AMOUNT_SUFFIX)] for key in record if key.endswith(AMOUNT_SUFFIX)}
    counts = {prefix for prefix in counts if not aggregate(prefix)}
    amounts = {prefix for prefix in amounts if not aggregate(prefix)}
    require(counts == amounts, f"Unpaired vehicle-class numeric columns: {sorted(counts ^ amounts)}")
    return sorted(counts)


def month_range(start, end):
    require(bool(MONTH.fullmatch(start)) and bool(MONTH.fullmatch(end)), "Months must be YYYY-MM")
    require(start <= end, "Start month is after end month")
    year, month = map(int, start.split("-"))
    result = []
    while f"{year:04d}-{month:02d}" <= end:
        result.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return result


def validate_month(directory, expected_month=None):
    directory = Path(directory)
    expected_month = directory.name if expected_month is None else expected_month
    require(bool(MONTH.fullmatch(expected_month)), f"Invalid monthly directory: {directory}")
    for name in FILES:
        require((directory / name).is_file() and (directory / name).stat().st_size > 0,
                f"{expected_month}: missing or empty {name}")
    metadata = json.loads((directory / "source-metadata.json").read_text(encoding="utf-8"))
    payload = json.loads((directory / "etc-traffic.json").read_text(encoding="utf-8"))
    require(payload.get("source") == metadata, f"{expected_month}: embedded and standalone metadata differ")
    require(metadata.get("month") == expected_month, f"{expected_month}: metadata reporting month differs")
    source_url = metadata.get("source_url", "")
    parsed_url = urlparse(source_url)
    require(parsed_url.scheme == "https" and parsed_url.hostname in ("ihmcl.co.in", "www.ihmcl.co.in"),
            f"{expected_month}: source URL is not official HTTPS IHMCL")
    if parsed_url.path.lower().endswith(".zip") or metadata.get("source_archive_url"):
        require(metadata.get("source_archive_url") == source_url,
                f"{expected_month}: ZIP source and archive URL differ")
        require(bool(metadata.get("source_archive_member")), f"{expected_month}: missing ZIP member provenance")
        require(bool(re.fullmatch(r"[0-9a-f]{64}", metadata.get("source_archive_sha256", ""))),
                f"{expected_month}: missing archive checksum")
    body = (directory / "source.pdf").read_bytes()
    require(body.startswith(b"%PDF-"), f"{expected_month}: archived source is not a PDF")
    digest = hashlib.sha256(body).hexdigest()
    require(metadata.get("source_pdf_sha256") == digest, f"{expected_month}: archived PDF checksum differs")
    pages = count(metadata.get("page_count"), "page_count")
    require(pages > 0, f"{expected_month}: no source pages")
    records = payload.get("records")
    require(isinstance(records, list) and bool(records), f"{expected_month}: records are missing or empty")
    require(metadata.get("plaza_rows") == len(records), f"{expected_month}: metadata row count differs")
    unit = metadata.get("amount_unit")
    require(unit in ("unspecified", "INR"), f"{expected_month}: unsupported amount unit {unit!r}")
    if unit == "INR":
        require(bool(metadata.get("unit_source_url")), f"{expected_month}: INR has no evidence URL")
        require(metadata.get("unit_status") not in (None, "not_labelled_in_report", "unspecified"),
                f"{expected_month}: INR has no established unit status")
    keys = set(records[0])
    prefixes = class_fields(records[0])
    declared_classes = metadata.get("vehicle_classes")
    require(isinstance(declared_classes, list), f"{expected_month}: vehicle_classes metadata missing")
    declared_prefixes = [str(value).lower().replace("-", "_") for value in declared_classes]
    require(len(declared_prefixes) == len(set(declared_prefixes)) and set(declared_prefixes) == set(prefixes),
            f"{expected_month}: declared vehicle classes differ from record columns")
    identities = set()
    labels = Counter()
    per_page = Counter()
    missing_cells = Counter()
    complete_disagreements = []
    totals = {"count": [], "amount": []}
    for index, record in enumerate(records, 1):
        label = f"{expected_month} row {index}"
        require(set(record) == keys, f"{label}: inconsistent record columns")
        require(record.get("month") == expected_month, f"{label}: wrong reporting month")
        require(record.get("source_url") == source_url, f"{label}: source URL differs from metadata")
        require(record.get("amount_unit") == unit, f"{label}: monetary unit differs from metadata")
        page = count(record.get("source_page"), f"{label} source_page")
        require(1 <= page <= pages, f"{label}: source page outside PDF")
        per_page[page] += 1
        blank_identity = marked_fields(record, "source_blank_identity_fields")
        for field in ("plaza_name_reported", "piu_reported", "ro_reported"):
            require(field in record, f"{label}: missing identity column {field}")
            if not record[field]:
                require(field in blank_identity, f"{label}: unmarked missing identity {field}")
        name_identity = tuple(record.get(key) for key in ("plaza_name_reported", "piu_reported", "ro_reported"))
        labels[name_identity] += 1
        row_id = record.get("source_row_id")
        code = record.get("netc_plaza_code_reported")
        identity = ("row", row_id) if row_id is not None else (("code", code) if code is not None else ("name", *name_identity))
        require(identity not in identities, f"{label}: duplicate source identity {identity}")
        identities.add(identity)
        dash = marked_fields(record, "source_dash_numeric_fields")
        blank = marked_fields(record, "source_blank_numeric_fields")
        require(not dash.intersection(blank), f"{label}: a cell cannot be both blank and dash")
        for field in dash | blank:
            require(field in record and record[field] is None, f"{label}: missing-cell marker disagrees with {field}")
        row_mismatch = False
        for kind, suffix in (("count", COUNT_SUFFIX), ("amount", AMOUNT_SUFFIX)):
            values = []
            absent = []
            for prefix in prefixes:
                field = prefix + suffix
                if record[field] is None:
                    require(field in dash | blank, f"{label}: unmarked null {field}")
                    absent.append(field)
                    missing_cells[kind] += 1
                else:
                    values.append(numeric(record[field], kind, f"{label} {field}"))
            observed = sum(values, 0 if kind == "count" else Decimal(0))
            calculated = None if absent or not prefixes else observed
            observed_field = "observed_class" + suffix
            if observed_field in record:
                require(numeric(record[observed_field], kind, f"{label} {observed_field}") == observed,
                        f"{label}: observed class subtotal differs from known cells")
            derived_field = "calculated_total" + suffix
            if derived_field in record:
                actual = record[derived_field]
                require((actual is None and calculated is None) or
                        (actual is not None and calculated is not None and numeric(actual, kind, f"{label} {derived_field}") == calculated),
                        f"{label}: derived category total is incorrect or silently fills missing cells")
            if absent:
                require(record.get(f"total_{kind}_calculation_status") == "partial_source_missing",
                        f"{label}: missing categories lack partial calculation status")
            source_field = "source_total" + suffix
            source_total = record.get(source_field)
            if source_field in record and source_total is None:
                require(source_field in dash | blank, f"{label}: unmarked null source total")
            if source_total is not None:
                source_total = numeric(source_total, kind, f"{label} {source_field}")
                expected = source_total
                if calculated is not None and calculated != source_total:
                    row_mismatch = True
                    complete_disagreements.append({"row": index, "kind": kind, "source_page": page,
                        "source_row_id": row_id, "plaza_name_reported": record.get("plaza_name_reported")})
            else:
                expected = calculated
            reconciliation_field = f"total_{kind}_reconciliation"
            if reconciliation_field in record:
                expected_status = ("source_total_missing" if source_total is None else
                                   "incomplete_categories" if calculated is None else
                                   "match" if source_total == calculated else "mismatch")
                require(record[reconciliation_field] == expected_status,
                        f"{label}: source/category reconciliation status is incorrect")
            common_field = "total" + suffix
            actual = record.get(common_field)
            if not prefixes and source_field not in record and metadata.get("total_basis") == "source_reported":
                expected = numeric(actual, kind, f"{label} {common_field}") if actual is not None else None
            require((expected is None and actual is None) or
                    (expected is not None and actual is not None and numeric(actual, kind, f"{label} {common_field}") == expected),
                    f"{label}: common total does not preserve source total or complete-category fallback")
            totals[kind].append(expected)
        if row_mismatch:
            require(record.get("source_total_mismatch") is True,
                    f"{label}: source/category disagreement is not flagged")
    if complete_disagreements:
        noted = metadata.get("validation", {}).get("total_discrepancies", [])
        require(isinstance(noted, list) and len(noted) >= len({item["row"] for item in complete_disagreements}),
                f"{expected_month}: source/category discrepancies absent from validation metadata")
    for kind, suffix in (("count", COUNT_SUFFIX), ("amount", AMOUNT_SUFFIX)):
        field = "total" + suffix
        known = sum((v for v in totals[kind] if v is not None), 0 if kind == "count" else Decimal(0))
        missing = sum(v is None for v in totals[kind])
        value = metadata.get(field)
        require((missing > 0 and value is None) or
                (missing == 0 and value is not None and numeric(value, kind, f"metadata {field}") == known),
                f"{expected_month}: metadata aggregate {field} is incorrect or masks unknown row totals")
        subtotal_field = field + "_known_subtotal"
        missing_field = "missing_" + field + "_rows"
        if missing:
            require(subtotal_field in metadata and missing_field in metadata,
                    f"{expected_month}: incomplete aggregate lacks subtotal and missing-row metadata")
        if subtotal_field in metadata:
            require(numeric(metadata[subtotal_field], kind, subtotal_field) == known,
                    f"{expected_month}: known subtotal differs from records")
        if missing_field in metadata:
            require(metadata[missing_field] == missing, f"{expected_month}: missing-total row count differs")
    with (directory / "etc-traffic.csv").open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        require(reader.fieldnames is not None and len(reader.fieldnames) == len(set(reader.fieldnames)),
                f"{expected_month}: duplicate or missing CSV columns")
        require(set(reader.fieldnames) == keys, f"{expected_month}: CSV and JSON columns differ")
        csv_rows = list(reader)
    require(len(csv_rows) == len(records), f"{expected_month}: CSV and JSON row counts differ")
    for index, (csv_row, record) in enumerate(zip(csv_rows, records), 1):
        require(csv_row == {key: scalar_csv(value) for key, value in record.items()},
                f"{expected_month} row {index}: CSV and JSON values differ")
    return {"month": expected_month, "plaza_rows": len(records), "page_count": pages,
            "amount_unit": unit, "source_pdf_sha256": digest,
            "total_etc_transaction_count": metadata["total_etc_transaction_count"],
            "total_collection_amount_reported": metadata["total_collection_amount_reported"],
            "missing_class_count_cells": missing_cells["count"],
            "missing_class_amount_cells": missing_cells["amount"],
            "source_total_disagreement_rows": len({item["row"] for item in complete_disagreements}),
            "repeated_name_identity_rows": sum(value - 1 for value in labels.values()),
            "file_sha256": {name: sha256(directory / name) for name in FILES}}


def validate_inventory(root):
    """Check a published coverage index against its full stated date range.

    A standalone monthly bundle need not have an index. When an index exists,
    however, neither its summary nor its CSV may silently hide a missing month
    or disagree with the underlying reports.
    """
    root = Path(root)
    index_path = root / "index.json"
    if not index_path.exists():
        return None
    inventory = json.loads(index_path.read_text(encoding="utf-8"))
    expected = month_range(inventory["coverage_start"], inventory["coverage_end"])
    require(inventory.get("expected_months") == expected,
            "index.json: expected months do not cover the declared calendar range")
    require(inventory.get("expected_month_count") == len(expected),
            "index.json: expected month count differs")
    for field in ("available_months", "imported_months"):
        values = inventory.get(field)
        require(isinstance(values, list) and values == sorted(set(values)) and set(values) <= set(expected),
                f"index.json: {field} contains duplicates, an invalid order or out-of-range months")
    imported = inventory["imported_months"]
    available = inventory["available_months"]
    missing = [month for month in expected if month not in imported]
    unavailable = [month for month in expected if month not in available]
    require(inventory.get("missing_months") == missing, "index.json: missing months differ")
    require(inventory.get("unavailable_source_months") == unavailable,
            "index.json: unavailable source months differ")
    require(inventory.get("imported_month_count") == len(imported),
            "index.json: imported month count differs")
    errors = inventory.get("errors")
    require(isinstance(errors, list), "index.json: errors must be a list")
    require(all(isinstance(error, dict) and isinstance(error.get("error"), str) and error["error"]
                for error in errors), "index.json: each source error must contain an explanation")
    status = "complete" if not missing and not unavailable and not errors else "needs_attention"
    require(inventory.get("status") == status, "index.json: coverage status conceals missing data or source errors")
    reports = inventory.get("reports")
    require(isinstance(reports, list) and [row.get("month") for row in reports] == expected,
            "index.json: report entries must cover each expected month once")
    require([row["month"] for row in reports if row.get("status") == "imported"] == imported,
            "index.json: imported month list and report statuses differ")
    total_rows = 0
    for row in reports:
        month = row["month"]
        metadata_path = root / month / "source-metadata.json"
        if row.get("status") != "imported":
            require(not metadata_path.exists(), f"index.json: {month} is marked missing but has archived metadata")
            expected_status = "missing" if month in available else "not_linked_by_source"
            require(row.get("status") == expected_status, f"index.json: {month} missing status disagrees with source availability")
            continue
        for filename in FILES:
            path = root / month / filename
            require(path.is_file() and path.stat().st_size > 0,
                    f"index.json: {month} is imported but {filename} is missing or empty")
        meta = json.loads(metadata_path.read_text(encoding="utf-8"))
        require(row.get("metadata_path") == f"{month}/source-metadata.json",
                f"index.json: {month} metadata path differs")
        require(meta.get("month") == month, f"index.json: {month} metadata month differs")
        for field in ("plaza_rows", "total_etc_transaction_count", "total_collection_amount_reported",
                      "amount_unit", "unit_status", "source_url", "source_pdf_sha256"):
            require(field in row and row[field] == meta.get(field),
                    f"index.json: {month} {field} differs from report metadata")
        require(row.get("layout") == meta.get("layout", "month_column_six_classes"),
                f"index.json: {month} layout differs from report metadata")
        for kind in ("etc_transaction_count", "collection_amount_reported"):
            field = f"missing_total_{kind}_rows"
            require(row.get(field) == meta.get(field, 0),
                    f"index.json: {month} {field} differs from report metadata")
            subtotal = f"total_{kind}_known_subtotal"
            if subtotal in row:
                require(row[subtotal] == meta.get(subtotal, meta.get(f"total_{kind}")),
                        f"index.json: {month} {subtotal} differs from report metadata")
        for field in ("source_dash_numeric_cell_count", "source_blank_numeric_cell_count"):
            if field in row:
                require(row[field] == meta.get("validation", {}).get(field),
                        f"index.json: {month} {field} differs from report metadata")
        discrepancies = meta.get("validation", {}).get("total_discrepancies", [])
        require(isinstance(discrepancies, list), f"index.json: {month} has invalid discrepancy metadata")
        require(row.get("source_total_discrepancy_rows") == len(discrepancies),
                f"index.json: {month} source discrepancy count differs from report metadata")
        total_rows += count(meta.get("plaza_rows"), f"{month} plaza_rows")
    require(inventory.get("plaza_month_rows") == total_rows, "index.json: plaza-month row count differs")
    csv_path = root / "coverage.csv"
    require(csv_path.is_file(), "index.json: companion coverage.csv is missing")
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        required_fields = {"month", "status", "plaza_rows", "total_etc_transaction_count",
                           "total_collection_amount_reported", "amount_unit", "unit_status", "layout",
                           "source_total_discrepancy_rows", "missing_total_etc_transaction_count_rows",
                           "missing_total_collection_amount_reported_rows", "source_url",
                           "source_pdf_sha256", "metadata_path"}
        require(fields is not None and len(fields) == len(set(fields)) and required_fields <= set(fields),
                "coverage.csv: missing or duplicate summary columns")
        csv_rows = list(reader)
    require(csv_rows == [{key: scalar_csv(row.get(key)) for key in fields} for row in reports],
            "coverage.csv: monthly inventory differs from index.json")
    return {"status": status, "coverage_start": expected[0], "coverage_end": expected[-1],
            "expected_month_count": len(expected), "imported_month_count": len(imported),
            "plaza_month_rows": total_rows, "missing_months": missing,
            "unavailable_source_months": unavailable, "source_errors": errors}


def validate_archive(root, start, end, baseline=None, allow_missing=False):
    """Validate requested months, retaining explicit attention items only by opt-in.

    The opt-in also examines every existing monthly directory and the full
    inventory range, so choosing a smaller range cannot hide a damaged report.
    Summary row/month counts describe the requested range; any additional
    validated months are listed separately.
    """
    root = Path(root)
    expected = month_range(start, end)
    reports, errors = [], []
    inventory = None
    try:
        inventory = validate_inventory(root)
    except (ValidationError, OSError, ValueError, TypeError, KeyError) as error:
        errors.append({"file": "index.json", "error": str(error)})
    if allow_missing and inventory is None and not errors:
        errors.append({"file": "index.json", "error": "--allow-missing requires a consistent coverage inventory"})
    recorded_missing = set(inventory["missing_months"]) if inventory else set()
    missing_months = set(recorded_missing)
    tolerated_missing = set()
    months_to_check = set(expected)
    if allow_missing:
        if inventory:
            months_to_check.update(month_range(inventory["coverage_start"], inventory["coverage_end"]))
        if root.is_dir():
            months_to_check.update(path.name for path in root.iterdir() if MONTH.fullmatch(path.name))
    for month in sorted(months_to_check):
        try:
            directory = root / month
            absent = not directory.exists() or (directory.is_dir() and not any(directory.iterdir()))
            if absent:
                missing_months.add(month)
                if allow_missing and month in recorded_missing:
                    tolerated_missing.add(month)
                    continue
            reports.append(validate_month(directory))
        except (ValidationError, OSError, ValueError, TypeError, KeyError) as error:
            errors.append({"month": month, "error": str(error)})
    sources = defaultdict(list)
    for report in reports:
        sources[report["source_pdf_sha256"]].append(report["month"])
    for checksum, months in sources.items():
        if len(months) > 1:
            errors.append({"months": months, "error": "Same source PDF reused across different reporting months", "sha256": checksum})
    if baseline:
        for relative, checksum in baseline.items():
            path = root / relative
            require(not Path(relative).is_absolute() and ".." not in Path(relative).parts,
                    "Baseline paths must stay under the traffic root")
            if not path.is_file() or sha256(path) != checksum:
                errors.append({"file": relative, "error": "Previously imported baseline file changed or is missing"})
    source_errors = inventory["source_errors"] if inventory else []
    unavailable = inventory["unavailable_source_months"] if inventory else []
    valid_months = {report["month"] for report in reports}
    for error in source_errors:
        if not allow_missing or error.get("month") not in valid_months | tolerated_missing:
            errors.append({**error, "file": "index.json", "error": "Source error: " + error["error"]})
    if not allow_missing:
        unchecked_missing = recorded_missing - months_to_check
        if unchecked_missing:
            errors.append({"file": "index.json", "months": sorted(unchecked_missing),
                           "error": "Coverage inventory records missing monthly reports"})
        if unavailable:
            errors.append({"file": "index.json", "months": unavailable,
                           "error": "Coverage inventory records unavailable source months"})
    attention = bool(missing_months or unavailable or source_errors)
    status = "failed" if errors else "needs_attention" if attention else "passed"
    requested_reports = [report for report in reports if report["month"] in expected]
    return {"status": status, "allow_missing": allow_missing, "start_month": start, "end_month": end,
            "expected_months": len(expected), "valid_months": len(requested_reports),
            "plaza_month_rows": sum(report["plaza_rows"] for report in requested_reports),
            "additional_validated_months": sorted(valid_months - set(expected)),
            "missing_months": sorted(missing_months), "unavailable_source_months": unavailable,
            "source_errors": source_errors, "errors": errors, "inventory": inventory, "months": reports}


def resolve_range(root, start=None, end=None):
    if start is None or end is None:
        index_path = Path(root) / "index.json"
        try:
            inventory = json.loads(index_path.read_text(encoding="utf-8"))
            start = start if start is not None else inventory["coverage_start"]
            end = end if end is not None else inventory["coverage_end"]
        except (OSError, ValueError, TypeError, KeyError) as error:
            raise ValidationError(
                f"Cannot infer omitted --start/--end from {index_path}; provide both bounds explicitly"
            ) from error
    require(isinstance(start, str) and isinstance(end, str), "Coverage bounds must be YYYY-MM strings")
    month_range(start, end)
    return start, end


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/traffic"))
    parser.add_argument("--start", help="First YYYY-MM; defaults to index.json coverage_start")
    parser.add_argument("--end", help="Last YYYY-MM; defaults to index.json coverage_end")
    parser.add_argument("--allow-missing", action="store_true",
                        help="Permit inventoried gaps and source outages only when all existing bundles validate; retain needs_attention status")
    parser.add_argument("--baseline", type=Path, help="JSON map of traffic-root-relative file paths to SHA-256; files must remain unchanged")
    parser.add_argument("--report", type=Path, help="Optional JSON output path")
    args = parser.parse_args(argv)
    start, end = resolve_range(args.root, args.start, args.end)
    baseline = json.loads(args.baseline.read_text()) if args.baseline else None
    result = validate_archive(args.root, start, end, baseline, allow_missing=args.allow_missing)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({key: value for key, value in result.items() if key != "months"}, indent=2))
    return 0 if result["status"] == "passed" or (args.allow_missing and result["status"] == "needs_attention") else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValidationError, OSError, ValueError) as error:
        print(f"Traffic validation failed: {error}", file=sys.stderr)
        sys.exit(1)
