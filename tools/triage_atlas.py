#!/usr/bin/env python3
"""Standalone Global Data Atlas triage utility for WorldData (10,513-record scale).

Evaluates external atlas records against WorldData commercial-licensing rules,
Wave 4 ('Planetary Pulse') selected-family anchors, active publisher holds,
and documented exclusions without making any network requests.
"""
from __future__ import annotations

import argparse
import csv
import json
import posixpath
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

try:
    import validate_catalog
except ImportError:  # pragma: no cover
    _tools_dir = str(Path(__file__).resolve().parent)
    if _tools_dir not in sys.path:
        sys.path.insert(0, _tools_dir)
    import validate_catalog

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "manifest"

ATLAS_TOTAL_RECORDS = 10_513

WAVE4_ANCHORS: dict[str, dict[str, Any]] = {
    "temp_benchmarks": {
        "family_id": "pulse_temp_benchmarks",
        "domain": "earth",
        "provider": "hadobs_metoffice",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": ("hadobs:hadcrut5", "ncei:globaltemp_v6", "giss:gistemp_v4"),
        "match_tokens": ("hadcrut5", "hadcrut.5", "globaltemp", "gistemp"),
    },
    "ghg_forcing": {
        "family_id": "pulse_ghg_forcing",
        "domain": "earth",
        "provider": "noaa_gml",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": ("noaa_gml:aggi",),
        "match_tokens": ("aggi_table", "annual greenhouse gas index", "noaa_gml:aggi"),
        "qualified_tokens": (
            ("radiative forcing",),
            ("greenhouse gas", "greenhouse gases", "greenhouse-gas", "ghg", "ghgs", "aggi"),
        ),
    },
    "sea_ice_index": {
        "family_id": "pulse_sea_ice_index",
        "domain": "earth",
        "provider": "nsidc",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": ("nsidc:g02135",),
        "match_tokens": ("g02135", "sea ice index", "nsidc:g02135"),
    },
    "ocean_chemistry": {
        "family_id": "pulse_ocean_chemistry",
        "domain": "earth",
        "provider": "hot_aloha_bats",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": ("hot:aloha_surface_co2",),
        "match_tokens": ("hot_surface_co2", "aloha_surface_co2"),
        "qualified_tokens": (
            ("station aloha",),
            ("ph", "pco2", "alkalinity", "acidification", "dic", "co2sys", "carbonate"),
        ),
    },
    "renewable_shares": {
        "family_id": "pulse_renewable_shares",
        "domain": "economy",
        "provider": "eurostat",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": ("eurostat:nrg_ind_ren",),
        "match_tokens": ("nrg_ind_ren",),
    },
    "municipal_waste": {
        "family_id": "pulse_municipal_waste",
        "domain": "economy",
        "provider": "eurostat",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": ("eurostat:env_wasmun",),
        "match_tokens": ("env_wasmun",),
    },
    "rd_intensity": {
        "family_id": "pulse_rd_intensity",
        "domain": "economy",
        "provider": "eurostat",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": ("eurostat:rd_e_gerdtot",),
        "match_tokens": ("rd_e_gerdtot",),
    },
    "business_dynamics": {
        "family_id": "pulse_business_dynamics",
        "domain": "economy",
        "provider": "us_census_bea_bts",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": ("census:bds2023",),
        "match_tokens": ("bds2023", "business dynamics statistics", "census:bds"),
    },
    "health_spending": {
        "family_id": "pulse_health_spending",
        "domain": "economy",
        "provider": "world_bank_wdi",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": (
            "wdi:SH.XPD.CHEX.PC.CD",
            "wdi:SH.XPD.CHEX.PP.CD",
            "wdi:SH.XPD.GHED.CH.ZS",
            "wdi:SH.XPD.OOPC.CH.ZS",
            "wdi:SH.XPD.PVTD.CH.ZS",
        ),
        "match_tokens": (
            "sh.xpd.chex.pc.cd",
            "sh.xpd.chex.pp.cd",
            "sh.xpd.ghed.ch.zs",
            "sh.xpd.oopc.ch.zs",
            "sh.xpd.pvtd.ch.zs",
        ),
    },
    "age_dependency": {
        "family_id": "pulse_age_dependency",
        "domain": "economy",
        "provider": "world_bank_wdi",
        "grade": "R1",
        "commercial_ok": True,
        "atlas_ids": (
            "wdi:SP.POP.DPND.YG",
            "wdi:SP.POP.DPND.OL",
            "wdi:SP.DYN.TO65.FE.ZS",
            "wdi:SP.DYN.TO65.MA.ZS",
            "wdi:SP.ADO.TFRT",
        ),
        "match_tokens": (
            "sp.pop.dpnd.yg",
            "sp.pop.dpnd.ol",
            "sp.dyn.to65.fe.zs",
            "sp.dyn.to65.ma.zs",
            "sp.ado.tfrt",
        ),
    },
}

HOLD_ENDPOINT_HOSTS: dict[str, tuple[str, ...]] = {
    "faroe_statbank": ("statbank.hagstova.fo", "px.hagstova.fo"),
    "lithuania_osp": ("osp.stat.gov.lt",),
    "uis_legacy_sdmx": (
        "apiportal.uis.unesco.org",
        "sdmx.uis.unesco.org",
        "api.uis.unesco.org",
    ),
    "soilgrids_beta_rest": ("rest.isric.org",),
}

HOLD_PUBLISHER_IDENTIFIERS: dict[str, tuple[str, ...]] = {
    "faroe_statbank": (
        "faroe_statbank",
        "hagstova",
        "statistics faroe islands",
        "faroe statbank",
    ),
    "lithuania_osp": (
        "lithuania_osp",
        "lithuania osp",
        "state data agency lithuania",
        "stat.gov.lt",
    ),
    "uis_legacy_sdmx": (
        "uis_legacy_sdmx",
        "uis.unesco",
        "unesco uis",
        "unesco institute for statistics",
        "uis legacy sdmx",
    ),
    "soilgrids_beta_rest": (
        "soilgrids_beta_rest",
        "soilgrids",
        "isric",
    ),
}

EXCLUSION_MATCHERS: dict[str, tuple[str, ...]] = {
    "nasa_ozonewatch": ("nasa_ozonewatch", "ozonewatch.gsfc.nasa.gov", "nasa ozone watch"),
    "ceda_ar6_water": ("ceda_ar6_water", "ar6 water cycle"),
    "noaa_gml_webdata": ("noaa_gml_webdata", "gml.noaa.gov/webdata"),
    "oecd_time_use": ("oecd_time_use", "oecd time use"),
    "horizon_climate_model_runs": ("horizon_climate_model_runs", "cmip6"),
    "horizon_wgms_mmsle": ("horizon_wgms_mmsle", "mmsle"),
    "horizon_eurostat_ecoicop_v2": ("horizon_eurostat_ecoicop_v2", "ecoicop v2"),
    "horizon_eurostat_cep_accounts": ("horizon_eurostat_cep_accounts", "cep environmental accounts"),
    "horizon_noaa_snow_no_greenland": ("horizon_noaa_snow_no_greenland", "excluding greenland"),
    "horizon_wdi_restricted_license": ("horizon_wdi_restricted_license", "iea restricted"),
    "horizon_common_era_instrumental_splice": (
        "horizon_common_era_instrumental_splice",
        "instrumental splice",
        "instrumental splices",
        "instrumental thermometer splice",
        "instrumental thermometer splices",
    ),
}

