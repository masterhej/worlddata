"""Build the fifth annual WDI chunk (Health Spending & Age Dependency) from the pinned bulk release."""

import zlib
from pathlib import Path
from zipfile import ZipFile

from annual import AnnualArchive
from indicators import BULK, CREDIT, tables
from io_data import FIXTURES, OUT, get
from prices import (
    ATLAS_INDICATORS_MD,
    GROUPS as PRICE_GROUPS,
    check_no_duplicates,
    group_codes,
    parse_groups,
    prior_wdi_chunks as price_prior_chunks,
)

# A leading minus on a short code enables signed ranking colors. No
# substitution of zeros, interpolation or rebasing across survey vintages.
HEALTH_SPENDING_CAVEAT = (
    "WHO Global Health Expenditure Database via WDI (1990-2025). Per-capita spending "
    "compares current US dollars (market exchange rates) with current PPP international "
    "dollars; neither is inflation-adjusted and the two scales are not interchangeable. "
    "Domestic general government (GovShr), out-of-pocket (OOPShr), and domestic private "
    "(PrivShr) are shares of current health expenditure; out-of-pocket is a subset of "
    "domestic private spending and external financing is omitted, so shares must not be summed."
)
AGE_DEPENDENCY_CAVEAT = (
    "UN World Population Prospects via WDI (1990-2025). Young (ages <15) and old-age "
    "(ages 65+) dependency ratios are expressed per 100 working-age people (ages 15-64), "
    "not as shares of total population. Survival to age 65 (female and male) is a synthetic "
    "period life-table probability, not a cohort projection. Adolescent fertility measures "
    "annual births per 1,000 women ages 15-19."
)
GROUPS = f"""
@HEALTH_SPENDING USA
{HEALTH_SPENDING_CAVEAT}
SH.XPD.CHEX.PC.CD Health$ | Health spending per capita | US$/cap
SH.XPD.CHEX.PP.CD HlthPPP | Health spending per capita, PPP | PPP $/cap
SH.XPD.GHED.CH.ZS GovShr | Government health share | %
SH.XPD.OOPC.CH.ZS OOPShr | Out-of-pocket health share | %
SH.XPD.PVTD.CH.ZS PrivShr | Domestic private health share | %
@AGE_DEPENDENCY JPN
{AGE_DEPENDENCY_CAVEAT}
SP.POP.DPND.YG YngDep | Young dependency ratio | %
SP.POP.DPND.OL OldDep | Old-age dependency ratio | %
SP.DYN.TO65.FE.ZS Surv65F | Survival to age 65, female | %
SP.DYN.TO65.MA.ZS Surv65M | Survival to age 65, male | %
SP.ADO.TFRT AdolFrt | Adolescent fertility | /1k
"""


def parse_pulse_groups(spec=GROUPS):
    groups = parse_groups(spec)
    if len(groups) != 2:
        raise ValueError(f"Expected exactly 2 pulse WDI groups, got {len(groups)}")
    parsed = []
    for block in groups:
        header, caveat, *lines = block.splitlines()
        key, default = header.split()
        entries = []
        for line in lines:
            item, label, unit = line.split(" | ")
            code, short = item.split()
            is_signed = short.startswith("-")
            if is_signed:
                short = short[1:]
            if len(short) > 7:
                raise ValueError(f"Short label exceeds 7 characters: {short!r}")
            entries.append((code, short, is_signed, label, unit))
        parsed.append((key, default, caveat, entries))
    return parsed


def prior_wdi_chunks(docs_path=ATLAS_INDICATORS_MD):
    docs_codes, tourism_codes, indicator_codes = price_prior_chunks(docs_path)
    price_codes = group_codes(PRICE_GROUPS)
    return (docs_codes, tourism_codes, indicator_codes, price_codes)


def used_wdi_codes(docs_path=ATLAS_INDICATORS_MD):
    docs_codes, tourism_codes, indicator_codes, price_codes = prior_wdi_chunks(
        docs_path
    )
    return (
        set(docs_codes)
        | set(tourism_codes)
        | set(indicator_codes)
        | set(price_codes)
    )


def prior_flags_len(fixtures=FIXTURES):
    obs = Path(fixtures) / "observations"
    return (
        len(zlib.decompress((obs / "flags.z").read_bytes()))
        + len(zlib.decompress((obs / "indicators-flags.z").read_bytes()))
        + len(zlib.decompress((obs / "prices-flags.z").read_bytes()))
    )


def build(zip_path=None, out=None, docs_path=None, fixtures=None):
    groups = parse_pulse_groups()
    codes = [code for *_, entries in groups for code, *_ in entries]
    docs_file = ATLAS_INDICATORS_MD if docs_path is None else Path(docs_path)
    all_seen = set()
    for chunk in (*prior_wdi_chunks(docs_file), codes):
        check_no_duplicates(chunk, all_seen)
        all_seen.update(chunk)
    atlas = AnnualArchive.from_atlas()
    # Pulse WDI groups follow the FAO/tourism, supplemental indicator, and price blocks.
    atlas.base += prior_flags_len(FIXTURES if fixtures is None else fixtures)
    archive_path = (
        get("atlas-wdi-20261218.zip", BULK) if zip_path is None else Path(zip_path)
    )
    with ZipFile(archive_path) as archive:
        if archive.getinfo("WDICSV.csv").date_time[:3] != (2026, 12, 18):
            raise ValueError("WDI edition changed, check licensing and coverage")
        meta, rows = tables(archive, set(codes))
    docs = [
        "# Pulse World Development Indicators",
        "",
        "World Bank, December 2026 bulk edition, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Each map uses published annual values for 1990–2025 where available. Missing economy observations stay blank.",
        "",
    ]
    keys = []
    for key, default, caveat, entries in groups:
        keys.append(key)
        docs.extend([caveat, ""])
        links, fields, signed = [], [], set()
        for code, short, is_signed, label, unit in entries:
            if is_signed:
                signed.add(short)
            links.append("https://data.worldbank.org/indicator/" + code)
            fields.append((label, short, unit, rows[code]))
            docs.extend(
                [
                    f"## [{meta[code]['Indicator Name']}]({links[-1]})",
                    "",
                    f"`{code}` · {' '.join(meta[code]['Source'].split())}",
                    "",
                ]
            )
        atlas.add_group(
            key,
            default,
            provider="WDI",
            tag="World Bank / annual indicators",
            credit=CREDIT,
            caveat=caveat,
            links=links,
            tables=fields,
            signed=signed,
        )
    atlas.groups.extend(
        [
            "#[cfg(test)]",
            "const PULSE_WORLD_GROUPS: &[Group] = &[" + ", ".join(keys) + "];",
        ]
    )
    target = OUT if out is None else Path(out)
    atlas.write(target, "pulse-world", "pulse-world-flags")
    (target / "pulse-series.md").write_text(
        "\n".join(docs), encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    build()
