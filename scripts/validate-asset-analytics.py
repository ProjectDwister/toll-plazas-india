#!/usr/bin/env python3
"""Independently reconcile asset analytics to source traffic and dated rights.

This validator deliberately does not import the builder or its identity resolver.
Source values come from traffic JSON, physical identities from the NHAI register,
and monthly entitlement is tested on every calendar day. CSV subtotals are then
recomputed with Decimal from those source rows, not from other output totals.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from pathlib import Path


REQUIRED_FILES = (
    "asset-master.json", "asset-master.csv", "spv-master.csv", "invit-master.csv",
    "ownership-periods.csv", "plaza-asset-links.csv", "plaza-register.csv", "plaza-crosswalk.csv",
    "plaza-month.csv", "asset-month.csv", "invit-month.csv", "coverage.csv",
    "coverage.json", "mapping-review.csv",
)
SOURCE_FIELDS = (
    "month", "plaza_name_reported", "piu_reported", "ro_reported", "amount_unit",
    "total_etc_transaction_count", "total_collection_amount_reported", "source_page",
    "source_url",
)
REGISTER_FIELDS = (
    "plaza_key", "id", "name", "data_source", "tollplaza_code", "state_name", "nh_no",
    "piu_name", "ro_name", "contractor_name", "verification_status", "source_retrieved_at",
)
NULL = ""


def csv_literal(value):
    """Expected safe CSV representation; numeric source strings stay lexical."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return str(value)


def fold(value):
    return "".join(c for c in unicodedata.normalize("NFKC", str(value or "")).casefold()
                   if c in "abcdefghijklmnopqrstuvwxyz0123456789")


def label(value):
    words = re.sub(r"\b(?:toll|fee)\s*plaza\b", "", str(value or ""), flags=re.I)
    return fold(words)


def official_labels(value):
    """Validate explicit official alternatives, never directional sub-plazas."""
    value = str(value or "")
    alternatives = {label(value)}
    if "(" in value:
        prefix, suffix = value.split("(", 1)
        directions = set(re.findall(r"[a-z]+", suffix.casefold()))
        if not directions.intersection({"entry", "exit", "north", "south", "east", "west", "left", "right"}):
            alternatives.add(label(prefix))
            for alternative in re.findall(r"\(([^()]*)\)", value):
                tokens = set(re.findall(r"[a-z]+", alternative.casefold()))
                if len(alternative.split()) <= 2 and not tokens.intersection({"km", "nh", "sh", "bypass", "end", "near", "entry", "exit"}):
                    alternatives.add(label(alternative))
    return {x for x in alternatives if len(x) >= 3}


def month_days(month):
    year, number = map(int, month.split("-"))
    return [date(year, number, day) for day in range(1, calendar.monthrange(year, number)[1] + 1)]


def day_assessment(period, month):
    """Independent day-by-day entitlement test, with exclusive end dates."""
    days = month_days(month)
    if period.get("status") != "verified" or not period.get("effective_from"):
        return {"state": "unverified", "claimed_days": frozenset()}
    ownership_start = date.fromisoformat(period["effective_from"])
    ownership_end = date.fromisoformat(period["effective_to_exclusive"]) if period.get("effective_to_exclusive") else None
    rights_start = date.fromisoformat(period["toll_rights_from"]) if period.get("toll_rights_from") else None
    rights_end = date.fromisoformat(period["toll_rights_to_exclusive"]) if period.get("toll_rights_to_exclusive") else None
    eligible = []
    for day in days:
        if day < ownership_start or (ownership_end is not None and day >= ownership_end):
            continue
        if rights_start is not None and day < rights_start:
            continue
        if rights_end is not None and day >= rights_end:
            continue
        eligible.append(day)
    observed = date.fromisoformat(period["verified_through"]) if period.get("verified_through") else None
    claimed = frozenset(day for day in eligible if observed is not None and day <= observed)
    if not eligible:
        state = "outside_period"
    elif observed is None or any(day > observed for day in eligible):
        state = "outside_verified_period"
    elif len(eligible) == len(days):
        state = "full_month"
    else:
        state = "partial_month"
    return {"state": state, "claimed_days": claimed}


class Audit:
    def __init__(self):
        self.errors = Counter()
        self.samples = []
        self.checked = Counter()

    def error(self, code, message, **context):
        self.errors[code] += 1
        if len(self.samples) < 300:
            self.samples.append({"code": code, "message": message, **context})

    def expect(self, condition, code, message, **context):
        self.checked[code] += 1
        if not condition:
            self.error(code, message, **context)
        return condition

    def cell(self, row, field, expected, code, key):
        actual = row.get(field)
        self.expect(actual == csv_literal(expected), code, "CSV value differs from independent expectation",
                    key=key, field=field, expected=csv_literal(expected), actual=actual)

    def number(self, row, field, expected, code, key):
        actual = row.get(field)
        if expected is None:
            self.expect(actual == "", code, "Unknown total must remain empty, not zero or a partial subtotal",
                        key=key, field=field, expected=None, actual=actual)
            return
        try:
            value = Decimal(actual)
            valid = value.is_finite() and value == Decimal(str(expected))
        except (InvalidOperation, TypeError, ValueError):
            valid = False
        self.expect(valid, code, "Numeric result differs from exact source-based recalculation",
                    key=key, field=field, expected=str(expected), actual=actual)

    def structured(self, row, field, default=None):
        try:
            return json.loads(row[field]) if row.get(field) else default
        except (TypeError, ValueError):
            self.error("malformed_json_cell", "Structured CSV cell is not valid JSON", field=field, value=row.get(field))
            return default


