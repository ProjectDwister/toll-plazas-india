"""Discover and cache actual IHMCL monthly report links, including year ZIPs."""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
import zlib
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse
from urllib.request import Request, urlopen

INDEX_URL = "https://ihmcl.co.in/etc-transaction-reports/"
USER_AGENT = "toll-plazas-india/2.1 (public ETC research; https://github.com/ProjectDwister/toll-plazas-india)"
MONTH_NAMES = {name: i for i, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
MONTH_PATTERN = re.compile(
    r"(?i)(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
    r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
    r"[ _-]+(20\d{2}|\d{2})(?=[^\d]|$)"
)


def official_url(value):
    parsed = urlparse(value)
    if parsed.scheme != "https" or parsed.hostname not in {"ihmcl.co.in", "www.ihmcl.co.in"}:
        raise ValueError("Expected an https://ihmcl.co.in/ source URL")
    if parsed.username or parsed.password:
        raise ValueError("Source URL must not contain credentials")
    return value


def download(url, max_bytes=20_000_000):
    official_url(url)
    request = Request(url, headers={"User-Agent": USER_AGENT,
                                   "Accept": "text/html,application/pdf,application/zip"})
    with urlopen(request, timeout=30) as response:
        official_url(response.url)
        body = response.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise ValueError(f"Source exceeds the {max_bytes} byte download limit")
    return body


def report_month(name):
    """Read the reporting month from the file name, never the upload directory."""
    name = unquote(name).rsplit("/", 1)[-1]
    found = set()
    for match in MONTH_PATTERN.finditer(name):
        year = int(match[2])
        if year < 100:
            year += 2000
        found.add(f"{year:04d}-{MONTH_NAMES[match[1][:3].lower()]:02d}")
    if len(found) != 1:
        raise ValueError(f"Expected one reporting month in filename: {name!r}")
    return found.pop()


def month_range(start, end):
    for value in (start, end):
        if not re.fullmatch(r"20\d{2}-(?:0[1-9]|1[0-2])", value):
            raise ValueError(f"Invalid reporting month: {value}")
    if start > end:
        raise ValueError("Start month is after end month")
    year, month = map(int, start.split("-"))
    result = []
    while f"{year:04d}-{month:02d}" <= end:
        result.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return result


class CatalogLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.active = False
        self.section_seen = False
        self.year = None
        self.anchor = None
        self.links = []

    def handle_data(self, data):
        text = " ".join(data.split())
        if text == "VC Wise Monthly ETC FASTag Report":
            self.active = self.section_seen = True
        elif text in {"Monthly Annual Pass Report", "Monthly Data for Toll Plazas on MLFF based tolling"}:
            self.active = False
        if self.active and re.fullmatch(r"20\d{2}", text):
            self.year = text
        if self.anchor is not None:
            self.anchor["label"] += text

    def handle_starttag(self, tag, attrs):
        if tag == "a" and self.active:
            href = dict(attrs).get("href", "")
            url = urljoin(INDEX_URL, href)
            if urlparse(url).path.lower().endswith((".pdf", ".zip")):
                self.anchor = {"url": official_url(url), "year": self.year, "label": ""}

    def handle_endtag(self, tag):
        if tag == "a" and self.anchor is not None:
            item = self.anchor
            if re.fullmatch(r"20\d{2}", item["label"]):
                item["year"] = item["label"]
            if item not in self.links:
                self.links.append(item)
            self.anchor = None


def discover_links(html):
    parser = CatalogLinks()
    parser.feed(html)
    if not parser.section_seen:
        raise ValueError("Official vehicle-class report section was not found")
    direct, archives = {}, []
    for link in parser.links:
        if urlparse(link["url"]).path.lower().endswith(".zip"):
            if not link["year"]:
                raise ValueError(f"Archive has no reporting-year label: {link['url']}")
            archives.append({"year": link["year"], "source_url": link["url"]})
        else:
            month = report_month(urlparse(link["url"]).path)
            if month in direct and direct[month]["source_url"] != link["url"]:
                raise ValueError(f"Multiple reports for {month}; review source selection")
            direct[month] = {"month": month, "source_url": link["url"]}
    if not direct and not archives:
        raise ValueError("No official monthly PDFs or year archives were linked")
    return direct, archives


def _write_cache(directory, body, metadata):
    directory.mkdir(parents=True, exist_ok=True)
    for name, data in (("source.pdf", body),
                       ("source.json", (json.dumps(metadata, indent=2) + "\n").encode())):
        tmp = directory / ("." + name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(directory / name)


def catalog_from_index(html, cache_dir, start_month="2022-01", end_month=None, discovery_errors=None):
    """Expand linked ZIP inventories and keep original member names and checksums."""
    cache_dir = Path(cache_dir)
    direct, archives = discover_links(html)
    catalog = dict(direct)
    for archive in archives:
        year, url = archive["year"], archive["source_url"]
        if year < start_month[:4] or (end_month and year > end_month[:4]):
            continue
        try:
            expanded = _expand_archive(archive, cache_dir)
            duplicate = set(expanded).intersection(catalog)
            if duplicate:
                raise ValueError(f"Multiple reports for {min(duplicate)}; review source selection")
        except (ValueError, RuntimeError, OSError, EOFError, zipfile.BadZipFile, zlib.error) as error:
            if discovery_errors is None:
                raise
            for month in month_range(f"{year}-01", f"{year}-12"):
                if month >= start_month and (end_month is None or month <= end_month):
                    discovery_errors.append({"month": month, "stage": "source_inventory",
                                             "source_url": url,
                                             "error": f"Cannot inspect {year} source archive: {error}"})
            continue
        catalog.update(expanded)
    return {month: item for month, item in sorted(catalog.items())
            if month >= start_month and (end_month is None or month <= end_month)}


def _expand_archive(archive, cache_dir):
    """Accept an archive's full inventory before adding any of it to the catalog."""
    year, url = archive["year"], archive["source_url"]
    catalog = {}
    archive_path = cache_dir / "archives" / f"ihmcl-vc-{year}.zip"
    # A cache is reusable only when its saved member provenance names this URL.
    known = cache_dir / f"{year}-01" / "source.json"
    old = json.loads(known.read_text()) if known.exists() else {}
    cached = archive_path.exists() and old.get("archive_url") == url
    body = archive_path.read_bytes() if cached else download(url)
    downloaded_at = old.get("source_downloaded_at") if cached else datetime.now(timezone.utc).isoformat()
    archive_sha = hashlib.sha256(body).hexdigest()
    if cached and old.get("archive_sha256") != archive_sha:
        raise ValueError(f"Cached {year} archive checksum differs from its provenance")
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    if not cached:
        archive_path.write_bytes(body)
    with zipfile.ZipFile(io.BytesIO(body)) as bundle:
        members = [entry for entry in bundle.infolist() if not entry.is_dir()
                   and entry.filename.lower().endswith(".pdf")
                   and not entry.filename.startswith("__MACOSX/")]
        if not members or len(members) > 24 or sum(x.file_size for x in members) > 250_000_000:
            raise ValueError(f"Unexpected {year} archive inventory")
        for entry in members:
            if entry.file_size > 20_000_000:
                raise ValueError(f"PDF member exceeds the size limit: {entry.filename}")
            month = report_month(entry.filename)
            if month[:4] != year:
                raise ValueError(f"Archive year {year} disagrees with member {entry.filename}")
            if month in catalog:
                raise ValueError(f"Multiple reports for {month}; review source selection")
            pdf = bundle.read(entry)
            if not pdf.startswith(b"%PDF-"):
                raise ValueError(f"Archive member is not a PDF: {entry.filename}")
            meta = {"month": month, "source_url": url, "archive_url": url,
                    "source_downloaded_at": downloaded_at,
                    "archive_member": entry.filename, "archive_sha256": archive_sha,
                    "source_pdf_sha256": hashlib.sha256(pdf).hexdigest(),
                    "source_pdf_size_bytes": len(pdf), "archive_size_bytes": len(body)}
            catalog[month] = meta
            _write_cache(cache_dir / month, pdf, meta)
    return catalog


def cached_pdf(source, cache_dir, refresh=False):
    directory = Path(cache_dir) / source["month"]
    pdf, provenance = directory / "source.pdf", directory / "source.json"
    if pdf.exists() and provenance.exists() and (not refresh or source.get("archive_member")):
        meta = json.loads(provenance.read_text())
        body = pdf.read_bytes()
        if (meta.get("source_url") == source["source_url"]
                and meta.get("archive_member") == source.get("archive_member")
                and meta.get("source_pdf_sha256") == hashlib.sha256(body).hexdigest()
                and body.startswith(b"%PDF-")):
            return pdf, meta
    if source.get("archive_member"):
        raise ValueError("Archived report cache is missing or inconsistent; rebuild the source inventory")
    body = download(source["source_url"])
    if not body.startswith(b"%PDF-"):
        raise ValueError(f"Source did not return a PDF for {source['month']}")
    meta = {**source, "source_pdf_sha256": hashlib.sha256(body).hexdigest(),
            "source_downloaded_at": datetime.now(timezone.utc).isoformat()}
    _write_cache(directory, body, meta)
    return pdf, meta