EXCLUSION_REQUIRED_CONTEXT: dict[str, tuple[str, ...]] = {
    "horizon_noaa_snow_no_greenland": ("snow", "snowpack", "snowfall", "nhsce"),
}

UNICODE_PUNCT_TRANS = validate_catalog.UNICODE_PUNCT_TRANS
NON_COMMERCIAL_RE = validate_catalog.NON_COMMERCIAL_RE
UNVERIFIED_QUALIFIER_RE = validate_catalog.UNVERIFIED_QUALIFIER_RE
URL_TOKEN_RE = validate_catalog.URL_TOKEN_RE
COMPOUND_LICENSE_DELIM_RE = validate_catalog.COMPOUND_LICENSE_DELIM_RE
PUBLIC_DOMAIN_AGENCY_RE = validate_catalog.PUBLIC_DOMAIN_AGENCY_RE
CANONICAL_LICENSE_CLAUSE_RE = validate_catalog.CANONICAL_LICENSE_CLAUSE_RE

PROSE_FIELDS = ("title", "description", "notes", "measurement_note")
KEYWORD_PROSE_FIELDS = PROSE_FIELDS
HOLD_IDENTITY_FIELDS = ("id", "publisher", "provider", "source", "organization")

IMMEDIATE_NEGATION_PREFIX_RE = re.compile(
    r"(?i)(?:\b(?:without|no|not|never|exclud(?:e|es|ing)|omit(?:s|ting)?)\s+"
    r"(?:(?:an?|the|any|reclassified|derived|modern|spliced|legacy|newer)\s+){0,2}"
    r"(?:(?:noaa|nasa|usgs|nsidc|wgms|eurostat|hot)\s+)?[({\[]*|"
    r"\bnon-[({\[]*)$"
)
DOUBLE_NEGATION_PREFIX_RE = re.compile(
    r"(?i)\b(?:(?:did|does|do|will|would|can|could|should)\s+not|"
    r"(?:didn't|doesn't|don't|won't|can't|couldn't|wouldn't|shouldn't|cannot)|"
    r"not(?:\s+to)?|never|no\s+longer|without)\s+$"
)
NEGATION_SUFFIX_RE = re.compile(
    r"(?i)^[)\]]*\s+(?:is|are|was|were)\s+(?:excluded|omitted)\b"
)
HOSTNAME_RE = re.compile(r"^[a-z0-9.-]+$")
NEWLINE_RE = re.compile(r"[\r\n]+")
TOKEN_LEFT_BOUNDARY = r"(?<![a-z0-9_])(?<![a-z0-9_]:)"
TOKEN_RIGHT_BOUNDARY = r"(?![a-z0-9_])(?!:[a-z0-9_])"

BOOL_FIELDS = ("commercial_ok", "requires_key", "has_time_axis")


