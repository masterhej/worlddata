#!/usr/bin/env python3
"""Validate WorldData TOML manifests and emit deterministic catalog.json & DATA_NOTICE.md."""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "manifest"

VALID_SOURCES = {"feed", "hybrid", "local", "archive", "visual", "reference"}
VALID_TIERS = {"flagship", "standard", "archive_deep", "utility"}
VALID_CADENCES = {"realtime", "hourly", "daily", "periodic", "static_archive", "local_live"}
VALID_COMMERCIAL_TIERS = {"open", "commercial_api_plan", "non_commercial_free_api"}
VALID_HOLD_STATUSES = {"temporary_hold", "scheduled_retirement", "eol", "paused", "restricted"}
VALID_READINESS_STATUSES = {"implemented", "queued", "blocked"}
VALID_READINESS_GRADES = {"R1", "R2", "R3"}

KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
PROVIDER_ID_RE = KEY_RE
IDENT_RE = re.compile(r"^[A-Z][A-Za-z0-9]*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

UNICODE_PUNCT_TRANS = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
        "\u2018": "'",
        "\u2019": "'",
    }
)

NON_COMMERCIAL_RE = re.compile(
    r"(?i)(\bcc[\s_-]*by[\s_-]*(?:(?:sa|nd)[\s_-]*)?nc(?:[\s_-]*(?:sa|nd))?(?:\b|[\d._/-])|"
    r"\bcc[\s_-]*by[\s_-]*nd(?:\b|[\d._/-])|"
    r"(?<![a-z0-9])by[-_\s]?(?:(?:sa|nd)[-_\s]?)?(?:nc|nd)(?:[-_\s]?(?:sa|nd))?(?:\b|[\d._/-])|"
    r"\bno[\s_-]+commercial\b|\bnon[\s_-]*commercial\b|\bnot[\s_-]+(?:for[\s_-]+)?commercial\b|"
    r"\bcommercial[\s_-]+use[\s_-]+prohibited\b|"
    r"\bnot[\s_-]+(?:a[\s_-]+|in[\s_-]+(?:the[\s_-]+)?)?public[\s_-]+domain\b|"
    r"\bnot[\s_-]+open\b|"
    r"\bnot[\s_-]+(?:cc0?|creative[\s_-]+commons|ogl|odbl|dbcl|nlod|mit|apache|bsd)\b|"
    r"\bacademic[\s_-]*(?:use[\s_-]+)?only\b|\bresearch[\s_-]*(?:use[\s_-]+)?only\b|"
    r"\bproprietary\b|\brestricted\b|\ball[\s_-]+rights[\s_-]+reserved\b|"
    r"\bpermission[\s_-]+required\b|\bno[\s_-]+redistribution\b)"
)

UNVERIFIED_QUALIFIER_RE = re.compile(
    r"(?i)(?:\bnot[\s_-]+verified\b|\bunverified\b|\bunknown\b|\bunspecified\b|"
    r"\bunclear\b|\bpending\b|\btbd\b|\bcustom\b|\bvendor\b|\bunlicensed\b|\bno[\s_-]+licen[cs]e\b)"
)

