"""Read the 17-column PDFs in IHMCL's republished 2022--2024 archives.

The archive PDFs already contain six published vehicle classes.  This module
does not reconstruct them from older, differently classified IHMCL reports.
Source TOTAL columns, missing cells and repeated source labels are retained.
Every numeric cell is checked against independently grouped text baselines;
row coverage is checked without using the drawn table's row boundaries.
"""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
import re


VEHICLE_CLASSES = ("CAR_JEEP", "LCV", "BUS_TRUCK", "3_AXLE", "4_6_AXLE", "OSV")
SOURCE_HEADER = ["PLAZA_NAME", "PIU", "RO"] + [
    f"{vehicle}_{suffix}"
    for vehicle in VEHICLE_CLASSES for suffix in ("CNT", "AMT")
] + ["TOTAL_CNT", "TOTAL_AMT"]
MONTHS = {name: i for i, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1
)}
TITLE_RE = re.compile(
    r"VC\s+Wise\s+Monthly\s+ETC\s+FASTag\s+Data\s+for\s+the\s+Month\s+of\s+"
    r"([A-Za-z]+)[\s-]+(20\d{2})", re.IGNORECASE
)
# Both Indian and international thousands grouping occur in IHMCL reports.
NUMBER_RE = re.compile(
    r"-?(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})"
    r"(?:\.\d+)?(?:[eE][+-]?\d+)?"
)
DASHES = {"-", "\u2013", "\u2014"}
TABLE_SETTINGS = {"text_x_tolerance": 0.5, "text_y_tolerance": 0.5}


def clean(value):
    return " ".join(str(value).split()) if value is not None else ""


def numeric_text(value):
    # PDF accounting-number spacing can separate a leading digit, e.g.
    # "1 ,00,014".  Remove whitespace only inside a verified numeric column.
    return re.sub(r"\s+", "", str(value)) if value is not None else ""


def parse_numeric(value, *, count=False):
    """Preserve a dash or an empty source cell as None, never numeric zero."""
    text = numeric_text(value)
    if not text or text in DASHES:
        return None
    if not NUMBER_RE.fullmatch(text):
        raise ValueError(f"Malformed numeric source cell: {value!r}")
    try:
        parsed = Decimal(text.replace(",", ""))
    except InvalidOperation as error:
        raise ValueError(f"Invalid numeric source cell: {value!r}") from error
    if not parsed.is_finite():
        raise ValueError(f"Non-finite source number: {value!r}")
    if count:
        if parsed < 0 or parsed != parsed.to_integral_value():
            raise ValueError(f"Transaction count must be a non-negative integer: {value!r}")
        return int(parsed)
    return format(parsed, "f")


def title_month(value):
    match = TITLE_RE.search(clean(value))
    if not match or match[1][:3].lower() not in MONTHS:
        raise ValueError(f"Unrecognized historical report title: {value!r}")
    return f"{int(match[2]):04d}-{MONTHS[match[1][:3].lower()]:02d}"


def _full_sum(values, *, count=False):
    if any(value is None for value in values):
        return None
    return sum(values) if count else format(sum(map(Decimal, values), Decimal(0)), "f")


def _reconcile(source, calculated):
    if source is None:
        return "source_total_missing"
    if calculated is None:
        return "incomplete_categories"
    return "match" if Decimal(source) == Decimal(calculated) else "mismatch"


