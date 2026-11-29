#!/usr/bin/env python3
"""Build auditable plaza, concession and dated InvIT collection summaries."""
from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from asset_identity import IdentityResolver, identity_id, load_register, load_traffic, normalized, source_key


def month_bounds(month):
    year, number = map(int, month.split("-"))
    return date(year, number, 1), date(year + (number == 12), 1 if number == 12 else number + 1, 1)


def period_state(period, month, *, rights=True):
    """End dates are exclusive. Monthly source totals are never prorated."""
    first, after = month_bounds(month)
    if period.get("status") != "verified" or not period.get("effective_from"):
        return "unverified"
    start = date.fromisoformat(period["effective_from"])
    end = date.fromisoformat(period["effective_to_exclusive"]) if period.get("effective_to_exclusive") else date.max
    if rights:
        if period.get("toll_rights_from"):
            start = max(start, date.fromisoformat(period["toll_rights_from"]))
        if period.get("toll_rights_to_exclusive"):
            end = min(end, date.fromisoformat(period["toll_rights_to_exclusive"]))
    if start >= after or end <= first:
        return "outside_period"
    observed = period.get("verified_through")
    overlap_after = min(end, after)
    if not observed or date.fromisoformat(observed) < date.fromordinal(overlap_after.toordinal() - 1):
        return "outside_verified_period"
    return "full_month" if start <= first and end >= after else "partial_month"


def aggregates(rows):
    count_values = [r.get("total_etc_transaction_count") for r in rows]
    amount_values = [r.get("total_collection_amount_reported") for r in rows]
    counts = sum(int(v) for v in count_values if v is not None)
    amounts = sum((Decimal(str(v)) for v in amount_values if v is not None), Decimal(0))
    missing_count = sum(v is None for v in count_values)
    missing_amount = sum(v is None for v in amount_values)
    return {"matched_source_rows": len(rows), "transaction_count_known_subtotal": counts,
            "collection_amount_known_subtotal": format(amounts, "f"),
            "missing_transaction_total_rows": missing_count,
            "missing_collection_total_rows": missing_amount,
            "matched_transaction_total": None if missing_count or not rows else counts,
            "matched_collection_total": None if missing_amount or not rows else format(amounts, "f")}


def text_cell(value):
    if value is None:
        return ""
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_csv(path, rows, columns=None):
    rows = list(rows)
    columns = columns or list(dict.fromkeys(k for row in rows for k in row))
    with Path(path).open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows({k: text_cell(row.get(k)) for k in columns} for row in rows)


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_registry(registry, resolver):
    ids, trust_ids = set(), {t["invit_id"] for t in registry["invits"]}
    for asset in registry["assets"]:
        aid = asset["asset_id"]
        if aid in ids or not asset.get("asset_name") or not asset.get("spv_name") or not asset.get("evidence"):
            raise ValueError(f"Duplicate or incomplete asset: {aid}")
        ids.add(aid)
        if asset["project_mode"] not in {"BOT", "TOT", "HAM", "ANNUITY", "UNKNOWN"}:
            raise ValueError(f"Unsupported project mode: {aid}")
        if asset["project_mode"] in {"HAM", "ANNUITY"} and asset.get("toll_collection_entitlement"):
            raise ValueError(f"Annuity concession cannot receive toll-income attribution: {aid}")
        for link in asset.get("plazas", []):
            if not link.get("evidence_urls"):
                raise ValueError(f"Plaza link has no evidence: {aid}")
            for id_ in link.get("nhai_ids", []):
                if str(id_) not in resolver.records:
                    raise ValueError(f"Unknown NHAI identity in asset {aid}: {id_}")
        verified = []
        for p in asset.get("ownership", []):
            if p["invit_id"] not in trust_ids or not p.get("evidence_urls"):
                raise ValueError(f"Ownership lacks trust identity or evidence: {aid}")
            if p.get("status") == "verified":
                if not p.get("effective_from") or not p.get("verified_through"):
                    raise ValueError(f"Verified ownership needs dated start and observation: {aid}")
                start = date.fromisoformat(p["effective_from"])
                end = date.fromisoformat(p["effective_to_exclusive"]) if p.get("effective_to_exclusive") else date.max
                if end <= start:
                    raise ValueError(f"Invalid ownership interval: {aid}")
                for old_start, old_end, old_owner in verified:
                    if max(start, old_start) < min(end, old_end):
                        raise ValueError(f"Overlapping ownership periods: {aid}, {old_owner}, {p['invit_id']}")
                verified.append((start, end, p["invit_id"]))