URL_TOKEN_RE = re.compile(
    r"(?i)(?:https?://[^\s;]+|(?:www\.)?creativecommons\.org/[^\s;]+|\bdl-de/by-2-0\b)"
)
COMPOUND_LICENSE_DELIM_RE = re.compile(r"(?i)(?:\s*(?:/|;)\s*|\s+(?:or|and)\s+)")
PUBLIC_DOMAIN_AGENCY_RE = (
    r"(?:u\.?s\.?\s+(?:government|federal|census(?:\s+bureau)?)|"
    r"noaa(?:\s+(?:ncei|gml|ngs|swpc|nhc|co-ops|ndbc))?|"
    r"nasa(?:\s+(?:giss|jpl|gsfc|pds))?|"
    r"usgs|nsidc|nist|eia|bea|bts|treasury|usda)"
)
CANONICAL_LICENSE_CLAUSE_RE = re.compile(
    r"(?i)^(?:"
    # CC0
    r"(?:creative\s+commons\s+)?cc0(?:[\s-]+v?1\.0)?(?:\s+universal)?(?:\s*\(cc0(?:[\s-]+1\.0)?\))?|"
    r"creative\s+commons\s+zero(?:\s+v?1\.0)?(?:\s+universal)?|"
    # CC BY / CC BY-SA [v2..4.0]
    r"cc[\s-]+by(?:[\s-]+sa)?(?:[\s-]+v?(?:2(?:\.[05])?|3(?:\.0)?|4(?:\.0)?))?"
    r"(?:\s+(?:international|unported|generic))?(?:\s+licen[cs]e)?|"
    r"creative\s+commons\s+attribution(?:[\s-]+share[\s-]*alike)?"
    r"(?:[\s-]+v?(?:2(?:\.[05])?|3(?:\.0)?|4(?:\.0)?))?"
    r"(?:\s+(?:international|unported|generic))?(?:\s+licen[cs]e)?|"
    # Creative Commons canonical URLs
    r"(?:https?://)?(?:www\.)?creativecommons\.org/licenses/by(?:-sa)?(?:/(?:2\.[05]|3\.0|4\.0))?(?:/(?:legalcode|deed\.[a-z]{2})?)?/?|"
    r"(?:https?://)?(?:www\.)?creativecommons\.org/publicdomain/zero(?:/1\.0)?(?:/(?:legalcode|deed\.[a-z]{2})?)?/?|"
    # Public Domain / U.S. Government Public Domain [optional agency in parens]
    r"(?:(?:u\.?s\.?\s+(?:government|federal)|noaa|nasa|usgs)\s+)?public\s+domain"
    rf"(?:\s*\({PUBLIC_DOMAIN_AGENCY_RE}\))?|"
    # OGL / Open Government Licence (v3 / v3.0 / 3.0 only)
    r"ogl(?:-(?:uk|canada))?(?:[\s-]+(?:v3(?:\.0)?|3\.0))?|"
    r"(?:uk\s+)?open\s+government\s+licen[cs]e(?:[\s-]+(?:uk|canada))?(?:[\s-]+(?:v3(?:\.0)?|3\.0))?"
    r"(?:\s*\(ogl(?:-(?:uk|canada))?(?:[\s-]+(?:v3(?:\.0)?|3\.0))?\))?|"
    # ODbL / DbCL / NLOD (explicit 2.0 required; reject bare NLOD)
    r"(?:odbl|open\s+database\s+licen[cs]e)(?:[\s-]+v?1\.0)?|"
    r"(?:dbcl|database\s+contents\s+licen[cs]e)(?:[\s-]+v?1\.0)?|"
    r"(?:nlod(?:[\s-]?2\.0|[\s-]+v2\.0)|norwegian\s+licen[cs]e\s+for\s+open\s+government\s+data[\s-]+v?2\.0)|"
    # National open government data licenses (German BfS ODL, Hong Kong DATA.GOV.HK, French Etalab)
    r"(?:datenlizenz\s+deutschland(?:\s*-\s*namensnennung)?(?:\s*-\s*version)?[\s-]+v?2\.0(?:\s*\(dl-de/by-2-0\))?|dl-de/by-2-0)|"
    r"data\.gov\.hk(?:\s+terms(?:\s+of\s+use)?)?|"
    r"(?:(?:etalab|french)\s+)?licen[cs]e\s+ouverte[\s-]+v?2\.0|"
    # MIT / Apache 2.0 / BSD-[23]-Clause
    r"mit(?:\s+licen[cs]e)?|"
    r"apache(?:\s+licen[cs]e,?)?(?:[\s-]+(?:version\s+|v)?)2\.0|"
    r"bsd[\s-]+[23][\s-]+clause(?:\s+licen[cs]e)?|"
    # Standalone Eurostat copyright/reuse/open data and World Bank / World Bank Open Data
    r"eurostat\s+(?:copyright|reuse|re-use|open\s+data)(?:\s*(?:/|&|and)\s*(?:copyright|reuse|re-use))?(?:\s+(?:notice|policy|licen[cs]e|terms(?:\s+of\s+use)?))?|"
    r"world\s+bank(?:\s+open\s+data)?"
    r")$"
)

# Exact-fullmatch per-provider allowlist for existing commercial_ok=true operational,
# protocol, and local computation provider licenses in manifest/providers.toml
# (never accepted by external data record triage via classify_license, and never
# transferable to other provider IDs such as scientific data archives).
PROVIDER_OPEN_LICENSE_ALLOWLIST: dict[str, frozenset[str]] = {
    "noaa_nexrad_iem": frozenset({"u.s. government public domain / open"}),
    "celestrak": frozenset({"public orbital elements / provider terms"}),
    "usgs_smithsonian": frozenset({"u.s. government public domain / academic"}),
    "netapi_sans": frozenset({"cc by 4.0 / public domain / open feeds"}),
    "ripe_ioda_ooni": frozenset({"open internet measurement data"}),
    "rdap_dns_ct": frozenset({"public protocol data"}),
    "mempool_space": frozenset({"open api / provider terms"}),
    "status_releases": frozenset({"public status / atom feeds"}),
    "user_probe": frozenset({"mit or apache-2.0 (user target)"}),
    "local_system": frozenset({"mit or apache-2.0 (local computation)"}),
}


def normalize_license_text(license_text: str) -> str:
    """Normalize Unicode hyphens/dashes/minus, typographic apostrophes, and whitespace."""
    return re.sub(r"\s+", " ", (license_text or "").translate(UNICODE_PUNCT_TRANS)).strip()


def _split_license_clauses(text: str) -> list[str]:
    """Split a normalized license expression on explicit compound delimiters without splitting URLs."""
    urls: list[str] = []

    def _mask(match: re.Match[str]) -> str:
        idx = len(urls)
        urls.append(match.group(0))
        return f"\x00URL{idx}\x00"

    masked = URL_TOKEN_RE.sub(_mask, text)
    raw_clauses = COMPOUND_LICENSE_DELIM_RE.split(masked)
    clauses: list[str] = []
    for clause in raw_clauses:
        restored = clause
        for idx, url in enumerate(urls):
            restored = restored.replace(f"\x00URL{idx}\x00", url)
        clauses.append(restored.strip())
    return clauses