def parse_bool(value: Any) -> bool | None:
    """Normalize JSON booleans and CSV boolean strings ('true'/'false'/'1'/'0'/'yes'/'no')."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        norm = value.strip().lower()
        if norm in {"true", "1", "yes"}:
            return True
        if norm in {"false", "0", "no"}:
            return False
    return None


def _load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as f:
        return tomllib.load(f)


def _validate_atlas_ids(value: Any, owner: str, errors: list[str]) -> None:
    if not isinstance(value, list) or not all(
        isinstance(x, str) and x.strip() for x in value
    ):
        errors.append(f"{owner} atlas_ids must be a list of non-empty strings")
    elif len(value) != len({x.strip().casefold() for x in value}):
        errors.append(f"{owner} atlas_ids contains duplicates")


def _load_raw_governance(mdir: Path) -> dict[str, Any]:
    atlas = validate_catalog.load_atlas(mdir)
    providers_path = mdir / "providers.toml"
    domains_path = mdir / "domains.toml"
    channels_dir = mdir / "channels"

    registry_missing_files: list[str] = []
    if not providers_path.is_file():
        registry_missing_files.append("providers.toml")
    if not channels_dir.is_dir():
        registry_missing_files.append("channels/")

    providers_doc = _load_toml(providers_path) if providers_path.is_file() else {}
    domains_doc = _load_toml(domains_path) if domains_path.is_file() else {}

    raw_channels: list[Any] = []
    if channels_dir.is_dir():
        for path in sorted(channels_dir.glob("*.toml")):
            doc = _load_toml(path)
            ch_list = doc.get("channels", [])
            if isinstance(ch_list, list):
                raw_channels.extend(ch_list)
            else:
                raw_channels.append(ch_list)

    return {
        "atlas": atlas,
        "registry_missing_files": registry_missing_files,
        "holds": atlas["holds"],
        "families": atlas["families"],
        "excluded": atlas["excluded"],
        "providers": providers_doc.get("providers", []),
        "domains": domains_doc.get("domains", []),
        "has_domains_file": domains_path.is_file(),
        "channels": raw_channels,
    }


def _validate_governance_schema(raw: dict[str, Any]) -> list[str]:
    """Validate registry schemas and delegate atlas governance validation to validate_catalog.validate_atlas."""
    errors: list[str] = []
    for missing in raw.get("registry_missing_files", []):
        errors.append(f"Missing governance manifest file: manifest/{missing}")

    valid_domains: list[dict[str, Any]] = []
    if raw.get("has_domains_file"):
        raw_domains = raw.get("domains", [])
        if not isinstance(raw_domains, list):
            errors.append("manifest/domains.toml domains must be a list")
        else:
            for d in raw_domains:
                if isinstance(d, dict) and isinstance(d.get("id"), str) and d["id"].strip():
                    valid_domains.append(d)

    prov_map: dict[str, dict[str, Any]] = {}
    raw_providers = raw.get("providers", [])
    if not isinstance(raw_providers, list):
        errors.append("manifest/providers.toml providers must be a list")
    else:
        for p in raw_providers:
            if not isinstance(p, dict):
                errors.append("Provider entry must be a table")
                continue
            pid = p.get("id")
            if not isinstance(pid, str) or not pid.strip():
                errors.append("Provider entry missing non-empty id")
                continue
            if not validate_catalog.PROVIDER_ID_RE.fullmatch(pid):
                errors.append(
                    f"Provider id {pid!r} must match {validate_catalog.PROVIDER_ID_RE.pattern}"
                )
                continue
            if pid in prov_map:
                errors.append(f"Duplicate provider id: {pid}")
                continue
            if not isinstance(p.get("commercial_ok"), bool):
                errors.append(
                    f"Provider {pid} commercial_ok must be a boolean, got {p.get('commercial_ok')!r}"
                )
            elif p["commercial_ok"] is True and not validate_catalog.validate_provider_license(
                p.get("license"), provider_id=pid
            ):
                errors.append(
                    f"Provider {pid} cannot be commercial_ok=true with unverified or non-commercial/restricted license {p.get('license')!r}"
                )
            prov_map[pid] = p

    chan_keys: set[str] = set()
    valid_channels: list[dict[str, Any]] = []
    raw_channels = raw.get("channels", [])
    if not isinstance(raw_channels, list):
        errors.append("Channel manifest channels must be a list")
    else:
        for ch in raw_channels:
            if not isinstance(ch, dict):
                errors.append("Channel entry must be a table")
                continue
            key = ch.get("key")
            if not isinstance(key, str) or not key.strip():
                errors.append("Channel entry missing non-empty key")
                continue
            if key in chan_keys:
                errors.append(f"Duplicate channel key: {key}")
                continue
            chan_keys.add(key)
            valid_channels.append(ch)
            prov_id = ch.get("provider")
            if not isinstance(prov_id, str) or not prov_id or prov_id not in prov_map:
                errors.append(f"Channel {key} references missing provider: {prov_id!r}")
            cprov_id = ch.get("commercial_provider")
            if cprov_id is not None:
                if not isinstance(cprov_id, str) or cprov_id not in prov_map:
                    errors.append(
                        f"Channel {key} references missing commercial_provider: {cprov_id!r}"
                    )
                elif not validate_catalog.provider_is_commercial_ok(prov_map[cprov_id]):
                    errors.append(
                        f"Channel {key} commercial_provider {cprov_id!r} must have commercial_ok=true"
                    )
            if "atlas_ids" in ch:
                _validate_atlas_ids(ch["atlas_ids"], f"Channel {key}", errors)

    catalog_data = {
        "domains": valid_domains,
        "providers": list(prov_map.values()),
        "channels": valid_channels,
    }
    errors.extend(validate_catalog.validate_atlas(raw["atlas"], catalog_data))
    return errors


def _build_governance(raw: dict[str, Any]) -> dict[str, Any]:
    holds = raw["holds"]
    families = raw["families"]
    excluded = raw["excluded"]
    providers = {
        p["id"]: p
        for p in raw["providers"]
        if isinstance(p, dict)
        and isinstance(p.get("id"), str)
        and validate_catalog.PROVIDER_ID_RE.fullmatch(p["id"])
    }

    channels: dict[str, dict[str, Any]] = {}
    atlas_id_to_channel: dict[str, str] = {}
    for ch in raw["channels"]:
        channels[ch["key"]] = ch
        for aid in ch.get("atlas_ids", ()):
            atlas_id_to_channel[aid.strip().casefold()] = ch["key"]

    atlas_id_to_queued: dict[str, dict[str, Any]] = {}
    atlas_id_to_blocked: dict[str, dict[str, Any]] = {}
    atlas_id_to_implemented_family: dict[str, str] = {}
    implemented_family_id_to_channel: dict[str, str] = {}
    channel_to_implemented_families: dict[str, list[str]] = {}
    for fam in families:
        ch_key = fam.get("channel")
        aid_list = fam.get("atlas_ids", ())
        status = fam.get("status")
        if status == "implemented" and ch_key:
            implemented_family_id_to_channel[fam["id"].strip().casefold()] = ch_key
            channel_to_implemented_families.setdefault(ch_key, []).append(fam["id"])
            for aid in aid_list:
                norm_aid = aid.strip().casefold()
                atlas_id_to_channel.setdefault(norm_aid, ch_key)
                atlas_id_to_implemented_family[norm_aid] = fam["id"]
        elif status == "queued":
            atlas_id_to_queued[fam["id"].strip().casefold()] = fam
            for aid in aid_list:
                atlas_id_to_queued[aid.strip().casefold()] = fam
        elif status == "blocked":
            atlas_id_to_blocked[fam["id"].strip().casefold()] = fam
            for aid in aid_list:
                atlas_id_to_blocked[aid.strip().casefold()] = fam

    return {
        "holds": {h["id"]: h for h in holds},
        "families": {f["id"]: f for f in families},
        "excluded": {e["id"]: e for e in excluded},
        "providers": providers,
        "channels": channels,
        "atlas_id_to_channel": atlas_id_to_channel,
        "atlas_id_to_queued": atlas_id_to_queued,
        "atlas_id_to_blocked": atlas_id_to_blocked,
        "atlas_id_to_implemented_family": atlas_id_to_implemented_family,
        "implemented_family_id_to_channel": implemented_family_id_to_channel,
        "channel_to_implemented_families": channel_to_implemented_families,
    }


def load_governance(manifest_dir: Path | None = None) -> dict[str, Any]:
    """Load and validate channel registry, providers, and atlas governance manifests."""
    mdir = DEFAULT_MANIFEST if manifest_dir is None else Path(manifest_dir)
    raw = _load_raw_governance(mdir)
    errors = _validate_governance_schema(raw)
    if errors:
        raise ValueError(
            "Invalid atlas governance manifest:\n"
            + "\n".join(f"  - {e}" for e in errors)
        )
    return _build_governance(raw)


def _normalize_license_text(license_text: str) -> str:
    """Normalize Unicode hyphens/dashes/minus, typographic apostrophes, and whitespace."""
    return validate_catalog.normalize_license_text(license_text)


def _split_license_clauses(text: str) -> list[str]:
    """Split a normalized license expression on explicit compound delimiters without splitting URLs."""
    return validate_catalog._split_license_clauses(text)


def classify_license(license_text: str) -> tuple[bool, str]:
    """Return (commercial_ok, classification_code) for a raw upstream data license string.

    Delegates to validate_catalog.classify_license (strict canonical data-license fullmatch;
    does not approve non-data provider allowlist strings).
    """
    return validate_catalog.classify_license(license_text)


def _str_field(record: dict[str, Any], key: str) -> str:
    val = record.get(key)
    if val is None:
        return ""
    return NEWLINE_RE.sub(" ", str(val)).strip()


def _normalize_prose_text(text: str) -> str:
    """Normalize Unicode punctuation and collapse whitespace runs for prose matching."""
    return re.sub(r"\s+", " ", (text or "").translate(UNICODE_PUNCT_TRANS)).strip()


def _keyword_prose_fields(record: dict[str, Any]) -> list[str]:
    """Return non-empty lowercased prose metadata fields for keyword matching (never URL/ID)."""
    return [
        _normalize_prose_text(_str_field(record, field)).lower()
        for field in KEYWORD_PROSE_FIELDS
        if _str_field(record, field)
    ]


def _has_time_axis(record: dict[str, Any]) -> bool:
    if parse_bool(record.get("has_time_axis")) is False:
        return False
    freq = _str_field(record, "frequency").lower()
    if freq in {"cross_section", "single_year", "static_snapshot", "none"}:
        return False
    span = _str_field(record, "time_span").lower()
    if "single-year" in span or "single year" in span or "cross-section" in span:
        return False
    return True


def _resolve_governance_target(
    ident: str, governance: dict[str, Any]
) -> tuple[str, str] | None:
    """Resolve one normalized identifier to its readiness/channel governance target."""
    if not ident:
        return None
    blocked_map = governance.get("atlas_id_to_blocked", {})
    if ident in blocked_map:
        return ("blocked", str(blocked_map[ident]["id"]))
    queued_map = governance.get("atlas_id_to_queued", {})
    if ident in queued_map:
        return ("queued", str(queued_map[ident]["id"]))
    atlas_map = governance.get("atlas_id_to_channel", {})
    if ident in atlas_map:
        return ("implemented", str(atlas_map[ident]))
    impl_fam_map = governance.get("implemented_family_id_to_channel", {})
    if ident in impl_fam_map:
        return ("implemented", str(impl_fam_map[ident]))
    for fam in governance.get("families", {}).values():
        if (
            isinstance(fam, dict)
            and fam.get("status") == "implemented"
            and isinstance(fam.get("id"), str)
            and fam["id"].strip().casefold() == ident
            and fam.get("channel")
        ):
            return ("implemented", str(fam["channel"]))
    return None


def _qualified_term_present_unnegated(
    field_text: str, term: str, all_terms: tuple[str, ...]
) -> bool:
    """Return True if a qualified keyword term appears in field_text without immediate negation."""
    normalized = _normalize_prose_text(field_text)
    term_union = "|".join(re.escape(t) for t in all_terms)
    adj_words = (
        r"(?:an?|the|any|surface|seawater|ocean|in-situ|total|dissolved|inorganic|"
        r"annual|global|noaa|nasa|usgs|nsidc|wgms|eurostat|hot|gml|well-mixed|long-lived)"
    )
    coord_word = (
        r"(?!and\b|or\b|nor\b|is\b|are\b|was\b|were\b|not\b|"
        r"measured\b|reported\b|recorded\b|sampled\b|included\b|"
        r"available\b|collected\b|observed\b|present\b|"
        r"absent\b|unavailable\b|missing\b)[a-z0-9][a-z0-9-]*"
    )
    negated_list_re = re.compile(
        rf"(?i)\b(?:without|no|not|never|exclud(?:e|es|ing)|omit(?:s|ting)?)\s+"
        rf"(?:{adj_words}\s+){{0,4}}"
        rf"(?:(?:{term_union})\s*(?:,\s*(?:or|nor|and|&)|,|/|&|\b(?:or|nor|and)\b)\s*"
        rf"(?:{adj_words}\s+){{0,4}})+$"
    )
    negated_adj_re = re.compile(
        rf"(?i)\b(?:without|no|not|never|exclud(?:e|es|ing)|omit(?:s|ting)?)\s+"
        rf"(?:{adj_words}\s+){{1,4}}[({{\[]*$"
    )
    negated_suffix_re = re.compile(
        rf"(?i)^[)\]]*"
        rf"(?:\s+{coord_word}){{0,2}}"
        rf"(?:(?:,\s*(?:(?:or|nor|and)\s+|&\s*)?|\s*(?:/|&)\s*|\s+(?:or|nor|and)\s+)"
        rf"{coord_word}(?:\s+{coord_word}){{0,3}}){{0,4}}"
        rf"[\s:\-]+"
        rf"(?:(?:is|are|was|were)\s+)?"
        rf"(?:not\s+(?:measured|reported|recorded|sampled|included|available|collected|observed|present)|"
        rf"absent|unavailable|missing)\b"
    )
    for match in re.finditer(
        TOKEN_LEFT_BOUNDARY + re.escape(term) + TOKEN_RIGHT_BOUNDARY, normalized
    ):
        prefix = normalized[max(0, match.start() - 100) : match.start()]
        suffix = normalized[match.end() : match.end() + 120]
        if (
            _is_negated_prefix(prefix)
            or NEGATION_SUFFIX_RE.search(suffix)
            or negated_suffix_re.search(suffix)
        ):
            continue
        list_match = negated_list_re.search(prefix)
        if list_match is not None and not DOUBLE_NEGATION_PREFIX_RE.search(
            prefix[: list_match.start()]
        ):
            continue
        adj_match = negated_adj_re.search(prefix)
        if adj_match is not None and not DOUBLE_NEGATION_PREFIX_RE.search(
            prefix[: adj_match.start()]
        ):
            continue
        return True
    return False


def _wave4_canonical_atlas_ids(
    anchor: dict[str, Any], governance: dict[str, Any] | None = None
) -> tuple[str, ...]:
    """Return deduplicated lowercased canonical Wave 4 atlas_ids for one anchor."""
    seen: set[str] = set()
    ids: list[str] = []

    def _add(raw_id: Any) -> None:
        if isinstance(raw_id, str):
            aid = raw_id.strip().lower()
            if aid and aid not in seen:
                seen.add(aid)
                ids.append(aid)

    for aid in anchor.get("atlas_ids", ()):
        _add(aid)
    if isinstance(governance, dict):
        fam = governance.get("families", {}).get(anchor.get("family_id", ""))
        if isinstance(fam, dict):
            for aid in fam.get("atlas_ids", ()):
                _add(aid)
    return tuple(ids)


def _wave4_generic_tokens(
    anchor: dict[str, Any], canonical_ids: tuple[str, ...] = ()
) -> tuple[str, ...]:
    """Return deduplicated lowercased generic match_tokens excluding canonical atlas_ids."""
    seen: set[str] = set(canonical_ids)
    tokens: list[str] = []
    for raw_tok in anchor.get("match_tokens", ()):
        if isinstance(raw_tok, str):
            tok = raw_tok.strip().lower()
            if tok and tok not in seen:
                seen.add(tok)
                tokens.append(tok)
    return tuple(tokens)


def _match_keyword_implemented_channel(
    record: dict[str, Any], governance: dict[str, Any] | None = None
) -> str | None:
    prose_fields = _keyword_prose_fields(record)
    if not prose_fields:
        return None
    canonical_by_channel: dict[str, tuple[str, ...]] = {}
    for ch_key, anchor in WAVE4_ANCHORS.items():
        canonical_ids = _wave4_canonical_atlas_ids(anchor, governance)
        canonical_by_channel[ch_key] = canonical_ids
        if any(
            _token_present_unnegated(field_text, aid)
            for field_text in prose_fields
            for aid in canonical_ids
        ):
            return ch_key
    for ch_key, anchor in WAVE4_ANCHORS.items():
        generic_tokens = _wave4_generic_tokens(anchor, canonical_by_channel[ch_key])
        if any(
            _token_present_unnegated(field_text, tok)
            for field_text in prose_fields
            for tok in generic_tokens
        ):
            return ch_key
        qualified = anchor.get("qualified_tokens")
        if qualified:
            base_tokens, required_terms = qualified
            has_base = any(
                _token_present_unnegated(field_text, tok)
                for field_text in prose_fields
                for tok in base_tokens
            )
            has_term = any(
                _qualified_term_present_unnegated(field_text, term, required_terms)
                for field_text in prose_fields
                for term in required_terms
            )
            if has_base and has_term:
                return ch_key
    return None


def _parse_url_host_path(url: str) -> tuple[str, str]:
    """Parse and strictly validate a URL, returning normalized (hostname, path) or ('', '')."""
    raw = (url or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        return "", ""
    if raw.startswith("//"):
        candidate = f"https:{raw}"
    elif "://" in raw:
        candidate = raw
    else:
        candidate = f"https://{raw}"
    try:
        parsed = urlparse(candidate)
        if parsed.scheme.lower() not in {"http", "https", "ftp"}:
            return "", ""
        netloc_hostport = parsed.netloc.rsplit("@", 1)[-1]
        if netloc_hostport.endswith(":"):
            return "", ""
        port = parsed.port
        if port is not None and not (1 <= port <= 65535):
            return "", ""
        hostname = parsed.hostname
    except ValueError:
        return "", ""
    if not hostname:
        return "", ""
    host = hostname.lower()
    if len(host) > 253 or "." not in host or not HOSTNAME_RE.fullmatch(host):
        return "", ""
    labels = host.split(".")
    if any(
        not (1 <= len(label) <= 63) or label.startswith("-") or label.endswith("-")
        for label in labels
    ):
        return "", ""
    raw_path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if not raw_path.startswith("/"):
        raw_path = f"/{raw_path}"
    norm_path = posixpath.normpath(raw_path)
    if norm_path.startswith("//"):
        norm_path = "/" + norm_path.lstrip("/")
    if not norm_path.startswith("/"):
        norm_path = f"/{norm_path}"
    return host, norm_path.lower()


def _extract_hostname(url: str) -> str:
    host, _ = _parse_url_host_path(url)
    return host


def _match_endpoint_url(rec_host: str, rec_path: str, token: str) -> bool:
    """Match a parsed normalized (hostname, path) against a host-scoped endpoint exclusion token."""
    if not rec_host:
        return False
    tok_host, tok_path = _parse_url_host_path(token)
    if not tok_host:
        return False
    if rec_host != tok_host and not rec_host.endswith(f".{tok_host}"):
        return False
    if tok_path == "/":
        return True
    prefix = tok_path.rstrip("/")
    return rec_path == prefix or rec_path.startswith(f"{prefix}/")


def _token_boundary_present(text: str, token: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(token)}(?![a-z0-9])", text))


def _hold_hosts(hold_id: str, hold: dict[str, Any]) -> set[str]:
    hosts: set[str] = set(HOLD_ENDPOINT_HOSTS.get(hold_id, ()))
    url_host = _extract_hostname(str(hold.get("url") or ""))
    if url_host:
        hosts.add(url_host)
    declared_hosts = hold.get("endpoint_hosts")
    if isinstance(declared_hosts, list):
        for entry in declared_hosts:
            if isinstance(entry, str):
                h = _extract_hostname(entry)
                if h:
                    hosts.add(h)
    return hosts


def _match_hold(record: dict[str, Any], governance: dict[str, Any]) -> str | None:
    holds = governance.get("holds", {})
    rec_host = _extract_hostname(_str_field(record, "url"))
    identity_fields = [
        _normalize_prose_text(_str_field(record, field)).lower()
        for field in HOLD_IDENTITY_FIELDS
        if _str_field(record, field)
    ]

    for hold_id, hold in holds.items():
        if rec_host:
            for host in _hold_hosts(hold_id, hold):
                if rec_host == host or rec_host.endswith(f".{host}"):
                    return hold_id
        identifiers = HOLD_PUBLISHER_IDENTIFIERS.get(hold_id, (hold_id.lower(),))
        for field_text in identity_fields:
            if any(_token_boundary_present(field_text, ident) for ident in identifiers):
                return hold_id
    return None


def _is_endpoint_token(token: str) -> bool:
    return "/" in token or "." in token


def _is_negated_prefix(prefix: str) -> bool:
    match = IMMEDIATE_NEGATION_PREFIX_RE.search(prefix)
    if match is None:
        return False
    before = prefix[: match.start()]
    if DOUBLE_NEGATION_PREFIX_RE.search(before):
        return False
    return True


def _token_present_unnegated(field_text: str, token: str) -> bool:
    """Return True if token occurs in field_text without immediate same-field negation."""
    normalized = _normalize_prose_text(field_text)
    for match in re.finditer(
        TOKEN_LEFT_BOUNDARY + re.escape(token) + TOKEN_RIGHT_BOUNDARY, normalized
    ):
        prefix = normalized[max(0, match.start() - 100) : match.start()]
        suffix = normalized[match.end() : match.end() + 40]
        if _is_negated_prefix(prefix) or NEGATION_SUFFIX_RE.search(suffix):
            continue
        return True
    return False


def _match_exclusion(
    record: dict[str, Any],
    governance: dict[str, Any],
    *,
    allow_phrase_match: bool = True,
) -> str | None:
    excluded = governance.get("excluded", {})
    rec_id = _str_field(record, "id").casefold()
    rec_host, rec_path = _parse_url_host_path(_str_field(record, "url"))
    prose_fields = [
        _normalize_prose_text(_str_field(record, field)).lower()
        for field in PROSE_FIELDS
        if _str_field(record, field)
    ]

    for excl_id in excluded:
        excl_key = excl_id.casefold()
        tokens = EXCLUSION_MATCHERS.get(excl_id, (excl_key,))
        if rec_id and excl_key == rec_id:
            return excl_id
        if rec_host:
            for tok in tokens:
                if _is_endpoint_token(tok) and _match_endpoint_url(
                    rec_host, rec_path, tok
                ):
                    return excl_id
        if allow_phrase_match:
            req_ctx = EXCLUSION_REQUIRED_CONTEXT.get(excl_id)
            if req_ctx and not any(
                _token_present_unnegated(field_text, ctx)
                for field_text in prose_fields
                for ctx in req_ctx
            ):
                continue
            for tok in tokens:
                if tok == excl_key or _is_endpoint_token(tok):
                    continue
                if any(
                    _token_present_unnegated(field_text, tok)
                    for field_text in prose_fields
                ):
                    return excl_id
    return None


def _channel_provider_commercial_ok(
    channel_key: str, governance: dict[str, Any]
) -> bool:
    """Return True only when channel and its active provider exist with commercial_ok=True."""
    ch = governance.get("channels", {}).get(channel_key)
    if not isinstance(ch, dict):
        return False
    prov_id = ch.get("commercial_provider") or ch.get("provider")
    if not isinstance(prov_id, str) or not validate_catalog.PROVIDER_ID_RE.fullmatch(
        prov_id
    ):
        return False
    prov = governance.get("providers", {}).get(prov_id)
    if not isinstance(prov, dict):
        return False
    return validate_catalog.provider_is_commercial_ok(prov)


def _readiness_provider_commercial_ok(
    family: dict[str, Any], governance: dict[str, Any]
) -> bool:
    """Require a readiness family's declared provider to exist in providers.toml with commercial_ok=True."""
    prov_id = family.get("provider")
    if prov_id is None or prov_id == "":
        return True
    if not isinstance(prov_id, str) or not validate_catalog.PROVIDER_ID_RE.fullmatch(
        prov_id
    ):
        return False
    providers = governance.get("providers", {})
    prov = providers.get(prov_id)
    if not isinstance(prov, dict):
        return False
    return validate_catalog.provider_is_commercial_ok(prov)


