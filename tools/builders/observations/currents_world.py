"""Build the sixth annual WDI chunk (Gender Parity) from the pinned bulk release."""

import zlib
from pathlib import Path
from zipfile import ZipFile

from annual import AnnualArchive
from indicators import BULK, CREDIT, tables
from io_data import FIXTURES, OUT, get
from prices import (
    ATLAS_INDICATORS_MD,
    check_no_duplicates,
    group_codes,
    parse_groups,
)
from pulse_world import (
    GROUPS as PULSE_GROUPS,
    prior_flags_len as pulse_prior_flags_len,
    prior_wdi_chunks as pulse_prior_chunks,
)

# A leading minus on a short code enables signed ranking colors. No
# substitution of zeros, interpolation or rebasing across survey vintages.
GENDER_PARITY_CAVEAT = (
    "World Bank WDI (1990-2025). Female and male labor force participation rates "
    "(% of population ages 15+) and their female-to-male ratio (%) are modeled ILO "
    "estimates, distinct from administrative and survey schooling and parliamentary "
    "records. Primary and secondary school enrollment uses the UNESCO UIS Gender "
    "Parity Index (GPI), where GPI=1.0 is parity, values below 1.0 favor boys, and "
    "values above 1.0 favor girls. Women in national parliaments (% of seats in "
    "single or lower houses, IPU) reflects legislative representation rather than "
    "executive or local office."
)
GROUPS = f"""
@GENDER_PARITY SWE
{GENDER_PARITY_CAVEAT}
SL.TLF.CACT.FE.ZS FemLFP | Female labor participation | %
SL.TLF.CACT.MA.ZS MaleLFP | Male labor participation | %
SL.TLF.CACT.FM.ZS F/M LFP | Female-to-male labor ratio | %
SE.ENR.PRSC.FM.ZS SchlGPI | Primary & secondary school GPI | GPI
SG.GEN.PARL.ZS ParlWom | Women in national parliaments | %
"""


def parse_currents_groups(spec=GROUPS):
    groups = parse_groups(spec)
    if len(groups) != 1:
        raise ValueError(f"Expected exactly 1 currents WDI group, got {len(groups)}")
    parsed = []
    for block in groups:
        header, caveat, *lines = block.splitlines()
        key, default = header.split()
        entries = []
        for line in lines:
            item, label, unit = line.split(" | ")
            code, short = item.split(None, 1)
            short = short.strip()
            is_signed = short.startswith("-")
            if is_signed:
                short = short[1:]
            if len(short) > 7:
                raise ValueError(f"Short label exceeds 7 characters: {short!r}")
            entries.append((code, short, is_signed, label, unit))
        parsed.append((key, default, caveat, entries))
    return parsed


def prior_wdi_chunks(docs_path=ATLAS_INDICATORS_MD):
    docs_codes, tourism_codes, indicator_codes, price_codes = pulse_prior_chunks(
        docs_path
    )
    pulse_codes = group_codes(PULSE_GROUPS)
    return (
        docs_codes,
        tourism_codes,
        indicator_codes,
        price_codes,
        pulse_codes,
    )


def used_wdi_codes(docs_path=ATLAS_INDICATORS_MD):
    (
        docs_codes,
        tourism_codes,
        indicator_codes,
        price_codes,
        pulse_codes,
    ) = prior_wdi_chunks(docs_path)
    return (
        set(docs_codes)
        | set(tourism_codes)
        | set(indicator_codes)
        | set(price_codes)
        | set(pulse_codes)
    )


def prior_flags_len(fixtures=FIXTURES):
    obs = Path(fixtures) / "observations"
    return pulse_prior_flags_len(fixtures) + len(
        zlib.decompress((obs / "pulse-world-flags.z").read_bytes())
    )


def build(zip_path=None, out=None, docs_path=None, fixtures=None):
    groups = parse_currents_groups()
    codes = [code for *_, entries in groups for code, *_ in entries]
    docs_file = ATLAS_INDICATORS_MD if docs_path is None else Path(docs_path)
    all_seen = set()
    for chunk in (*prior_wdi_chunks(docs_file), codes):
        check_no_duplicates(chunk, all_seen)
        all_seen.update(chunk)
    atlas = AnnualArchive.from_atlas()
    # Currents WDI groups follow FAO/tourism, indicators, prices, and pulse blocks.
    atlas.base += prior_flags_len(FIXTURES if fixtures is None else fixtures)
    archive_path = (
        get("atlas-wdi-20261218.zip", BULK) if zip_path is None else Path(zip_path)
    )
    with ZipFile(archive_path) as archive:
        if archive.getinfo("WDICSV.csv").date_time[:3] != (2026, 12, 18):
            raise ValueError("WDI edition changed, check licensing and coverage")
        meta, rows = tables(archive, set(codes))
    docs = [
        "# Currents World Development Indicators",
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
            "const CURRENTS_WORLD_GROUPS: &[Group] = &[" + ", ".join(keys) + "];",
        ]
    )
    target = OUT if out is None else Path(out)
    atlas.write(target, "currents-world", "currents-world-flags")
    (target / "currents-series.md").write_text(
        "\n".join(docs), encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    build()