def classify_license(license_text: str) -> tuple[bool, str]:
    """Return (commercial_ok, classification_code) for a raw upstream data license string.

    Uses strict fullmatch validation against a closed canonical open commercial license
    grammar. Fails closed on missing, restricted, non-commercial, unverified, or custom
    licenses and rejects any extra or contradictory qualifiers.
    """
    text = normalize_license_text(license_text)
    if not text:
        return False, "missing_license"
    if NON_COMMERCIAL_RE.search(text):
        return False, "non_commercial_or_restricted"
    if UNVERIFIED_QUALIFIER_RE.search(text):
        return False, "unverified_license"
    if CANONICAL_LICENSE_CLAUSE_RE.fullmatch(text):
        return True, "open_commercial_ok"
    clauses = _split_license_clauses(text)
    if clauses and all(
        clause and CANONICAL_LICENSE_CLAUSE_RE.fullmatch(clause) for clause in clauses
    ):
        return True, "open_commercial_ok"
    return False, "unverified_license"


def classify_provider_license(
    license_text: object, provider_id: str | None = None
) -> tuple[bool, str]:
    """Validate a manifest provider license via strict canonical fullmatch or the
    per-provider exact-fullmatch commercial allowlist.

    Fails closed on missing, restricted, non-commercial, unverified, or unrecognized strings
    (including any extra qualifiers appended to an otherwise open license, and any
    operational/protocol/local allowlist string used on a non-matching provider_id).
    """
    if provider_id is not None and (
        not isinstance(provider_id, str) or not PROVIDER_ID_RE.fullmatch(provider_id)
    ):
        return False, "invalid_provider_id"
    if not isinstance(license_text, str):
        return False, "missing_license"
    norm = normalize_license_text(license_text)
    if not norm:
        return False, "missing_license"
    if NON_COMMERCIAL_RE.search(norm):
        return False, "non_commercial_or_restricted"
    if UNVERIFIED_QUALIFIER_RE.search(norm):
        return False, "unverified_license"
    ok, code = classify_license(norm)
    if ok:
        return True, code
    if provider_id is not None:
        allowed = PROVIDER_OPEN_LICENSE_ALLOWLIST.get(provider_id)
        if allowed is not None and norm.lower() in allowed:
            return True, "provider_allowlist_commercial_ok"
    return False, "unverified_license"


def validate_provider_license(
    license_text: object, provider_id: str | None = None
) -> bool:
    """Return True only when a provider license passes strict fullmatch commercial validation."""
    ok, _ = classify_provider_license(license_text, provider_id=provider_id)
    return ok


def provider_license_is_restricted(
    license_text: object, provider_id: str | None = None
) -> bool:
    """Return True if a provider license fails strict commercial open-license validation."""
    return not validate_provider_license(license_text, provider_id=provider_id)


def provider_is_commercial_ok(provider: object) -> bool:
    """Return True only when provider sets literal commercial_ok=True with a valid id and verified open license."""
    if not isinstance(provider, dict):
        return False
    if provider.get("commercial_ok") is not True:
        return False
    pid = provider.get("id")
    if not isinstance(pid, str) or not PROVIDER_ID_RE.fullmatch(pid):
        return False
    return validate_provider_license(provider.get("license"), provider_id=pid)

ALLOWED_CHANNEL_FIELDS = {
    "key",
    "rust_ident",
    "title",
    "short",
    "domain",
    "collections",
    "source",
    "tier",
    "rank",
    "cadence",
    "mapped",
    "requires_key",
    "provider",
    "commercial_provider",
    "aliases",
    "description",
    "measurement_note",
    "reference_period",
    "source_edition",
    "atlas_ids",
}


