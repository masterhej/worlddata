"""Pulse edition observation builders: temperature benchmarks, AGGI, sea ice, Station ALOHA, Eurostat, US BDS."""

import csv
import io
import math
import re
from datetime import date, timedelta

import civic
from io_data import emit, get, rec
from pulse_books import (
    AGGI_NOTE,
    ALOHA_NOTE,
    BDS_NOTE,
    RD_NOTE,
    RENEWABLE_NOTE,
    SEA_ICE_NOTE,
    TEMP_NOTE,
    WASTE_NOTE,
)
from society_records import FilteredCube

TEMP_END_YEAR = 2025
HADCRUT5_START_YEAR = 1850
NOAA_GLOBALTEMP_START_YEAR = 1850
NASA_GISTEMP_START_YEAR = 1880

HADCRUT5_SERIES = (
    (
        "hadcrut5-global-annual.csv",
        "https://www.metoffice.gov.uk/hadobs/hadcrut5/data/HadCRUT.5.2.0.0/analysis/diagnostics/HadCRUT.5.2.0.0.analysis.summary_series.global.annual.csv",
        "hadcrut5-global",
        "HadCRUT5 Global",
        "Global / 1961-1990 baseline",
    ),
    (
        "hadcrut5-nh-annual.csv",
        "https://www.metoffice.gov.uk/hadobs/hadcrut5/data/HadCRUT.5.2.0.0/analysis/diagnostics/HadCRUT.5.2.0.0.analysis.summary_series.northern_hemisphere.annual.csv",
        "hadcrut5-nh",
        "HadCRUT5 Northern Hemisphere",
        "Northern Hemisphere / 1961-1990 baseline",
    ),
    (
        "hadcrut5-sh-annual.csv",
        "https://www.metoffice.gov.uk/hadobs/hadcrut5/data/HadCRUT.5.2.0.0/analysis/diagnostics/HadCRUT.5.2.0.0.analysis.summary_series.southern_hemisphere.annual.csv",
        "hadcrut5-sh",
        "HadCRUT5 Southern Hemisphere",
        "Southern Hemisphere / 1961-1990 baseline",
    ),
)

NOAA_GLOBALTEMP_SERIES = (
    (
        "noaa-globaltemp-globe.csv",
        "https://www.ncei.noaa.gov/access/monitoring/climate-at-a-glance/global/time-series/globe/land_ocean/12/12/1850-2025/data.csv",
        "noaa-globaltemp-globe",
        "NOAA GlobalTemp Global",
        "Global / 1901-2000 baseline",
    ),
    (
        "noaa-globaltemp-nh.csv",
        "https://www.ncei.noaa.gov/access/monitoring/climate-at-a-glance/global/time-series/nhem/land_ocean/12/12/1850-2025/data.csv",
        "noaa-globaltemp-nh",
        "NOAA GlobalTemp Northern Hemisphere",
        "Northern Hemisphere / 1901-2000 baseline",
    ),
    (
        "noaa-globaltemp-sh.csv",
        "https://www.ncei.noaa.gov/access/monitoring/climate-at-a-glance/global/time-series/shem/land_ocean/12/12/1850-2025/data.csv",
        "noaa-globaltemp-sh",
        "NOAA GlobalTemp Southern Hemisphere",
        "Southern Hemisphere / 1901-2000 baseline",
    ),
)

NASA_GISTEMP_SERIES = (
    (
        "nasa-gistemp-glb.csv",
        "https://data.giss.nasa.gov/gistemp/tabledata_v4/GLB.Ts+dSST.csv",
        "nasa-gistemp-glb",
        "NASA GISTEMP Global",
        "Global / 1951-1980 baseline",
    ),
    (
        "nasa-gistemp-nh.csv",
        "https://data.giss.nasa.gov/gistemp/tabledata_v4/NH.Ts+dSST.csv",
        "nasa-gistemp-nh",
        "NASA GISTEMP Northern Hemisphere",
        "Northern Hemisphere / 1951-1980 baseline",
    ),
    (
        "nasa-gistemp-sh.csv",
        "https://data.giss.nasa.gov/gistemp/tabledata_v4/SH.Ts+dSST.csv",
        "nasa-gistemp-sh",
        "NASA GISTEMP Southern Hemisphere",
        "Southern Hemisphere / 1951-1980 baseline",
    ),
)

