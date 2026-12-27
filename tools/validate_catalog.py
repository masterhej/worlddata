#!/usr/bin/env python3
"""Validate WorldData TOML manifests and emit deterministic catalog.json & DATA_NOTICE.md."""
from __future__ import annotations

import argparse
import json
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

    prov_ids = {p["id"] for p in data["providers"]}
    if len(prov_ids) != len(data["providers"]):
        errors.append("Duplicate provider id")
    for p in data["providers"]:
        if not p["license"].strip() or not p["attribution"].strip():
            errors.append(f"Provider {p['id']} missing license or attribution")
        if p.get("commercial_tier") not in VALID_COMMERCIAL_TIERS:
            errors.append(f"Provider {p['id']} invalid commercial_tier {p.get('commercial_tier')!r}")
        if not p.get("commercial_note", "").strip():
            errors.append(f"Provider {p['id']} missing commercial_note")
        if p["commercial_ok"] and p.get("commercial_tier") != "open":
            errors.append(f"Provider {p['id']} cannot be commercial_ok=true with tier {p.get('commercial_tier')}")

    prov_map = {p["id"]: p for p in data["providers"]}
    chan_keys: set[str] = set()
    chan_idents: set[str] = set()
    coll_members: Counter[str] = Counter()
    prov_members: Counter[str] = Counter()
    for ch in data["channels"]:
        key = ch["key"]
        if key in chan_keys:
            errors.append(f"Duplicate channel key {key}")
        chan_keys.add(key)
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
            elif not prov_map[cprov]["commercial_ok"]:
                errors.append(f"Channel {key} commercial_provider {cprov} must have commercial_ok=true")
            else:
                prov_members[cprov] += 1
        if not ch["collections"]:
            errors.append(f"Channel {key} has no collections")
        for cid in ch["collections"]:
            if cid not in coll_ids:
                errors.append(f"Channel {key} unknown collection {cid}")
            coll_members[cid] += 1

    for p in data["providers"]:
        if prov_members[p["id"]] < 1:
            errors.append(f"Provider {p['id']} is unused (0 channels reference it)")

    for c in data["collections"]:
        if c["lead"] not in chan_keys:
            errors.append(f"Collection {c['id']} unknown lead channel {c['lead']}")
        for pid in c["parents"]:
            if pid not in topic_ids:
                errors.append(f"Collection {c['id']} unknown parent topic {pid}")
        if len(c["parents"]) != len(set(c["parents"])):
            errors.append(f"Collection {c['id']} repeats a parent topic")
        if coll_members[c["id"]] < 1:
            errors.append(f"Collection {c['id']} has no member channels")

    return errors


def build_notice(data: dict) -> str:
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
        "`manifest/providers.toml` by `tools/validate_catalog.py`.\n",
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
    lines.append("")
    return "\n".join(lines)


def write_outputs(data: dict, strict: bool) -> bool:
    gen_dir = MANIFEST / "generated"
    gen_dir.mkdir(parents=True, exist_ok=True)
    json_path = gen_dir / "catalog.json"
    notice_path = ROOT / "DATA_NOTICE.md"

    json_text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    notice_text = build_notice(data)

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


def print_report(data: dict) -> None:
    by_dom = Counter(c["domain"] for c in data["channels"])
    by_src = Counter(c["source"] for c in data["channels"])
    by_tier = Counter(c["tier"] for c in data["channels"])
    prov_ok = {p["id"]: p["commercial_ok"] for p in data["providers"]}
    comm_ok = sum(
        1 for c in data["channels"]
        if prov_ok[c.get("commercial_provider") or c["provider"]]
    )
    print(f"WorldData Catalog v{data['schema_version']}: "
          f"{len(data['domains'])} domains, {len(data['topics'])} topics, "
          f"{len(data['collections'])} collections, {len(data['providers'])} providers, "
          f"{len(data['channels'])} channels ({comm_ok}/{len(data['channels'])} commercial_ok)")
    print("  Domains:", dict(by_dom))
    print("  Sources:", dict(by_src))
    print("  Tiers:  ", dict(by_tier))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true", help="Regenerate catalog.json and DATA_NOTICE.md")
    parser.add_argument("--strict", action="store_true", help="Fail if generated files are missing or stale")
    parser.add_argument("--report", action="store_true", help="Print domain/source/license summary")
    args = parser.parse_args()

    data = load_all(MANIFEST)
    errors = validate(data)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    if args.write or not args.strict:
        write_outputs(data, strict=False)
    elif not write_outputs(data, strict=True):
        return 1
    if args.report or not args.strict:
        print_report(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