def load_toml(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def load_all(manifest_dir: Path) -> dict:
    domains = sorted(load_toml(manifest_dir / "domains.toml")["domains"], key=lambda d: d["order"])
    topics = sorted(load_toml(manifest_dir / "topics.toml")["topics"], key=lambda t: t["order"])
    collections = sorted(load_toml(manifest_dir / "collections.toml")["collections"], key=lambda c: c["order"])
    providers = sorted(load_toml(manifest_dir / "providers.toml")["providers"], key=lambda p: p["id"])
    channels = []
    for path in sorted((manifest_dir / "channels").glob("*.toml")):
        channels.extend(load_toml(path).get("channels", []))
    return {
        "schema_version": 1,
        "domains": domains,
        "topics": topics,
        "collections": collections,
        "providers": providers,
        "channels": channels,
    }


ATLAS_FILE_SCHEMAS = (
    ("source_holds.toml", "holds"),
    ("readiness.toml", "families"),
    ("excluded.toml", "excluded"),
)


def load_atlas(manifest_dir: Path) -> dict:
    atlas_dir = manifest_dir / "atlas"
    result: dict = {
        "holds": [],
        "families": [],
        "excluded": [],
        "missing_files": [],
        "schema_errors": [],
    }
    for filename, expected_key in ATLAS_FILE_SCHEMAS:
        path = atlas_dir / filename
        if not path.exists():
            result["missing_files"].append(filename)
            continue
        doc = load_toml(path)
        keys = set(doc.keys())
        if expected_key not in keys:
            result["schema_errors"].append(
                f"manifest/atlas/{filename} missing required top-level key {expected_key!r}"
            )
        unexpected = sorted(keys - {expected_key})
        if unexpected:
            result["schema_errors"].append(
                f"manifest/atlas/{filename} has unexpected top-level keys {unexpected} "
                f"(expected only {expected_key!r})"
            )
        if expected_key in keys:
            val = doc[expected_key]
            if not isinstance(val, list):
                result["schema_errors"].append(
                    f"manifest/atlas/{filename} top-level key {expected_key!r} must be a list"
                )
            else:
                result[expected_key] = val
    return result


def validate(data: dict) -> list[str]:
    errors: list[str] = []
    dom_ids = {d["id"] for d in data["domains"]}
    if len(dom_ids) != len(data["domains"]):
        errors.append("Duplicate domain id")

    topic_ids = {t["id"] for t in data["topics"]}
    if len(topic_ids) != len(data["topics"]):
        errors.append("Duplicate topic id")
    for t in data["topics"]:
        if t["domain"] not in dom_ids:
            errors.append(f"Topic {t['id']} references unknown domain {t['domain']}")

    coll_ids = {c["id"] for c in data["collections"]}
    if len(coll_ids) != len(data["collections"]):
        errors.append("Duplicate collection id")

    prov_ids: set[str] = set()
    prov_map: dict[str, dict] = {}
    for p in data["providers"]:
        pid = p.get("id")
        if not isinstance(pid, str) or not PROVIDER_ID_RE.fullmatch(pid):
            errors.append(f"Provider id {pid!r} must match {PROVIDER_ID_RE.pattern}")
        else:
            if pid in prov_ids:
                errors.append(f"Duplicate provider id {pid}")
            prov_ids.add(pid)
            prov_map[pid] = p
        lic = p.get("license")
        attr = p.get("attribution")
        if not isinstance(lic, str) or not lic.strip() or not isinstance(attr, str) or not attr.strip():
            errors.append(f"Provider {pid} missing license or attribution")
        if not isinstance(p.get("commercial_ok"), bool):
            errors.append(
                f"Provider {pid} commercial_ok must be a boolean, got {p.get('commercial_ok')!r}"
            )
        if p.get("commercial_tier") not in VALID_COMMERCIAL_TIERS:
            errors.append(f"Provider {pid} invalid commercial_tier {p.get('commercial_tier')!r}")
        cnote = p.get("commercial_note", "")
        if not isinstance(cnote, str) or not cnote.strip():
            errors.append(f"Provider {pid} missing commercial_note")
        if p.get("commercial_ok") is True and p.get("commercial_tier") != "open":
            errors.append(f"Provider {pid} cannot be commercial_ok=true with tier {p.get('commercial_tier')}")
        if p.get("commercial_ok") is True and not validate_provider_license(
            lic, provider_id=pid
        ):
            errors.append(
                f"Provider {pid} cannot be commercial_ok=true with unverified or non-commercial/restricted license {lic!r}"
            )
    chan_keys: set[str] = set()
    chan_idents: set[str] = set()
    coll_members: Counter[str] = Counter()
    prov_members: Counter[str] = Counter()
    for ch in data["channels"]:
        key = ch["key"]
        unknown_fields = set(ch.keys()) - ALLOWED_CHANNEL_FIELDS
        if unknown_fields:
            errors.append(f"Channel {key} has unknown fields {sorted(unknown_fields)}")
        if not KEY_RE.fullmatch(key):
            errors.append(f"Channel key {key!r} must match {KEY_RE.pattern}")
        if key in chan_keys:
            errors.append(f"Duplicate channel key {key}")
        chan_keys.add(key)
        if not IDENT_RE.fullmatch(ch["rust_ident"]):
            errors.append(f"Channel {key} rust_ident {ch['rust_ident']!r} must be PascalCase")
        if ch["rust_ident"] in chan_idents:
            errors.append(f"Duplicate rust_ident {ch['rust_ident']}")
        chan_idents.add(ch["rust_ident"])
        if ch["domain"] not in dom_ids:
            errors.append(f"Channel {key} unknown domain {ch['domain']}")
        if ch["source"] not in VALID_SOURCES:
            errors.append(f"Channel {key} invalid source {ch['source']}")
        if ch["tier"] not in VALID_TIERS:
            errors.append(f"Channel {key} invalid tier {ch['tier']}")
        if ch["cadence"] not in VALID_CADENCES:
            errors.append(f"Channel {key} invalid cadence {ch['cadence']}")
        if ch["provider"] not in prov_ids:
            errors.append(f"Channel {key} unknown provider {ch['provider']}")
        else:
            prov_members[ch["provider"]] += 1
        cprov = ch.get("commercial_provider")
        if cprov is not None:
            if cprov not in prov_ids:
                errors.append(f"Channel {key} unknown commercial_provider {cprov}")
            elif not provider_is_commercial_ok(prov_map[cprov]):
                errors.append(f"Channel {key} commercial_provider {cprov} must have commercial_ok=true")
            else:
                prov_members[cprov] += 1
        if not ch["collections"]:
            errors.append(f"Channel {key} has no collections")
        if len(ch["collections"]) != len(set(ch["collections"])):
            errors.append(f"Channel {key} repeats a collection")
        for cid in ch["collections"]:
            if cid not in coll_ids:
                errors.append(f"Channel {key} unknown collection {cid}")
        for cid in set(ch["collections"]):
            if cid in coll_ids:
                coll_members[cid] += 1
        for str_field in ("measurement_note", "reference_period", "source_edition"):
            if str_field in ch and not isinstance(ch[str_field], str):
                errors.append(f"Channel {key} field {str_field} must be a string")
        if "atlas_ids" in ch:
            aids = ch["atlas_ids"]
            if not isinstance(aids, list) or not all(isinstance(x, str) and x.strip() for x in aids):
                errors.append(f"Channel {key} atlas_ids must be a list of non-empty strings")
            elif len(aids) != len({x.strip().casefold() for x in aids}):
                errors.append(f"Channel {key} atlas_ids contains duplicates")

    for p in data["providers"]:
        pid = p.get("id")
        if isinstance(pid, str) and PROVIDER_ID_RE.fullmatch(pid) and prov_members[pid] < 1:
            errors.append(f"Provider {pid} is unused (0 channels reference it)")

    topic_colls: Counter[str] = Counter()
    for c in data["collections"]:
        if c["lead"] not in chan_keys:
            errors.append(f"Collection {c['id']} unknown lead channel {c['lead']}")
        for pid in c["parents"]:
            if pid not in topic_ids:
                errors.append(f"Collection {c['id']} unknown parent topic {pid}")
        if len(c["parents"]) != len(set(c["parents"])):
            errors.append(f"Collection {c['id']} repeats a parent topic")
        for pid in set(c["parents"]):
            if pid in topic_ids:
                topic_colls[pid] += 1
        member_count = coll_members[c["id"]]
        if member_count < 2 or member_count > 6:
            errors.append(
                f"Collection {c['id']} has {member_count} member channels (expected 2..=6)"
            )

    for t in data["topics"]:
        coll_count = topic_colls[t["id"]]
        if coll_count < 2 or coll_count > 6:
            errors.append(
                f"Topic {t['id']} has {coll_count} collections (expected 2..=6)"
            )

    return errors


def validate_atlas(atlas: dict, data: dict) -> list[str]:
    errors: list[str] = []
    for missing in atlas.get("missing_files", []):
        errors.append(f"Missing atlas governance file manifest/atlas/{missing}")
    errors.extend(atlas.get("schema_errors", []))

    chan_map = {
        c["key"]: c
        for c in data.get("channels", [])
        if isinstance(c, dict) and isinstance(c.get("key"), str) and c["key"].strip()
    }
    chan_keys = set(chan_map.keys())
    prov_map = {
        p["id"]: p
        for p in data.get("providers", [])
        if isinstance(p, dict)
        and isinstance(p.get("id"), str)
        and PROVIDER_ID_RE.fullmatch(p["id"])
    }
    prov_ids = set(prov_map.keys())
    dom_ids = {
        d["id"]
        for d in data.get("domains", [])
        if isinstance(d, dict) and isinstance(d.get("id"), str) and d["id"].strip()
    }

    channel_atlas_id_owners: dict[str, set[str]] = {}
    channel_atlas_id_raw: dict[str, str] = {}
    for ch_key, ch_entry in chan_map.items():
        ch_aids = ch_entry.get("atlas_ids", [])
        if isinstance(ch_aids, list):
            for raw_aid in ch_aids:
                if isinstance(raw_aid, str) and raw_aid.strip():
                    norm_aid = raw_aid.strip().casefold()
                    channel_atlas_id_raw.setdefault(norm_aid, raw_aid.strip())
                    channel_atlas_id_owners.setdefault(norm_aid, set()).add(ch_key)

    for norm_aid, owners in sorted(channel_atlas_id_owners.items()):
        if len(owners) > 1:
            errors.append(
                f"Duplicate channel atlas_id {channel_atlas_id_raw[norm_aid]!r} "
                f"across channels {sorted(owners)}"
            )

    hold_ids: set[str] = set()
    raw_holds = atlas.get("holds", [])
    if not isinstance(raw_holds, list):
        errors.append("manifest/atlas/source_holds.toml holds must be a list")
    else:
        for hold in raw_holds:
            if not isinstance(hold, dict):
                errors.append("Atlas hold entry must be a table")
                continue
            hid = hold.get("id", "")
            if not isinstance(hid, str) or not hid.strip():
                errors.append("Atlas hold missing non-empty id")
                continue
            if hid in hold_ids:
                errors.append(f"Duplicate atlas hold id {hid}")
            hold_ids.add(hid)
            for req in ("publisher", "status", "reason"):
                val = hold.get(req)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"Atlas hold {hid} missing required field {req}")
            status = hold.get("status", "")
            if isinstance(status, str) and status.strip() and status not in VALID_HOLD_STATUSES:
                errors.append(f"Atlas hold {hid} invalid status {status!r}")
            eff = hold.get("effective_date")
            if isinstance(eff, datetime.date) and not isinstance(eff, datetime.datetime):
                pass
            elif isinstance(eff, str) and eff.strip():
                if not DATE_RE.fullmatch(eff):
                    errors.append(f"Atlas hold {hid} effective_date {eff!r} must be YYYY-MM-DD")
                else:
                    try:
                        datetime.date.fromisoformat(eff)
                    except ValueError:
                        errors.append(
                            f"Atlas hold {hid} effective_date {eff!r} is not a valid calendar date"
                        )
            else:
                errors.append(f"Atlas hold {hid} missing required field effective_date")
            if "endpoint_hosts" in hold:
                ehosts = hold["endpoint_hosts"]
                if not isinstance(ehosts, list) or not all(
                    isinstance(x, str) and x.strip() for x in ehosts
                ):
                    errors.append(
                        f"Atlas hold {hid} endpoint_hosts must be a list of non-empty strings"
                    )

    seen_readiness_ids: dict[str, tuple[str, str]] = {}
    raw_families = atlas.get("families", [])
    if not isinstance(raw_families, list):
        errors.append("manifest/atlas/readiness.toml families must be a list")
    elif not raw_families:
        if not any(
            "readiness.toml" in err and "'families'" in err
            for err in atlas.get("schema_errors", [])
        ):
            errors.append("manifest/atlas/readiness.toml families must not be empty")
    else:
        for fam in raw_families:
            if not isinstance(fam, dict):
                errors.append("Atlas readiness entry must be a table")
                continue
            fid = fam.get("id", "")
            if not isinstance(fid, str) or not fid.strip():
                errors.append("Atlas readiness entry missing non-empty id")
                continue
            status = fam.get("status", "")
            ch = fam.get("channel")
            owned_channels = (
                {ch}
                if status == "implemented" and isinstance(ch, str) and ch.strip()
                else set()
            )
            norm_fid = fid.strip().casefold()
            prev_id = seen_readiness_ids.get(norm_fid)
            if prev_id is not None:
                prev_fid, prev_kind = prev_id
                if prev_kind == "family_id":
                    errors.append(
                        f"Duplicate atlas readiness id {fid!r} (conflicts with family {prev_fid!r})"
                    )
                else:
                    errors.append(
                        f"Readiness identifier collision: family id {fid!r} collides with "
                        f"atlas_id in readiness family {prev_fid!r}"
                    )
            else:
                seen_readiness_ids[norm_fid] = (fid, "family_id")
            fid_ch_owners = channel_atlas_id_owners.get(norm_fid)
            if fid_ch_owners:
                other_channels = sorted(fid_ch_owners - owned_channels)
                if other_channels:
                    errors.append(
                        f"Readiness identifier collision: family id {fid!r} collides with "
                        f"channel atlas_id on {other_channels}"
                    )
            for req in ("title", "provider", "domain", "wave", "status", "grade"):
                val = fam.get(req)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"Atlas readiness {fid} missing required field {req}")
            if not isinstance(fam.get("commercial_ok"), bool):
                errors.append(
                    f"Atlas readiness {fid} commercial_ok must be a boolean, got {fam.get('commercial_ok')!r}"
                )
            fam_prov = fam.get("provider")
            if isinstance(fam_prov, str) and fam_prov.strip() and fam_prov not in prov_ids:
                errors.append(f"Atlas readiness {fid} unknown provider {fam_prov}")
            elif (
                fam.get("commercial_ok") is True
                and isinstance(fam_prov, str)
                and fam_prov in prov_map
                and not provider_is_commercial_ok(prov_map[fam_prov])
            ):
                errors.append(
                    f"Atlas readiness {fid} cannot set commercial_ok=true when provider "
                    f"{fam_prov!r} is not commercial_ok"
                )
            fam_dom = fam.get("domain")
            if dom_ids and isinstance(fam_dom, str) and fam_dom.strip() and fam_dom not in dom_ids:
                errors.append(f"Atlas readiness {fid} unknown domain {fam_dom}")
            if isinstance(status, str) and status.strip() and status not in VALID_READINESS_STATUSES:
                errors.append(f"Atlas readiness {fid} invalid status {status!r}")
            grade = fam.get("grade", "")
            if isinstance(grade, str) and grade.strip() and grade not in VALID_READINESS_GRADES:
                errors.append(f"Atlas readiness {fid} invalid grade {grade!r}")
            if status == "implemented":
                if not isinstance(ch, str) or not ch.strip() or ch not in chan_keys:
                    errors.append(
                        f"Atlas readiness {fid} is implemented but references unknown channel {ch!r}"
                    )
                elif fam.get("commercial_ok") is True:
                    ch_entry = chan_map[ch]
                    ch_prov = ch_entry.get("commercial_provider") or ch_entry.get("provider")
                    if (
                        isinstance(ch_prov, str)
                        and ch_prov in prov_map
                        and not provider_is_commercial_ok(prov_map[ch_prov])
                    ):
                        errors.append(
                            f"Atlas readiness {fid} cannot set commercial_ok=true when channel "
                            f"{ch!r} provider {ch_prov!r} is not commercial_ok"
                        )
            elif ch is not None:
                if not isinstance(ch, str) or not ch.strip() or ch not in chan_keys:
                    errors.append(f"Atlas readiness {fid} references unknown channel {ch!r}")
            if "atlas_ids" not in fam:
                errors.append(
                    f"Atlas readiness {fid} missing required atlas_ids (must be a non-empty list of non-empty strings)"
                )
            else:
                aids = fam["atlas_ids"]
                if not isinstance(aids, list) or not all(
                    isinstance(x, str) and x.strip() for x in aids
                ):
                    errors.append(
                        f"Atlas readiness {fid} atlas_ids must be a list of non-empty strings"
                    )
                elif not aids:
                    errors.append(f"Atlas readiness {fid} atlas_ids must not be empty")
                else:
                    local_seen: set[str] = set()
                    for raw_aid in aids:
                        norm_aid = raw_aid.strip().casefold()
                        if norm_aid in local_seen:
                            errors.append(f"Atlas readiness {fid} atlas_ids contains duplicates")
                        else:
                            local_seen.add(norm_aid)
                            prev = seen_readiness_ids.get(norm_aid)
                            if prev is not None:
                                prev_fid, prev_kind = prev
                                if prev_kind == "atlas_id":
                                    errors.append(
                                        f"Duplicate atlas_id {raw_aid!r} across readiness families "
                                        f"{prev_fid} and {fid}"
                                    )
                                else:
                                    errors.append(
                                        f"Readiness identifier collision: atlas_id {raw_aid!r} in "
                                        f"readiness family {fid!r} collides with family id {prev_fid!r}"
                                    )
                            else:
                                seen_readiness_ids[norm_aid] = (fid, "atlas_id")
                        aid_ch_owners = channel_atlas_id_owners.get(norm_aid)
                        if aid_ch_owners:
                            other_channels = sorted(aid_ch_owners - owned_channels)
                            if other_channels:
                                errors.append(
                                    f"Readiness identifier collision: atlas_id {raw_aid!r} in "
                                    f"readiness family {fid!r} collides with channel atlas_id on "
                                    f"{other_channels}"
                                )

    excl_ids: set[str] = set()
    raw_excluded = atlas.get("excluded", [])
    if not isinstance(raw_excluded, list):
        errors.append("manifest/atlas/excluded.toml excluded must be a list")
    else:
        for item in raw_excluded:
            if not isinstance(item, dict):
                errors.append("Atlas excluded entry must be a table")
                continue
            eid = item.get("id", "")
            if not isinstance(eid, str) or not eid.strip():
                errors.append("Atlas excluded entry missing non-empty id")
                continue
            if eid in excl_ids:
                errors.append(f"Duplicate atlas excluded id {eid}")
            excl_ids.add(eid)
            for req in ("name", "wave", "category", "reason"):
                val = item.get(req)
                if not isinstance(val, str) or not val.strip():
                    errors.append(f"Atlas excluded {eid} missing required field {req}")

    return errors