def parse_legacy_row(row, *, month, page, row_number, source_url, amount_unit="unspecified"):
    """Normalize one verified 17-column source row without filling missing cells."""
    if len(row) != len(SOURCE_HEADER):
        raise ValueError(f"Expected 17 historical source columns; found {len(row)}")
    if not clean(row[0]):
        raise ValueError("Source plaza name is missing")
    record = {
        "month": month,
        "plaza_name_reported": clean(row[0]),
        "piu_reported": clean(row[1]) or None,
        "ro_reported": clean(row[2]) or None,
        "amount_unit": amount_unit,
    }
    counts, amounts, dash_fields, blank_fields = [], [], [], []
    numeric_fields = []
    for vehicle in VEHICLE_CLASSES:
        prefix = vehicle.lower()
        numeric_fields.extend((f"{prefix}_etc_transaction_count", f"{prefix}_collection_amount_reported"))
    numeric_fields += ["source_total_etc_transaction_count", "source_total_collection_amount_reported"]
    for index, field in enumerate(numeric_fields):
        value = row[3 + index]
        is_count = index % 2 == 0
        parsed = parse_numeric(value, count=is_count)
        record[field] = parsed
        if numeric_text(value) in DASHES:
            dash_fields.append(field)
        elif not numeric_text(value):
            blank_fields.append(field)
        if index < 12:
            (counts if is_count else amounts).append(parsed)

    calculated_count = _full_sum(counts, count=True)
    calculated_amount = _full_sum(amounts)
    source_count = record["source_total_etc_transaction_count"]
    source_amount = record["source_total_collection_amount_reported"]
    record.update({
        "calculated_total_etc_transaction_count": calculated_count,
        "calculated_total_collection_amount_reported": calculated_amount,
        "total_etc_transaction_count": source_count if source_count is not None else calculated_count,
        "total_collection_amount_reported": source_amount if source_amount is not None else calculated_amount,
        "total_count_basis": "source_reported" if source_count is not None else (
            "calculated_from_classes" if calculated_count is not None else "unavailable"
        ),
        "total_amount_basis": "source_reported" if source_amount is not None else (
            "calculated_from_classes" if calculated_amount is not None else "unavailable"
        ),
        "total_count_reconciliation": _reconcile(source_count, calculated_count),
        "total_amount_reconciliation": _reconcile(source_amount, calculated_amount),
        "source_total_mismatch": (
            _reconcile(source_count, calculated_count) == "mismatch"
            or _reconcile(source_amount, calculated_amount) == "mismatch"
        ),
        "source_dash_numeric_fields": "|".join(dash_fields),
        "source_blank_numeric_fields": "|".join(blank_fields),
        "source_blank_identity_fields": "|".join(key for key in ("piu_reported", "ro_reported") if record[key] is None),
        "total_count_calculation_status": "complete" if calculated_count is not None else "partial_source_missing",
        "total_amount_calculation_status": "complete" if calculated_amount is not None else "partial_source_missing",
        "source_total_discrepancy_fields": "|".join(key for key, status in (
            ("count", _reconcile(source_count, calculated_count)),
            ("amount", _reconcile(source_amount, calculated_amount)),
        ) if status == "mismatch"),
        "source_page": page,
        "source_row_number": row_number,
        "source_row_id": f"{month}:p{page}:r{row_number}",
        "source_url": source_url,
    })
    return record


def _independent_numeric_rows(words, boundaries, data_top):
    """Find numeric row baselines independently of detected table row edges."""
    selected = []
    for word in words:
        x0, y0, x1, y1, text = word[:5]
        center_x, center_y = (x0 + x1) / 2, (y0 + y1) / 2
        if boundaries[0] < center_x < boundaries[-1] and center_y > data_top:
            if not (NUMBER_RE.fullmatch(numeric_text(text)) or numeric_text(text) in DASHES):
                raise ValueError(f"Unexpected text in numeric data area: {text!r}")
            selected.append((center_y, center_x, text))
    groups = []
    for y, x, text in sorted(selected):
        if not groups or abs(y - groups[-1][0]) > 0.8:
            groups.append([y, []])
        groups[-1][1].append((x, text))
    rows = []
    for y, words_in_row in groups:
        cells = [[] for _ in range(len(boundaries) - 1)]
        for x, text in sorted(words_in_row):
            matches = [index for index in range(len(cells)) if boundaries[index] <= x < boundaries[index + 1]]
            if len(matches) != 1:
                raise ValueError("Ambiguous independent numeric column placement")
            cells[matches[0]].append(text)
        rows.append((y, ["".join(cell) for cell in cells]))
    return rows