NOAA_AGGI_URL = "https://gml.noaa.gov/aggi/AGGI_Table.csv"
AGGI_START_YEAR = 1979
AGGI_END_YEAR = 2025

NSIDC_BASE = "https://noaadata.apps.nsidc.org/NOAA/G02135/"
SEA_ICE_START_YEAR = 1979
SEA_ICE_END_YEAR = 2025
SEA_ICE_HEMISPHERES = (
    (
        "n",
        "north",
        "N",
        "arctic-ice",
        "Arctic Sea Ice",
        "Northern Hemisphere",
        (80.0, 0.0),
    ),
    (
        "s",
        "south",
        "S",
        "antarctic-ice",
        "Antarctic Sea Ice",
        "Southern Hemisphere",
        (-75.0, 0.0),
    ),
)

HOT_ALOHA_URL = "https://hahana.soest.hawaii.edu/hot/hotco2/HOT_surface_CO2.txt"
ALOHA_COORDS = (22.75, -158.0)
ALOHA_ORIGIN = date(1988, 10, 1)
ALOHA_START_YEAR = 1988
ALOHA_END_YEAR = 2024
MONTH_NAMES = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

EUROSTAT_QUERIES = {
    "nrg_ind_ren": "?lang=EN&unit=PC",
    "env_wasmun": "?lang=EN&unit=KG_HAB",
    "rd_e_gerdtot": "?lang=EN&unit=PC_GDP",
}

CENSUS_BDS_URL = (
    "https://www2.census.gov/programs-surveys/bds/tables/time-series/2023/bds2023.csv"
)
BDS_START_YEAR = 1978
BDS_END_YEAR = 2023
BDS_MISSING = frozenset({"D", "S", "X", "N", "d", "s", "x", "n"})


def _parse_optional_float(token, *, missing_tokens=(), min_sentinel=None):
    text = token.strip()
    if not text or text.lower() in {"nan", "na", "n/a", "null", "inf", "-inf", "-", "--"}:
        return None
    if text in missing_tokens:
        return None
    value = float(text)
    if not math.isfinite(value):
        return None
    if min_sentinel is not None and value <= min_sentinel:
        return None
    return value


def _parse_bds_count(token):
    value = _parse_optional_float(token, missing_tokens=BDS_MISSING)
    if value is None:
        return None
    if value < 0:
        raise ValueError(f"Negative BDS count: {token!r}")
    return int(value) if value.is_integer() else value