def build_notice(data: dict, atlas: dict | None = None) -> str:
    prov_counts = Counter()
    for c in data["channels"]:
        prov_counts[c["provider"]] += 1
        if c.get("commercial_provider"):
            prov_counts[c["commercial_provider"]] += 1
    lines = [
        "# WorldData Third-Party Data Sources & Attribution Notice\n",
        "WorldData source code and catalog manifests are dual-licensed under **MIT OR Apache-2.0**.",
        "Third-party upstream feeds and embedded scientific/economic datasets retain their own",
        "licenses and attributions listed below. This file is generated automatically from",
        "`manifest/providers.toml` and `manifest/atlas/source_holds.toml` by `tools/validate_catalog.py`.\n",
        "| Provider | Channels | Upstream License | Commercial Status | URL |",
        "| --- | ---: | --- | :---: | --- |",
    ]
    tier_labels = {
        "open": "Open (Commercial OK)",
        "commercial_api_plan": "**Commercial API Plan Required**",
        "non_commercial_free_api": "**Non-Commercial Free API**",
    }
    for p in data["providers"]:
        status = tier_labels[p["commercial_tier"]]
        lines.append(
            f"| {p['name']} | {prov_counts[p['id']]} | {p['license']} | {status} | {p['url']} |"
        )
    lines.append("\n## Detailed Attributions & Commercial Guidance\n")
    for p in data["providers"]:
        lines.append(
            f"- **{p['name']}** (`{p['id']}`): {p['attribution']} — *{p['license']}* ({p['url']})\n"
            f"  - Commercial guidance (`{p['commercial_tier']}`): {p['commercial_note']}"
        )
    holds = (atlas or {}).get("holds", [])
    if holds:
        lines.append("\n## Active Publisher Holds & Lifecycle Notices\n")
        lines.append(
            "The following upstream publishers or endpoints are currently under access holds, "
            "paused, or scheduled for retirement (tracked in `manifest/atlas/source_holds.toml`):\n"
        )
        lines.append("| Hold ID | Publisher | Status | Effective Date | Reason |")
        lines.append("| --- | --- | :---: | :---: | --- |")
        for h in holds:
            eff_val = h["effective_date"]
            eff_text = (
                eff_val.isoformat()
                if isinstance(eff_val, datetime.date) and not isinstance(eff_val, datetime.datetime)
                else eff_val
            )
            lines.append(
                f"| `{h['id']}` | {h['publisher']} | `{h['status']}` | {eff_text} | {h['reason']} |"
            )
    lines.append("")
    return "\n".join(lines)


