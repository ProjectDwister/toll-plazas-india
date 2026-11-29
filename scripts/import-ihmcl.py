#!/usr/bin/env python3
"""Import IHMCL's monthly ETC reports without guessing units or plaza IDs.

Supports an individual PDF or all missing linked months, including year ZIPs.
Extraction and validation finish before each report is published.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import Request, urlopen

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

INDEX_URL = "https://ihmcl.co.in/etc-transaction-reports/"
USER_AGENT = "toll-plazas-india/2.0 (public ETC research; https://github.com/ProjectDwister/toll-plazas-india)"
VEHICLE_CLASSES = ("CAR_JEEP", "LCV", "BUS_TRUCK", "3_AXLE", "4-6_AXLE", "OSV")
HEADER = ["MONTH", "PLAZA_NAME", "PIU", "RO"] + [f"{v}_{suffix}" for v in VEHICLE_CLASSES for suffix in ("CNT", "AMT")]
MONTHS = {name: i for i, name in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
MONTH_RE = re.compile(r"^([A-Za-z]+)[\s-]+(\d{2}|\d{4})$")
WARNINGS = [
    "Counts are reported monthly ETC/FASTag transactions, not unique vehicles, PCU or total road traffic.",
    "Amounts are reported ETC collections, not all-mode, cumulative or audited concessionaire revenue.",
    "The October 2026 PDF does not label amount units. Native amounts stay unscaled unless a unit and evidence URL are supplied.",
    "Plaza names/PIU/RO are source labels. No inferred NHAI plaza ID, road-asset owner or InvIT mapping is applied.",
    "IHMCL says transaction data may change after reconciliation, settlement adjustments or allocation among agencies.",
]


def clean(value):
    return " ".join(str(value).split()) if value is not None else ""


def month_iso(value):
    match = MONTH_RE.fullmatch(clean(value))
    if not match or match[1][:3].lower() not in MONTHS:
        raise ValueError(f"Invalid report month: {value!r}")
    year = int(match[2])
    if len(match[2]) == 2:
        year += 2000
    if not 2000 <= year <= 2099:
        raise ValueError(f"Unsupported report year: {year}")
    return f"{year:04d}-{MONTHS[match[1][:3].lower()]:02d}"


def number(value, *, count=False):
    text = clean(value)
    if not text or not re.fullmatch(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", text):
        raise ValueError(f"Missing or malformed numeric cell: {value!r}")
    try:
        parsed = Decimal(text.replace(",", ""))
    except InvalidOperation as error:
        raise ValueError(f"Invalid numeric cell: {value!r}") from error
    if count:
        if parsed < 0 or parsed != parsed.to_integral_value():
            raise ValueError(f"Transaction count must be a non-negative integer: {value!r}")
        return int(parsed)
    # Monetary cells remain decimal strings, preserving precision and native scale.
    return format(parsed, "f")


def parse_row(row, page, source_url, amount_unit="unspecified"):
    if len(row) != len(HEADER):
        raise ValueError(f"Page {page}: expected {len(HEADER)} columns, found {len(row)}")
    cells = [clean(v) for v in row]
    record = {
        "month": month_iso(cells[0]),
        "plaza_name_reported": cells[1],
        "piu_reported": cells[2],
        "ro_reported": cells[3],
        "amount_unit": amount_unit,
    }
    if any(not record[k] for k in ("plaza_name_reported", "piu_reported", "ro_reported")):
        raise ValueError(f"Page {page}: missing plaza name/PIU/RO")
    total_count, total_amount = 0, Decimal(0)
    for i, vehicle in enumerate(VEHICLE_CLASSES):
        key = vehicle.lower().replace("-", "_")
        count = number(cells[4 + 2 * i], count=True)
        amount = number(cells[5 + 2 * i])
        record[f"{key}_etc_transaction_count"] = count
        record[f"{key}_collection_amount_reported"] = amount
        total_count += count
        total_amount += Decimal(amount)
    record.update({
        "total_etc_transaction_count": total_count,
        "total_collection_amount_reported": format(total_amount, "f"),
        "source_page": page,
        "source_url": source_url,
    })
    return record


def parse_tables(pages, source_url, amount_unit="unspecified", expected_month=None):
    """pages is an iterable of (1-based page number, extracted table list).

    Kept separate from PDF I/O so malformed rows and shifted schemas can be
    tested without relying on the same parser implementation to build fixtures.
    """
    records, seen, header_seen = [], set(), False
    for page, tables in pages:
        if not tables:
            raise ValueError(f"Page {page}: no tables detected; refusing a partial import")
        page_count = 0
        for table in tables:
            for row in table:
                cells = [clean(v) for v in row]
                if not any(cells):
                    continue
                if cells[0].startswith("VC Wise Monthly ETC FASTag") and not any(cells[1:]):
                    continue
                if cells[0] == "MONTH":
                    if cells != HEADER:
                        raise ValueError(f"Page {page}: unsupported table header: {cells}")
                    header_seen = True
                    continue
                if not header_seen:
                    raise ValueError(f"Page {page}: data encountered before a verified table header")
                try:
                    record = parse_row(row, page, source_url, amount_unit)
                except ValueError as error:
                    raise ValueError(f"Page {page}, row {cells[:4]}: {error}") from error
                if expected_month and record["month"] != expected_month:
                    raise ValueError(f"Page {page}: report month {record['month']} does not match {expected_month}")
                key = tuple(record[k] for k in ("month", "plaza_name_reported", "piu_reported", "ro_reported"))
                if key in seen:
                    raise ValueError(f"Duplicate report row, refusing double counting: {key}")
                seen.add(key)
                records.append(record)
                page_count += 1
        if not page_count:
            raise ValueError(f"Page {page}: no data rows; refusing a partial import")
    if not records:
        raise ValueError("No ETC data records found")
    months = {r["month"] for r in records}
    if len(months) != 1:
        raise ValueError(f"Expected one monthly report; found {sorted(months)}")
    return records


def extract_pdf(pdf_path, source_url, amount_unit="unspecified", expected_month=None):
    try:
        import pdfplumber
    except ImportError as error:
        raise RuntimeError("Install the optional importer dependency: python -m pip install 'pdfplumber>=0.11,<0.12'") from error
    pages, token_counts = [], {}
    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, 1):
            pages.append((page_num, page.extract_tables()))
            # Independent text coverage check catches rows dropped by table extraction.
            token_counts[page_num] = sum(
                bool(match and match[1][:3].lower() in MONTHS)
                for match in (MONTH_RE.fullmatch(w["text"]) for w in page.extract_words())
            )
    records = parse_tables(pages, source_url, amount_unit, expected_month)
    for page_num, expected in token_counts.items():
        found = sum(r["source_page"] == page_num for r in records)
        if not expected or expected != found:
            raise ValueError(f"Page {page_num}: table rows ({found}) differ from month tokens ({expected}); review PDF layout")
    return records, len(pages)


def official_url(value):
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.hostname not in ("ihmcl.co.in", "www.ihmcl.co.in"):
        raise ValueError("Expected an https://ihmcl.co.in/ source URL")
    return value


def download(url, max_bytes=20_000_000):
    official_url(url)
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/pdf"})
    with urlopen(request, timeout=30) as response:
        official_url(response.url)
        body = response.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise ValueError("Source exceeds the 20 MB importer limit")
    return body


class ReportLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.section_seen = False
        self.urls = []

    def handle_data(self, data):
        text = clean(data)
        if text == "VC Wise Monthly ETC FASTag Report":
            self.active = self.section_seen = True
        elif text in ("Monthly Annual Pass Report", "Monthly Data for Toll Plazas on MLFF based tolling"):
            self.active = False

    def handle_starttag(self, tag, attrs):
        if self.active and tag == "a":
            url = urljoin(INDEX_URL, dict(attrs).get("href", ""))
            if urlparse(url).path.lower().endswith(".pdf"):
                self.urls.append(official_url(url))


def discover_latest(html):
    parser = ReportLinks()
    parser.feed(html)
    if not parser.section_seen:
        raise ValueError("Official report section was not found; supply a verified source URL explicitly")
    candidates = {}
    for url in set(parser.urls):
        name = unquote(urlparse(url).path.rsplit("/", 1)[-1])
        match = re.search(r"(?:^|[-_ ])([A-Za-z]+)[-_ ]+(20\d{2})(?:[-_.]|$)", name)
        if match and match[1][:3].lower() in MONTHS:
            month = month_iso(f"{match[1]}-{match[2]}")
            candidates.setdefault(month, []).append(url)
    if not candidates:
        raise ValueError("No dated monthly PDF links found in official ETC report section")
    latest = max(candidates)
    if len(candidates[latest]) != 1:
        raise ValueError(f"Multiple reports for {latest}; select a source URL explicitly")
    return latest, candidates[latest][0]


def preserve_source_pdf(target, body, checksum):
    """Restore a missing archive without ever replacing an existing source."""
    destination = Path(target) / "source.pdf"
    if destination.exists():
        if hashlib.sha256(destination.read_bytes()).hexdigest() != checksum:
            raise ValueError("Archived source.pdf differs from its metadata; review and use --overwrite if intended")
        return False
    with tempfile.TemporaryDirectory(dir=target, prefix=".ihmcl-source-") as tmp:
        staged = Path(tmp) / "source.pdf"
        staged.write_bytes(body)
        # A hard link publishes a complete file and fails if a concurrent writer
        # created the destination. It cannot overwrite an existing revision.
        try:
            os.link(staged, destination)
        except FileExistsError:
            if hashlib.sha256(destination.read_bytes()).hexdigest() != checksum:
                raise ValueError("source.pdf changed concurrently; refusing to overwrite it")
            return False
    return True


def append_step_summary(status, metadata):
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    status_text = (
        "Source checked: PDF checksum unchanged. The existing reporting-month data was retained."
        if status == "unchanged" else
        "Report imported successfully. The reporting month below is the period covered by the source."
    )
    unit = metadata.get("amount_unit", "unspecified")
    unit_text = (
        "Unspecified; collection amounts are raw source values without scaling."
        if unit == "unspecified" else
        f"{unit}, explicitly declared with evidence; amounts are unscaled."
    )
    lines = [
        "\n### IHMCL monthly ETC report\n",
        status_text,
        "",
        f"- Reporting month: **{metadata['month']}**",
        f"- Plaza rows: **{metadata.get('plaza_rows', 'not recorded')}**",
        f"- Source: <{metadata['source_url']}>",
        f"- Amount unit: {unit_text}",
        "- Counts are monthly ETC transactions, not PCU or total road traffic.",
    ]
    if metadata.get("unit_source_url"):
        lines.append(f"- Unit declaration evidence: <{metadata['unit_source_url']}>")
    with Path(summary_path).open("a", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")


def write_outputs(output_dir, records, metadata, overwrite=False, source_pdf=None):
    target = Path(output_dir)
    files = ("etc-traffic.csv", "etc-traffic.json", "source-metadata.json")
    if source_pdf is not None:
        if hashlib.sha256(source_pdf).hexdigest() != metadata.get("source_pdf_sha256"):
            raise ValueError("Original source PDF does not match the metadata checksum")
        files += ("source.pdf",)
    if not overwrite and any((target / name).exists() for name in files):
        raise ValueError(f"Output exists at {target}; review revisions and use --overwrite if intended")
    new_directory = not target.exists()
    target.parent.mkdir(parents=True, exist_ok=True)
    staging_parent = target.parent if new_directory else target
    with tempfile.TemporaryDirectory(dir=staging_parent, prefix=".ihmcl-") as tmp:
        tmp_path = Path(tmp)
        with (tmp_path / files[0]).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(dict.fromkeys(key for row in records for key in row)))
            writer.writeheader()
            # Preserve exact source text in JSON; neutralize spreadsheet formulas
            # in text labels when the CSV is opened interactively in Excel.
            def csv_value(value):
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    if not re.fullmatch(r"-?\d+(?:\.\d+)?", value):
                        return "'" + value
                return value
            writer.writerows({k: csv_value(v) for k, v in row.items()} for row in records)
        (tmp_path / files[1]).write_text(json.dumps({"source": metadata, "records": records}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (tmp_path / files[2]).write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if source_pdf is not None:
            (tmp_path / "source.pdf").write_bytes(source_pdf)
        if new_directory:
            if target.exists():
                raise ValueError(f"Output appeared concurrently at {target}; refusing to overwrite it")
            tmp_path.rename(target)
        else:
            for name in files:
                (tmp_path / name).replace(target / name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--pdf", type=Path, help="Local original PDF; requires --source-url for provenance")
    source.add_argument("--latest", action="store_true", help="Discover latest PDF from the official ETC section")
    source.add_argument("--missing", action="store_true", help="Discover all linked reports and import missing months, including ZIP archives")
    parser.add_argument("--source-url", help="Explicit official PDF URL, or provenance URL for --pdf")
    parser.add_argument("--month", help="Expected reporting month YYYY-MM (checked against every row)")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--output-dir", type=Path)
    target.add_argument("--output-root", type=Path, default=Path("data/traffic"))
    parser.add_argument("--amount-unit", choices=("unspecified", "INR"), default="unspecified")
    parser.add_argument("--unit-source-url", help="Evidence for an explicit INR declaration; never inferred by the importer")
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing month's files after reviewing a source revision")
    parser.add_argument("--start-month", default="2022-01", help="First month for --missing, inclusive (default: 2022-01)")
    parser.add_argument("--end-month", help="Last month for --missing; defaults to the latest published report")
    parser.add_argument("--cache-dir", type=Path, help="Reuse checked source downloads; default is a temporary cache")
    parser.add_argument("--archive-member", help="Original PDF member name when a local PDF came from an official ZIP")
    parser.add_argument("--archive-sha256", help="SHA-256 of that original ZIP archive")
    args = parser.parse_args(argv)
    if args.month and not re.fullmatch(r"20\d{2}-(?:0[1-9]|1[0-2])", args.month):
        parser.error("--month must be YYYY-MM")
    if args.amount_unit != "unspecified" and not args.unit_source_url:
        parser.error("An explicit --amount-unit requires --unit-source-url evidence")
    if args.unit_source_url and args.amount_unit == "unspecified":
        parser.error("--unit-source-url requires an explicit --amount-unit")
    if args.unit_source_url and urlparse(args.unit_source_url).scheme not in ("http", "https"):
        parser.error("--unit-source-url must be an HTTP(S) evidence URL")
    if bool(args.archive_member) != bool(args.archive_sha256):
        parser.error("Archive provenance requires both --archive-member and --archive-sha256")
    if args.archive_sha256 and not re.fullmatch(r"[0-9a-f]{64}", args.archive_sha256):
        parser.error("--archive-sha256 must be a lowercase SHA-256 digest")
    if args.missing:
        if args.source_url or args.month or args.output_dir or args.archive_member:
            parser.error("--missing uses --start-month/--end-month and --output-root, not a single source or output directory")
        if args.amount_unit != "unspecified":
            parser.error("Bulk imports retain report-specific units; apply independent unit evidence one report at a time")
        from ihmcl_backfill import run_backfill
        if args.cache_dir:
            return run_backfill(args, write_outputs)
        with tempfile.TemporaryDirectory(prefix="ihmcl-cache-") as cache:
            args.cache_dir = Path(cache)
            return run_backfill(args, write_outputs)
    if args.latest and args.source_url:
        parser.error("Use either --latest or --source-url")
    if not args.latest and not args.source_url:
        parser.error("Supply --latest or --source-url; local PDFs still require a source URL")
    source_url = args.source_url
    expected_month = args.month
    downloaded_at = None
    if args.latest:
        discovered_month, source_url = discover_latest(download(INDEX_URL).decode("utf-8"))
        if expected_month and expected_month != discovered_month:
            raise ValueError(f"Latest official link is {discovered_month}, not {expected_month}")
        expected_month = discovered_month
    official_url(source_url)
    if urlparse(source_url).path.lower().endswith(".zip") and not (args.pdf and args.archive_member):
        parser.error("An individual ZIP-member import needs --pdf, --month, --archive-member and --archive-sha256")
    if args.archive_member and (not args.pdf or not urlparse(source_url).path.lower().endswith(".zip")):
        parser.error("Archive provenance applies to a local PDF from an official ZIP source URL")
    # Establish the reporting period before accepting an existing checksum. In
    # particular, a named ZIP member must agree with an explicit --month.
    from ihmcl_sources import report_month
    if args.archive_member or expected_month is None:
        filename_month = report_month(args.archive_member or urlparse(source_url).path)
        if expected_month and filename_month != expected_month:
            raise ValueError(f"Source filename month {filename_month} does not match {expected_month}")
        expected_month = filename_month
    from ihmcl_backfill import existing_report, import_one
    body = args.pdf.read_bytes() if args.pdf else download(source_url)
    if not args.pdf:
        downloaded_at = datetime.now(timezone.utc).isoformat()
    if not body.startswith(b"%PDF-"):
        raise ValueError("Source did not return a PDF")
    checksum = hashlib.sha256(body).hexdigest()
    # Never turn a recheck of the same report into a falsely newer reporting month.
    known_target = args.output_dir or (args.output_root / expected_month if expected_month else None)
    if known_target and (known_target / "source-metadata.json").exists() and not args.overwrite:
        old = json.loads((known_target / "source-metadata.json").read_text(encoding="utf-8"))
        if not isinstance(old, dict):
            raise ValueError("Existing source metadata must be an object")
        if expected_month and old.get("month") != expected_month:
            raise ValueError(f"Existing output month {old.get('month')} does not match {expected_month}")
        same_declaration = ((args.amount_unit == "unspecified" and args.unit_source_url is None)
                            or (old.get("amount_unit") == args.amount_unit and old.get("unit_source_url") == args.unit_source_url))
        if old.get("source_pdf_sha256") == checksum and same_declaration:
            restored = preserve_source_pdf(known_target, body, checksum)
            # A matching PDF cannot establish that the stored rows and metadata
            # remain intact. Validate the full bundle, including a restored PDF.
            old = existing_report(known_target, expected_month)
            append_step_summary("unchanged", old)
            print(json.dumps({"status": "unchanged", "month": old["month"], "source_url": source_url, "output_dir": str(known_target), "source_pdf_restored": restored}))
            return 0
    source_details = {"month": expected_month, "source_url": source_url, "source_downloaded_at": downloaded_at}
    if args.archive_member:
        source_details.update({"archive_url": source_url, "archive_member": args.archive_member,
                               "archive_sha256": args.archive_sha256})
    with tempfile.NamedTemporaryFile(suffix=".pdf") as tmp:
        tmp.write(body)
        tmp.flush()
        output_dir = args.output_dir or args.output_root / expected_month
        status, metadata = import_one(tmp.name, source_details, output_dir, write_outputs,
                                      amount_unit=args.amount_unit, unit_source_url=args.unit_source_url,
                                      overwrite=args.overwrite)
    append_step_summary(status, metadata)
    print(json.dumps({"status": status, "month": expected_month, "plaza_rows": metadata["plaza_rows"],
                      "page_count": metadata["page_count"], "amount_unit": metadata["amount_unit"], "output_dir": str(output_dir)}))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError) as error:
        print(f"IHMCL import failed: {error}", file=sys.stderr)
        sys.exit(1)
