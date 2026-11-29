#!/usr/bin/env python3
"""Normalize reviewed research records without inventing identities or dates."""
from __future__ import annotations
import argparse
import copy
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path
from asset_identity import normalized


def urls(evidence):
    return sorted({e["url"] for e in evidence or [] if isinstance(e, dict) and e.get("url")})


def compile_registry(root):
    root = Path(root)
    identity_master = json.loads((root / "config/spv-identities.json").read_text())
    spv_names = {}
    for spv in identity_master["spvs"]:
        for name in [spv["canonical_name"]] + [a for a in spv.get("aliases", []) if len(normalized(a)) >= 12]:
            key = normalized(name)
            if key in spv_names and spv_names[key] != spv["spv_id"]:
                raise ValueError(f"Ambiguous legal SPV name: {name}")
            spv_names[key] = spv["spv_id"]
    paths = [root / "config/research" / name for name in
             ("irb-assets.json", "nhit-indus-assets.json", "cube-oriental-capital-assets.json")]
    assets, trusts, source_info = [], {}, []
    for path in paths:
        document = json.loads(path.read_text())
        source_info.append({"file": str(path.relative_to(root)), "scope": document.get("research_scope"),
                            "limitations": document.get("limitations", document.get("coverage_limits", document.get("research_gaps", []))),
                            "pending_acquisitions": document.get("pending_acquisitions", [])})
        for trust in document.get("invits", document.get("trusts", document.get("funds", []))):
            trust = copy.deepcopy(trust)
            trust.setdefault("verified_complete_portfolio_periods", [])
            for period in trust["verified_complete_portfolio_periods"]:
                period.setdefault("from_month", period.get("valid_from_month"))
                period.setdefault("to_month", period.get("valid_to_month"))
                if not period["from_month"] or not period["to_month"]:
                    raise ValueError(f"Undated complete portfolio claim: {trust['invit_id']}")
            if trust["invit_id"] in trusts:
                raise ValueError(f"Trust must have one canonical definition: {trust['invit_id']}")
            trusts[trust["invit_id"]] = trust
        for original in document["assets"]:
            asset = copy.deepcopy(original)
            asset["research_file"] = str(path.relative_to(root))
            asset["source_spv_id"] = asset.get("spv_id")
            if normalized(asset["spv_name"]) not in spv_names:
                raise ValueError(f"New SPV requires a reviewed stable identity: {asset['spv_name']}")
            asset["spv_id"] = spv_names[normalized(asset["spv_name"])]
            asset.setdefault("toll_collection_entitlement", asset["project_mode"] in {"BOT", "TOT"})
            for plaza in asset.get("plazas", []):
                if "nhai_ids" not in plaza:
                    id_ = plaza.get("nhai_id", plaza.get("tollplaza_id"))
                    plaza["nhai_ids"] = [str(id_)] if id_ is not None and str(id_).strip() else []
                plaza["nhai_ids"] = [str(i) for i in plaza["nhai_ids"]]
                plaza["evidence_urls"] = sorted(set(plaza.get("evidence_urls", []) + urls(plaza.get("evidence")) + urls(asset.get("evidence"))))
                plaza["aggregation_allowed"] = bool(asset["toll_collection_entitlement"] and plaza.get("aggregation_allowed", True)
                    and not plaza.get("exclude_from_toll_aggregation", False))
                plaza.setdefault("note", plaza.get("notes", plaza.get("identity_resolution_basis")))
            # The NHIT valuation enumerates every toll plaza for each numbered
            # asset; unresolvable IDs still contribute to the expected inventory.
            if asset.get("nhit_round"):
                asset["expected_toll_plaza_count"] = len(asset.get("plazas", []))
                asset["plaza_inventory_complete"] = True
            else:
                asset.setdefault("expected_toll_plaza_count", asset.get("expected_plaza_count"))
                asset.setdefault("plaza_inventory_complete", False)
            for period in asset.get("ownership", []):
                period.setdefault("effective_to_exclusive", period.get("effective_to"))
                period["evidence_urls"] = sorted(set(period.get("evidence_urls", []) + urls(period.get("evidence")) + urls(period.get("observation_evidence"))))
                period.setdefault("verified_through", period.get("observed_on", asset.get("portfolio_observed_on")))
                rights = asset.get("concession_rights", {})
                if rights:
                    period.setdefault("toll_rights_from", rights.get("tolling_from"))
                    period.setdefault("toll_rights_to_exclusive", rights.get("effective_to_exclusive"))
                    period["evidence_urls"] = sorted(set(period["evidence_urls"] + urls(rights.get("evidence"))))
                matches = [r for r in asset.get("toll_rights", []) if r.get("invit_id") == period["invit_id"]]
                if len(matches) > 1:
                    raise ValueError(f"Multiple toll-rights periods need explicit intersection: {asset['asset_id']}")
                if matches:
                    right = matches[0]
                    period.setdefault("toll_rights_from", right.get("effective_from"))
                    end = right.get("effective_to_exclusive")
                    if not end and right.get("effective_to"):
                        if not str(right.get("end_semantics", "")).startswith("inclusive"):
                            raise ValueError(f"Unclear toll-rights end convention: {asset['asset_id']}")
                        end = (date.fromisoformat(right["effective_to"]) + timedelta(days=1)).isoformat()
                    period.setdefault("toll_rights_to_exclusive", end)
                    period["evidence_urls"] = sorted(set(period["evidence_urls"] + urls(right.get("evidence"))))
                period["end_date_convention"] = "exclusive"
            assets.append(asset)
    ids = [a["asset_id"] for a in assets]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate asset IDs across research files")
    result = {"schema_version": 1, "as_of": "2026-11-29",
              "date_semantics": "Ownership and toll-rights starts inclusive; *_to_exclusive dates exclusive. Observation limits are explicit, separate from research retrieval dates.",
              "research_scope": {"groups": source_info,
                 "universe_complete": False,
                 "note": "These seven researched trusts are not the entire Indian road-InvIT universe. Unresearched trusts/assets are not classified as non-InvIT. Portfolio-wide complete totals require separately evidenced historical completeness."},
              "invits": sorted(trusts.values(), key=lambda t: t["invit_id"]),
              "assets": sorted(assets, key=lambda a: a["asset_id"])}
    target = root / "config/asset-registry.json"
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args()
    result = compile_registry(args.root)
    print(json.dumps({"assets": len(result["assets"]), "invits": len(result["invits"])}))