def _implemented_readiness_commercial_ok(
    channel_key: str, record: dict[str, Any], governance: dict[str, Any]
) -> bool:
    """Return True only when every tracked implemented readiness family for the channel
    sets commercial_ok=True and (when present in providers.toml) references a commercial_ok provider.
    """
    families = governance.get("families", {})
    matched_ids: set[str] = set()
    matched_fams: list[dict[str, Any]] = []

    def _add_fam(fam_id: str | None, fam: Any) -> None:
        if not isinstance(fam, dict) or fam.get("status") != "implemented":
            return
        dedup_key = fam_id if fam_id is not None else str(fam.get("id", id(fam)))
        if dedup_key not in matched_ids:
            matched_ids.add(dedup_key)
            matched_fams.append(fam)

    ch_to_fams = governance.get("channel_to_implemented_families", {})
    for fid in ch_to_fams.get(channel_key, ()):
        _add_fam(fid, families.get(fid))

    for fid, fam in families.items():
        if isinstance(fam, dict) and fam.get("channel") == channel_key:
            _add_fam(fid, fam)

    aid_to_fam = governance.get("atlas_id_to_implemented_family", {})
    for candidate_key in ("atlas_id", "id"):
        val = _str_field(record, candidate_key).casefold()
        if val and val in aid_to_fam:
            fid = aid_to_fam[val]
            _add_fam(fid, families.get(fid))

    if matched_fams:
        return all(
            f.get("commercial_ok") is True
            and _readiness_provider_commercial_ok(f, governance)
            for f in matched_fams
        )
    return True


