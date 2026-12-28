"""Currents edition observation builders: Eurostat energy prices, Eurostat air transport, and NOAA GML CH4 & N2O."""

import csv
import json
import math
import re

import civic
from currents_books import (
    AIR_TRANSPORT_NOTE,
    ENERGY_PRICES_NOTE,
    METHANE_NITROUS_NOTE,
)
from io_data import emit, get, rec
from society_records import normalize_flag

EUROSTAT_QUERIES = {
    "nrg_pc_204": "?format=JSON&lang=EN&currency=EUR&unit=KWH&nrg_cons=KWH2500-4999&tax=I_TAX&tax=X_TAX",
    "nrg_pc_202": "?format=JSON&lang=EN&currency=EUR&unit=KWH&nrg_cons=GJ20-199&tax=I_TAX&tax=X_TAX",
    "nrg_pc_205": "?format=JSON&lang=EN&currency=EUR&unit=KWH&nrg_cons=MWH500-1999&tax=I_TAX&tax=X_TAX",
    "avia_paoc": "?format=JSON&lang=EN&freq=Q&unit=PAS&tra_meas=PAS_CRD&tra_cov=TOTAL",
}

ENERGY_END_YEAR = 2025
AIR_END_YEAR = 2025
ENERGY_MIN_SEMESTERS = 10
AIR_MIN_QUARTERS = 12

SEMESTER_RE = re.compile(r"^(\d{4})-S([12])$")
QUARTER_RE = re.compile(r"^(\d{4})-Q([1-4])$")
TWO_LETTER_GEO = re.compile(r"^[A-Z]{2}$")

NOAA_CH4_URL = "https://gml.noaa.gov/webdata/ccgg/trends/ch4/ch4_mm_gl.csv"
NOAA_N2O_URL = "https://gml.noaa.gov/webdata/ccgg/trends/n2o/n2o_mm_gl.csv"
CH4_START_YM = (1983, 7)
N2O_START_YM = (2001, 1)
NOAA_GAS_END_YM = (2025, 12)
NOAA_SENTINEL = -9.0


class JsonStatCube:
    """Eurostat JSON-stat 2.0 cube with explicit dimension slicing and normalized flags."""

    def __init__(self, code, table, *, allow_negative=False):
        self.code = code
        self.table = table
        self.allow_negative = allow_negative
        self.geo = self.table["dimension"]["geo"]["category"]["label"]
        self.url = civic.WEB + code + "/default/table?lang=en"
        self.axes = {}
        stride = 1
        for axis in reversed(self.table["id"]):
            raw_index = self.table["dimension"][axis]["category"]["index"]
            if isinstance(raw_index, list):
                index = {key: i * stride for i, key in enumerate(raw_index)}
            else:
                index = {key: i * stride for key, i in raw_index.items()}
            self.axes[axis] = index
            stride *= len(raw_index)
        self.flags = self.table.get("status") or {}

    def read(self, allow_negative=None, **selection):
        if selection.keys() - self.axes.keys():
            raise ValueError(selection)
        offset = 0
        for axis, index in self.axes.items():
            if axis in selection:
                if selection[axis] not in index:
                    if axis not in {"geo", "time"}:
                        raise ValueError(axis, selection[axis])
                    return None
                offset += index[selection[axis]]
            elif len(index) != 1:
                raise ValueError(self.code, axis)
        key = str(offset)
        if isinstance(self.flags, list):
            raw_flag = self.flags[offset] if offset < len(self.flags) else ""
        else:
            raw_flag = self.flags.get(key, "")
        flag = normalize_flag(raw_flag or "")
        if flag is None:
            return None
        values = self.table["value"]
        if isinstance(values, list):
            value = values[offset] if offset < len(values) else None
        else:
            value = values.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not math.isfinite(value):
            raise ValueError(self.code, key, value)
        signed = self.allow_negative if allow_negative is None else allow_negative
        if not signed and value < 0:
            raise ValueError(self.code, key, value)
        return value, flag


def load_cube(code, *, allow_negative=False):
    path = get(f"es-{code}.json", civic.API + code + EUROSTAT_QUERIES[code])
    return JsonStatCube(
        code, json.loads(path.read_bytes()), allow_negative=allow_negative
    )


def _parse_optional_float(token, *, min_sentinel=None):
    text = token.strip()
    if not text or text.lower() in {"nan", "na", "n/a", "null", "inf", "-inf", "-", "--"}:
        return None
    value = float(text)
    if not math.isfinite(value):
        return None
    if min_sentinel is not None and value <= min_sentinel:
        return None
    return value


