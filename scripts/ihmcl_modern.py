"""Read the ruled IHMCL vehicle-class reports published from January 2025.

The PDFs are spreadsheet exports.  Their drawn rules, not whitespace in the
plain-text extraction, define the cells.  Every ruled row is classified and
every text word in the table is accounted for.  Missing values and source
totals are retained; the parser does not decide the monetary unit.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
from urllib.parse import unquote, urlparse


VEHICLE_CLASSES = ("CAR_JEEP", "LCV", "BUS_TRUCK", "3_AXLE", "4_6_AXLE", "OSV")
CLASS_COLUMNS = [f"{vehicle}_{kind}" for vehicle in VEHICLE_CLASSES for kind in ("CNT", "AMT")]
TOTAL_HEADER = ["PLAZA_NAME", "PIU", "RO", *CLASS_COLUMNS, "TOTAL_CNT", "TOTAL_AMT"]
MONTH_HEADER = ["MONTH", "PLAZA_NAME", "PIU", "RO", *CLASS_COLUMNS]
MONTHS = {name: index for index, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
DASHES = {"-", "\u2013", "\u2014"}


def clean(value):
    return " ".join(str(value).split()) if value is not None else ""


def normalize_header(value):
    """Only presentation differences are normalized, never column order."""
    return re.sub(r"[\s_-]+", "", clean(value)).upper()


def parse_number(value, *, count=False):
    """Return native exact values, retaining blank/accounting dashes as None.

    Whitespace inside a ruled cell is an extraction artifact in these PDFs.
    Both Indian and international comma grouping are accepted, but malformed
    groups are rejected instead of simply removing all punctuation.
    """
    raw = clean(value)
    if not raw or raw in DASHES:
        return None
    text = re.sub(r"\s+", "", raw)
    pattern = r"-?(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})(?:\.\d+)?"
    if not re.fullmatch(pattern, text):
        raise ValueError(f"Malformed numeric cell: {value!r}")
    try:
        number = Decimal(text.replace(",", ""))
    except InvalidOperation as error:
        raise ValueError(f"Malformed numeric cell: {value!r}") from error
    if count:
        if number < 0 or number != number.to_integral_value():
            raise ValueError(f"Transaction count must be a non-negative integer: {value!r}")
        return int(number)
    return format(number, "f")


def _merge_coordinates(values, tolerance=0.6):
    groups = []
    for value in sorted(values):
        if groups and value - groups[-1][-1] <= tolerance:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [sum(group) / len(group) for group in groups]


def extract_ruled_rows(page):
    """Extract all cells from one PyMuPDF page, including title/header rows.

    Returns (rows, geometry_validation).  The drawn grid is independently
    counted, so an empty or unrecognized ruled row cannot silently disappear.
    This helper is also usable by earlier reports sharing this grid layout.
    """
    vertical, horizontal = [], []
    for drawing in page.get_drawings():
        for item in drawing["items"]:
            if item[0] == "re":
                rect = item[1]
                if 0 < rect.width <= 2 and rect.height > 3:
                    vertical.append(((rect.x0 + rect.x1) / 2, rect.y0, rect.y1))
                if 0 < rect.height <= 2 and rect.width > 100:
                    horizontal.append(((rect.y0 + rect.y1) / 2, rect.x0, rect.x1))
            elif item[0] == "l":
                start, end = item[1:3]
                if abs(start.x - end.x) <= 0.1 and abs(start.y - end.y) > 3:
                    vertical.append(((start.x + end.x) / 2, min(start.y, end.y), max(start.y, end.y)))
                if abs(start.y - end.y) <= 0.1 and abs(start.x - end.x) > 100:
                    horizontal.append(((start.y + end.y) / 2, min(start.x, end.x), max(start.x, end.x)))
    if not vertical or not horizontal:
        raise ValueError("No complete ruled table grid found")
    xs = _merge_coordinates([line[0] for line in vertical])
    table_width = xs[-1] - xs[0]
    # A short underline or a cell decoration is not a table row boundary.
    horizontal = [line for line in horizontal if line[2] - line[1] >= table_width * 0.95]
    ys = _merge_coordinates([line[0] for line in horizontal])
    if len(xs) < 2 or len(ys) < 2:
        raise ValueError("Incomplete ruled table boundaries")
    cells = [[[] for _ in xs[:-1]] for _ in ys[:-1]]
    outside = []
    words = page.get_text("words")
    for word in words:
        center_x = (word[0] + word[2]) / 2
        center_y = (word[1] + word[3]) / 2
        row_index = bisect_right(ys, center_y) - 1
        column_index = bisect_right(xs, center_x) - 1
        if 0 <= row_index < len(cells) and 0 <= column_index < len(xs) - 1:
            cells[row_index][column_index].append(word)
        else:
            outside.append(word[4])
    if outside:
        # The supported exports have no page footer. Unexpected outside text
        # can indicate a second table or clipped geometry and requires review.
        raise ValueError(f"Text outside the ruled table: {' '.join(outside)[:200]!r}")
    rows = []
    for row in cells:
        rows.append([clean(" ".join(word[4] for word in sorted(
            cell, key=lambda word: (round(word[1], 1), word[0])))) for cell in row])
    return rows, {
        "ruled_rows": len(rows),
        "column_count": len(xs) - 1,
        "table_word_count": len(words),
        "assigned_word_count": sum(len(cell) for row in cells for cell in row),
        "outside_word_count": 0,
        "grid_bbox": [round(xs[0], 3), round(ys[0], 3), round(xs[-1], 3), round(ys[-1], 3)],
        "column_edges": xs,
        "row_edges": ys,
    }


def _month(month_name, year):
    prefix = month_name[:3].lower()
    if prefix not in MONTHS:
        raise ValueError(f"Unknown month {month_name!r}")
    year = int(year)
    if year < 100:
        year += 2000
    if not 2000 <= year <= 2099:
        raise ValueError("Unsupported reporting year")
    return f"{year:04d}-{MONTHS[prefix]:02d}"


def validate_numeric_baselines(page, source_rows, geometry, first_data_index, numeric_offset):
    """Cross-check cells against text rows grouped without the ruled row grid."""
    boundaries = geometry["column_edges"][numeric_offset:]
    data_top = geometry["row_edges"][first_data_index]
    selected = []
    for word in page.get_text("words"):
        x = (word[0] + word[2]) / 2
        y = (word[1] + word[3]) / 2
        if boundaries[0] < x < boundaries[-1] and y > data_top:
            # Numbers in these exports are single words or spaced digit groups;
            # an unexpected label in this area means the schema needs review.
            parse_number(word[4])
            selected.append((y, x, word[4]))
    groups = []
    for y, x, text in sorted(selected):
        if not groups or abs(y - groups[-1][0]) > 0.8:
            groups.append([y, []])
        groups[-1][1].append((x, text))
    if len(groups) != len(source_rows):
        raise ValueError(f"Ruled data rows ({len(source_rows)}) differ from independent numeric baselines ({len(groups)})")
    comparisons = 0
    for row_number, (source_row, (_, words)) in enumerate(zip(source_rows, groups), 1):
        text_cells = [[] for _ in boundaries[:-1]]
        for x, text in sorted(words):
            index = bisect_right(boundaries, x) - 1
            text_cells[index].append(text)
        for index, (table_value, parts) in enumerate(zip(source_row[numeric_offset:], text_cells)):
            word_value = "".join(parts)
            if parse_number(table_value, count=index % 2 == 0) != parse_number(word_value, count=index % 2 == 0):
                raise ValueError(f"Row {row_number}, numeric column {index + 1}: independent text disagrees with grid extraction")
            if (clean(table_value) in DASHES) != (clean(word_value) in DASHES):
                raise ValueError(f"Row {row_number}: independent dash/blank disagreement")
            comparisons += 1
    return {"independent_numeric_rows": len(groups), "independent_numeric_cells_compared": comparisons}


def _filename_month(source_url):
    filename = unquote(urlparse(source_url).path.rsplit("/", 1)[-1])
    match = re.search(r"(?:^|[-_ ])([A-Za-z]+)[-_ ]+(20\d{2})(?:[-_.]|$)", filename)
    return _month(match[1], match[2]) if match and match[1][:3].lower() in MONTHS else None


def parse_record(cells, *, month, source_page, source_row_id, source_url,
                 amount_unit="unspecified", has_source_totals=True):
    expected_columns = 17 if has_source_totals else 16
    if len(cells) != expected_columns:
        raise ValueError(f"Expected {expected_columns} columns, found {len(cells)}")
    cells = [clean(value) for value in cells]
    offset = 0
    if not has_source_totals:
        match = re.fullmatch(r"([A-Za-z]+)[\s-]+(\d{2}|\d{4})", cells[0])
        if not match or _month(match[1], match[2]) != month:
            raise ValueError(f"Source row month {cells[0]!r} does not match {month}")
        offset = 1
    identity = cells[offset:offset + 3]
    if not identity[0]:
        raise ValueError("Source row has no plaza name")
    record = {
        "month": month,
        "plaza_name_reported": identity[0],
        "piu_reported": identity[1],
        "ro_reported": identity[2],
        "amount_unit": amount_unit,
    }
    blank_fields, dash_fields = [], []
    counts, amounts = [], []
    for index, vehicle in enumerate(VEHICLE_CLASSES):
        prefix = vehicle.lower()
        for suffix, position, is_count in (
            ("etc_transaction_count", offset + 3 + index * 2, True),
            ("collection_amount_reported", offset + 4 + index * 2, False),
        ):
            key = f"{prefix}_{suffix}"
            value = parse_number(cells[position], count=is_count)
            record[key] = value
            if not cells[position]:
                blank_fields.append(key)
            elif cells[position] in DASHES:
                dash_fields.append(key)
            (counts if is_count else amounts).append(value)
    observed_count = sum(value for value in counts if value is not None)
    observed_amount = sum((Decimal(value) for value in amounts if value is not None), Decimal(0))
    calculated_count = observed_count if all(value is not None for value in counts) else None
    calculated_amount = format(observed_amount, "f") if all(value is not None for value in amounts) else None
    source_count = source_amount = None
    if has_source_totals:
        for key, cell, is_count in (
            ("source_total_etc_transaction_count", cells[-2], True),
            ("source_total_collection_amount_reported", cells[-1], False),
        ):
            record[key] = parse_number(cell, count=is_count)
            if not cell:
                blank_fields.append(key)
            elif cell in DASHES:
                dash_fields.append(key)
        source_count = record["source_total_etc_transaction_count"]
        source_amount = record["source_total_collection_amount_reported"]
    total_count = source_count if source_count is not None else calculated_count
    total_amount = source_amount if source_amount is not None else calculated_amount
    record.update({
        "total_etc_transaction_count": total_count,
        "total_collection_amount_reported": total_amount,
        "calculated_total_etc_transaction_count": calculated_count,
        "calculated_total_collection_amount_reported": calculated_amount,
        "observed_class_etc_transaction_count": observed_count,
        "observed_class_collection_amount_reported": format(observed_amount, "f"),
        "total_count_calculation_status": "complete" if calculated_count is not None else "partial_source_missing",
        "total_amount_calculation_status": "complete" if calculated_amount is not None else "partial_source_missing",
        "total_count_basis": "source_reported" if source_count is not None else (
            "calculated_from_classes" if calculated_count is not None else "unavailable"),
        "total_amount_basis": "source_reported" if source_amount is not None else (
            "calculated_from_classes" if calculated_amount is not None else "unavailable"),
        "source_blank_numeric_fields": "|".join(blank_fields),
        "source_dash_numeric_fields": "|".join(dash_fields),
        "source_blank_identity_fields": "|".join(key for key in ("piu_reported", "ro_reported") if not record[key]),
        "source_page": source_page,
        "source_row_id": source_row_id,
        "source_url": source_url,
    })
    mismatches = []
    if source_count is not None and calculated_count is not None and source_count != calculated_count:
        mismatches.append("count")
    if source_amount is not None and calculated_amount is not None and Decimal(source_amount) != Decimal(calculated_amount):
        mismatches.append("amount")
    record["source_total_discrepancy_fields"] = "|".join(mismatches)
    record["source_total_mismatch"] = bool(mismatches)
    return record


def extract_modern_pdf(pdf_path, source_url, expected_month, amount_unit="unspecified"):
    """Return (records, page_count, parser_metadata), without writing outputs."""
    try:
        import fitz
    except ImportError as error:
        raise RuntimeError("Install PyMuPDF to read IHMCL spreadsheet PDF grids") from error
    if not re.fullmatch(r"20\d{2}-(?:0[1-9]|1[0-2])", expected_month or ""):
        raise ValueError("An expected YYYY-MM reporting month is required")
    filename_month = _filename_month(source_url)
    if filename_month and filename_month != expected_month:
        raise ValueError(f"Source filename month {filename_month} differs from {expected_month}")
    records, page_checks, title_months, discrepancies = [], [], set(), []
    header_seen = False
    has_source_totals = None
    with fitz.open(Path(pdf_path)) as document:
        for page_number, page in enumerate(document, 1):
            try:
                rows, check = extract_ruled_rows(page)
            except ValueError as error:
                raise ValueError(f"Page {page_number}: {error}") from error
            data_rows = title_rows = header_rows = 0
            source_data_rows = []
            first_data_index = None
            for grid_index, cells in enumerate(rows):
                joined = clean(" ".join(cells))
                if joined.startswith("VC Wise Monthly ETC FASTag Data for the Month of"):
                    title_rows += 1
                    match = re.search(r"Month of\s+([A-Za-z]+)[\s-]+(20\d{2})", joined)
                    if match:
                        observed = _month(match[1], match[2])
                        if observed != expected_month:
                            raise ValueError(f"Page {page_number}: title month {observed} differs from {expected_month}")
                        title_months.add(observed)
                    continue
                normalized = [normalize_header(value) for value in cells]
                if normalized and normalized[0] in ("PLAZANAME", "MONTH"):
                    if normalized == [normalize_header(value) for value in TOTAL_HEADER]:
                        page_schema = True
                    elif normalized == [normalize_header(value) for value in MONTH_HEADER]:
                        page_schema = False
                    else:
                        raise ValueError(f"Page {page_number}: unsupported or shifted table header {cells}")
                    if header_seen and page_schema != has_source_totals:
                        raise ValueError(f"Page {page_number}: table schema changed within report")
                    has_source_totals, header_seen = page_schema, True
                    header_rows += 1
                    continue
                if not header_seen:
                    raise ValueError(f"Page {page_number}: data encountered before a verified header")
                if first_data_index is None:
                    first_data_index = grid_index
                source_data_rows.append(cells)
                data_rows += 1
                row_id = f"{expected_month}:p{page_number}:r{data_rows}"
                try:
                    record = parse_record(cells, month=expected_month, source_page=page_number,
                        source_row_id=row_id, source_url=source_url, amount_unit=amount_unit,
                        has_source_totals=has_source_totals)
                except ValueError as error:
                    raise ValueError(f"Page {page_number}, data row {data_rows}: {error}") from error
                records.append(record)
                if record["source_total_discrepancy_fields"]:
                    discrepancies.append({key: record.get(key) for key in (
                        "source_row_id", "source_page", "plaza_name_reported", "piu_reported", "ro_reported",
                        "source_total_etc_transaction_count", "calculated_total_etc_transaction_count",
                        "source_total_collection_amount_reported", "calculated_total_collection_amount_reported",
                        "source_total_discrepancy_fields")})
            if not data_rows:
                raise ValueError(f"Page {page_number}: no data rows")
            if data_rows + title_rows + header_rows != check["ruled_rows"]:
                raise ValueError(f"Page {page_number}: unaccounted ruled rows")
            independent = validate_numeric_baselines(page, source_data_rows, check, first_data_index,
                3 if has_source_totals else 4)
            compact_check = {key: value for key, value in check.items() if key not in ("column_edges", "row_edges")}
            page_checks.append({"source_page": page_number, **compact_check, **independent, "data_rows": data_rows,
                "title_rows": title_rows, "header_rows": header_rows})
        page_count = len(document)
    if not records:
        raise ValueError("No vehicle-class observations found")
    if not title_months and not filename_month and has_source_totals:
        raise ValueError("No source title or filename establishes the reporting month")
    identities = Counter((row["plaza_name_reported"], row["piu_reported"], row["ro_reported"]) for row in records)
    duplicate_identities = [{"plaza_name_reported": identity[0], "piu_reported": identity[1],
        "ro_reported": identity[2], "rows": count} for identity, count in identities.items() if count > 1]
    metadata = {
        "layout": "vc_class_totals" if has_source_totals else "vc_month_column",
        "extraction_engine": "pymupdf_ruled_grid",
        "vehicle_classes": [name.replace("4_6", "4-6") for name in VEHICLE_CLASSES],
        "total_basis": "source_reported" if has_source_totals else "calculated_from_classes",
        "period_evidence": {"expected_month": expected_month, "filename_month": filename_month,
            "title_months": sorted(title_months), "row_month_checked": not has_source_totals},
        "printed_amount_unit": None,
        "printed_unit_evidence": [],
        "validation": {
            "all_ruled_rows_accounted_for": True,
            "all_table_words_accounted_for": True,
            "independent_numeric_baselines_checked": True,
            "pages": page_checks,
            "total_discrepancies": discrepancies,
            "total_discrepancy_rows": len(discrepancies),
            "source_dash_numeric_cell_count": sum(len(row["source_dash_numeric_fields"].split("|"))
                for row in records if row["source_dash_numeric_fields"]),
            "source_blank_numeric_cell_count": sum(len(row["source_blank_numeric_fields"].split("|"))
                for row in records if row["source_blank_numeric_fields"]),
            "missing_identity_rows": sum(bool(row["source_blank_identity_fields"]) for row in records),
            "duplicate_source_identities": duplicate_identities,
            "duplicate_rows_preserved": True,
        },
    }
    return records, page_count, metadata