def _decision(
    rec_id: str,
    *,
    status: str,
    grade: str,
    commercial_ok: bool,
    reasons: list[str],
    matched_channel: str | None = None,
    matched_family: str | None = None,
    matched_hold: str | None = None,
    matched_exclusion: str | None = None,
) -> dict[str, Any]:
    return {
        "id": rec_id,
        "status": status,
        "grade": grade,
        "commercial_ok": commercial_ok,
        "matched_channel": matched_channel,
        "matched_family": matched_family,
        "matched_hold": matched_hold,
        "matched_exclusion": matched_exclusion,
        "reasons": reasons,
    }


def triage_record(record: dict[str, Any], governance: dict[str, Any]) -> dict[str, Any]:
    """Classify one Global Data Atlas record into a deterministic readiness decision.

    Precedence:
      1. Active publisher holds (manifest/atlas/source_holds.toml)
      2. Documented exclusions (manifest/atlas/excluded.toml), skipping phrase false-positives
         on exact implemented atlas_ids and negated measurement notes
      3. Conflicting id vs atlas_id governance entries (fail closed)
      4. Blocked readiness entries (manifest/atlas/readiness.toml)
      5. Queued readiness entries (manifest/atlas/readiness.toml)
      6. Explicit non-commercial license or commercial_ok=false flags
      7. Implemented channels (exact atlas_ids; keyword anchors only when record license is commercial_ok)
      8. General license, time-axis, URL, and API-key triage
    """
    rec_id = _str_field(record, "id") or _str_field(record, "atlas_id")

    matched_hold = _match_hold(record, governance)
    if matched_hold is not None:
        hold = governance["holds"][matched_hold]
        return _decision(
            rec_id,
            status="held",
            grade="HOLD",
            commercial_ok=False,
            matched_hold=matched_hold,
            reasons=[f"publisher_hold:{hold['status']}"],
        )

    id_norm = _str_field(record, "id").casefold()
    atlas_id_norm = _str_field(record, "atlas_id").casefold()
    id_target = _resolve_governance_target(id_norm, governance)
    atlas_id_target = _resolve_governance_target(atlas_id_norm, governance)
    has_governance_conflict = (
        id_target is not None
        and atlas_id_target is not None
        and id_target != atlas_id_target
    )

    resolved_target = (
        None if has_governance_conflict else (atlas_id_target or id_target)
    )
    resolved_ident = atlas_id_norm if atlas_id_target is not None else id_norm
    exact_channel = (
        resolved_target[1]
        if resolved_target is not None and resolved_target[0] == "implemented"
        else None
    )

    matched_excl = _match_exclusion(
        record, governance, allow_phrase_match=(exact_channel is None)
    )
    if matched_excl is not None:
        excl = governance["excluded"][matched_excl]
        return _decision(
            rec_id,
            status="excluded",
            grade="EXCLUDED",
            commercial_ok=False,
            matched_exclusion=matched_excl,
            reasons=[f"excluded:{excl['category']}"],
        )

    if has_governance_conflict:
        assert id_target is not None and atlas_id_target is not None
        return _decision(
            rec_id,
            status="rejected",
            grade="R3",
            commercial_ok=False,
            reasons=[
                "conflicting_governance_ids",
                f"id:{id_target[0]}:{id_target[1]}",
                f"atlas_id:{atlas_id_target[0]}:{atlas_id_target[1]}",
            ],
        )

    explicit_comm = parse_bool(record.get("commercial_ok"))
    raw_license = _str_field(record, "license")
    lic_ok, lic_class = classify_license(raw_license)
    has_rejected_license = bool(raw_license and not lic_ok)
    explicit_non_comm = (explicit_comm is False) or has_rejected_license

    if explicit_comm is False:
        record_comm_ok = False
        lic_code = "explicit_non_commercial"
    elif has_rejected_license:
        record_comm_ok = False
        lic_code = lic_class
    else:
        record_comm_ok = lic_ok
        lic_code = lic_class

    if resolved_target is not None and resolved_target[0] == "blocked":
        matched_blocked = governance.get("atlas_id_to_blocked", {}).get(
            resolved_ident
        ) or governance.get("families", {}).get(resolved_target[1])
        fam_id = (
            matched_blocked["id"]
            if isinstance(matched_blocked, dict) and matched_blocked.get("id")
            else resolved_target[1]
        )
        reasons = [f"blocked_readiness:{fam_id}"]
        if explicit_non_comm:
            reasons.append(lic_code)
        return _decision(
            rec_id,
            status="blocked",
            grade="R3",
            commercial_ok=False,
            matched_family=fam_id,
            reasons=reasons,
        )

    if resolved_target is not None and resolved_target[0] == "queued":
        matched_queued = governance.get("atlas_id_to_queued", {}).get(
            resolved_ident
        ) or governance.get("families", {}).get(resolved_target[1])
        assert isinstance(matched_queued, dict)
        fam_comm_ok = matched_queued.get("commercial_ok") is True
        prov_comm_ok = _readiness_provider_commercial_ok(matched_queued, governance)
        comm_ok = fam_comm_ok and prov_comm_ok and not explicit_non_comm
        reasons = [f"queued_readiness:{matched_queued['id']}"]
        if not fam_comm_ok:
            reasons.append("readiness_non_commercial")
        if not prov_comm_ok:
            reasons.append("provider_not_commercial_ok")
        if explicit_non_comm:
            reasons.append(lic_code)
        grade = "R3" if explicit_non_comm else str(matched_queued.get("grade", "R2"))
        return _decision(
            rec_id,
            status="queued",
            grade=grade,
            commercial_ok=comm_ok,
            matched_family=matched_queued["id"],
            reasons=reasons,
        )

    if explicit_non_comm:
        return _decision(
            rec_id,
            status="non_commercial",
            grade="R3",
            commercial_ok=False,
            reasons=[lic_code],
        )

    if exact_channel is not None:
        prov_comm_ok = _channel_provider_commercial_ok(exact_channel, governance)
        readiness_comm_ok = _implemented_readiness_commercial_ok(
            exact_channel, record, governance
        )
        comm_ok = prov_comm_ok and readiness_comm_ok
        reasons = [f"implemented_channel:{exact_channel}"]
        if not prov_comm_ok:
            reasons.append("provider_not_commercial_ok")
        if not readiness_comm_ok:
            reasons.append("readiness_non_commercial")
        return _decision(
            rec_id,
            status="implemented",
            grade="R1",
            commercial_ok=comm_ok,
            matched_channel=exact_channel,
            reasons=reasons,
        )

    has_time_axis = _has_time_axis(record)
    if record_comm_ok and has_time_axis:
        keyword_channel = _match_keyword_implemented_channel(record, governance)
        if keyword_channel is not None:
            prov_comm_ok = _channel_provider_commercial_ok(keyword_channel, governance)
            readiness_comm_ok = _implemented_readiness_commercial_ok(
                keyword_channel, record, governance
            )
            comm_ok = prov_comm_ok and readiness_comm_ok and record_comm_ok
            reasons = [f"implemented_channel:{keyword_channel}"]
            if not prov_comm_ok:
                reasons.append("provider_not_commercial_ok")
            if not readiness_comm_ok:
                reasons.append("readiness_non_commercial")
            return _decision(
                rec_id,
                status="implemented",
                grade="R1",
                commercial_ok=comm_ok,
                matched_channel=keyword_channel,
                reasons=reasons,
            )

    reasons = [lic_code]

    if not record_comm_ok:
        return _decision(
            rec_id,
            status="non_commercial",
            grade="R3",
            commercial_ok=False,
            reasons=reasons,
        )

    if not has_time_axis:
        reasons.append("no_time_axis")
        return _decision(
            rec_id,
            status="rejected",
            grade="R3",
            commercial_ok=True,
            reasons=reasons,
        )

    has_url = bool(_extract_hostname(_str_field(record, "url")))
    requires_key = parse_bool(record.get("requires_key")) is True
    if has_url and not requires_key:
        reasons.append("direct_open_series")
        return _decision(
            rec_id,
            status="ready_r1",
            grade="R1",
            commercial_ok=True,
            reasons=reasons,
        )

    if requires_key:
        reasons.append("requires_api_key")
    if not has_url:
        reasons.append("missing_direct_url")
    return _decision(
        rec_id,
        status="candidate_r2",
        grade="R2",
        commercial_ok=True,
        reasons=reasons,
    )