def parse_semester(token, *, end_year=ENERGY_END_YEAR):
    match = SEMESTER_RE.fullmatch(token.strip())
    if not match:
        return None
    year, half = int(match.group(1)), int(match.group(2))
    if year > end_year:
        return None
    return year * 2 + (0 if half == 1 else 1)


def format_semester(index):
    year, half = divmod(index, 2)
    return f"{year:04d}-S{half + 1}"


def parse_quarter(token, *, end_year=AIR_END_YEAR):
    match = QUARTER_RE.fullmatch(token.strip())
    if not match:
        return None
    year, quarter = int(match.group(1)), int(match.group(2))
    if year > end_year:
        return None
    return year * 4 + (quarter - 1)


def format_quarter(index):
    year, q0 = divmod(index, 4)
    return f"{year:04d}-Q{q0 + 1}"


def _eurostat_places(geo_maps, *, include_eu=True, include_ea=False):
    merged = {}
    for geo_map in geo_maps:
        for code, label in geo_map.items():
            merged.setdefault(code, label)
    places = []
    seen_ids = set()
    if include_eu and "EU27_2020" in merged:
        places.append(("EU27_2020", "EU", "European Union", "Europe / EU"))
        seen_ids.add("EU")
    if include_ea and "EA" in merged:
        places.append(("EA", "EA", "Euro area", "Europe / EA"))
        seen_ids.add("EA")
    for code, label in merged.items():
        if code in {"EU27_2020", "EA"}:
            continue
        if not TWO_LETTER_GEO.fullmatch(code) or code in seen_ids:
            continue
        places.append((code, code, label, "Europe / " + code))
        seen_ids.add(code)
    return places


def build_energy_prices(
    elec_hh,
    gas_hh,
    elec_non_hh,
    *,
    end_year=ENERGY_END_YEAR,
    min_count=ENERGY_MIN_SEMESTERS,
):
    """Build half-yearly Eurostat energy prices (EUR/kWh) through 2025-S2 on a shared scale."""
    semesters = sorted(
        {
            idx
            for cube in (elec_hh, gas_hh, elec_non_hh)
            for token in cube.axes["time"]
            if (idx := parse_semester(token, end_year=end_year)) is not None
        }
    )
    if not semesters:
        raise ValueError("No completed semesters found in Eurostat energy price cubes")
    all_x = list(range(semesters[0], semesters[-1] + 1))
    all_labels = [format_semester(idx) for idx in all_x]

    specs = (
        (
            elec_hh,
            "Elec HH incl. tax",
            "EUR/kWh",
            {
                "nrg_cons": "KWH2500-4999",
                "unit": "KWH",
                "currency": "EUR",
                "tax": "I_TAX",
            },
            True,
        ),
        (
            elec_hh,
            "Elec HH ex-tax",
            "EUR/kWh",
            {
                "nrg_cons": "KWH2500-4999",
                "unit": "KWH",
                "currency": "EUR",
                "tax": "X_TAX",
            },
            False,
        ),
        (
            gas_hh,
            "Gas HH incl. tax",
            "EUR/kWh",
            {
                "nrg_cons": "GJ20-199",
                "unit": "KWH",
                "currency": "EUR",
                "tax": "I_TAX",
            },
            True,
        ),
        (
            gas_hh,
            "Gas HH ex-tax",
            "EUR/kWh",
            {
                "nrg_cons": "GJ20-199",
                "unit": "KWH",
                "currency": "EUR",
                "tax": "X_TAX",
            },
            False,
        ),
        (
            elec_non_hh,
            "Elec non-HH incl. tax",
            "EUR/kWh",
            {
                "nrg_cons": "MWH500-1999",
                "unit": "KWH",
                "currency": "EUR",
                "tax": "I_TAX",
            },
            True,
        ),
        (
            elec_non_hh,
            "Elec non-HH ex-tax",
            "EUR/kWh",
            {
                "nrg_cons": "MWH500-1999",
                "unit": "KWH",
                "currency": "EUR",
                "tax": "X_TAX",
            },
            False,
        ),
    )

    credit = (
        civic.CREDIT
        + " / "
        + ", ".join(dict.fromkeys(cube.code for cube, *_ in specs))
    )
    note = ENERGY_PRICES_NOTE + " Breaks and withheld values are omitted."
    places = _eurostat_places(
        (elec_hh.geo, gas_hh.geo, elec_non_hh.geo),
        include_eu=True,
        include_ea=True,
    )

    items = []
    for geo_code, place_id, name, region in places:
        kept = []
        for cube, series_name, unit, dims, is_primary in specs:
            readings = [
                cube.read(geo=geo_code, time=label, **dims) or (None, "")
                for label in all_labels
            ]
            values, flags = zip(*readings)
            if sum(v is not None for v in values) >= 2:
                kept.append((series_name, unit, values, flags, is_primary))
        if not kept:
            continue
        primary_observations = sum(
            value is not None
            for _, _, values, _, is_primary in kept
            if is_primary
            for value in values
        )
        if primary_observations < min_count:
            continue
        non_null_indices = [
            i
            for i in range(len(all_x))
            if any(values[i] is not None for _, _, values, _, _ in kept)
        ]
        lo, hi = non_null_indices[0], non_null_indices[-1] + 1
        row = rec(
            place_id,
            name,
            region,
            credit,
            elec_hh.url,
            note,
            "Half-year",
            all_x[lo:hi],
            all_labels[lo:hi],
            [(s_name, unit, values[lo:hi]) for s_name, unit, values, _, _ in kept],
            overlay=True,
        )
        for field, (*_, flags, _) in zip(row["series"], kept, strict=True):
            sliced_flags = tuple(flags[lo:hi])
            if any(sliced_flags):
                field["flags"] = sliced_flags
        items.append(row)

    return civic.ordered(items, "DE")