def _validate_independent_numbers(source_rows, independent_rows, page, *, numeric_offset=3, source_header=SOURCE_HEADER):
    """Check numeric cells for this layout or a supplied verified modern header."""
    if len(source_rows) != len(independent_rows):
        raise ValueError(
            f"Page {page}: detected table rows ({len(source_rows)}) differ from "
            f"independent numeric text rows ({len(independent_rows)})"
        )
    comparisons = 0
    for row_number, (source_row, (_, text_cells)) in enumerate(zip(source_rows, independent_rows), 1):
        if len(text_cells) != len(source_header) - numeric_offset:
            raise ValueError(f"Page {page}: independent numeric columns changed")
        if len(source_row) != len(source_header):
            raise ValueError(f"Page {page}: source columns changed during independent verification")
        for index, (table_value, word_value) in enumerate(zip(source_row[numeric_offset:], text_cells)):
            parsed_table = parse_numeric(table_value, count=index % 2 == 0)
            parsed_word = parse_numeric(word_value, count=index % 2 == 0)
            if parsed_table != parsed_word:
                raise ValueError(
                    f"Page {page}, row {row_number}, column {source_header[index + numeric_offset]}: "
                    f"table value {table_value!r} disagrees with independent text {word_value!r}"
                )
            # Distinguish source dashes from actual blanks as well as numbers.
            if (numeric_text(table_value) in DASHES) != (numeric_text(word_value) in DASHES):
                raise ValueError(f"Page {page}, row {row_number}: dash/blank extraction disagreement")
            comparisons += 1
    return comparisons


