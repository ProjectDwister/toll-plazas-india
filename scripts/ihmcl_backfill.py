"""Validated monthly imports and an explicit coverage inventory."""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
from functools import lru_cache
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

from ihmcl_sources import INDEX_URL, cached_pdf, catalog_from_index, download, month_range

REQUIRED_FILES = ("etc-traffic.csv", "etc-traffic.json", "source-metadata.json", "source.pdf")
WARNINGS = [
    "Counts are monthly ETC/FASTag transactions, not unique vehicles, PCU or all road traffic.",
    "Amounts are raw source ETC collections, not all-mode or audited concessionaire revenue.",
    "An unspecified monetary unit is not a verified INR declaration; amounts are not rescaled.",
    "Source dashes and blanks remain null, with their affected fields recorded; they are not assumed zero.",
    "Published row totals are retained where supplied; class sums are separately reconciled.",
    "Plaza labels do not establish stable NHAI IDs, road ownership or InvIT membership.",
    "IHMCL may revise figures after settlement, reconciliation or allocation adjustments.",
]


def aggregate(records, field, *, money=False):
    known = [r.get(field) for r in records if r.get(field) is not None]
    subtotal = sum((Decimal(str(x)) for x in known), Decimal(0)) if money else sum(known)
    rendered = format(subtotal, "f") if money else subtotal
    missing = len(records) - len(known)
    return (None if missing else rendered), rendered, missing


def extract_report(pdf_path, source_url, expected_month, amount_unit="unspecified"):
    if expected_month < "2025-01":
        from ihmcl_legacy import extract_legacy_pdf
        return extract_legacy_pdf(pdf_path, source_url, expected_month, amount_unit)
    from ihmcl_modern import extract_modern_pdf
    return extract_modern_pdf(pdf_path, source_url, expected_month, amount_unit)


