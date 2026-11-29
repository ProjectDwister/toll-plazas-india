"""Corroborated IHMCL-to-NHAI identities; suggestions never become accepted links."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path


def normalized(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"[^a-z0-9]", "", value)


def plaza_name(value):
    value = str(value or "").casefold()
    value = re.sub(r"\b(?:toll|fee)\s*plaza\b", "", value)
    return normalized(value)


def official_name_forms(value):
    """Retain full labels and explicitly parenthesised official name variants."""
    text = str(value or "")
    forms = {plaza_name(text)}
    prefix = text.split("(", 1)[0].strip()
    if "(" in text and prefix and not re.search(r"\b(?:entry|exit|north|south|east|west|left|right)\b", text.split("(", 1)[1], re.I):
        forms.add(plaza_name(prefix))
        # Only short parenthetical labels can be a second name. Road descriptions
        # are never treated as alternate plaza names.
        for label in re.findall(r"\(([^()]*)\)", text):
            if len(label.split()) <= 2 and not re.search(r"\b(?:km|nh|sh|bypass|end|near|entry|exit)\b", label, re.I):
                forms.add(plaza_name(label))
    return {x for x in forms if len(x) >= 3}


def source_key(row):
    return tuple(str(row.get(k) or "").strip() for k in
                 ("plaza_name_reported", "piu_reported", "ro_reported"))


def identity_id(key):
    return "ihmcl-" + hashlib.sha256(json.dumps(key, ensure_ascii=False).encode()).hexdigest()[:16]


def load_register(root, override=None):
    if override:
        data = json.loads(Path(override).read_text())
        return data["records"], {k: v for k, v in data.items() if k != "records"}
    latest = json.loads((Path(root) / "data/latest.json").read_text())
    path = Path(root) / "data" / latest["snapshot_path"] / "tolls-with-metadata.csv"
    with path.open(encoding="utf-8-sig", newline="") as stream:
        records = list(csv.DictReader(stream))
    return records, {"source_snapshot": str(path.relative_to(root)),
                     "generated_at": latest["generated_at"],
                     "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


class IdentityResolver:
    def __init__(self, records, office_aliases=None, reviewed=None, equivalent_ids=None):
        self.records = {str(r["id"]): r for r in records if r["data_source"] == "nhai"}
        self.office_aliases = office_aliases or {}
        self.reviewed = reviewed or []
        self.by_name = defaultdict(set)
        self.uid_members = defaultdict(list)
        self.id_to_uid = {}
        equivalent = {}
        for group in equivalent_ids or []:
            ids = [str(i) for i in group["nhai_ids"]]
            if len(ids) < 2 or not group.get("evidence_urls") or any(i not in self.records or i in equivalent for i in ids):
                raise ValueError("Invalid reviewed equivalent-ID group")
            uid = group.get("plaza_uid") or "reviewed-plaza:" + hashlib.sha256("|".join(sorted(ids)).encode()).hexdigest()[:16]
            equivalent.update({i: uid for i in ids})
        for id_, record in self.records.items():
            # Duplicate official codes can contain contradictory road locations.
            # Coalescing IDs therefore requires an explicit reviewed equivalence.
            uid = equivalent.get(id_, "nhai:" + id_)
            self.id_to_uid[id_] = uid
            self.uid_members[uid].append(id_)
            for name in official_name_forms(record["name"]):
                self.by_name[name].add(uid)

    def office(self, text):
        key = normalized(text)
        return normalized(self.office_aliases.get(key, key))

    def resolve(self, key, month):
        name, piu, ro = key
        uid_candidates = set(self.by_name.get(plaza_name(name), set()))
        matched = []
        if piu and ro:
            for uid in uid_candidates:
                if any(self.office(self.records[i].get("piu_name")) == self.office(piu)
                       and self.office(self.records[i].get("ro_name")) == self.office(ro)
                       and self.records[i].get("verification_status") == "official_live"
                       for i in self.uid_members[uid]):
                    matched.append(uid)
        reviews = [r for r in self.reviewed if tuple(r["source_identity"]) == tuple(key)
                   and r.get("valid_from_month", "0000-00") <= month <= r.get("valid_to_month", "9999-99")]
        if reviews:
            uids = {self.id_to_uid.get(str(r["nhai_id"])) for r in reviews}
            if None in uids or len(uids) != 1 or any(not r.get("evidence_urls") or not r.get("reviewed_on") for r in reviews):
                raise ValueError(f"Invalid or conflicting reviewed identity: {key}")
            uid = uids.pop()
            return {"status": "accepted", "plaza_uid": uid, "nhai_ids": sorted(self.uid_members[uid], key=int),
                    "method": "reviewed_alias", "candidate_uids": sorted(uid_candidates),
                    "evidence": reviews[0]["evidence_urls"], "review_note": reviews[0].get("note")}
        if len(matched) == 1:
            uid = matched[0]
            return {"status": "accepted", "plaza_uid": uid, "nhai_ids": sorted(self.uid_members[uid], key=int),
                    "method": "official_name_and_piu_and_ro", "candidate_uids": sorted(uid_candidates),
                    "evidence": "NHAI snapshot name/PIU/RO corroborate the IHMCL source row; no ownership inferred"}
        return {"status": "ambiguous" if len(matched) > 1 else "unresolved", "plaza_uid": None,
                "nhai_ids": [], "method": None, "candidate_uids": sorted(uid_candidates),
                "reason": "multiple corroborated identities" if len(matched) > 1 else
                          "missing PIU or RO" if not piu or not ro else
                          "name candidate requires office/alias review" if uid_candidates else "no exact official name candidate"}


def load_traffic(root):
    """Read every input row once without altering imported source files."""
    rows, sources = [], {}
    for path in sorted((Path(root) / "data/traffic").glob("????-??/etc-traffic.json")):
        content = json.loads(path.read_text())
        metadata = content["source"]
        month = path.parent.name
        if metadata["month"] != month:
            raise ValueError(f"Traffic source month differs from path: {path}")
        sources[month] = metadata
        for index, original in enumerate(content["records"], 1):
            if original["month"] != month:
                raise ValueError(f"Traffic record month differs from path: {path}")
            rows.append({**original, "source_record_index": index,
                         "input_row_id": original.get("source_row_id") or f"{month}:record:{index}",
                         "source_pdf_sha256": metadata["source_pdf_sha256"]})
    if not rows:
        raise ValueError("No monthly traffic records found")
    return rows, sources