def parse_hadcrut5(
    text,
    place_id,
    name,
    region,
    url,
    *,
    start_year=HADCRUT5_START_YEAR,
    end_year=TEMP_END_YEAR,
):
    """Parse a HadCRUT 5.2.0.0 annual summary CSV (1850-2025, 1961-1990 baseline)."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    headers = {h.strip() for h in (reader.fieldnames or ()) if h is not None}
    required = {
        "Time",
        "Anomaly (deg C)",
        "Lower confidence limit (2.5%)",
        "Upper confidence limit (97.5%)",
    }
    if not required <= headers:
        raise ValueError(f"HadCRUT5 missing columns: {sorted(required - headers)}")
    by_year = {}
    for raw in reader:
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k is not None}
        if not row.get("Time"):
            continue
        year = int(row["Time"])
        if not start_year <= year <= end_year:
            continue
        if year in by_year:
            raise ValueError(f"Duplicate year {year} in HadCRUT5 {place_id}")
        anom = _parse_optional_float(row["Anomaly (deg C)"])
        low = _parse_optional_float(row["Lower confidence limit (2.5%)"])
        high = _parse_optional_float(row["Upper confidence limit (97.5%)"])
        if (
            anom is not None
            and low is not None
            and high is not None
            and not (low <= anom <= high)
        ):
            raise ValueError(
                f"HadCRUT5 confidence bounds violated in {year}: {low}, {anom}, {high}"
            )
        by_year[year] = (anom, low, high)
    if not by_year:
        raise ValueError(f"No valid HadCRUT5 rows for {place_id}")
    years = list(range(min(by_year), max(by_year) + 1))
    empty = (None, None, None)
    cols = [by_year.get(y, empty) for y in years]
    note = (
        "HadCRUT 5.2.0.0 annual surface temperature anomaly relative to 1961-1990 "
        "(1850-2025 complete years; 2026 excluded) with 2.5% and 97.5% confidence "
        "limits on a shared deg C scale. " + TEMP_NOTE
    )
    return rec(
        place_id,
        name,
        region,
        "Met Office Hadley Centre / CRU (HadCRUT 5.2.0.0, OGL v3.0)",
        url,
        note,
        "Year",
        years,
        [str(y) for y in years],
        [
            ("Anomaly", "deg C", [c[0] for c in cols]),
            ("2.5% lower", "deg C", [c[1] for c in cols]),
            ("97.5% upper", "deg C", [c[2] for c in cols]),
        ],
        overlay=True,
    )


def parse_noaa_globaltemp(
    text,
    place_id,
    name,
    region,
    url,
    *,
    start_year=NOAA_GLOBALTEMP_START_YEAR,
    end_year=TEMP_END_YEAR,
):
    """Parse a NOAA GlobalTemp v6.1 annual CSV (1850-2025, 1901-2000 baseline)."""
    lines = [
        line
        for line in text.lstrip("\ufeff").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if len(lines) < 2:
        raise ValueError(f"NOAA GlobalTemp CSV missing header or data for {place_id}")
    rows = list(csv.reader(lines))
    header = [c.strip() for c in rows[0]]
    if len(header) < 2 or header[0].lower() != "year":
        raise ValueError(f"Unexpected NOAA GlobalTemp header: {header!r}")
    by_year = {}
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        if len(row) < 2:
            raise ValueError(f"Short NOAA GlobalTemp row: {row!r}")
        year = int(row[0].strip())
        if not start_year <= year <= end_year:
            continue
        if year in by_year:
            raise ValueError(f"Duplicate year {year} in NOAA GlobalTemp {place_id}")
        by_year[year] = _parse_optional_float(row[1], min_sentinel=-999.0)
    if not by_year:
        raise ValueError(f"No valid NOAA GlobalTemp rows for {place_id}")
    years = list(range(min(by_year), max(by_year) + 1))
    note = (
        "NOAA GlobalTemp v6.1 annual land-ocean temperature departure relative to "
        "1901-2000 (1850-2025) in deg C. " + TEMP_NOTE
    )
    return rec(
        place_id,
        name,
        region,
        "NOAA NCEI / GlobalTemp v6.1 (Public Domain)",
        url,
        note,
        "Year",
        years,
        [str(y) for y in years],
        [("Departure", "deg C", [by_year.get(y) for y in years])],
    )


def parse_nasa_gistemp(
    text,
    place_id,
    name,
    region,
    url,
    *,
    start_year=NASA_GISTEMP_START_YEAR,
    end_year=TEMP_END_YEAR,
):
    """Parse a NASA GISTEMP v4 CSV (1880-2025 complete years, 1951-1980 baseline)."""
    lines = text.lstrip("\ufeff").splitlines()
    header_idx = next(
        (i for i, line in enumerate(lines) if line.strip().lower().startswith("year,")),
        None,
    )
    if header_idx is None:
        raise ValueError(f"Missing Year header in NASA GISTEMP {place_id}")
    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
    headers = {h.strip() for h in (reader.fieldnames or ()) if h is not None}
    required = {"Year", "J-D", "DJF", "JJA"}
    if not required <= headers:
        raise ValueError(f"NASA GISTEMP missing columns: {sorted(required - headers)}")
    by_year = {}
    for raw in reader:
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k is not None}
        if not row.get("Year"):
            continue
        year = int(row["Year"])
        if not start_year <= year <= end_year:
            continue
        if year in by_year:
            raise ValueError(f"Duplicate year {year} in NASA GISTEMP {place_id}")
        by_year[year] = (
            _parse_optional_float(row["J-D"], missing_tokens=("***",)),
            _parse_optional_float(row["DJF"], missing_tokens=("***",)),
            _parse_optional_float(row["JJA"], missing_tokens=("***",)),
        )
    if not by_year:
        raise ValueError(f"No valid NASA GISTEMP rows for {place_id}")
    years = list(range(min(by_year), max(by_year) + 1))
    empty = (None, None, None)
    cols = [by_year.get(y, empty) for y in years]
    note = (
        "NASA GISTEMP v4 annual (J-D) and seasonal (DJF, JJA) surface temperature "
        "anomalies relative to 1951-1980 (1880-2025 complete years; 2026 excluded, "
        "*** missing values omitted) on a shared deg C scale. " + TEMP_NOTE
    )
    return rec(
        place_id,
        name,
        region,
        "NASA GISS / GISTEMP v4 (Public Domain)",
        url,
        note,
        "Year",
        years,
        [str(y) for y in years],
        [
            ("Annual (J-D)", "deg C", [c[0] for c in cols]),
            ("DJF", "deg C", [c[1] for c in cols]),
            ("JJA", "deg C", [c[2] for c in cols]),
        ],
        overlay=True,
    )


def temp_benchmarks():
    records = []
    for filename, url, place_id, name, region in HADCRUT5_SERIES:
        text = get(filename, url).read_text(encoding="utf-8-sig")
        records.append(parse_hadcrut5(text, place_id, name, region, url))
    for filename, url, place_id, name, region in NOAA_GLOBALTEMP_SERIES:
        text = get(filename, url).read_text(encoding="utf-8-sig")
        records.append(parse_noaa_globaltemp(text, place_id, name, region, url))
    for filename, url, place_id, name, region in NASA_GISTEMP_SERIES:
        text = get(filename, url).read_text(encoding="utf-8-sig")
        records.append(parse_nasa_gistemp(text, place_id, name, region, url))
    return records


def _clean_aggi_header(token):
    return token.strip().rstrip("*").strip()


def parse_noaa_aggi(text, *, start_year=AGGI_START_YEAR, end_year=AGGI_END_YEAR):
    """Parse NOAA GML AGGI_Table.csv into radiative forcing and AGGI summary views."""
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    header_idx = next(
        (i for i, r in enumerate(rows) if r and r[0].strip().lower() == "year"),
        None,
    )
    if header_idx is None:
        raise ValueError("Missing Year header in NOAA AGGI table")
    header = [_clean_aggi_header(c) for c in rows[header_idx]]
    if (
        len(header) < 11
        or header[0].lower() != "year"
        or header[1].upper() != "CO2"
        or header[2].upper() != "CH4"
        or header[3].upper() != "N2O"
        or not header[4].upper().startswith("CFC")
        or not header[5].upper().startswith("HCFC")
        or not header[6].upper().startswith("HFC")
        or header[7].lower() != "total"
        or ("total" not in header[8].lower() and "co2" not in header[8].lower())
        or ("1990" not in header[9].lower() and "aggi" not in header[9].lower())
        or "change" not in header[10].lower()
    ):
        raise ValueError(f"Unexpected NOAA AGGI header: {header!r}")
    by_year = {}
    for row in rows[header_idx + 1 :]:
        if not row or not any(c.strip() for c in row):
            continue
        first = row[0].strip()
        if not first or not first[0].isdigit():
            continue
        year = int(first)
        if not start_year <= year <= end_year:
            continue
        if year in by_year:
            raise ValueError(f"Duplicate year {year} in NOAA AGGI table")
        if len(row) < 11:
            raise ValueError(f"Short NOAA AGGI row for {year}: {row!r}")
        by_year[year] = tuple(_parse_optional_float(row[i]) for i in range(1, 11))
    if not by_year:
        raise ValueError("No valid rows in NOAA AGGI table")
    years = list(range(min(by_year), max(by_year) + 1))
    empty = (None,) * 10
    cols = [by_year.get(y, empty) for y in years]
    labels = [str(y) for y in years]
    credit = "NOAA GML / Annual Greenhouse Gas Index (Public Domain)"
    return [
        rec(
            "radiative-forcing",
            "GHG Radiative Forcing",
            "Global / 1750 baseline",
            credit,
            NOAA_AGGI_URL,
            AGGI_NOTE,
            "Year",
            years,
            labels,
            [
                ("CO2", "W/m2", [c[0] for c in cols]),
                ("CH4", "W/m2", [c[1] for c in cols]),
                ("N2O", "W/m2", [c[2] for c in cols]),
                ("CFCs", "W/m2", [c[3] for c in cols]),
                ("HCFCs", "W/m2", [c[4] for c in cols]),
                ("HFCs", "W/m2", [c[5] for c in cols]),
            ],
            overlay=True,
        ),
        rec(
            "aggi-index",
            "NOAA AGGI Summary",
            "Global / 1990 = 1",
            credit,
            NOAA_AGGI_URL,
            AGGI_NOTE,
            "Year",
            years,
            labels,
            [
                ("Total forcing", "W/m2", [c[6] for c in cols]),
                ("CO2-eq", "ppm", [c[7] for c in cols]),
                ("AGGI (1990=1)", "index", [c[8] for c in cols]),
                ("YoY change", "%", [c[9] for c in cols]),
            ],
            overlay=False,
        ),
    ]


def ghg_forcing():
    text = get("noaa-aggi-table.csv", NOAA_AGGI_URL).read_text(encoding="utf-8-sig")
    return parse_noaa_aggi(text)


def parse_nsidc_monthly_csv(
    text, *, start_year=SEA_ICE_START_YEAR, end_year=SEA_ICE_END_YEAR
):
    """Parse one NSIDC Sea Ice Index v4.0 monthly CSV into {(year, month): (extent, area)}."""
    rows = [
        r
        for r in csv.reader(io.StringIO(text.lstrip("\ufeff")))
        if r and any(c.strip() for c in r)
    ]
    if not rows:
        raise ValueError("Empty NSIDC sea ice CSV")
    header = [c.strip().lower() for c in rows[0]]
    required = {"year", "mo", "extent", "area"}
    if not required <= set(header):
        raise ValueError(f"NSIDC CSV missing columns: {sorted(required - set(header))}")
    i_year = header.index("year")
    i_mo = header.index("mo")
    i_ext = header.index("extent")
    i_area = header.index("area")
    max_idx = max(i_year, i_mo, i_ext, i_area)
    out = {}
    for row in rows[1:]:
        if len(row) <= max_idx:
            raise ValueError(f"Short NSIDC row: {row!r}")
        year = int(row[i_year].strip())
        month = int(row[i_mo].strip())
        if not 1 <= month <= 12:
            raise ValueError(f"Invalid NSIDC month {month} in year {year}")
        if not start_year <= year <= end_year:
            continue
        key = (year, month)
        if key in out:
            raise ValueError(f"Duplicate NSIDC observation for {year}-{month:02d}")
        extent = _parse_optional_float(row[i_ext], min_sentinel=-999.0)
        area = _parse_optional_float(row[i_area], min_sentinel=-999.0)
        out[key] = (extent, area)
    return out


def build_sea_ice_record(place_id, name, region, coords, url, monthly_map):
    """Build one Seasons record (1979-01..2025-12, 564 months) with Extent and Area."""
    months = [
        (y, m)
        for y in range(SEA_ICE_START_YEAR, SEA_ICE_END_YEAR + 1)
        for m in range(1, 13)
    ]
    x = list(range(SEA_ICE_START_YEAR * 12, (SEA_ICE_END_YEAR + 1) * 12))
    labels = [f"{y}-{m:02d}" for y, m in months]
    extents = [monthly_map.get(ym, (None, None))[0] for ym in months]
    areas = [monthly_map.get(ym, (None, None))[1] for ym in months]
    return rec(
        place_id,
        name,
        region,
        "NSIDC / NOAA@NSIDC Sea Ice Index v4.0 (Public Domain)",
        url,
        SEA_ICE_NOTE,
        "Month",
        x,
        labels,
        [
            ("Extent", "M km2", extents),
            ("Area", "M km2", areas),
        ],
        coords=coords,
        overlay=True,
    )


def sea_ice_index():
    records = []
    for short, folder, prefix, place_id, name, region, coords in SEA_ICE_HEMISPHERES:
        combined = {}
        for month in range(1, 13):
            url = f"{NSIDC_BASE}{folder}/monthly/data/{prefix}_{month:02d}_extent_v4.0.csv"
            text = get(f"nsidc-{short}-{month:02d}-v4.csv", url).read_text(
                encoding="utf-8-sig"
            )
            parsed = parse_nsidc_monthly_csv(text)
            overlap = combined.keys() & parsed.keys()
            if overlap:
                raise ValueError(
                    f"Duplicate NSIDC months across files for {place_id}: {sorted(overlap)}"
                )
            combined.update(parsed)
        records.append(
            build_sea_ice_record(
                place_id,
                name,
                region,
                coords,
                f"{NSIDC_BASE}{folder}/monthly/data/",
                combined,
            )
        )
    return records


def _parse_aloha_date(raw_date, days):
    token = raw_date.strip()
    iso_match = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", token)
    if iso_match:
        y, m, d = map(int, iso_match.groups())
        return date(y, m, d)
    dmy_match = re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{2}|\d{4})", token)
    if dmy_match:
        day = int(dmy_match.group(1))
        mon_key = dmy_match.group(2).lower()
        if mon_key not in MONTH_NAMES:
            raise ValueError(f"Unknown month in ALOHA date: {raw_date!r}")
        yr_str = dmy_match.group(3)
        year = int(yr_str)
        if len(yr_str) == 2:
            year = 1900 + year if year >= 70 else 2000 + year
        return date(year, MONTH_NAMES[mon_key], day)
    if not token or token == "-999":
        return ALOHA_ORIGIN + timedelta(days=int(round(days)))
    raise ValueError(f"Unsupported ALOHA date format: {raw_date!r}")


def parse_hot_aloha(
    text, *, start_year=ALOHA_START_YEAR, end_year=ALOHA_END_YEAR
):
    """Parse HOT Station ALOHA surface CO2 tab-delimited text into 2 views."""
    lines = text.lstrip("\ufeff").splitlines()
    header_idx = None
    header = None
    for i, line in enumerate(lines):
        cols = [c.strip() for c in line.split("\t")]
        if cols and cols[0].lower() == "cruise":
            header_idx = i
            header = cols
            break
    if header_idx is None or header is None:
        raise ValueError("Missing 'cruise' header line in HOT ALOHA file")
    col_idx = {name: i for i, name in enumerate(header)}
    required = (
        "days",
        "date",
        "temp",
        "sal",
        "DIC",
        "TA",
        "pHmeas_insitu",
        "pHcalc_insitu",
        "pCO2calc_insitu",
        "aragsatcalc_insitu",
    )
    missing_cols = [c for c in required if c not in col_idx]
    if missing_cols:
        raise ValueError(f"HOT ALOHA missing columns: {missing_cols}")
    max_idx = max(col_idx[c] for c in required)
    by_days = {}
    for line in lines[header_idx + 1 :]:
        if not line.strip():
            continue
        cols = line.split("\t")
        if len(cols) <= col_idx["days"]:
            if not by_days:
                continue
            raise ValueError(f"Short HOT ALOHA row: {line!r}")
        raw_days = cols[col_idx["days"]].strip()
        try:
            days = _parse_optional_float(raw_days, min_sentinel=-999.0)
        except ValueError:
            if not by_days:
                continue
            raise
        if days is None:
            continue
        if len(cols) <= max_idx:
            raise ValueError(f"Short HOT ALOHA data row: {line!r}")
        days_key = int(days) if days.is_integer() else days
        obs_date = _parse_aloha_date(cols[col_idx["date"]], days_key)
        if not start_year <= obs_date.year <= end_year:
            continue
        if days_key in by_days:
            continue
        label = obs_date.isoformat()
        values = (
            _parse_optional_float(cols[col_idx["pHcalc_insitu"]], min_sentinel=-999.0),
            _parse_optional_float(cols[col_idx["pHmeas_insitu"]], min_sentinel=-999.0),
            _parse_optional_float(cols[col_idx["pCO2calc_insitu"]], min_sentinel=-999.0),
            _parse_optional_float(
                cols[col_idx["aragsatcalc_insitu"]], min_sentinel=-999.0
            ),
            _parse_optional_float(cols[col_idx["DIC"]], min_sentinel=-999.0),
            _parse_optional_float(cols[col_idx["TA"]], min_sentinel=-999.0),
            _parse_optional_float(cols[col_idx["temp"]], min_sentinel=-999.0),
            _parse_optional_float(cols[col_idx["sal"]], min_sentinel=-999.0),
        )
        if all(v is None for v in values):
            continue
        by_days[days_key] = (label, *values)
    if len(by_days) < 2:
        raise ValueError("Insufficient valid HOT ALOHA rows")
    sorted_days = sorted(by_days)
    entries = [by_days[d] for d in sorted_days]
    labels = [e[0] for e in entries]
    credit = "HOT / Station ALOHA Surface CO2 (CC BY 4.0)"
    return [
        rec(
            "aloha-acidification",
            "Station ALOHA Acidification",
            "North Pacific Subtropical Gyre",
            credit,
            HOT_ALOHA_URL,
            ALOHA_NOTE,
            "Days since 1988-10-01",
            sorted_days,
            labels,
            [
                ("pH (calc, in situ)", "pH total", [e[1] for e in entries]),
                ("pH (meas, in situ)", "pH total", [e[2] for e in entries]),
                ("pCO2 (calc, in situ)", "uatm", [e[3] for e in entries]),
                ("Aragonite sat.", "Omega", [e[4] for e in entries]),
            ],
            coords=ALOHA_COORDS,
            overlay=False,
        ),
        rec(
            "aloha-carbon",
            "Station ALOHA Carbon & Hydrography",
            "North Pacific Subtropical Gyre",
            credit,
            HOT_ALOHA_URL,
            ALOHA_NOTE,
            "Days since 1988-10-01",
            sorted_days,
            labels,
            [
                ("DIC", "umol/kg", [e[5] for e in entries]),
                ("TA", "umol/kg", [e[6] for e in entries]),
                ("Temperature", "deg C", [e[7] for e in entries]),
                ("Salinity", "PSS-78", [e[8] for e in entries]),
            ],
            coords=ALOHA_COORDS,
            overlay=False,
        ),
    ]


def ocean_chemistry():
    text = get("hot-aloha-surface-co2.txt", HOT_ALOHA_URL).read_text(
        encoding="utf-8-sig"
    )
    return parse_hot_aloha(text)


def build_renewable_shares(cube):
    """Build Eurostat renewable energy shares (2004-2024 completed years) on a shared % scale."""
    dates = [str(y) for y in range(2004, 2025) if str(y) in cube.axes["time"]]
    base = {"freq": "A"} if "freq" in cube.axes else {}
    specs = [
        (cube, label, "%", {**base, "nrg_bal": key, "unit": "PC"})
        for key, label in [
            ("REN", "Overall"),
            ("REN_ELC", "Electricity"),
            ("REN_HEAT_CL", "Heating & cooling"),
            ("REN_TRA", "Transport"),
        ]
    ]
    note = RENEWABLE_NOTE + " Breaks and withheld values are omitted."
    return civic.ordered(
        civic.rows(cube, dates, specs, "Year", note, overlay=True, min_count=8),
        "SE",
    )


def build_municipal_waste(cube):
    """Build Eurostat municipal waste generation & treatment (1995-2024) in kg/cap."""
    dates = [str(y) for y in range(1995, 2025) if str(y) in cube.axes["time"]]
    base = {"freq": "A"} if "freq" in cube.axes else {}
    specs = [
        (cube, label, "kg/cap", {**base, "wst_oper": key, "unit": "KG_HAB"})
        for key, label in [
            ("GEN", "Generated"),
            ("RCY_M", "Material recycling"),
            ("RCY_C_D", "Composting"),
            ("DSP_I_RCV_E", "Incineration & energy rec."),
            ("DSP_L_OTH", "Landfill"),
        ]
    ]
    note = WASTE_NOTE + " Breaks and withheld values are omitted."
    return civic.ordered(
        civic.rows(cube, dates, specs, "Year", note, overlay=True, min_count=8),
        "DE",
    )


def build_rd_intensity(cube):
    """Build Eurostat R&D intensity (GERD, 1995-2024) by sector of performance in % GDP."""
    dates = [str(y) for y in range(1995, 2025) if str(y) in cube.axes["time"]]
    base = {"freq": "A"} if "freq" in cube.axes else {}
    specs = [
        (cube, label, "% GDP", {**base, "sectperf": key, "unit": "PC_GDP"})
        for key, label in [
            ("TOTAL", "All sectors"),
            ("BES", "Business"),
            ("HES", "Higher ed."),
            ("GOV", "Government"),
        ]
    ]
    note = RD_NOTE + " Breaks and withheld values are omitted."
    return civic.ordered(
        civic.rows(cube, dates, specs, "Year", note, overlay=True, min_count=8),
        "DE",
    )


def parse_census_bds(text, *, start_year=BDS_START_YEAR, end_year=BDS_END_YEAR):
    """Parse US Census BDS 2023 economy-wide CSV (1978-2023) into counts and rates views."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    headers = {h.strip() for h in (reader.fieldnames or ()) if h is not None}
    required = {
        "year",
        "firms",
        "estabs",
        "emp",
        "job_creation",
        "job_destruction",
        "estabs_entry_rate",
        "estabs_exit_rate",
        "job_creation_rate",
        "job_destruction_rate",
        "net_job_creation_rate",
        "reallocation_rate",
    }
    if not required <= headers:
        raise ValueError(f"Census BDS missing columns: {sorted(required - headers)}")
    by_year = {}
    for raw in reader:
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k is not None}
        if not row.get("year"):
            continue
        year = int(row["year"])
        if not start_year <= year <= end_year:
            continue
        if year in by_year:
            raise ValueError(f"Duplicate year {year} in Census BDS")
        by_year[year] = (
            _parse_bds_count(row["firms"]),
            _parse_bds_count(row["estabs"]),
            _parse_bds_count(row["emp"]),
            _parse_bds_count(row["job_creation"]),
            _parse_bds_count(row["job_destruction"]),
            _parse_optional_float(row["estabs_entry_rate"], missing_tokens=BDS_MISSING),
            _parse_optional_float(row["estabs_exit_rate"], missing_tokens=BDS_MISSING),
            _parse_optional_float(row["job_creation_rate"], missing_tokens=BDS_MISSING),
            _parse_optional_float(
                row["job_destruction_rate"], missing_tokens=BDS_MISSING
            ),
            _parse_optional_float(
                row["net_job_creation_rate"], missing_tokens=BDS_MISSING
            ),
            _parse_optional_float(row["reallocation_rate"], missing_tokens=BDS_MISSING),
        )
    if not by_year:
        raise ValueError("No valid rows in Census BDS")
    years = list(range(min(by_year), max(by_year) + 1))
    empty = (None,) * 11
    cols = [by_year.get(y, empty) for y in years]
    labels = [str(y) for y in years]
    credit = "US Census Bureau / BDS 2023 (Public Domain)"
    return [
        rec(
            "us-firm-counts",
            "US Business Counts & Jobs",
            "United States / Economy-wide",
            credit,
            CENSUS_BDS_URL,
            BDS_NOTE,
            "Year",
            years,
            labels,
            [
                ("Firms", "count", [c[0] for c in cols]),
                ("Establishments", "count", [c[1] for c in cols]),
                ("Employment", "jobs", [c[2] for c in cols]),
                ("Job creation", "jobs", [c[3] for c in cols]),
                ("Job destruction", "jobs", [c[4] for c in cols]),
            ],
            overlay=False,
        ),
        rec(
            "us-turnover-rates",
            "US Business Turnover & Job Rates",
            "United States / Economy-wide",
            credit,
            CENSUS_BDS_URL,
            BDS_NOTE,
            "Year",
            years,
            labels,
            [
                ("Estab. entry", "%", [c[5] for c in cols]),
                ("Estab. exit", "%", [c[6] for c in cols]),
                ("Job creation", "%", [c[7] for c in cols]),
                ("Job destruction", "%", [c[8] for c in cols]),
                ("Net job creation", "%", [c[9] for c in cols]),
                ("Reallocation", "%", [c[10] for c in cols]),
            ],
            overlay=True,
        ),
    ]


def business_dynamics():
    text = get("census-bds-2023.csv", CENSUS_BDS_URL).read_text(encoding="utf-8-sig")
    return parse_census_bds(text)


def main():
    emit("temp_benchmarks", temp_benchmarks())
    emit("ghg_forcing", ghg_forcing())
    emit("sea_ice_index", sea_ice_index())
    emit("ocean_chemistry", ocean_chemistry())
    emit(
        "renewable_shares",
        build_renewable_shares(
            FilteredCube("nrg_ind_ren", query=EUROSTAT_QUERIES["nrg_ind_ren"])
        ),
    )
    emit(
        "municipal_waste",
        build_municipal_waste(
            FilteredCube("env_wasmun", query=EUROSTAT_QUERIES["env_wasmun"])
        ),
    )
    emit(
        "rd_intensity",
        build_rd_intensity(
            FilteredCube("rd_e_gerdtot", query=EUROSTAT_QUERIES["rd_e_gerdtot"])
        ),
    )
    emit("business_dynamics", business_dynamics())


if __name__ == "__main__":
    main()