def read_csv(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def as_bool(value):
    return value is True or value in ("True", "true", "1")


def unique_rows(rows, fields, audit, code):
    result = {}
    for row in rows:
        key = tuple(row.get(field) for field in fields)
        audit.expect(key not in result, code, "Duplicate output key", key=key)
        result[key] = row
    return result


def source_statistics(rows):
    counts = [r.get("total_etc_transaction_count") for r in rows]
    amounts = [r.get("total_collection_amount_reported") for r in rows]
    subtotal_count = sum(int(value) for value in counts if value is not None)
    subtotal_amount = sum((Decimal(str(value)) for value in amounts if value is not None), Decimal("0"))
    absent_count = sum(value is None for value in counts)
    absent_amount = sum(value is None for value in amounts)
    return {
        "matched_source_rows": len(rows),
        "transaction_count_known_subtotal": subtotal_count,
        "collection_amount_known_subtotal": subtotal_amount,
        "missing_transaction_total_rows": absent_count,
        "missing_collection_total_rows": absent_amount,
        "matched_transaction_total": subtotal_count if rows and not absent_count else None,
        "matched_collection_total": subtotal_amount if rows and not absent_amount else None,
    }


def stats_check(audit, row, rows, code, key):
    statistics = source_statistics(rows)
    for field, expected in statistics.items():
        audit.number(row, field, expected, code, key)
    return statistics


def read_register(root, override):
    if override:
        payload = json.loads(Path(override).read_text())
        return payload["records"], {k: v for k, v in payload.items() if k != "records"}
    latest = json.loads((root / "data/latest.json").read_text())
    path = root / "data" / latest["snapshot_path"] / "tolls-with-metadata.csv"
    return read_csv(path), {"source_snapshot": str(path.relative_to(root)),
                            "generated_at": latest["generated_at"],
                            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


class RegisterProof:
    """Opaque output UIDs are checked against independently grouped official IDs."""
    def __init__(self, records, aliases, audit):
        self.audit = audit
        self.records = {}
        self.office_aliases = aliases.get("office_spelling_aliases", {})
        self.reviewed = aliases.get("reviewed_plaza_aliases", [])
        self.groups = defaultdict(set)
        self.by_name_offices = defaultdict(set)
        self.id_group = {}
        self.uid_group = {}
        self.group_uid = {}
        for record in records:
            if record.get("data_source") != "nhai":
                continue
            id_ = str(record["id"])
            audit.expect(id_ not in self.records, "register_duplicate_id", "NHAI ID is repeated in register", nhai_id=id_)
            self.records[id_] = record
            self.id_group[id_] = ("single", id_)
        grouped_ids = set()
        for item in aliases.get("verified_equivalent_ids", []):
            ids = [str(value) for value in item.get("nhai_ids", [])]
            valid = len(ids) >= 2 and len(set(ids)) == len(ids) and bool(item.get("evidence_urls")) and all(id_ in self.records and id_ not in grouped_ids for id_ in ids)
            if not audit.expect(valid, "invalid_reviewed_equivalence", "Coalescing official IDs requires explicit nonconflicting evidence", nhai_ids=ids):
                continue
            group = ("reviewed", *sorted(ids))
            for id_ in ids:
                self.id_group[id_] = group
            grouped_ids.update(ids)
        for id_, record in self.records.items():
            group = self.id_group[id_]
            piu, ro = self.office(record.get("piu_name")), self.office(record.get("ro_name"))
            self.groups[group].add(id_)
            if record.get("verification_status") == "official_live":
                for name in official_labels(record.get("name")):
                    self.by_name_offices[(name, piu, ro)].add(group)

    def office(self, value):
        key = fold(value)
        return fold(self.office_aliases.get(key, key))

    def identity(self, ids, uid, context):
        ids = [str(value) for value in (ids or [])]
        if not self.audit.expect(bool(ids) and bool(uid), "identity_missing_key", "Accepted/link identity needs NHAI IDs and a UID", context=context):
            return None
        unknown = [value for value in ids if value not in self.records]
        if not self.audit.expect(not unknown, "identity_unknown_nhai_id", "Identity refers to a nonexistent NHAI record", context=context, nhai_ids=unknown):
            return None
        groups = {self.id_group[value] for value in ids}
        if not self.audit.expect(len(groups) == 1, "identity_conflated_plazas", "One output UID combines different official plaza identities", context=context, nhai_ids=ids):
            return None
        group = next(iter(groups))
        self.audit.expect(set(ids) == self.groups[group] and len(ids) == len(set(ids)), "identity_incomplete_members", "Output identity omits or duplicates official aliases of its physical group", context=context, expected=sorted(self.groups[group]), actual=ids)
        self.audit.expect(uid not in self.uid_group or self.uid_group[uid] == group, "uid_multiple_physical_plazas", "A UID is reused for distinct physical plaza groups", context=context, plaza_uid=uid)
        self.audit.expect(group not in self.group_uid or self.group_uid[group] == uid, "physical_plaza_multiple_uids", "One physical plaza was assigned multiple UIDs", context=context, plaza_uid=uid)
        self.uid_group[uid] = group
        self.group_uid[group] = uid
        return group

    def corroborate(self, row, group, month):
        source = tuple(str(row.get(field) or "").strip() for field in ("plaza_name_reported", "piu_reported", "ro_reported"))
        reviews = [item for item in self.reviewed
                   if tuple(item.get("source_identity", [])) == source
                   and item.get("valid_from_month", "0000-00") <= month <= item.get("valid_to_month", "9999-99")]
        if row.get("identity_method") == "official_name_and_piu_and_ro":
            self.audit.expect(not reviews, "reviewed_alias_bypassed", "Applicable reviewed identity must take precedence over an automatic name match", source_identity=source, month=month)
            candidates = self.by_name_offices.get((label(source[0]), self.office(source[1]), self.office(source[2])), set()) if source[1] and source[2] else set()
            self.audit.expect(candidates == {group}, "identity_not_corroborated", "Name and both offices do not independently establish one official identity", source_identity=source, month=month, candidate_count=len(candidates))
        elif row.get("identity_method") == "reviewed_alias":
            valid = bool(reviews) and all(item.get("evidence_urls") and item.get("reviewed_on")
                                         and self.id_group.get(str(item.get("nhai_id"))) == group for item in reviews)
            self.audit.expect(valid, "identity_alias_not_supported", "Reviewed alias lacks dated evidence for this source identity/month", source_identity=source, month=month)
        else:
            self.audit.error("identity_unknown_method", "Accepted identity has no supported verification method", method=row.get("identity_method"), month=month)


def validate(root, output, register_override=None):
    root, output = Path(root).resolve(), Path(output).resolve()
    audit = Audit()
    context = {"root": str(root), "output": str(output)}
    try:
        return _validate(root, output, register_override, audit, context)
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation) as error:
        audit.error("validation_input_error", "Validation could not safely continue", detail=str(error), error_type=type(error).__name__)
        return finish(audit, context)


def _validate(root, output, register_override, audit, context):
    registry_path = root / "config/asset-registry.json"
    registry = json.loads(registry_path.read_text())
    aliases_path = root / "config/plaza-identity-aliases.json"
    aliases = json.loads(aliases_path.read_text()) if aliases_path.exists() else {}
    spv_catalog_path = root / "config/spv-identities.json"
    spv_catalog = json.loads(spv_catalog_path.read_text())
    register, register_source = read_register(root, register_override)
    proof = RegisterProof(register, aliases, audit)
    assets = {}
    invits = {}
    for asset in registry["assets"]:
        aid = asset["asset_id"]
        audit.expect(aid not in assets, "registry_duplicate_asset", "Registry asset ID is duplicated", asset_id=aid)
        assets[aid] = asset
        audit.expect(bool(asset.get("asset_name")) and bool(asset.get("spv_name")) and bool(asset.get("evidence")), "registry_asset_evidence", "Asset needs identity and primary evidence", asset_id=aid)
        audit.expect(not (asset.get("project_mode") in {"HAM", "ANNUITY"} and asset.get("toll_collection_entitlement")), "annuity_toll_entitlement", "HAM/annuity asset cannot receive toll cashflow attribution", asset_id=aid)
    for trust in registry["invits"]:
        iid = trust["invit_id"]
        audit.expect(iid not in invits, "registry_duplicate_invit", "Registry trust ID is duplicated", invit_id=iid)
        invits[iid] = trust

    source_rows = {}
    source_months = {}
    source_sequence = {}
    source_hashes = {}
    for path in sorted((root / "data/traffic").glob("????-??/etc-traffic.json")):
        payload = json.loads(path.read_text())
        month = path.parent.name
        metadata, original_rows = payload["source"], payload["records"]
        month_days(month)
        audit.expect(metadata.get("month") == month, "source_month_mismatch", "Source metadata month differs from directory", month=month)
        audit.expect(metadata.get("plaza_rows", len(original_rows)) == len(original_rows), "source_row_count_mismatch", "Source metadata row count differs from records", month=month)
        source_months[month] = metadata
        source_hashes[month] = hashlib.sha256(path.read_bytes()).hexdigest()
        for index, original in enumerate(original_rows, 1):
            input_id = original.get("source_row_id") or f"{month}:record:{index}"
            audit.expect(input_id not in source_rows, "source_duplicate_row_id", "Source row ID is not globally unique", input_row_id=input_id)
            audit.expect(original.get("month") == month, "source_month_mismatch", "Source record month differs from directory", input_row_id=input_id)
            audit.expect(original.get("amount_unit") == metadata.get("amount_unit"), "source_unit_mismatch", "Source record and month metadata use different units", input_row_id=input_id)
            source_rows[input_id] = original
            source_sequence[input_id] = index
    months = sorted(source_months)
    audit.expect(bool(source_rows), "source_empty", "No traffic source rows were found")
    context.update(source_rows=len(source_rows), report_months=len(months), assets=len(assets), invits=len(invits))
    traffic_index = root / "data/traffic/index.json"
    if traffic_index.exists():
        index = json.loads(traffic_index.read_text())
        if "plaza_month_rows" in index:
            audit.expect(index["plaza_month_rows"] == len(source_rows), "source_index_count", "All indexed source rows must be present", expected=index["plaza_month_rows"], actual=len(source_rows))
        for field in ("imported_months", "expected_months"):
            if isinstance(index.get(field), list):
                audit.expect(set(index[field]) == set(months), "source_month_gap", "Indexed report months must all be present", field=field, missing=sorted(set(index[field]) - set(months)), extra=sorted(set(months) - set(index[field])))
    context["source_json_sha256"] = source_hashes
    context["registry_sha256"] = hashlib.sha256(registry_path.read_bytes()).hexdigest()
    context["spv_identity_catalog_sha256"] = hashlib.sha256(spv_catalog_path.read_bytes()).hexdigest()
    context["identity_aliases_sha256"] = hashlib.sha256(aliases_path.read_bytes()).hexdigest() if aliases_path.exists() else None
    context["register_source"] = register_source
    missing_files = [name for name in REQUIRED_FILES if not (output / name).exists()]
    for name in missing_files:
        audit.error("missing_output_file", "Required analytics output is absent", file=name)
    if missing_files:
        return finish(audit, context)
    files = {name: read_csv(output / name) for name in REQUIRED_FILES if name.endswith(".csv")}
    audit.expect(json.loads((output / "asset-master.json").read_text()) == registry,
                 "registry_copy_mismatch", "Published full registry differs from canonical registry")

    # Registry links are reconstructed from official IDs, not output asset lists.
    expected_links = defaultdict(list)
    related = defaultdict(set)
    permitted = defaultdict(set)
    by_asset = defaultdict(set)
    for aid, asset in assets.items():
        for plaza in asset.get("plazas", []):
            audit.expect(bool(plaza.get("evidence_urls")), "registry_plaza_evidence", "Plaza association lacks evidence", asset_id=aid, plaza=plaza.get("name"))
            seen_groups = set()
            for id_ in plaza.get("nhai_ids", []):
                id_ = str(id_)
                if not audit.expect(id_ in proof.records, "registry_unknown_nhai_id", "Registry association references absent NHAI ID", asset_id=aid, nhai_id=id_):
                    continue
                seen_groups.add(proof.id_group[id_])
            for group in seen_groups:
                expected_links[(aid, group)].append(plaza)
                by_asset[aid].add(group)
                related[group].add(aid)
                if asset.get("toll_collection_entitlement") and plaza.get("aggregation_allowed", True):
                    permitted[group].add(aid)
        periods = asset.get("ownership", [])
        for number, period in enumerate(periods):
            audit.expect(period.get("invit_id") in invits and bool(period.get("evidence_urls")), "registry_ownership_evidence", "Ownership lacks a registered trust or evidence", asset_id=aid, period=number)
            for key in ("effective_from", "effective_to_exclusive", "toll_rights_from", "toll_rights_to_exclusive", "verified_through"):
                if period.get(key):
                    date.fromisoformat(period[key])
            if period.get("status") == "verified":
                audit.expect(bool(period.get("effective_from")) and bool(period.get("verified_through")), "registry_verified_date_missing", "Verified ownership requires start and observation dates", asset_id=aid, period=number)
                if period.get("effective_from") and period.get("effective_to_exclusive"):
                    audit.expect(period["effective_from"] < period["effective_to_exclusive"], "registry_invalid_interval", "Ownership end must follow start", asset_id=aid, period=number)
        verified = [p for p in periods if p.get("status") == "verified" and p.get("effective_from")]
        for i, left in enumerate(verified):
            for right in verified[i + 1:]:
                disjoint = (left.get("effective_to_exclusive") and left["effective_to_exclusive"] <= right["effective_from"]) or (right.get("effective_to_exclusive") and right["effective_to_exclusive"] <= left["effective_from"])
                audit.expect(bool(disjoint), "registry_overlapping_owners", "Asset ownership periods overlap", asset_id=aid)

    link_rows = {}
    for row in files["plaza-asset-links.csv"]:
        aid = row.get("asset_id")
        group = proof.identity(audit.structured(row, "nhai_ids", []), row.get("plaza_uid"), f"asset link {aid}")
        if not audit.expect(aid in assets and group is not None, "link_unknown_asset_or_identity", "Output link lacks a known asset/identity", asset_id=aid):
            continue
        key = (aid, group)
        audit.expect(key not in link_rows, "duplicate_asset_plaza_link", "Physical plaza is duplicated within an asset", asset_id=aid)
        link_rows[key] = row
        candidates = expected_links.get(key, [])
        audit.expect(bool(candidates), "unregistered_asset_plaza_link", "Output asset/plaza association is absent from registry", asset_id=aid)
        for field in ("asset_name", "spv_name", "project_mode", "toll_collection_entitlement"):
            audit.cell(row, field, assets[aid].get(field), "asset_link_mismatch", aid)
        allowed = aid in permitted[group]
        audit.cell(row, "aggregation_allowed", allowed, "asset_link_permission", aid)
        if candidates:
            audit.expect(row.get("plaza_name") in {csv_literal(p["name"]) for p in candidates}, "asset_link_name", "Link name differs from portfolio plaza", asset_id=aid)
            evidence = set(audit.structured(row, "evidence_urls", []))
            audit.expect(any(set(p.get("evidence_urls", [])) <= evidence for p in candidates), "asset_link_evidence", "Output association dropped its portfolio evidence", asset_id=aid)
    audit.expect(set(link_rows) == set(expected_links), "asset_link_coverage", "Output plaza links do not exactly cover registry identities", missing=len(set(expected_links) - set(link_rows)), extra=len(set(link_rows) - set(expected_links)))

    # Daily date calculations are shared only inside this independent validator.
    period_days = {(aid, month): [(period, day_assessment(period, month)) for period in asset.get("ownership", [])]
                   for aid, asset in assets.items() for month in months}
    enriched = unique_rows(files["plaza-month.csv"], ["input_row_id"], audit, "duplicate_output_source_row")
    actual_ids = {key[0] for key in enriched}
    audit.expect(actual_ids == set(source_rows), "source_rows_not_preserved", "Enriched output must preserve every source row exactly once", missing=len(set(source_rows) - actual_ids), extra=len(actual_ids - set(source_rows)))
    audit.expect(len(files["plaza-month.csv"]) == len(source_rows), "source_output_count", "Enriched row count differs from source row count", expected=len(source_rows), actual=len(files["plaza-month.csv"]))
    context["plaza_month_rows"] = len(files["plaza-month.csv"])
    identities = defaultdict(list)
    groups_by_month = defaultdict(list)
    row_group = {}
    for input_id, original in source_rows.items():
        row = enriched.get((input_id,))
        if row is None:
            continue
        month = original["month"]
        for field in SOURCE_FIELDS:
            audit.cell(row, field, original.get(field), "source_value_changed", input_id)
        audit.cell(row, "source_record_index", source_sequence[input_id], "source_value_changed", input_id)
        audit.cell(row, "source_pdf_sha256", source_months[month]["source_pdf_sha256"], "source_value_changed", input_id)
        source_identity = tuple(str(original.get(key) or "").strip() for key in ("plaza_name_reported", "piu_reported", "ro_reported"))
        identities[source_identity].append(row)
        ids = audit.structured(row, "nhai_ids", [])
        if row.get("identity_status") == "accepted":
            group = proof.identity(ids, row.get("plaza_uid"), input_id)
            if group is not None:
                proof.corroborate({**row, **{k: original.get(k) for k in ("plaza_name_reported", "piu_reported", "ro_reported")}}, group, month)
                row_group[input_id] = group
                groups_by_month[(month, group)].append(input_id)
        else:
            audit.expect(not ids and not row.get("plaza_uid"), "unresolved_identity_used", "Unresolved identity must not carry an accepted NHAI identity", input_row_id=input_id)

    expected_assignment = {}
    expected_status = {}
    observed_asset_rows = defaultdict(list)
    observed_asset_groups = defaultdict(set)
    allocated_rows = defaultdict(list)
    allocated_groups = defaultdict(set)
    overlaps = set()
    duplicate_keys = {key for key, values in groups_by_month.items() if len(values) > 1}
    for input_id, original in source_rows.items():
        row = enriched.get((input_id,))
        if row is None:
            continue
        month, unit = original["month"], original["amount_unit"]
        group = row_group.get(input_id)
        associations = related[group] if group is not None else set()
        candidates = permitted[group] if group is not None else set()
        audit.cell(row, "related_asset_ids", sorted(associations), "row_asset_association", input_id)
        audit.cell(row, "asset_ids", sorted(candidates), "row_asset_association", input_id)
        duplicate = group is not None and (month, group) in duplicate_keys
        audit.cell(row, "duplicate_plaza_month", duplicate, "duplicate_plaza_flag", input_id)
        full, partial, uncertain = set(), set(), set()
        day_claims = defaultdict(set)
        for aid in candidates:
            for period, assessment in period_days[(aid, month)]:
                pair = (aid, period["invit_id"])
                state = assessment["state"]
                if state == "full_month":
                    full.add(pair)
                elif state == "partial_month":
                    partial.add(aid)
                elif state in {"unverified", "outside_verified_period"}:
                    uncertain.add(aid)
                for day in assessment["claimed_days"]:
                    day_claims[day].add(pair)
        overlap = any(len(claims) > 1 for claims in day_claims.values())
        if overlap:
            overlaps.add((month, group))
        assignment = None
        if duplicate:
            status = "duplicate_plaza_month_review"
        elif group is None:
            status = "identity_unresolved"
        elif not associations:
            status = "asset_unmapped"
        elif not candidates:
            status = "annuity_or_corridor_association_only"
        elif overlap:
            status = "overlapping_toll_rights_review"
        elif len(full) == 1 and not partial and not uncertain:
            assignment = next(iter(full))
            status = "full_month_toll_rights"
        elif partial:
            status = "partial_ownership_or_rights_month"
        elif uncertain:
            status = "ownership_period_unverified"
        else:
            status = "outside_verified_toll_rights_period"
        expected_assignment[input_id] = assignment
        expected_status[input_id] = status
        audit.cell(row, "attribution_status", status, "attribution_status_mismatch", input_id)
        actual_pair = (row.get("attributed_asset_id"), row.get("attributed_invit_id"))
        required_pair = assignment if assignment else ("", "")
        audit.expect(actual_pair == required_pair, "dated_attribution_mismatch", "InvIT allocation fails independent full-calendar-month rights test", input_row_id=input_id, expected=required_pair, actual=actual_pair, reason=status)
        if actual_pair[0] in assets:
            asset = assets[actual_pair[0]]
            audit.expect(asset.get("project_mode") not in {"HAM", "ANNUITY"} and asset.get("toll_collection_entitlement"), "annuity_toll_allocation", "Output allocates source tolls to an annuity/no-entitlement asset", input_row_id=input_id, asset_id=actual_pair[0])
        if group is not None and not duplicate:
            for aid in candidates:
                observed_asset_rows[(month, aid, unit)].append(original)
                observed_asset_groups[(month, aid)].add(group)
        if assignment:
            aid, iid = assignment
            allocated_rows[(month, iid, unit)].append(original)
            allocated_groups[(month, iid, aid)].add(group)
    actual_allocation_keys = Counter((source_rows[key[0]]["month"], row_group.get(key[0]))
                                     for key, row in enriched.items() if key[0] in source_rows and row.get("attributed_invit_id"))
    audit.expect(all(group is not None and count == 1 for (_, group), count in actual_allocation_keys.items()), "duplicate_plaza_month_allocation", "An InvIT total uses a physical plaza-month more than once, or uses an unresolved identity")

    asset_month = unique_rows(files["asset-month.csv"], ["month", "asset_id"], audit, "duplicate_asset_month")
    expected_asset_keys = {(month, aid) for month in months for aid in assets}
    audit.expect(set(asset_month) == expected_asset_keys, "asset_month_grid", "Asset monthly output does not cover every source month and registered asset")
    asset_complete = {}
    for month, aid in sorted(expected_asset_keys):
        row = asset_month.get((month, aid))
        if row is None:
            continue
        asset, unit = assets[aid], source_months[month]["amount_unit"]
        rows = observed_asset_rows[(month, aid, unit)]
        observed_groups = observed_asset_groups[(month, aid)]
        expected = asset.get("expected_toll_plaza_count")
        scope_complete = bool(asset.get("plaza_inventory_complete")) and isinstance(expected, int) and expected > 0 and len(by_asset[aid]) == expected and len(observed_groups) == expected
        key = f"{month}/{aid}"
        for field in ("asset_name", "spv_name", "project_mode", "toll_collection_entitlement"):
            audit.cell(row, field, asset.get(field), "asset_month_identity", key)
        for field, expected_value in {
            "amount_unit": unit, "expected_toll_plazas": expected, "linked_plazas": len(by_asset[aid]),
            "observed_plazas": len(observed_groups), "plaza_inventory_complete": bool(asset.get("plaza_inventory_complete")),
            "observed_plaza_coverage_complete": scope_complete,
            "ownership_states": [{"invit_id": p["invit_id"], "state": value["state"]} for p, value in period_days[(aid, month)]],
        }.items():
            audit.cell(row, field, expected_value, "asset_month_coverage", key)
        statistics = stats_check(audit, row, rows, "asset_month_subtotal", key)
        complete_amount = statistics["matched_collection_total"] if scope_complete else None
        complete_count = statistics["matched_transaction_total"] if scope_complete else None
        audit.number(row, "complete_asset_collection_total", complete_amount, "complete_asset_total", key)
        audit.number(row, "complete_asset_transaction_total", complete_count, "complete_asset_total", key)
        asset_complete[(month, aid)] = complete_amount is not None

    invit_month = unique_rows(files["invit-month.csv"], ["month", "invit_id"], audit, "duplicate_invit_month")
    expected_invit_keys = {(month, iid) for month in months for iid in invits}
    audit.expect(set(invit_month) == expected_invit_keys, "invit_month_grid", "InvIT monthly output does not cover every source month and registered trust")
    for month, iid in sorted(expected_invit_keys):
        row = invit_month.get((month, iid))
        if row is None:
            continue
        unit, trust = source_months[month]["amount_unit"], invits[iid]
        full, partial, uncertain = set(), set(), set()
        for aid, asset in assets.items():
            if not asset.get("toll_collection_entitlement"):
                continue
            for period, assessment in period_days[(aid, month)]:
                if period["invit_id"] != iid:
                    continue
                state = assessment["state"]
                if state == "full_month":
                    full.add(aid)
                elif state == "partial_month":
                    partial.add(aid)
                elif state in {"unverified", "outside_verified_period"}:
                    uncertain.add(aid)
        rows = allocated_rows[(month, iid, unit)]
        complete_assets = {aid for aid in full if asset_complete.get((month, aid))
                           and allocated_groups[(month, iid, aid)] == by_asset[aid]}
        allocated_assets = {aid for (m, owner, aid), groups in allocated_groups.items() if m == month and owner == iid and groups}
        matched_plazas = set().union(*(allocated_groups[(month, iid, aid)] for aid in allocated_assets)) if allocated_assets else set()
        scopes = [item for item in trust.get("verified_complete_portfolio_periods", [])
                  if item["from_month"] <= month <= item["to_month"]]
        inventory_complete = bool(scopes)
        required_asset_counts = {int(item["expected_operating_toll_asset_count"]) for item in scopes
                                 if item.get("expected_operating_toll_asset_count") is not None}
        inventory_count_matches = all(count == len(full) for count in required_asset_counts)
        all_expected_allocated = all(by_asset[aid] and allocated_groups[(month, iid, aid)] == by_asset[aid] for aid in full)
        complete = bool(full) and inventory_complete and inventory_count_matches and complete_assets == full and not partial and not uncertain and all_expected_allocated
        key = f"{month}/{iid}"
        for field, expected in {
            "invit_name": trust["invit_name"], "amount_unit": unit,
            "verified_full_month_toll_assets": len(full), "partial_month_assets_excluded": len(partial),
            "ownership_observation_gap_assets": len(uncertain),
            "assets_with_observed_rows": len(allocated_assets), "assets_with_complete_collections": len(complete_assets),
            "matched_plazas": len(matched_plazas), "portfolio_inventory_complete": inventory_complete,
            "expected_operating_toll_asset_count": next(iter(required_asset_counts)) if len(required_asset_counts) == 1 else None,
            "portfolio_asset_count_matches": inventory_count_matches,
        }.items():
            audit.cell(row, field, expected, "invit_month_coverage", key)
        statistics = stats_check(audit, row, rows, "invit_month_subtotal", key)
        audit.number(row, "complete_portfolio_etc_collection_total", statistics["matched_collection_total"] if complete else None, "complete_portfolio_total", key)
        audit.number(row, "complete_portfolio_etc_transaction_total", statistics["matched_transaction_total"] if complete else None, "complete_portfolio_total", key)

    check_masters(files, registry, assets, invits, by_asset, spv_catalog, audit)
    register_metrics = check_plaza_register(files, register, registry, assets, invits, proof, related, permitted, link_rows, audit)
    context.update(register_metrics)
    check_crosswalk(files, identities, registry, audit)
    coverage_rows = unique_rows(files["coverage.csv"], ["month"], audit, "duplicate_coverage_month")
    coverage_json = json.loads((output / "coverage.json").read_text())
    json_months = {item["month"]: item for item in coverage_json.get("months", [])}
    audit.expect(set(coverage_rows) == {(m,) for m in months} and set(json_months) == set(months), "coverage_month_grid", "Coverage output omits or duplicates report months")
    month_expected = []
    for month in months:
        ids = [input_id for input_id, row in source_rows.items() if row["month"] == month]
        accepted = sum(input_id in row_group for input_id in ids)
        linked = sum(bool(related[row_group[input_id]]) for input_id in ids if input_id in row_group)
        attributed = sum(expected_assignment.get(input_id) is not None for input_id in ids)
        percentage = Decimal(100 * accepted) / Decimal(len(ids)) if ids else Decimal(0)
        percentage = percentage.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        expected = {"month": month, "source_rows": len(ids), "identity_linked_rows": accepted,
                    "identity_linked_percent": float(percentage), "asset_linked_rows": linked,
                    "full_month_invit_attributed_rows": attributed,
                    "duplicate_plaza_month_rows": sum(input_id in row_group and (month, row_group[input_id]) in duplicate_keys for input_id in ids),
                    "source_missing_collection_rows": sum(source_rows[input_id].get("total_collection_amount_reported") is None for input_id in ids),
                    "attribution_status_counts": dict(Counter(expected_status.get(input_id, "missing_output") for input_id in ids))}
        month_expected.append(expected)
        row = coverage_rows.get((month,))
        if row:
            for field, value in expected.items():
                if field == "identity_linked_percent":
                    audit.number(row, field, percentage, "coverage_reconciliation", month)
                else:
                    audit.cell(row, field, value, "coverage_reconciliation", month)
        audit.expect(json_months.get(month) == expected, "coverage_json_reconciliation", "JSON month coverage differs from independent counts", month=month)
    summary_expected = {
        "registry_as_of": registry["as_of"], "coverage_start": months[0], "coverage_end": months[-1],
        "report_months": len(months), "source_rows": len(source_rows), "distinct_source_identities": len(identities),
        "identity_linked_rows": sum(m["identity_linked_rows"] for m in month_expected),
        "asset_linked_rows": sum(m["asset_linked_rows"] for m in month_expected),
        "invit_attributed_rows": sum(m["full_month_invit_attributed_rows"] for m in month_expected),
        "assets": len(assets), "spvs": len({a["spv_id"] for a in assets.values()}), "invits": len(invits),
        "plaza_asset_links": len(expected_links), "ownership_periods": sum(len(a.get("ownership", [])) for a in assets.values()),
        "plazas_with_researched_asset_links": register_metrics["register_plazas_with_asset_links"],
        "review_items": len(files["mapping-review.csv"]), "registry_sha256": context["registry_sha256"],
        "traffic_source_sha256": {month: source_months[month]["source_pdf_sha256"] for month in months},
        "register_source": register_source,
    }
    for field, expected in summary_expected.items():
        audit.expect(coverage_json.get(field) == expected, "coverage_summary_reconciliation", "Coverage summary differs from independently checked inputs", field=field, expected=expected, actual=coverage_json.get(field))
    context.update(identity_linked_rows=len(row_group), invit_attributed_rows=sum(value is not None for value in expected_assignment.values()),
                   duplicate_physical_plaza_months=len(duplicate_keys), overlapping_toll_rights_plaza_months=len(overlaps),
                   asset_month_rows=len(files["asset-month.csv"]), invit_month_rows=len(files["invit-month.csv"]))
    return finish(audit, context)


def check_masters(files, registry, assets, invits, by_asset, spv_catalog, audit):
    master = unique_rows(files["asset-master.csv"], ["asset_id"], audit, "duplicate_asset_master")
    audit.expect(set(master) == {(aid,) for aid in assets}, "asset_master_coverage", "Asset master differs from registry asset inventory")
    for aid, asset in assets.items():
        row = master.get((aid,))
        if row is None:
            continue
        expected = {k: v for k, v in asset.items() if k not in {"ownership", "plazas"}}
        expected.update(linked_plaza_count=len(by_asset[aid]), named_plaza_count=len(asset.get("plazas", [])), ownership_period_count=len(asset.get("ownership", [])))
        for field, value in expected.items():
            audit.cell(row, field, value, "asset_master_mismatch", aid)
    assigned = {}
    for item in spv_catalog.get("spvs", []):
        id_ = item.get("spv_id")
        audit.expect(bool(id_) and id_ not in assigned, "spv_catalog_id_collision", "Assigned SPV ID is empty or duplicated", spv_id=id_)
        assigned[id_] = item
    spvs = defaultdict(list)
    for asset in assets.values():
        id_ = asset.get("spv_id")
        spvs[id_].append(asset)
        if audit.expect(id_ in assigned, "spv_id_not_assigned", "Asset SPV foreign key is absent from the fixed identity catalogue", asset_id=asset["asset_id"], spv_id=id_):
            labels = {assigned[id_]["canonical_name"], *assigned[id_].get("aliases", [])}
            audit.expect(asset["spv_name"] in labels, "spv_catalog_name_mismatch", "Asset legal SPV name is not a documented name of its assigned ID", asset_id=asset["asset_id"], spv_id=id_, spv_name=asset["spv_name"])
    spv_rows = unique_rows(files["spv-master.csv"], ["spv_id"], audit, "duplicate_spv_master")
    audit.expect(set(spv_rows) == {(id_,) for id_ in spvs}, "spv_master_coverage", "SPV master does not cover all fixed SPV foreign keys")
    audit.expect(len({r.get("spv_id") for r in spv_rows.values()}) == len(spv_rows) and all(r.get("spv_id") for r in spv_rows.values()), "spv_id_collision", "SPV IDs are empty or duplicated")
    for id_, group in spvs.items():
        row = spv_rows.get((id_,))
        if row is None:
            continue
        name = row.get("spv_name")
        if id_ in assigned:
            audit.expect(name in {assigned[id_]["canonical_name"], *assigned[id_].get("aliases", [])}, "spv_master_name_mismatch", "Published SPV name is not a documented name of its stable assigned ID", spv_id=id_, spv_name=name)
        for field, expected in {"asset_ids": {a["asset_id"] for a in group}, "aliases": {v for a in group for v in a.get("spv_aliases", [])}, "project_modes": {a["project_mode"] for a in group}}.items():
            actual = audit.structured(row, field, [])
            audit.expect(len(actual) == len(set(actual)) and set(actual) == expected, "spv_master_mismatch", "SPV membership or aliases differ from registry", spv_name=name, field=field)
    trust_rows = unique_rows(files["invit-master.csv"], ["invit_id"], audit, "duplicate_invit_master")
    audit.expect(set(trust_rows) == {(iid,) for iid in invits}, "invit_master_coverage", "Trust master differs from registry inventory")
    for iid, trust in invits.items():
        if (iid,) in trust_rows:
            for field, value in trust.items():
                audit.cell(trust_rows[(iid,)], field, value, "invit_master_mismatch", iid)
    expected_periods = []
    for aid, asset in assets.items():
        for period in asset.get("ownership", []):
            expected_periods.append({"asset_id": aid, "asset_name": asset["asset_name"], "spv_name": asset["spv_name"], "project_mode": asset["project_mode"], "toll_collection_entitlement": asset["toll_collection_entitlement"], **period})
    fields = sorted({key for row in expected_periods for key in row} | {key for row in files["ownership-periods.csv"] for key in row})
    expected_counter = Counter(tuple(csv_literal(row.get(field)) for field in fields) for row in expected_periods)
    actual_counter = Counter(tuple(row.get(field, "") for field in fields) for row in files["ownership-periods.csv"])
    audit.expect(expected_counter == actual_counter, "ownership_export_mismatch", "Ownership CSV lost or changed dated intervals, rights or evidence")


def check_plaza_register(files, register, registry, assets, invits, proof, related, permitted, link_rows, audit):
    """Check source preservation and bounded observations in the register view."""
    published = unique_rows(files["plaza-register.csv"], ["plaza_key"], audit, "duplicate_plaza_register_row")
    originals = {}
    for record in register:
        key = record.get("plaza_key")
        audit.expect(bool(key) and key not in originals, "source_register_key_invalid", "Source plaza key is empty or duplicated", plaza_key=key)
        originals[key] = record
    audit.expect(set(published) == {(key,) for key in originals} and len(files["plaza-register.csv"]) == len(register),
                 "plaza_register_rows_not_preserved", "Register view must retain every NHAI and state source row once",
                 expected=len(register), actual=len(files["plaza-register.csv"]))
    mapped_keys, association_keys = set(), set()
    association_rows = 0
    observed_owner_bounds = Counter()
    for key, original in originals.items():
        row = published.get((key,))
        if row is None:
            continue
        for field in REGISTER_FIELDS:
            audit.cell(row, field, original.get(field), "plaza_register_source_changed", key)
        id_ = str(original["id"])
        group = proof.id_group.get(id_) if original.get("data_source") == "nhai" else None
        expected_assets = related[group] if group is not None else set()
        if group is not None:
            expected_uid = proof.group_uid.get(group)
            if expected_uid is None and len(proof.groups[group]) == 1:
                expected_uid = "nhai:" + id_
            if expected_uid is not None:
                audit.cell(row, "plaza_uid", expected_uid, "plaza_register_identity", key)
            proof.identity(sorted(proof.groups[group]), row.get("plaza_uid"), f"register {key}")
        else:
            audit.cell(row, "plaza_uid", None, "plaza_register_identity", key)
        audit.cell(row, "asset_ids", sorted(expected_assets), "plaza_register_associations", key)
        audit.cell(row, "mapping_status", "evidence_recorded" if expected_assets else "unmapped", "plaza_register_associations", key)
        expected_evidence = set()
        for aid in expected_assets:
            expected_evidence.update(audit.structured(link_rows[(aid, group)], "evidence_urls", []))
        audit.cell(row, "evidence_urls", sorted(expected_evidence), "plaza_register_evidence", key)
        interests = audit.structured(row, "interests", [])
        interest_ids = [interest.get("asset_id") for interest in interests]
        audit.expect(len(interest_ids) == len(set(interest_ids)) and set(interest_ids) == expected_assets,
                     "plaza_register_interest_coverage", "Register interests must join each evidenced asset exactly once", plaza_key=key)
        audit.expect("verified_through" in row.get("ownership_interpretation", "")
                     and "observation" in row.get("ownership_interpretation", "").lower(),
                     "plaza_register_owner_qualification", "Register must label ownership as a bounded observation", plaza_key=key)
        if expected_assets:
            mapped_keys.add(key)
            association_rows += len(expected_assets)
            association_keys.update((aid, group) for aid in expected_assets)
        for interest in interests:
            aid = interest.get("asset_id")
            if aid not in assets:
                audit.error("plaza_register_unknown_asset", "Register interest names an unknown asset", plaza_key=key, asset_id=aid)
                continue
            asset = assets[aid]
            for field in ("asset_name", "spv_id", "spv_name", "project_mode", "toll_collection_entitlement"):
                audit.expect(interest.get(field) == asset.get(field), "plaza_register_interest_mismatch", "Interest identity or economic mode differs from registry", plaza_key=key, asset_id=aid, field=field)
            audit.expect(interest.get("aggregation_allowed") == (aid in permitted[group]), "plaza_register_interest_permission", "Register changed the toll aggregation permission", plaza_key=key, asset_id=aid)
            documented = [period for period in asset.get("ownership", [])
                          if period.get("status") == "verified" and period.get("verified_through") and period.get("effective_from")]
            observation_day = max((date.fromisoformat(period["verified_through"]) for period in documented), default=None)
            expected_owners = []
            for period in documented:
                starts = date.fromisoformat(period["effective_from"])
                ends = date.fromisoformat(period["effective_to_exclusive"]) if period.get("effective_to_exclusive") else None
                if observation_day is None or observation_day < starts or (ends is not None and observation_day >= ends):
                    continue
                expected_owners.append({"invit_id": period["invit_id"], "invit_name": invits[period["invit_id"]]["invit_name"],
                                        "effective_from": period["effective_from"], "effective_to_exclusive": period.get("effective_to_exclusive"),
                                        "verified_through": period["verified_through"]})
            owner_signature = lambda owner: json.dumps(owner, sort_keys=True, ensure_ascii=False)
            actual_owners = interest.get("latest_verified_owners", [])
            audit.expect(Counter(map(owner_signature, actual_owners)) == Counter(map(owner_signature, expected_owners)),
                         "plaza_register_owner_bounds", "Latest owner observation lost its documented owner, start/end or verification bound; research date is not a replacement",
                         plaza_key=key, asset_id=aid, expected=expected_owners, actual=actual_owners)
            for owner in actual_owners:
                observed_owner_bounds[owner.get("verified_through")] += 1
    return {"register_source_rows": len(register), "register_output_rows": len(files["plaza-register.csv"]),
            "register_plazas_with_asset_links": len(mapped_keys),
            "register_distinct_nhai_plazas_with_asset_links": sum(originals[key]["data_source"] == "nhai" for key in mapped_keys),
            "register_asset_associations": len(association_keys), "register_asset_association_rows": association_rows,
            "register_unmapped_plazas": len(register) - len(mapped_keys),
            "latest_owner_observation_bounds": dict(sorted(observed_owner_bounds.items(), key=lambda item: str(item[0]))),
            "stable_spv_ids_joined": len({asset["spv_id"] for asset in assets.values()})}


def check_crosswalk(files, identities, registry, audit):
    crosswalk = unique_rows(files["plaza-crosswalk.csv"], ["source_identity_id"], audit, "duplicate_crosswalk_identity")
    expected_ids = set()
    unresolved_ids = set()
    for source_identity, rows in identities.items():
        ids = {row.get("source_identity_id") for row in rows}
        if not audit.expect(len(ids) == 1 and None not in ids and "" not in ids, "unstable_source_identity", "One exact source identity has multiple or empty IDs", source_identity=source_identity):
            continue
        sid = next(iter(ids))
        audit.expect(sid not in expected_ids, "source_identity_collision", "One source identity ID identifies different source labels", source_identity_id=sid)
        expected_ids.add(sid)
        row = crosswalk.get((sid,))
        if row is None:
            continue
        accepted = sum(item.get("identity_status") == "accepted" for item in rows)
        if accepted != len(rows):
            unresolved_ids.add(sid)
        for field, expected in {
            "plaza_name_reported": source_identity[0], "piu_reported": source_identity[1], "ro_reported": source_identity[2],
            "first_month": min(item["month"] for item in rows), "last_month": max(item["month"] for item in rows),
            "source_rows": len(rows), "accepted_rows": accepted,
            "statuses": sorted({item["identity_status"] for item in rows}),
            "methods": sorted({item.get("identity_method") or "none" for item in rows}),
            "nhai_ids": sorted({id_ for item in rows for id_ in audit.structured(item, "nhai_ids", [])}),
        }.items():
            audit.cell(row, field, expected, "crosswalk_reconciliation", sid)
    audit.expect(set(crosswalk) == {(sid,) for sid in expected_ids}, "crosswalk_coverage", "Source crosswalk does not cover each exact source identity once")
    reviews = files["mapping-review.csv"]
    actual_unresolved = [row["source_identity_id"] for row in reviews if row.get("source_identity_id")]
    audit.expect(Counter(actual_unresolved) == Counter(unresolved_ids), "review_identity_coverage", "Unresolved source identities are not all exposed in the review output")
    expected_plazas = Counter((asset["asset_id"], plaza["name"]) for asset in registry["assets"] for plaza in asset.get("plazas", []) if not plaza.get("nhai_ids"))
    actual_plazas = Counter((row.get("asset_id"), row.get("plaza_name_reported")) for row in reviews if row.get("asset_id"))
    audit.expect(actual_plazas == expected_plazas, "review_plaza_coverage", "Unresolved portfolio plazas are not all exposed in the review output")


def finish(audit, context):
    return {"schema_version": 1, "status": "failed" if audit.errors else "passed",
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "independent_algorithm": "No builder/resolver imports; source JSON values, official-ID corroboration, every calendar day of ownership/rights, Decimal arithmetic and independent allocation coverage.",
            **context, "error_count": sum(audit.errors.values()), "error_counts": dict(audit.errors),
            "checks_performed": dict(audit.checked), "errors": audit.samples,
            "error_samples_truncated": sum(audit.errors.values()) > len(audit.samples)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, default=Path("data/asset-analytics"))
    parser.add_argument("--register", type=Path, help="Optional local projection of the published NHAI register")
    parser.add_argument("--report", type=Path, help="Validation JSON; defaults to OUTPUT/validation.json")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    output = args.output.resolve() if args.output.is_absolute() else root / args.output
    report_path = args.report if args.report else output / "validation.json"
    report_path = report_path if report_path.is_absolute() else root / report_path
    result = validate(root, output, args.register)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("status", "source_rows", "plaza_month_rows", "report_months", "assets", "invits", "error_count", "error_counts") if key in result} | {"report": str(report_path)}, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