def extract_legacy_pdf(pdf_path, source_url, expected_month, amount_unit="unspecified"):
    """Return (records, page_count, metadata) after every page passes coverage.

    The only implemented layout is the republished six-class archive layout.
    Unknown headers, missing titles and damaged numeric cells fail explicitly.
    """
    try:
        import fitz
        from ihmcl_modern import extract_ruled_rows
    except ImportError as error:
        raise RuntimeError("Historical PDF extraction requires PyMuPDF and the shared ruled-grid helper") from error
    if not re.fullmatch(r"20\d{2}-(?:0[1-9]|1[012])", str(expected_month)):
        raise ValueError("A valid expected YYYY-MM reporting month is required")
    records, page_coverage, title_pages, printed_months = [], [], [], set()
    verified_header = False
    explicit_unit_evidence = []
    with fitz.open(pdf_path) as document:
        page_count = len(document)
        for page_number, page in enumerate(document, 1):
            extracted, geometry = extract_ruled_rows(page)
            header_index, first_data_index, source_rows, page_title_seen = None, None, [], False
            for index, row in enumerate(extracted):
                cells = [clean(value) for value in row]
                if not any(cells):
                    raise ValueError(f"Page {page_number}: empty ruled source row cannot be silently discarded")
                joined = clean(" ".join(cells))
                if TITLE_RE.search(joined):
                    found_month = title_month(joined)
                    if found_month != expected_month:
                        raise ValueError(f"Page {page_number}: printed month {found_month} differs from {expected_month}")
                    printed_months.add(found_month)
                    page_title_seen = True
                    continue
                if cells[0] == "PLAZA_NAME":
                    if cells != SOURCE_HEADER:
                        raise ValueError(f"Page {page_number}: unsupported historical header {cells}")
                    if header_index is not None:
                        raise ValueError(f"Page {page_number}: repeated header inside table")
                    header_index = index
                    verified_header = True
                    continue
                if not verified_header:
                    raise ValueError(f"Page {page_number}: data precedes verified source header")
                if first_data_index is None:
                    first_data_index = index
                source_rows.append(row)
            if not source_rows:
                raise ValueError(f"Page {page_number}: data rows missing")
            if page_title_seen:
                title_pages.append(page_number)
            if geometry["column_count"] != 17:
                raise ValueError(f"Page {page_number}: incomplete numeric column geometry")
            # The primary parser uses drawn grid rules. This coverage check
            # groups text baselines without consulting any data-row rules.
            boundaries = geometry["column_edges"][3:]
            data_top = geometry["row_edges"][first_data_index]
            independent_rows = _independent_numeric_rows(page.get_text("words"), boundaries, data_top)
            compared_cells = _validate_independent_numbers(source_rows, independent_rows, page_number)
            for row_number, row in enumerate(source_rows, 1):
                try:
                    record = parse_legacy_row(
                        row, month=expected_month, page=page_number, row_number=row_number,
                        source_url=source_url, amount_unit="unspecified",
                    )
                except ValueError as error:
                    raise ValueError(f"Page {page_number}, row {row_number}, {clean(row[0])!r}: {error}") from error
                records.append(record)
            page_coverage.append({
                "page": page_number, "source_page": page_number,
                **{key: value for key, value in geometry.items() if key not in ("column_edges", "row_edges")},
                "table_rows": len(source_rows), "data_rows": len(source_rows),
                "header_rows": int(header_index is not None), "title_rows": int(page_title_seen),
                "independent_text_rows": len(independent_rows),
                "numeric_cells_compared": compared_cells,
                "status": "passed",
            })
            # Unit declarations must be printed evidence, never a magnitude guess.
            page_text = page.get_text() or ""
            unit_match = re.search(r"(?:collection|amount)\s*\(\s*(?:in\s+)?(?:INR|Rs\.?|Rupees)\s*\)", page_text, re.IGNORECASE)
            if unit_match:
                explicit_unit_evidence.append({"page": page_number, "text": unit_match.group(0)})
    if printed_months != {expected_month} or not title_pages:
        raise ValueError("No printed source title verifies the requested reporting month")
    if not records:
        raise ValueError("Historical report contains no plaza records")
    source_unit = "INR" if explicit_unit_evidence else "unspecified"
    if amount_unit not in ("unspecified", source_unit):
        raise ValueError("Requested monetary unit is not explicitly supported by this source PDF")
    for record in records:
        record["amount_unit"] = source_unit

    discrepancies = [{
        "source_row_id": record["source_row_id"], "source_page": record["source_page"],
        "plaza_name_reported": record["plaza_name_reported"],
        "source_total_etc_transaction_count": record["source_total_etc_transaction_count"],
        "calculated_total_etc_transaction_count": record["calculated_total_etc_transaction_count"],
        "source_total_collection_amount_reported": record["source_total_collection_amount_reported"],
        "calculated_total_collection_amount_reported": record["calculated_total_collection_amount_reported"],
        "count_status": record["total_count_reconciliation"],
        "amount_status": record["total_amount_reconciliation"],
    } for record in records if record["source_total_mismatch"]]
    identities = Counter((record["plaza_name_reported"], record["piu_reported"], record["ro_reported"]) for record in records)
    repeated = [{"plaza_name_reported": key[0], "piu_reported": key[1], "ro_reported": key[2], "rows": count}
                for key, count in identities.items() if count > 1]
    missing_class_rows = sum(
        record["calculated_total_etc_transaction_count"] is None
        or record["calculated_total_collection_amount_reported"] is None for record in records
    )
    warnings = [
        "Source TOTAL_CNT/TOTAL_AMT values are retained. Common totals prefer these printed values; calculated category sums are separate.",
        "No plaza-code, ownership or InvIT mapping is inferred from source plaza labels.",
    ]
    if source_unit == "unspecified":
        warnings.append("The archived PDF does not explicitly state its monetary scale. Amounts remain unscaled and the unit is unspecified.")
    if missing_class_rows:
        warnings.append("Source dashes and empty numeric cells remain null. Category totals are not calculated when any component is missing.")
    if discrepancies:
        warnings.append("Some printed totals differ from complete category sums. Both values and discrepancy flags are retained without correction.")
    if repeated:
        warnings.append("Repeated plaza/PIU/RO labels are preserved as separate source rows and identified by source_row_id.")
    metadata = {
        "layout": "archive_six_vehicle_classes_with_source_totals",
        "schema": "ihmcl_vc_17_columns",
        "vehicle_classes": list(VEHICLE_CLASSES),
        "source_columns": list(SOURCE_HEADER),
        "total_basis": "source_reported",
        "amount_unit": source_unit,
        "unit_status": "explicit_source_label" if explicit_unit_evidence else "unspecified",
        "unit_source_url": source_url if explicit_unit_evidence else None,
        "unit_evidence": explicit_unit_evidence,
        "month_verification": {"printed_month": expected_month, "title_pages": title_pages},
        "validation": {
            "row_coverage_status": "passed",
            "coverage_method": "drawn-grid rows versus independent numeric text baselines and every numeric cell",
            "page_coverage": page_coverage,
            "numeric_cells_compared": sum(item["numeric_cells_compared"] for item in page_coverage),
            "total_discrepancies": discrepancies,
            "total_discrepancy_rows": len(discrepancies),
            "rows_with_missing_class_values": missing_class_rows,
            "rows_with_missing_numeric_values": sum(bool(record["source_dash_numeric_fields"] or record["source_blank_numeric_fields"]) for record in records),
            "rows_with_missing_source_totals": sum(record["source_total_etc_transaction_count"] is None or record["source_total_collection_amount_reported"] is None for record in records),
            "rows_with_missing_piu_or_ro": sum(record["piu_reported"] is None or record["ro_reported"] is None for record in records),
            "repeated_source_labels": repeated,
        },
        "warnings": warnings,
    }
    return records, page_count, metadata