def write_outputs(data: dict, atlas: dict, strict: bool) -> bool:
    gen_dir = MANIFEST / "generated"
    gen_dir.mkdir(parents=True, exist_ok=True)
    json_path = gen_dir / "catalog.json"
    notice_path = ROOT / "DATA_NOTICE.md"

    json_text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    notice_text = build_notice(data, atlas)

    if strict:
        stale = False
        if not json_path.exists() or json_path.read_text(encoding="utf-8") != json_text:
            print(f"STALE: {json_path} (run python3 tools/validate_catalog.py --write)", file=sys.stderr)
            stale = True
        if not notice_path.exists() or notice_path.read_text(encoding="utf-8") != notice_text:
            print(f"STALE: {notice_path} (run python3 tools/validate_catalog.py --write)", file=sys.stderr)
            stale = True
        return not stale

    json_path.write_text(json_text, encoding="utf-8")
    notice_path.write_text(notice_text, encoding="utf-8")
    return True


def effective_channel_commercial_map(
    data: dict, atlas: dict | None = None
) -> dict[str, bool]:
    """Compute per-channel commercial eligibility intersecting channel providers
    with all implemented readiness families targeting each channel.
    """
    prov_ok = {
        p["id"]: provider_is_commercial_ok(p)
        for p in data["providers"]
        if isinstance(p, dict)
        and isinstance(p.get("id"), str)
        and PROVIDER_ID_RE.fullmatch(p["id"])
    }
    impl_by_channel: dict[str, list[dict]] = {}
    for fam in (atlas or {}).get("families", []):
        if isinstance(fam, dict) and fam.get("status") == "implemented":
            ch_key = fam.get("channel")
            if isinstance(ch_key, str) and ch_key:
                impl_by_channel.setdefault(ch_key, []).append(fam)

    result: dict[str, bool] = {}
    for c in data["channels"]:
        key = c["key"]
        ch_prov = c.get("commercial_provider") or c["provider"]
        ok = prov_ok.get(ch_prov) is True
        if ok:
            for fam in impl_by_channel.get(key, ()):
                if fam.get("commercial_ok") is not True:
                    ok = False
                    break
                fam_prov = fam.get("provider")
                if fam_prov is not None and fam_prov != "":
                    if (
                        not isinstance(fam_prov, str)
                        or not PROVIDER_ID_RE.fullmatch(fam_prov)
                        or prov_ok.get(fam_prov) is not True
                    ):
                        ok = False
                        break
        result[key] = ok
    return result