@lru_cache(maxsize=1)
def integrity_validator():
    spec = importlib.util.spec_from_file_location("ihmcl_integrity", Path(__file__).with_name("validate-traffic.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def existing_report(target, expected_month):
    target = Path(target)
    present = [name for name in REQUIRED_FILES if (target / name).exists()]
    if not present:
        return None
    if len(present) != len(REQUIRED_FILES) or any((target / name).stat().st_size == 0 for name in REQUIRED_FILES):
        raise ValueError(f"Incomplete existing output for {expected_month}; review before replacing it")
    metadata = json.loads((target / "source-metadata.json").read_text())
    if metadata.get("month") != expected_month:
        raise ValueError(f"Stored report month disagrees with directory {expected_month}")
    if hashlib.sha256((target / "source.pdf").read_bytes()).hexdigest() != metadata.get("source_pdf_sha256"):
        raise ValueError(f"Stored PDF checksum failed for {expected_month}")
    if not metadata.get("plaza_rows"):
        raise ValueError(f"Stored report has no plaza rows for {expected_month}")
    integrity_validator().validate_month(target, expected_month=expected_month)
    return metadata


def import_one(pdf_path, source, target, write_outputs, *, amount_unit="unspecified",
               unit_source_url=None, overwrite=False):
    month, url = source["month"], source["source_url"]
    body = Path(pdf_path).read_bytes()
    checksum = hashlib.sha256(body).hexdigest()
    if not body.startswith(b"%PDF-"):
        raise ValueError("Source did not return a PDF")
    old = existing_report(target, month) if not overwrite else None
    if old and not overwrite:
        if old.get("source_pdf_sha256") != checksum:
            raise ValueError(f"Published PDF for {month} has changed; retain the original and review the revision")
        if amount_unit != "unspecified" and (old.get("amount_unit") != amount_unit
                                             or old.get("unit_source_url") != unit_source_url):
            raise ValueError(f"Unit declaration for {month} differs from existing evidence; review before replacing it")
        # A default invocation never removes an existing, evidenced unit declaration.
        return "unchanged", old
    if amount_unit not in {"unspecified", "INR"}:
        raise ValueError("Unsupported monetary unit declaration")
    if amount_unit != "unspecified":
        evidence_url = urlparse(unit_source_url or "")
        if evidence_url.scheme not in {"http", "https"} or not evidence_url.netloc:
            raise ValueError("An explicit unit declaration needs an evidence URL")
    # Parsers establish only what is printed. Independent declarations are applied below.
    records, page_count, details = extract_report(pdf_path, url, month, "unspecified")
    if not records or {row.get("month") for row in records} != {month}:
        raise ValueError(f"Parser did not return a nonempty, single-month report for {month}")
    if amount_unit != "unspecified":
        unit, status, evidence = amount_unit, "explicit_declaration_with_evidence", unit_source_url
    else:
        unit = details.get("amount_unit", "unspecified")
        status = details.get("unit_status", "not_labelled_in_report")
        evidence = details.get("unit_source_url")
        if unit != "unspecified" and not evidence:
            raise ValueError("Parser declared a monetary unit without report evidence")
    for row in records:
        row["amount_unit"] = unit
    count_total, count_known, missing_counts = aggregate(records, "total_etc_transaction_count")
    amount_total, amount_known, missing_amounts = aggregate(records, "total_collection_amount_reported", money=True)
    metadata = {
        "schema_version": 2, "month": month, "source_url": url,
        "source_index_url": INDEX_URL, "source_pdf_sha256": checksum,
        "source_downloaded_at": source.get("source_downloaded_at"),
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "page_count": page_count, "plaza_rows": len(records),
        "vehicle_classes": details.get("vehicle_classes", ["CAR_JEEP", "LCV", "BUS_TRUCK", "3_AXLE", "4-6_AXLE", "OSV"]),
        "amount_unit": unit, "unit_status": status, "unit_source_url": evidence,
        "layout": details.get("layout", details.get("parser", "unspecified")),
        "total_basis": details.get("total_basis", "source_reported"),
        "total_etc_transaction_count": count_total,
        "total_collection_amount_reported": amount_total,
        "total_etc_transaction_count_known_subtotal": count_known,
        "total_collection_amount_reported_known_subtotal": amount_known,
        "missing_total_etc_transaction_count_rows": missing_counts,
        "missing_total_collection_amount_reported_rows": missing_amounts,
        "validation": details.get("validation", {}),
        "warnings": list(dict.fromkeys(WARNINGS + details.get("warnings", []))),
    }
    for key in ("month_evidence", "parser_version", "source_columns", "source_report_title", "schema",
                "period_evidence", "month_verification", "extraction_engine", "printed_amount_unit",
                "printed_unit_evidence", "unit_evidence"):
        if key in details:
            metadata[key] = details[key]
    if source.get("archive_member"):
        metadata.update({"source_archive_url": source.get("archive_url", url),
                         "source_archive_member": source["archive_member"],
                         "source_archive_sha256": source["archive_sha256"]})
    write_outputs(target, records, metadata, overwrite=overwrite, source_pdf=body)
    return "imported", metadata


def _atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def write_inventory(output_root, catalog, start, end, errors):
    root = Path(output_root)
    expected = month_range(start, end)
    reports, imported = [], []
    for month in expected:
        path = root / month / "source-metadata.json"
        row = {"month": month, "status": "missing", "source_url": catalog.get(month, {}).get("source_url")}
        if path.exists():
            try:
                meta = existing_report(root / month, month)
            except (ValueError, OSError) as error:
                row.update({"status": "invalid_existing_output", "error": str(error)})
                if not any(item["month"] == month for item in errors):
                    errors.append({"month": month, "error": str(error)})
                reports.append(row)
                continue
            imported.append(month)
            validation = meta.get("validation", {})
            discrepancies = validation.get("total_discrepancies", [])
            row.update({"status": "imported", "plaza_rows": meta["plaza_rows"],
                        "total_etc_transaction_count": meta.get("total_etc_transaction_count"),
                        "total_collection_amount_reported": meta.get("total_collection_amount_reported"),
                        "amount_unit": meta.get("amount_unit"),
                        "unit_status": meta.get("unit_status"),
                        "layout": meta.get("layout", "month_column_six_classes"),
                        "source_url": meta.get("source_url"),
                        "source_pdf_sha256": meta.get("source_pdf_sha256"),
                        "metadata_path": f"{month}/source-metadata.json",
                        "source_total_discrepancy_rows": len(discrepancies) if isinstance(discrepancies, list) else discrepancies,
                        "source_dash_numeric_cell_count": validation.get("source_dash_numeric_cell_count"),
                        "source_blank_numeric_cell_count": validation.get("source_blank_numeric_cell_count"),
                        "total_etc_transaction_count_known_subtotal": meta.get("total_etc_transaction_count_known_subtotal", meta.get("total_etc_transaction_count")),
                        "total_collection_amount_reported_known_subtotal": meta.get("total_collection_amount_reported_known_subtotal", meta.get("total_collection_amount_reported")),
                        "missing_total_etc_transaction_count_rows": meta.get("missing_total_etc_transaction_count_rows", 0),
                        "missing_total_collection_amount_reported_rows": meta.get("missing_total_collection_amount_reported_rows", 0)})
        elif month not in catalog:
            row["status"] = "not_linked_by_source"
        reports.append(row)
    missing = [month for month in expected if month not in imported]
    inventory = {
        "schema_version": 1, "checked_at": datetime.now(timezone.utc).isoformat(),
        "source_index_url": INDEX_URL, "coverage_start": start, "coverage_end": end,
        "expected_months": expected, "available_months": sorted(catalog),
        "imported_months": imported, "missing_months": missing,
        "unavailable_source_months": [month for month in expected if month not in catalog],
        "expected_month_count": len(expected), "imported_month_count": len(imported),
        "plaza_month_rows": sum(row.get("plaza_rows", 0) for row in reports),
        "status": "complete" if not missing and not errors else "needs_attention",
        "errors": errors, "reports": reports,
        "qualification": "Coverage counts report months. Missing source cells, source-total discrepancies, varying plaza coverage and unspecified units remain qualified in each report. No stable plaza-ID or ownership match is inferred.",
    }
    _atomic_text(root / "index.json", json.dumps(inventory, indent=2, ensure_ascii=False) + "\n")
    columns = ["month", "status", "plaza_rows", "total_etc_transaction_count", "total_collection_amount_reported",
               "amount_unit", "unit_status", "layout", "source_total_discrepancy_rows",
               "source_dash_numeric_cell_count", "source_blank_numeric_cell_count",
               "total_etc_transaction_count_known_subtotal", "total_collection_amount_reported_known_subtotal",
               "missing_total_etc_transaction_count_rows", "missing_total_collection_amount_reported_rows",
               "source_url", "source_pdf_sha256", "metadata_path"]
    import io
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    writer.writerows({key: row.get(key) for key in columns} for row in reports)
    _atomic_text(root / "coverage.csv", stream.getvalue())
    lines = ["# Monthly IHMCL traffic and collections", "",
             f"Coverage: **{len(imported)} of {len(expected)} report months**, {start} to {end}.", "",
             "- [Coverage and source inventory](index.json)", "- [Monthly coverage and totals, CSV](coverage.csv)", "",
             "Each month contains the original PDF, plaza-level CSV/JSON, checksums and validation metadata.",
             "Amounts remain in the source's native scale. Check each report's unit and missing-cell qualifications before comparison.", "",
             "| Month | Status | Plaza rows | Data | Source and validation |",
             "| --- | --- | ---: | --- | --- |"]
    for row in reports:
        month = row["month"]
        links = f"[CSV]({month}/etc-traffic.csv) / [JSON]({month}/etc-traffic.json)" if row["status"] == "imported" else ""
        metadata = f"[PDF]({month}/source.pdf) / [Metadata]({month}/source-metadata.json)" if links else ""
        lines.append(f"| {month} | {row['status']} | {row.get('plaza_rows', '')} | {links} | {metadata} |")
    if errors:
        lines += ["", "## Reports requiring attention", ""]
        lines += [f"- {error['month']}: {error['error']}" for error in errors]
    _atomic_text(root / "README.md", "\n".join(lines) + "\n")
    return inventory


def run_backfill(args, write_outputs):
    html = download(INDEX_URL).decode("utf-8")
    errors = []
    catalog = catalog_from_index(html, args.cache_dir, args.start_month, args.end_month,
                                 discovery_errors=errors)
    if not catalog and not errors:
        raise ValueError("No monthly reports found in the requested period")
    # A year-labelled archive does not prove that all twelve report months exist.
    known_months = list(catalog)
    prior_index = args.output_root / "index.json"
    if prior_index.exists():
        previous_end = json.loads(prior_index.read_text()).get("coverage_end")
        if previous_end:
            month_range(previous_end, previous_end)
            if previous_end >= args.start_month:
                known_months.append(previous_end)
    if not args.end_month and not known_months:
        raise ValueError("Cannot establish the latest report month from unreadable archives; supply --end-month")
    end = args.end_month or max(known_months)
    errors = [error for error in errors if args.start_month <= error["month"] <= end]
    expected = month_range(args.start_month, end)
    if args.overwrite:
        raise ValueError("Bulk backfill never overwrites history; review revisions one report at a time")
    imported, unchanged = [], []
    # Establish recent comparisons first, then older history, without losing any month.
    order = sorted(catalog, key=lambda month: (month < "2025-01", month))
    for month in order:
        source = catalog[month]
        try:
            pdf, provenance = cached_pdf(source, args.cache_dir)
            status, meta = import_one(pdf, {**source, **provenance}, args.output_root / month,
                                      write_outputs, amount_unit=args.amount_unit,
                                      unit_source_url=args.unit_source_url)
            (imported if status == "imported" else unchanged).append(month)
            print(json.dumps({"status": status, "month": month, "plaza_rows": meta["plaza_rows"],
                              "amount_unit": meta.get("amount_unit"), "layout": meta.get("layout")}), flush=True)
        except (ValueError, RuntimeError, OSError) as error:
            errors.append({"month": month, "error": str(error), "source_url": source["source_url"]})
            print(json.dumps({"status": "failed", **errors[-1]}), flush=True)
    for month in expected:
        if month not in catalog and not any(error["month"] == month for error in errors):
            errors.append({"month": month, "error": "No report linked in the official source inventory"})
    inventory = write_inventory(args.output_root, catalog, args.start_month, end, errors)
    summary = {"status": inventory["status"], "coverage_start": args.start_month, "coverage_end": end,
               "newly_imported_months": len(imported), "unchanged_months": len(unchanged),
               "imported_month_count": inventory["imported_month_count"],
               "missing_months": inventory["missing_months"], "failed_months": [e["month"] for e in errors],
               "plaza_month_rows": inventory["plaza_month_rows"]}
    print(json.dumps(summary), flush=True)
    import os
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as stream:
            stream.write(f"\n### IHMCL monthly coverage\n\n{inventory['imported_month_count']}/{len(expected)} months, "
                         f"{args.start_month} to {end}; {len(imported)} imported, {len(unchanged)} unchanged.\n\n"
                         "Original PDFs, source units, missing cells and total reconciliation are retained.\n")
            if errors:
                stream.write("\nReports requiring attention: " + ", ".join(e["month"] for e in errors) + ".\n")
    return 1 if errors or inventory["missing_months"] else 0