def asset_links(registry, resolver):
    result = []
    for asset in registry["assets"]:
        seen = set()
        for plaza in asset.get("plazas", []):
            for id_ in plaza.get("nhai_ids", []):
                uid = resolver.id_to_uid[str(id_)]
                if uid in seen:
                    continue
                seen.add(uid)
                result.append({"asset_id": asset["asset_id"], "asset_name": asset["asset_name"],
                               "spv_name": asset["spv_name"], "project_mode": asset["project_mode"],
                               "toll_collection_entitlement": asset["toll_collection_entitlement"],
                               "aggregation_allowed": asset["toll_collection_entitlement"] and plaza.get("aggregation_allowed", True),
                               "plaza_uid": uid, "nhai_ids": resolver.uid_members[uid],
                               "plaza_name": plaza["name"], "evidence_urls": plaza["evidence_urls"],
                               "identity_note": plaza.get("note"), "reviewed_on": registry["as_of"]})
    return result


def build(root, output, register_override=None):
    root, output = Path(root), Path(output)
    registry_path = root / "config/asset-registry.json"
    registry = json.loads(registry_path.read_text())
    alias_path = root / "config/plaza-identity-aliases.json"
    aliases = json.loads(alias_path.read_text()) if alias_path.exists() else {}
    records, register_provenance = load_register(root, register_override)
    resolver = IdentityResolver(records, aliases.get("office_spelling_aliases", {}), aliases.get("reviewed_plaza_aliases", []), aliases.get("verified_equivalent_ids", []))
    validate_registry(registry, resolver)
    traffic, sources = load_traffic(root)
    months = sorted(sources)
    assets = {a["asset_id"]: a for a in registry["assets"]}
    invits = {i["invit_id"]: i for i in registry["invits"]}
    links = asset_links(registry, resolver)
    by_uid, by_asset = defaultdict(list), defaultdict(set)
    for link in links:
        by_uid[link["plaza_uid"]].append(link)
        by_asset[link["asset_id"]].add(link["plaza_uid"])
    enriched, identities = [], {}
    for original in traffic:
        key, month = source_key(original), original["month"]
        match = resolver.resolve(key, month)
        ident = identity_id(key)
        identity = identities.setdefault(ident, {"source_identity_id": ident,
            "plaza_name_reported": key[0], "piu_reported": key[1], "ro_reported": key[2],
            "first_month": month, "last_month": month, "source_rows": 0, "accepted_rows": 0,
            "statuses": set(), "methods": set(), "nhai_ids": set(), "candidate_uids": set()})
        identity["source_rows"] += 1
        identity["last_month"] = month
        identity["statuses"].add(match["status"])
        identity["methods"].add(match.get("method") or "none")
        identity["nhai_ids"].update(match["nhai_ids"])
        identity["candidate_uids"].update(match["candidate_uids"])
        if match["status"] == "accepted":
            identity["accepted_rows"] += 1
        uid = match.get("plaza_uid")
        related = by_uid.get(uid, [])
        candidates = [link for link in related if link["aggregation_allowed"]]
        row = {k: original.get(k) for k in ["month", "input_row_id", "source_record_index",
                 "plaza_name_reported", "piu_reported", "ro_reported", "amount_unit",
                 "total_etc_transaction_count", "total_collection_amount_reported", "source_page",
                 "source_url", "source_pdf_sha256"]}
        row.update({"source_identity_id": ident, "identity_status": match["status"], "identity_method": match.get("method"),
                    "identity_note": match.get("reason") or match.get("review_note"), "plaza_uid": uid,
                    "nhai_ids": match["nhai_ids"], "asset_ids": sorted({a["asset_id"] for a in candidates}),
                    "related_asset_ids": sorted({a["asset_id"] for a in related}),
                    "duplicate_plaza_month": False, "attributed_asset_id": None, "attributed_invit_id": None,
                    "attribution_status": "identity_unresolved" if not uid else
                                          "annuity_or_corridor_association_only" if related and not candidates else "asset_unmapped"})
        if candidates:
            qualifying, partial, uncertain, eligible_spans = [], [], [], []
            for candidate in candidates:
                asset = assets[candidate["asset_id"]]
                if not asset["toll_collection_entitlement"]:
                    continue
                for period in asset.get("ownership", []):
                    state = period_state(period, month)
                    if state in {"full_month", "partial_month"}:
                        first, after = month_bounds(month)
                        begin = max(first, date.fromisoformat(period["effective_from"]),
                                    date.fromisoformat(period.get("toll_rights_from") or "0001-01-01"))
                        finish = min(after, date.fromisoformat(period.get("effective_to_exclusive") or "9999-12-31"),
                                     date.fromisoformat(period.get("toll_rights_to_exclusive") or "9999-12-31"))
                        eligible_spans.append((asset["asset_id"], begin, finish))
                    if state == "full_month":
                        qualifying.append((asset["asset_id"], period["invit_id"]))
                    elif state == "partial_month":
                        partial.append(asset["asset_id"])
                    elif state in {"unverified", "outside_verified_period"}:
                        uncertain.append(asset["asset_id"])
            qualifying = sorted(set(qualifying))
            overlap = any(a[0] != b[0] and max(a[1], b[1]) < min(a[2], b[2])
                          for i, a in enumerate(eligible_spans) for b in eligible_spans[i + 1:])
            if overlap:
                row["attribution_status"] = "overlapping_toll_rights_review"
            elif len(qualifying) == 1 and not partial and not uncertain:
                row.update(attributed_asset_id=qualifying[0][0], attributed_invit_id=qualifying[0][1], attribution_status="full_month_toll_rights")
            elif len(qualifying) > 1:
                row["attribution_status"] = "overlapping_toll_rights_review"
            elif partial:
                row["attribution_status"] = "partial_ownership_or_rights_month"
            elif uncertain:
                row["attribution_status"] = "ownership_period_unverified"
            elif all(not a["toll_collection_entitlement"] for a in candidates):
                row["attribution_status"] = "annuity_asset_no_invit_toll_entitlement"
            else:
                row["attribution_status"] = "outside_verified_toll_rights_period"
        enriched.append(row)
    duplicates = defaultdict(list)
    for row in enriched:
        if row["plaza_uid"]:
            duplicates[(row["month"], row["plaza_uid"])].append(row)
    for group in duplicates.values():
        if len(group) > 1:
            for row in group:
                row.update(duplicate_plaza_month=True, attribution_status="duplicate_plaza_month_review",
                           attributed_asset_id=None, attributed_invit_id=None)
    crosswalk = []
    for item in identities.values():
        crosswalk.append({k: sorted(v) if isinstance(v, set) else v for k, v in item.items()})
    crosswalk.sort(key=lambda r: (r["plaza_name_reported"].casefold(), r["piu_reported"], r["ro_reported"]))

    observed = defaultdict(list)
    for row in enriched:
        if row["plaza_uid"] and not row["duplicate_plaza_month"]:
            for aid in row["asset_ids"]:
                observed[(row["month"], aid, row["amount_unit"])].append(row)
    asset_months = []
    for month in months:
        unit = sources[month]["amount_unit"]
        for aid, asset in assets.items():
            rows = observed[(month, aid, unit)]
            expected = asset.get("expected_toll_plaza_count")
            linked = len(by_asset[aid])
            seen = len({r["plaza_uid"] for r in rows})
            full_scope = bool(asset.get("plaza_inventory_complete")) and expected is not None and expected == linked == seen and expected > 0
            stats = aggregates(rows)
            periods = [{"invit_id": p["invit_id"], "state": period_state(p, month)} for p in asset.get("ownership", [])]
            asset_months.append({"month": month, "asset_id": aid, "asset_name": asset["asset_name"],
                "spv_name": asset["spv_name"], "project_mode": asset["project_mode"], "amount_unit": unit,
                "toll_collection_entitlement": asset["toll_collection_entitlement"],
                "expected_toll_plazas": expected, "linked_plazas": linked, "observed_plazas": seen,
                "plaza_inventory_complete": bool(asset.get("plaza_inventory_complete")),
                "observed_plaza_coverage_complete": full_scope,
                "ownership_states": periods, **stats,
                "complete_asset_transaction_total": stats["matched_transaction_total"] if full_scope else None,
                "complete_asset_collection_total": stats["matched_collection_total"] if full_scope else None,
                "data_status": "not_applicable_annuity_interest" if not asset["toll_collection_entitlement"] else
                               "complete_observed_plaza_inventory" if full_scope and not stats["missing_collection_total_rows"] else
                               "partial_observed_data" if rows else "no_verified_observations",
                "interpretation": "Observed plaza ETC activity; ownership entitlement is evaluated separately. HAM/annuity collections are not InvIT toll income."})
    asset_index = {(r["month"], r["asset_id"]): r for r in asset_months}
    allocated = defaultdict(list)
    for row in enriched:
        if row["attributed_invit_id"]:
            allocated[(row["month"], row["attributed_invit_id"], row["amount_unit"])].append(row)
    invit_months = []
    for month in months:
        unit = sources[month]["amount_unit"]
        for iid, trust in invits.items():
            full_assets, partial_assets, uncertain_assets = set(), set(), set()
            for aid, asset in assets.items():
                if not asset["toll_collection_entitlement"]:
                    continue
                for period in asset.get("ownership", []):
                    if period["invit_id"] == iid:
                        state = period_state(period, month)
                        if state == "full_month": full_assets.add(aid)
                        if state == "partial_month": partial_assets.add(aid)
                        if state in {"unverified", "outside_verified_period"}: uncertain_assets.add(aid)
            rows = allocated[(month, iid, unit)]
            stats = aggregates(rows)
            allocated_plazas = defaultdict(set)
            for row in rows: allocated_plazas[row["attributed_asset_id"]].add(row["plaza_uid"])
            complete_assets = {a for a in full_assets
                if asset_index[(month, a)]["complete_asset_collection_total"] is not None
                and allocated_plazas[a] == by_asset[a]}
            # Research coverage is distinct from matching completeness. The latter
            # never establishes a complete trust portfolio or audited revenue.
            portfolio_periods = [p for p in trust.get("verified_complete_portfolio_periods", [])
                                 if p["from_month"] <= month <= p["to_month"]]
            portfolio_complete = bool(portfolio_periods)
            expected_asset_counts = {int(p["expected_operating_toll_asset_count"]) for p in portfolio_periods
                                     if p.get("expected_operating_toll_asset_count") is not None}
            portfolio_asset_count_matches = not expected_asset_counts or expected_asset_counts == {len(full_assets)}
            complete = (bool(full_assets) and portfolio_complete and portfolio_asset_count_matches
                        and complete_assets == full_assets and not partial_assets and not uncertain_assets)
            has_toll_assets = any(a["toll_collection_entitlement"] and any(p["invit_id"] == iid for p in a.get("ownership", [])) for a in assets.values())
            data_status = ("not_applicable_annuity_only" if not has_toll_assets else
                           "complete_portfolio_etc" if complete else "partial_verified_portfolio_etc" if rows else
                           "ownership_observation_gap" if uncertain_assets else "only_partial_month_interests" if partial_assets else
                           "no_verified_plaza_observations" if full_assets else "no_verified_toll_interests_in_month")
            invit_months.append({"month": month, "invit_id": iid, "invit_name": trust["invit_name"], "amount_unit": unit,
                "data_status": data_status,
                "verified_full_month_toll_assets": len(full_assets), "partial_month_assets_excluded": len(partial_assets),
                "ownership_observation_gap_assets": len(uncertain_assets),
                "assets_with_observed_rows": len({r["attributed_asset_id"] for r in rows}),
                "assets_with_complete_collections": len(complete_assets), "matched_plazas": len({r["plaza_uid"] for r in rows}),
                "portfolio_inventory_complete": portfolio_complete,
                "expected_operating_toll_asset_count": next(iter(expected_asset_counts)) if len(expected_asset_counts) == 1 else None,
                "portfolio_asset_count_matches": portfolio_asset_count_matches, **stats,
                "complete_portfolio_etc_collection_total": stats["matched_collection_total"] if complete else None,
                "complete_portfolio_etc_transaction_total": stats["matched_transaction_total"] if complete and not stats["missing_transaction_total_rows"] else None,
                "qualification": "Gross ETC collections for verified full-month toll rights only; no prorating, HAM allocation, audited-revenue or distribution inference."})
    coverage = []
    for month in months:
        rows = [r for r in enriched if r["month"] == month]
        statuses = Counter(r["attribution_status"] for r in rows)
        accepted = sum(r["identity_status"] == "accepted" for r in rows)
        coverage.append({"month": month, "source_rows": len(rows), "identity_linked_rows": accepted,
            "identity_linked_percent": round(100 * accepted / len(rows), 2),
            "asset_linked_rows": sum(bool(r["related_asset_ids"]) for r in rows),
            "full_month_invit_attributed_rows": sum(bool(r["attributed_invit_id"]) for r in rows),
            "duplicate_plaza_month_rows": sum(r["duplicate_plaza_month"] for r in rows),
            "source_missing_collection_rows": sum(r["total_collection_amount_reported"] is None for r in rows),
            "attribution_status_counts": dict(statuses)})
    ownership = []
    for aid, asset in assets.items():
        for period in asset.get("ownership", []):
            ownership.append({"asset_id": aid, "asset_name": asset["asset_name"], "spv_name": asset["spv_name"],
                              "project_mode": asset["project_mode"],
                              "toll_collection_entitlement": asset["toll_collection_entitlement"], **period})
    asset_master = [{k: v for k, v in a.items() if k not in {"ownership", "plazas"}} |
                    {"linked_plaza_count": len(by_asset[a["asset_id"]]),
                     "named_plaza_count": len(a.get("plazas", [])),
                     "ownership_period_count": len(a.get("ownership", []))} for a in assets.values()]
    spvs = defaultdict(list)
    for asset in assets.values(): spvs[asset["spv_id"]].append(asset)
    spv_master = [{"spv_id": spv_id,
                   "spv_name": group[0]["spv_name"], "asset_ids": [a["asset_id"] for a in group],
                   "aliases": sorted({alias for a in group for alias in a.get("spv_aliases", [])}),
                   "project_modes": sorted({a["project_mode"] for a in group})} for spv_id, group in sorted(spvs.items())]
    review = [r | {"review_reason": "Source identity is unresolved or ambiguous; candidates are not used in totals"}
              for r in crosswalk if r["accepted_rows"] != r["source_rows"]]
    for asset in assets.values():
        for plaza in asset.get("plazas", []):
            if not plaza.get("nhai_ids"):
                review.append({"asset_id": asset["asset_id"], "plaza_name_reported": plaza["name"],
                               "review_reason": "Portfolio plaza lacks a verified NHAI identity", "evidence_urls": plaza["evidence_urls"]})
    plaza_register = []
    for original in records:
        uid = resolver.id_to_uid.get(str(original["id"])) if original["data_source"] == "nhai" else None
        associations = by_uid.get(uid, [])
        interests = []
        for link in associations:
            asset = assets[link["asset_id"]]
            known = [p for p in asset.get("ownership", []) if p.get("status") == "verified" and p.get("verified_through")]
            latest = max((p["verified_through"] for p in known), default=None)
            owners = [{"invit_id": p["invit_id"], "invit_name": invits[p["invit_id"]]["invit_name"],
                       "verified_through": p["verified_through"], "effective_from": p["effective_from"],
                       "effective_to_exclusive": p.get("effective_to_exclusive")}
                      for p in known if p["effective_from"] <= latest and (not p.get("effective_to_exclusive") or latest < p["effective_to_exclusive"])]
            interests.append({"asset_id": asset["asset_id"], "asset_name": asset["asset_name"],
                              "spv_id": asset["spv_id"], "spv_name": asset["spv_name"],
                              "project_mode": asset["project_mode"], "toll_collection_entitlement": asset["toll_collection_entitlement"],
                              "aggregation_allowed": link["aggregation_allowed"], "latest_verified_owners": owners})
        plaza_register.append({k: original.get(k) for k in ["plaza_key", "id", "name", "data_source", "tollplaza_code",
            "state_name", "nh_no", "piu_name", "ro_name", "contractor_name", "verification_status", "source_retrieved_at"]} |
            {"plaza_uid": uid, "asset_ids": sorted({x["asset_id"] for x in interests}),
             "mapping_status": "evidence_recorded" if interests else "unmapped",
             "interests": interests, "evidence_urls": sorted({u for link in associations for u in link["evidence_urls"]}),
             "ownership_interpretation": "Latest dated observation shown; do not infer ownership after verified_through. Interest flags are not a current-rights determination; use dated ownership and toll-rights intervals for monthly eligibility."})
    summary = {"schema_version": 1, "generated_at": datetime.now(timezone.utc).isoformat(),
        "registry_as_of": registry["as_of"], "coverage_start": months[0], "coverage_end": months[-1],
        "report_months": len(months), "source_rows": len(enriched), "distinct_source_identities": len(crosswalk),
        "identity_linked_rows": sum(c["identity_linked_rows"] for c in coverage),
        "asset_linked_rows": sum(c["asset_linked_rows"] for c in coverage),
        "invit_attributed_rows": sum(c["full_month_invit_attributed_rows"] for c in coverage),
        "assets": len(assets), "spvs": len(spv_master), "invits": len(invits), "plaza_asset_links": len(links),
        "plazas_with_researched_asset_links": sum(bool(r["asset_ids"]) for r in plaza_register),
        "ownership_periods": len(ownership), "review_items": len(review), "register_source": register_provenance,
        "registry_sha256": hashlib.sha256(registry_path.read_bytes()).hexdigest(),
        "traffic_source_sha256": {m: s["source_pdf_sha256"] for m, s in sources.items()},
        "qualification": "Mapping coverage is explicit. Unresolved identities and overlapping/partial/unknown ownership are excluded from InvIT attribution. Amounts remain in source units. Matched subtotals are not full portfolio revenue.",
        "research_scope": registry.get("research_scope", {})}
    if sum(c["source_rows"] for c in coverage) != len(traffic) or len({r["input_row_id"] for r in enriched}) != len(traffic):
        raise ValueError("Input rows were lost or duplicated")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".asset-analytics-", dir=output.parent) as temp:
        stage = Path(temp)
        write_csv(stage / "asset-master.csv", asset_master)
        write_json(stage / "asset-master.json", registry)
        write_csv(stage / "spv-master.csv", spv_master)
        write_csv(stage / "invit-master.csv", registry["invits"])
        write_csv(stage / "ownership-periods.csv", ownership)
        write_csv(stage / "plaza-asset-links.csv", links)
        write_csv(stage / "plaza-register.csv", plaza_register)
        write_csv(stage / "plaza-crosswalk.csv", crosswalk)
        write_csv(stage / "plaza-month.csv", enriched)
        write_csv(stage / "asset-month.csv", asset_months)
        write_csv(stage / "invit-month.csv", invit_months)
        write_csv(stage / "coverage.csv", coverage)
        write_csv(stage / "mapping-review.csv", review)
        write_json(stage / "coverage.json", summary | {"months": coverage})
        lines = ["# Asset and InvIT traffic history", "",
            f"Reporting period: **{months[0]}–{months[-1]}**. Registry evidence checked through **{registry['as_of']}**.", "",
            "| Measure | Count |", "| --- | ---: |",
            f"| Source plaza-month rows | {len(enriched):,} |",
            f"| Rows linked to a corroborated NHAI identity | {summary['identity_linked_rows']:,} |",
            f"| Rows linked to a researched concession asset | {summary['asset_linked_rows']:,} |",
            f"| Rows attributed to verified full-month InvIT toll rights | {summary['invit_attributed_rows']:,} |",
            f"| Concession assets / SPVs / InvITs | {len(assets)} / {len(spv_master)} / {len(invits)} |", "",
            "## Data", "",
            "- [Asset master](asset-master.csv), [SPV master](spv-master.csv), [InvIT master](invit-master.csv)",
            "- [Dated ownership and toll rights](ownership-periods.csv)",
            "- [Plaza register with researched asset associations](plaza-register.csv)",
            "- [Plaza identity crosswalk](plaza-crosswalk.csv), [plaza-to-asset evidence](plaza-asset-links.csv)",
            "- [All enriched source rows](plaza-month.csv)",
            "- [Asset monthly observations](asset-month.csv), [InvIT monthly attribution](invit-month.csv)",
            "- [Monthly coverage](coverage.csv), [unresolved mapping review](mapping-review.csv)",
            "- [Full registry and evidence](asset-master.json), [validation](validation.json)", "",
            "## Interpretation", "",
            "Amounts are unscaled ETC source collections with the source unit attached. They are not audited revenue, all-mode toll income, distributable cash flow or equity-share allocations.", "",
            "Known subtotals include only accepted source rows. Complete asset totals require an evidenced complete plaza inventory, every expected plaza observed and no missing source totals. Complete portfolio totals additionally require an evidenced complete historical portfolio. Empty complete-total cells mean unknown, not zero.", "",
            "InvIT attribution requires a verified owner and toll entitlement throughout the whole calendar month. Acquisition, disposal and concession-expiry months are not prorated. HAM and annuity interests receive no toll-income allocation. An asset's observed traffic can exist before an InvIT acquired it.", "",
            "Exact source names must be corroborated by PIU and RO. Reviewed aliases retain explicit evidence and applicability periods. Ambiguous identities, duplicate plaza-months, conflicting toll rights and ownership gaps are listed for review and excluded from InvIT totals.", "",
            "End dates in ownership-periods.csv are exclusive. Current ownership is never projected backward before its supported start. Trust name changes use one stable InvIT ID.", "",
            "See [methodology and limitations](../../docs/asset-mapping.md) for research scope and maintenance."]
        (stage / "README.md").write_text("\n".join(lines) + "\n")
        output.mkdir(parents=True, exist_ok=True)
        for path in stage.iterdir(): path.replace(output / path.name)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, default=Path("data/asset-analytics"))
    parser.add_argument("--register", type=Path, help="Optional local projection of a published register for offline analysis")
    args = parser.parse_args(argv)
    summary = build(args.root.resolve(), args.output.resolve(), args.register)
    print(json.dumps({k: v for k, v in summary.items() if k not in {"traffic_source_sha256", "research_scope"}}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
