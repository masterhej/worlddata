# WorldData research index

The 2026-12-31 snapshot credits the WorldData contributors to
[issue 1](https://github.com/kuzkicom/worlddata/issues/1) for 8,404 measurement
concepts and [issue 2](https://github.com/kuzkicom/worlddata/issues/2) for
380 feed leads. This offline finding aid has no effect on the production
catalog, provider approvals or atlas readiness totals.

## Search from the repository root

```sh
python3 tools/research.py search euro_exchange
python3 tools/research.py search reef_heat
python3 tools/research.py search --issue 1 "tax-to-GDP"
python3 tools/research.py search --issue 2 --id 74 --tier open
```

Each JSON line gives the issue, issue-local ID, title, exact upstream post
URL and post update time. The last command finds the Treasury Fiscal Data
API in [this comment](https://github.com/kuzkicom/worlddata/issues/2#issuecomment-8181767021).
Filters combine. Text matches a case-insensitive substring of the title,
endpoint host, license reference URL or channel key. Omit filters to list all.

Feed `claimed_tier` values are `open`, `non_commercial_free_api`,
`commercial_api_plan`, `mixed` and `unclear`. Mixed sources stay mixed.
Unknown or qualified open claims go to unclear. A license link records where
the issue points, even when the author could not confirm the terms. Every
claim is unverified. Review primary publisher terms, attribution and dataset
restrictions independently before reuse. The index grants no permission and
never promotes a feed.

## Channel cross-references

The CLI adds these hints by issue and ID. `related_channel` indicates related
scope, possibly with different sources, units or measures. A
`matching_feed_channel` uses the named source only within the scope shown.
These hints add no live integrations and leave all tier claims unverified.

| Channel | Related issue 1 concepts | Issue 2 source and scope |
| --- | --- | --- |
| `cultural_work` | 37 | |
| `tax_receipts` | 41, 402 | |
| `material_cycles` | 47 | |
| `income_finance` | 89 | |
| `ocean_heat` | 127 | |
| `fiscal_balance` | 144 | |
| `income_shares` | 162, 269 | |
| `renewable_shares` | 180 | |
| `age_dependency` | 197, 1674 | |
| `international_tourism` | 200, 492 | |
| `consumer_prices` | 291 | |
| `price_levels` | 310, 457 | |
| `grid_week` | 470 | 59 · SMARD archived German generation at 15-minute intervals |
| `gender_parity` | 635 | |
| `euro_exchange` | 1319 | 72 · ECB archived monthly exchange rates and indices |
| `reef_heat` | 1356 | 49 · Related only. NOAA Coral Reef Watch regional station archives |
| `seismology` | 1903 | 38 · USGS HANS elevated volcanoes |
| `air_quality` | 1983 | |
| `potomac_gauges` | | 39 · NOAA NWPS archived Potomac gauge observations |
| `treasury_debt` | | 74 · US Treasury archived month-end debt observations |
| `daylight` | | 93 · GeoNames offline selection of city coordinates and time zones |
| `river_gauge` | | 154 · ČHMÚ hydrology for Czech river gauges |

The issue 2 entries in the table are feed matches except for 49. Its proposed
live global 5 km grid differs from the regional station archive, so both `reef_heat`
results use `related_channel`. Concept 1319 compares changes while the ECB
channel tracks monthly levels. Concepts 41 and 402 concern tax ratios and
composition. The channel uses Eurostat receipts as percentages of GDP.

## Reproduce and validate

Use Python 3 and the two private UTF-8 JSON arrays in `target/research/`.
Keep the raw exports out of version control. Each starts with the issue,
then all comments in creation order, including summaries. Preserve the
original body, HTML permalink and UTC timestamps. To collect a **new**
snapshot manually with GitHub CLI and network access, run the following
in a fresh export directory from the repository root. Live edits can
change the revision even if the number of items stays fixed.

```sh
python3 - <<'PY'
import json, subprocess
from pathlib import Path

out = Path("target/research")
out.mkdir(parents=True, exist_ok=True)
for n in (1, 2):
    api = f"repos/kuzkicom/worlddata/issues/{n}"
    issue = json.loads(subprocess.check_output(["gh", "api", api]))
    pages = json.loads(subprocess.check_output(
        ["gh", "api", "--paginate", "--slurp", api + "/comments?per_page=100"]))
    posts = [issue] + [comment for page in pages for comment in page]
    rows = [dict(body=p["body"], url=p["html_url"], created_at=p["created_at"],
                 updated_at=p["updated_at"]) for p in posts]
    with (out / f"issue{n}.json").open("x", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False)
PY
```

All remaining commands run offline with the standard library. The first
compares the supplied exports with the shipped bytes. The second replaces
the index after validating both exports. Tests and CI need only the index.

```sh
python3 tools/research.py build target/research --check
python3 tools/research.py build target/research --counts 8404 380
python3 -m unittest tools/test_research.py
```

`index.json.z` contains zlib level 9 compressed UTF-8 JSON keyed by issue
number. Each issue stores items, post count and the SHA-256 of its complete
export array serialized with sorted keys, compact separators and unescaped
Unicode. Only the fingerprint covers unindexed prose. The builder requires
consecutive IDs starting at 1 and exact totals. For an expansion, supply
both reviewed totals via `--counts`. Counts below `COUNTS` are rejected.
Review revisions and channel links, update `COUNTS` in the CLI and the
post counts and revision hashes in `tools/test_research.py`, then rerun
the byte check and tests.