def triage_catalog(
    records: list[dict[str, Any]],
    governance: dict[str, Any],
    *,
    include_items: bool = True,
) -> dict[str, Any]:
    """Run triage across a full Global Data Atlas record list (scales to 10,513+ records)."""
    by_status: Counter[str] = Counter()
    by_grade: Counter[str] = Counter()
    holds_hit: Counter[str] = Counter()
    exclusions_hit: Counter[str] = Counter()
    channels_hit: Counter[str] = Counter()
    queued_hit: Counter[str] = Counter()
    blocked_hit: Counter[str] = Counter()
    commercial_safe = 0
    items: list[dict[str, Any]] = []

    for rec in records:
        result = triage_record(rec, governance)
        by_status[result["status"]] += 1
        by_grade[result["grade"]] += 1
        if result["commercial_ok"]:
            commercial_safe += 1
        if result["matched_hold"]:
            holds_hit[result["matched_hold"]] += 1
        if result["matched_exclusion"]:
            exclusions_hit[result["matched_exclusion"]] += 1
        if result["matched_channel"]:
            channels_hit[result["matched_channel"]] += 1
        if result["matched_family"]:
            if result["status"] == "blocked":
                blocked_hit[result["matched_family"]] += 1
            else:
                queued_hit[result["matched_family"]] += 1
        if include_items:
            items.append(result)

    return {
        "atlas_reference_size": ATLAS_TOTAL_RECORDS,
        "total_records": len(records),
        "commercial_safe_count": commercial_safe,
        "counts_by_status": dict(sorted(by_status.items())),
        "counts_by_grade": dict(sorted(by_grade.items())),
        "holds_triggered": dict(sorted(holds_hit.items())),
        "exclusions_triggered": dict(sorted(exclusions_hit.items())),
        "implemented_channels_matched": dict(sorted(channels_hit.items())),
        "queued_families_matched": dict(sorted(queued_hit.items())),
        "blocked_families_matched": dict(sorted(blocked_hit.items())),
        "items": items,
    }


