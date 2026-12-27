#!/usr/bin/env python3
"""App-independent scaffolder to add a new data source to WorldData."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def to_pascal(key: str) -> str:
    return "".join(part.capitalize() for part in key.split("_") if part)


def escape_toml(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )


def main() -> int:
    p = argparse.ArgumentParser(description="Add a new data source entry to WorldData manifests")
    p.add_argument("--key", required=True, help="Stable snake_case channel key (e.g. buoy_drift)")
    p.add_argument("--title", required=True, help="Display title (e.g. 'BUOY DRIFT')")
    p.add_argument("--short", required=True, help="Compact badge title (e.g. 'BUOYS')")
    p.add_argument("--domain", required=True, help="Primary domain id (operations, earth, space, economy, networks, systems, visuals)")
    p.add_argument("--collection", required=True, help="Primary collection id (from manifest/collections.toml)")
    p.add_argument("--source", default="feed", choices=["feed", "hybrid", "local", "archive", "visual", "reference"])
    p.add_argument("--tier", default="standard", choices=["flagship", "standard", "archive_deep", "utility"])
    p.add_argument("--rank", type=int, default=500, help="Editorial sort rank within domain/tier")
    p.add_argument("--cadence", default="hourly", choices=["realtime", "hourly", "daily", "periodic", "static_archive", "local_live"])
    p.add_argument("--mapped", action="store_true", help="Channel has geographic locations / map coordinates")
    p.add_argument("--requires-key", action="store_true", help="Channel requires an optional or mandatory API key")
    p.add_argument("--provider", required=True, help="Provider id from manifest/providers.toml")
    p.add_argument("--aliases", default="", help="Space-separated search keywords")
    p.add_argument("--description", required=True, help="Concise one-line description")
    args = p.parse_args()

    if not KEY_RE.match(args.key):
        print(f"ERROR: Invalid key {args.key!r} (must match ^[a-z][a-z0-9_]*$)", file=sys.stderr)
        return 1
    if args.rank < 1:
        print(f"ERROR: Rank must be >= 1 (got {args.rank})", file=sys.stderr)
        return 1

    chan_file = ROOT / "manifest/channels" / f"{args.domain}.toml"
    if not chan_file.exists():
        print(f"ERROR: Unknown domain file {chan_file}", file=sys.stderr)
        return 1

    original = chan_file.read_text(encoding="utf-8")
    ident = to_pascal(args.key)
    block = (
        f'\n[[channels]]\n'
        f'key = "{escape_toml(args.key)}"\n'
        f'rust_ident = "{escape_toml(ident)}"\n'
        f'title = "{escape_toml(args.title)}"\n'
        f'short = "{escape_toml(args.short)}"\n'
        f'domain = "{escape_toml(args.domain)}"\n'
        f'collections = ["{escape_toml(args.collection)}"]\n'
        f'source = "{escape_toml(args.source)}"\n'
        f'tier = "{escape_toml(args.tier)}"\n'
        f'rank = {args.rank}\n'
        f'cadence = "{escape_toml(args.cadence)}"\n'
        f'mapped = {"true" if args.mapped else "false"}\n'
        f'requires_key = {"true" if args.requires_key else "false"}\n'
        f'provider = "{escape_toml(args.provider)}"\n'
        f'aliases = "{escape_toml(args.aliases)}"\n'
        f'description = "{escape_toml(args.description)}"\n'
    )
    chan_file.write_text(original + block, encoding="utf-8")

    res = subprocess.run([sys.executable, str(ROOT / "tools/validate_catalog.py"), "--write", "--report"])
    if res.returncode != 0:
        chan_file.write_text(original, encoding="utf-8")
        print(f"Validation failed; rolled back {chan_file.relative_to(ROOT)} cleanly.", file=sys.stderr)
        return res.returncode
    print(f"Added channel '{args.key}' ({ident}) to {chan_file.relative_to(ROOT)} and refreshed catalog.json + DATA_NOTICE.md.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