def energy_prices():
    return build_energy_prices(
        load_cube("nrg_pc_204"),
        load_cube("nrg_pc_202"),
        load_cube("nrg_pc_205"),
    )


def build_air_transport(
    cube,
    *,
    end_year=AIR_END_YEAR,
    min_count=AIR_MIN_QUARTERS,
):
    """Build quarterly Eurostat commercial air passengers carried (k pax) through 2025-Q4."""
    quarters = sorted(
        {
            idx
            for token in cube.axes["time"]
            if (idx := parse_quarter(token, end_year=end_year)) is not None
        }
    )
    if not quarters:
        raise ValueError("No completed quarters found in Eurostat air transport cube")
    all_x = list(range(quarters[0], quarters[-1] + 1))
    all_labels = [format_quarter(idx) for idx in all_x]

    base = {
        "freq": "Q",
        "unit": "PAS",
        "tra_meas": "PAS_CRD",
        "tra_cov": "TOTAL",
    }
    specs = (
        ("Total carried", "k pax", {**base, "schedule": "TOTAL"}),
        ("Scheduled", "k pax", {**base, "schedule": "SCHED"}),
        ("Non-scheduled", "k pax", {**base, "schedule": "NSCHED"}),
    )

    credit = civic.CREDIT + " / " + cube.code
    note = AIR_TRANSPORT_NOTE + " Breaks and withheld values are omitted."
    places = _eurostat_places((cube.geo,), include_eu=True, include_ea=False)

    items = []
    for geo_code, place_id, name, region in places:
        kept = []
        total_count = 0
        for idx, (series_name, unit, dims) in enumerate(specs):
            readings = []
            for label in all_labels:
                sample = cube.read(geo=geo_code, time=label, **dims)
                if sample is None:
                    readings.append((None, ""))
                else:
                    val, flag = sample
                    readings.append((val / 1000.0, flag))
            values, flags = zip(*readings)
            non_null = sum(v is not None for v in values)
            if idx == 0:
                total_count = non_null
                if total_count < min_count:
                    break
            if non_null >= 2:
                kept.append((series_name, unit, values, flags))
        if total_count < min_count or not kept:
            continue
        non_null_indices = [
            i
            for i in range(len(all_x))
            if any(values[i] is not None for _, _, values, _ in kept)
        ]
        lo, hi = non_null_indices[0], non_null_indices[-1] + 1
        row = rec(
            place_id,
            name,
            region,
            credit,
            cube.url,
            note,
            "Quarter",
            all_x[lo:hi],
            all_labels[lo:hi],
            [(s_name, unit, values[lo:hi]) for s_name, unit, values, _ in kept],
            overlay=True,
        )
        for field, (*_, flags) in zip(row["series"], kept, strict=True):
            sliced_flags = tuple(flags[lo:hi])
            if any(sliced_flags):
                field["flags"] = sliced_flags
        items.append(row)

    return civic.ordered(items, "DE")


