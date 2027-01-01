#!/usr/bin/env python3
"""Build and search the offline WorldData issue index."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zlib
from datetime import datetime
from pathlib import Path
from typing import Sequence
from urllib.parse import urlsplit

INDEX = Path(__file__).resolve().parents[1] / "manifest/research/index.json.z"
COUNTS = (8404, 380)
HEADINGS = {
    1: re.compile(r"^([0-9]+)\. +\*\*(.+?)\*\*", re.MULTILINE),
    2: re.compile(r"^\*\*#([0-9]+) (.+?)\*\*", re.MULTILINE),
}
TIERS = ("open", "non_commercial_free_api", "commercial_api_plan", "mixed", "unclear")
# Curated by (issue, ordinal). Keep these separate from the exported facts.
CHANNEL_HINTS = {
    "related_channel": {
        (1, 37): "cultural_work",
        (1, 41): "tax_receipts",
        (1, 47): "material_cycles",
        (1, 89): "income_finance",
        (1, 127): "ocean_heat",
        (1, 144): "fiscal_balance",
        (1, 162): "income_shares",
        (1, 180): "renewable_shares",
        (1, 197): "age_dependency",
        (1, 200): "international_tourism",
        (1, 269): "income_shares",
        (1, 291): "consumer_prices",
        (1, 310): "price_levels",
        (1, 402): "tax_receipts",
        (1, 457): "price_levels",
        (1, 470): "grid_week",
        (1, 492): "international_tourism",
        (1, 635): "gender_parity",
        (1, 1319): "euro_exchange",
        (1, 1356): "reef_heat",
        (1, 1674): "age_dependency",
        (1, 1903): "seismology",
        (1, 1983): "air_quality",
        (2, 49): "reef_heat",
    },
    "matching_feed_channel": {
        (2, 38): "seismology",
        (2, 39): "potomac_gauges",
        (2, 59): "grid_week",
        (2, 72): "euro_exchange",
        (2, 74): "treasury_debt",
        (2, 93): "daylight",
        (2, 154): "river_gauge",
    },
}
SEARCH_FIELDS = ("title", "endpoint_host", "license_url", *CHANNEL_HINTS)


def encode(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def claimed_tier(line: str) -> str:
    """Read only explicit claims. Never infer a tier from licensing text."""
    label, sep, rest = line.partition("|")
    label = label.strip()
    if re.match(r"^`?mixed\b", label, re.IGNORECASE):
        return "mixed"
    if label.startswith("`") and label.endswith("`"):
        label = label[1:-1]
    if label not in TIERS:
        return "unclear"
    if label == "open" and sep:
        # Even an exact label can have share-alike conditions in the next field.
        safety, more, attribution = rest.partition("|")
        if safety.strip() != "Safe for AGPL CyberCenter / commercial WorldCenter: Yes / Yes":
            return "unclear"
        if more and not attribution.strip().startswith("Attribution:"):
            return "unclear"
    return label


def feed_fields(block: str) -> dict:
    def field(name):
        values = re.findall(rf"^- {name}:(.*)$", block, re.MULTILINE)
        if len(values) != 1 or not values[0].strip():
            raise ValueError(f"expected one nonempty {name} field")
        return values[0].strip()

    def host(url):
        parsed = urlsplit(url)
        if (
            parsed.scheme not in ("http", "https")
            or not url.isprintable()
            or " " in url
            or not re.fullmatch(r"(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]+", parsed.netloc)
        ):
            raise ValueError("invalid feed reference")
        return parsed.hostname

    result = {
        "endpoint_host": host(field("Endpoint/docs")),
        "claimed_tier": claimed_tier(field("Tier")),
    }
    links = re.findall(r"https?://[^\s)]+", field("License"))
    if len(links) == 1:
        host(links[0])
        result["license_url"] = links[0]
    return result


def extract(issue: int, posts: list, expected: int) -> dict:
    if issue not in HEADINGS or expected < 1:
        raise ValueError("expected a known issue and a positive count")
    if not isinstance(posts, list) or not posts:
        raise ValueError(f"issue {issue} requires an array starting with the issue")
    root = f"https://github.com/kuzkicom/worlddata/issues/{issue}"
    fields = {"url", "body", "created_at", "updated_at"}
    seen = set()
    items = []
    for position, post in enumerate(posts):
        if (
            not isinstance(post, dict)
            or post.keys() != fields
            or not all(isinstance(v, str) and v.strip() for v in post.values())
        ):
            raise ValueError(f"invalid issue {issue} post {position}")
        url = post["url"]
        pattern = re.escape(root) + (r"#issuecomment-[1-9][0-9]*" if position else "")
        if url in seen or not re.fullmatch(pattern, url):
            raise ValueError(f"invalid or duplicate issue {issue} permalink at post {position}")
        seen.add(url)
        created, updated = post["created_at"], post["updated_at"]
        for stamp in (created, updated):
            if len(stamp) != 20:
                raise ValueError("expected UTC timestamp")
            datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
        if updated < created:
            raise ValueError(f"update predates creation for {url}")

        body = post["body"]
        headings = list(HEADINGS[issue].finditer(body))
        for i, match in enumerate(headings):
            ordinal = len(items) + 1
            if match[1] != str(ordinal):
                raise ValueError(f"expected item {ordinal} at {url}, found {match[1]}")
            title = match[2].strip()
            if not title or len(title) > 200 or not title.isprintable():
                raise ValueError(f"invalid title for item {ordinal} at {url}")
            item = {"id": ordinal, "title": title, "url": url, "updated_at": updated}
            if issue == 2:
                end = headings[i + 1].start() if i + 1 < len(headings) else len(body)
                item.update(feed_fields(body[match.end():end]))
            items.append(item)
    if len(items) != expected:
        raise ValueError(f"issue {issue} expected {expected} items, found {len(items)}")
    return {
        "revision_sha256": hashlib.sha256(encode(posts)).hexdigest(),
        "post_count": len(posts),
        "items": items,
    }


def build(directory: Path, counts: Sequence[int]) -> bytes:
    if len(counts) != 2 or any(n < minimum for n, minimum in zip(counts, COUNTS)):
        raise ValueError(f"expected at least {COUNTS[0]} concepts and {COUNTS[1]} feeds")
    index = {}
    for issue, expected in enumerate(counts, 1):
        raw = (directory / f"issue{issue}.json").read_text(encoding="utf-8")
        index[str(issue)] = extract(issue, json.loads(raw), expected)
    return zlib.compress(encode(index), 9)


def search(index: dict, text="", issue=None, ordinal=None, tier=None):
    query = text.casefold()
    for number, source in index.items():
        if issue is not None and int(number) != issue:
            continue
        for item in source["items"]:
            if ordinal is not None and item["id"] != ordinal:
                continue
            if tier and tier != item.get("claimed_tier"):
                continue
            row = {"issue": int(number), **item}
            key = (row["issue"], row["id"])
            for field, hints in CHANNEL_HINTS.items():
                if key in hints:
                    row[field] = hints[key]
            if any(query in row.get(k, "").casefold() for k in SEARCH_FIELDS):
                yield row


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("build", help="regenerate from issue1.json and issue2.json")
    make.add_argument("directory", type=Path)
    make.add_argument("--counts", type=int, nargs=2, default=COUNTS, metavar=("CONCEPTS", "FEEDS"))
    make.add_argument("--check", action="store_true", help="compare bytes without writing")
    find = sub.add_parser("search", help="print matching research metadata as JSON lines")
    find.add_argument("text", nargs="?", default="")
    find.add_argument("--issue", type=int, choices=(1, 2))
    find.add_argument("--id", type=int)
    find.add_argument("--tier", choices=TIERS, help="unverified feed claim")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            packed = build(args.directory, args.counts)
            if args.check:
                if packed != INDEX.read_bytes():
                    raise ValueError("index differs from supplied exports")
            else:
                INDEX.write_bytes(packed)
            for issue, source in json.loads(zlib.decompress(packed)).items():
                print(f"#{issue} {len(source['items'])} items  sha256 {source['revision_sha256']}")
        else:
            index = json.loads(zlib.decompress(INDEX.read_bytes()))
            for row in search(index, args.text, args.issue, args.id, args.tier):
                print(json.dumps(row, ensure_ascii=False))
    except (OSError, ValueError, zlib.error) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