def load_atlas_records(path: Path) -> list[dict[str, Any]]:
    """Load atlas records from JSON, JSONL/NDJSON, or CSV files."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        records: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                rec: dict[str, Any] = dict(row)
                for field in BOOL_FIELDS:
                    if field in rec:
                        val = rec[field]
                        if val is None or not str(val).strip():
                            rec.pop(field, None)
                        else:
                            parsed_bool = parse_bool(val)
                            if parsed_bool is not None:
                                rec[field] = parsed_bool
                records.append(rec)
        return records
    raw = path.read_text(encoding="utf-8-sig")
    if suffix in {".jsonl", ".ndjson"}:
        return [json.loads(line) for line in raw.splitlines() if line.strip()]
    parsed = json.loads(raw)
    if isinstance(parsed, list):
        return parsed
    if isinstance(parsed, dict) and isinstance(parsed.get("records"), list):
        return parsed["records"]
    raise ValueError(f"Unsupported atlas JSON structure in {path}")


def verify_wave4_anchors(manifest_dir: Path | None = None) -> list[str]:
    """Validate atlas governance manifests and verify all 10 Wave 4 ('Planetary Pulse') anchors."""
    mdir = DEFAULT_MANIFEST if manifest_dir is None else Path(manifest_dir)
    raw = _load_raw_governance(mdir)
    schema_errors = _validate_governance_schema(raw)
    if schema_errors:
        return schema_errors

    gov = _build_governance(raw)
    channels = gov["channels"]
    providers = gov["providers"]
    families = gov["families"]
    effective_comm = validate_catalog.effective_channel_commercial_map(
        {
            "providers": raw["providers"],
            "channels": raw["channels"],
        },
        raw["atlas"],
    )
    errors: list[str] = []

    if len(WAVE4_ANCHORS) != 10:
        errors.append(f"Expected 10 Wave 4 anchors, found {len(WAVE4_ANCHORS)}")

    for key, anchor in WAVE4_ANCHORS.items():
        if anchor.get("commercial_ok") is not True:
            errors.append(f"Wave 4 anchor {key} must require commercial_ok=true")
        ch = channels.get(key)
        if ch is None:
            errors.append(f"Wave 4 anchor channel missing from manifest: {key}")
            continue
        if ch.get("domain") != anchor["domain"]:
            errors.append(f"Wave 4 channel {key} domain mismatch: {ch.get('domain')}")
        if ch.get("provider") != anchor["provider"]:
            errors.append(f"Wave 4 channel {key} provider mismatch: {ch.get('provider')}")
        if ch.get("source") != "archive" or ch.get("cadence") != "static_archive":
            errors.append(f"Wave 4 channel {key} must be archive/static_archive")
        if ch.get("requires_key") is not False:
            errors.append(f"Wave 4 channel {key} must have requires_key=false")
        prov = providers.get(ch.get("commercial_provider") or ch.get("provider", ""), {})
        if not validate_catalog.provider_is_commercial_ok(prov):
            errors.append(f"Wave 4 channel {key} provider is not commercial_ok")
        if effective_comm.get(key) is not True:
            errors.append(
                f"Wave 4 channel {key} is not effectively commercial_ok "
                "(channel provider or implemented readiness family restricts commercial use)"
            )
        for meta_field in ("measurement_note", "reference_period", "source_edition"):
            if not str(ch.get(meta_field, "")).strip():
                errors.append(f"Wave 4 channel {key} missing {meta_field}")
        expected_ids = list(anchor["atlas_ids"])
        ch_ids = ch.get("atlas_ids")
        if not ch_ids:
            errors.append(f"Wave 4 channel {key} missing atlas_ids")
        elif list(ch_ids) != expected_ids:
            errors.append(
                f"Wave 4 channel {key} atlas_ids mismatch: expected {expected_ids}, got {list(ch_ids)}"
            )
        fam = families.get(anchor["family_id"])
        if fam is None or fam.get("status") != "implemented" or fam.get("channel") != key:
            errors.append(
                f"Wave 4 readiness entry {anchor['family_id']} missing or not implemented for {key}"
            )
            continue
        if fam.get("commercial_ok") is not True:
            errors.append(
                f"Wave 4 readiness entry {anchor['family_id']} must have commercial_ok=true"
            )
        if fam.get("domain") != anchor["domain"]:
            errors.append(
                f"Wave 4 readiness entry {anchor['family_id']} domain mismatch: {fam.get('domain')}"
            )
        if fam.get("provider") != anchor["provider"]:
            errors.append(
                f"Wave 4 readiness entry {anchor['family_id']} provider mismatch: {fam.get('provider')}"
            )
        if fam.get("grade") != anchor["grade"]:
            errors.append(
                f"Wave 4 readiness entry {anchor['family_id']} grade mismatch: {fam.get('grade')}"
            )
        fam_ids = fam.get("atlas_ids")
        if list(fam_ids or []) != expected_ids:
            errors.append(
                f"Wave 4 readiness entry {anchor['family_id']} atlas_ids mismatch: "
                f"expected {expected_ids}, got {list(fam_ids or [])}"
            )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Triage Global Data Atlas records against WorldData manifests and Wave 4 anchors."
    )
    parser.add_argument(
        "--manifest-dir",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="Path to WorldData manifest directory",
    )
    parser.add_argument(
        "--atlas",
        type=Path,
        default=None,
        help="Optional JSON/JSONL/CSV Global Data Atlas snapshot to triage",
    )
    parser.add_argument(
        "--verify-anchors",
        action="store_true",
        help="Verify all 10 Wave 4 ('Planetary Pulse') anchors against manifest files",
    )
    parser.add_argument(
        "--only",
        choices=(
            "implemented",
            "queued",
            "blocked",
            "held",
            "excluded",
            "ready_r1",
            "candidate_r2",
            "non_commercial",
            "rejected",
        ),
        default=None,
        help="Filter emitted items to a single triage status",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output",
    )
    args = parser.parse_args(argv)

    try:
        anchor_errors = verify_wave4_anchors(args.manifest_dir)
    except (OSError, tomllib.TOMLDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if anchor_errors:
        for err in anchor_errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    try:
        gov = load_governance(args.manifest_dir)
    except (OSError, tomllib.TOMLDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if args.atlas is None:
        summary = {
            "atlas_reference_size": ATLAS_TOTAL_RECORDS,
            "wave4_anchors": sorted(WAVE4_ANCHORS.keys()),
            "wave4_anchors_verified": len(WAVE4_ANCHORS),
            "total_channels": len(gov["channels"]),
            "active_holds": sorted(gov["holds"].keys()),
            "excluded_count": len(gov["excluded"]),
        }
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            print(
                f"Verified {summary['wave4_anchors_verified']} Wave 4 anchors "
                f"across {summary['total_channels']} channels "
                f"({len(summary['active_holds'])} holds, {summary['excluded_count']} exclusions)."
            )
        return 0

    records = load_atlas_records(args.atlas)
    report = triage_catalog(records, gov, include_items=True)
    if args.only:
        report["items"] = [it for it in report["items"] if it["status"] == args.only]

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(
            f"Triaged {report['total_records']} records "
            f"(reference atlas: {report['atlas_reference_size']}): "
            f"{report['commercial_safe_count']} commercial_ok | "
            f"statuses={report['counts_by_status']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