def air_transport():
    return build_air_transport(load_cube("avia_paoc"))


def parse_noaa_gml_monthly(
    text,
    place_id,
    name,
    gas_label,
    url,
    *,
    start_ym,
    end_ym=NOAA_GAS_END_YM,
):
    """Parse a NOAA GML global marine boundary layer monthly mean CSV (CH4 or N2O)."""
    lines = [
        line
        for line in text.lstrip("\ufeff").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if len(lines) < 2:
        raise ValueError(f"NOAA GML CSV missing header or data for {place_id}")
    reader = csv.DictReader(lines)
    headers = {h.strip() for h in (reader.fieldnames or ()) if h is not None}
    required = {"year", "month", "average", "average_unc", "trend"}
    if not required <= headers:
        raise ValueError(f"NOAA GML CSV missing columns: {sorted(required - headers)}")

    by_ym = {}
    for raw in reader:
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k is not None}
        if not row.get("year") or not row.get("month"):
            continue
        year = int(row["year"])
        month = int(row["month"])
        if not 1 <= month <= 12:
            raise ValueError(f"Invalid month {month} in year {year} for {place_id}")
        ym = (year, month)
        if not (start_ym <= ym <= end_ym):
            continue
        if ym in by_ym:
            raise ValueError(f"Duplicate month {year:04d}-{month:02d} in {place_id}")
        by_ym[ym] = (
            _parse_optional_float(row["average"], min_sentinel=NOAA_SENTINEL),
            _parse_optional_float(row["trend"], min_sentinel=NOAA_SENTINEL),
            _parse_optional_float(row["average_unc"], min_sentinel=NOAA_SENTINEL),
        )
    if not by_ym:
        raise ValueError(f"No valid NOAA GML rows for {place_id}")

    min_y, min_m = min(by_ym)
    max_y, max_m = max(by_ym)
    start_idx = min_y * 12 + (min_m - 1)
    end_idx = max_y * 12 + (max_m - 1)
    x = list(range(start_idx, end_idx + 1))
    labels = []
    empty = (None, None, None)
    cols = []
    for idx in x:
        year, m0 = divmod(idx, 12)
        month = m0 + 1
        labels.append(f"{year:04d}-{month:02d}")
        cols.append(by_ym.get((year, month), empty))

    means = [c[0] for c in cols]
    trends = [c[1] for c in cols]
    uncs = [c[2] for c in cols]
    for series_name, values in (
        (f"{gas_label} mean", means),
        (f"{gas_label} trend", trends),
        (f"{gas_label} 1-sigma unc.", uncs),
    ):
        if sum(v is not None for v in values) < 2:
            raise ValueError(f"Insufficient finite readings for {place_id} {series_name}")

    note = (
        f"NOAA GML global marine boundary layer monthly {gas_label} dry-air mole "
        f"fraction ({labels[0]} to {labels[-1]}; incomplete 2026 excluded). "
        + METHANE_NITROUS_NOTE
    )
    return rec(
        place_id,
        name,
        "Global marine boundary layer",
        f"NOAA GML / Global Marine Boundary Layer {gas_label} (Public Domain)",
        url,
        note,
        "Month",
        x,
        labels,
        [
            (f"{gas_label} mean", "ppb", means),
            (f"{gas_label} trend", "ppb", trends),
            (f"{gas_label} 1-sigma unc.", "ppb", uncs),
        ],
        overlay=False,
    )


def methane_nitrous():
    ch4_text = get("noaa-ch4-mm-gl.csv", NOAA_CH4_URL).read_text(encoding="utf-8-sig")
    n2o_text = get("noaa-n2o-mm-gl.csv", NOAA_N2O_URL).read_text(encoding="utf-8-sig")
    return [
        parse_noaa_gml_monthly(
            ch4_text,
            "global-ch4",
            "Global Methane (CH4)",
            "CH4",
            NOAA_CH4_URL,
            start_ym=CH4_START_YM,
        ),
        parse_noaa_gml_monthly(
            n2o_text,
            "global-n2o",
            "Global Nitrous Oxide (N2O)",
            "N2O",
            NOAA_N2O_URL,
            start_ym=N2O_START_YM,
        ),
    ]


def main():
    emit("energy_prices", energy_prices())
    emit("air_transport", air_transport())
    emit("methane_nitrous", methane_nitrous())


if __name__ == "__main__":
    main()