def print_report(data: dict, atlas: dict) -> None:
    by_dom = Counter(c["domain"] for c in data["channels"])
    by_src = Counter(c["source"] for c in data["channels"])
    by_tier = Counter(c["tier"] for c in data["channels"])
    comm_map = effective_channel_commercial_map(data, atlas)
    comm_ok = sum(1 for ok in comm_map.values() if ok)
    annotated = sum(1 for c in data["channels"] if c.get("measurement_note"))
    impl_fam = sum(1 for f in atlas.get("families", []) if f.get("status") == "implemented")
    queued_fam = sum(1 for f in atlas.get("families", []) if f.get("status") == "queued")
    print(f"WorldData Catalog v{data['schema_version']}: "
          f"{len(data['domains'])} domains, {len(data['topics'])} topics, "
          f"{len(data['collections'])} collections, {len(data['providers'])} providers, "
          f"{len(data['channels'])} channels ({comm_ok}/{len(data['channels'])} commercial_ok, "
          f"{annotated} with measurement_note)")
    print("  Domains:", dict(by_dom))
    print("  Sources:", dict(by_src))
    print("  Tiers:  ", dict(by_tier))
    print(f"  Atlas:   {len(atlas.get('holds', []))} active holds, "
          f"{impl_fam} implemented / {queued_fam} queued families, "
          f"{len(atlas.get('excluded', []))} exclusions")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="Regenerate catalog.json and DATA_NOTICE.md")
    parser.add_argument("--strict", action="store_true", help="Fail if generated files are missing or stale")
    parser.add_argument("--report", action="store_true", help="Print domain/source/license summary")
    args = parser.parse_args()

    data = load_all(MANIFEST)
    atlas = load_atlas(MANIFEST)
    errors = validate(data) + validate_atlas(atlas, data)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    if args.write or not args.strict:
        write_outputs(data, atlas, strict=False)
    elif not write_outputs(data, atlas, strict=True):
        return 1
    if args.report or not args.strict:
        print_report(data, atlas)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
