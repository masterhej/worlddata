"""Annual Eurostat public accounts, monthly US debt stocks and ECB exchange rates."""

import csv
import io
import json
import math
import re
from datetime import date, datetime
from decimal import Decimal

import civic
from balances_books import BALANCES, ECB_DATA, EUROSTAT_UPDATES, TAX_AND_CONTRIBUTIONS
from currents_records import JsonStatCube, _eurostat_places
from io_data import emit, get, rec

ACCOUNTS = {
    "fiscal_balance": (
        "gov_10dd_edpt1",
        (("B9", "Net lending (+) / borrowing (-)"), ("GD", "Consolidated gross debt")),
    ),
    "tax_receipts": (
        "gov_10a_taxag",
        (
            ("D2_D5_D91", "Total tax receipts"),
            (TAX_AND_CONTRIBUTIONS, "Taxes + compulsory contributions (net)"),
            ("D2", "Production and import taxes"),
            ("D5", "Current income, wealth and other taxes"),
            ("D91", "Capital taxes"),
        ),
    ),
}
ANNUAL = {"freq": "A", "sector": "S13", "unit": "PC_GDP"}
YEARS = range(1995, 2026)
TREASURY_URL = (
    "https://api.fiscaldata.treasury.gov/services/api/fiscal_service/v2/accounting/od/"
    "debt_to_penny?filter=record_date:gte:2000-01-01,record_date:lte:2025-12-31"
    "&sort=record_date&page%5Bsize%5D=10000"
)
DEBT = {
    "tot_pub_debt_out_amt": "Total Public Debt Outstanding",
    "debt_held_public_amt": "Debt Held by the Public",
    "intragov_hold_amt": "Intragovernmental Holdings",
}
ECB_API = "https://data-api.ecb.europa.eu/service/data/EXR/M."
ECB_PERIOD = "?startPeriod=1999-01&endPeriod=2025-12&format=csvdata"
EFFECTIVE = {
    "EXR.M.E03.EUR.EN00.A": "Nominal EER-40",
    "EXR.M.E03.EUR.ERC0.A": "Real EER-40 (CPI)",
}
CURRENCIES = ("USD", "GBP", "JPY", "CHF", "CAD", "AUD")
BILATERAL = {f"EXR.M.{code}.EUR.SP00.A": code for code in CURRENCIES}


def with_flags(row, flags):
    for field, status in zip(row["series"], flags, strict=True):
        if any(status):
            field["flags"] = status
    return row


def build_accounts(group, table):
    code, fields = ACCOUNTS[group]
    labels = list(map(str, YEARS))
    axes = table["id"]
    if (
        table["source"] != "ESTAT"
        or table["extension"]["id"] != code.upper()
        or set(axes) != ANNUAL.keys() | {"na_item", "geo", "time"}
        or len(set(axes)) != len(axes)
    ):
        raise ValueError(f"Unexpected Eurostat dataset for {code}")
    updated = table.get("updated")
    if (
        not isinstance(updated, str)
        or datetime.fromisoformat(updated).date().isoformat() != EUROSTAT_UPDATES[code]
    ):
        raise ValueError(f"Unexpected Eurostat update for {code}: {updated!r}")
    for axis, size in zip(axes, table["size"], strict=True):
        index = table["dimension"][axis]["category"]["index"]
        positions = index.values() if isinstance(index, dict) else range(len(index))
        if len(set(index)) != size or sorted(positions) != list(range(size)):
            raise ValueError(f"Invalid {code} index for {axis}")
    cube = JsonStatCube(code, table)
    if (
        set(cube.geo) != cube.axes["geo"].keys()
        or "EU27_2020" not in cube.geo
        or not set(labels).issubset(cube.axes["time"])
        or any(not re.fullmatch("[0-9]{4}", t) for t in cube.axes["time"])
    ):
        raise ValueError(f"Missing geography or annual coverage for {code}")

    _, credit, note, url, *_ = BALANCES[group]
    rows = []
    for geo, place, name, region in _eurostat_places((cube.geo,)):
        series, flags = [], []
        for item, title in fields:
            samples = [
                cube.read(
                    **ANNUAL,
                    na_item=item,
                    geo=geo,
                    time=year,
                    allow_negative=item == "B9",
                )
                or (None, "")
                for year in labels
            ]
            values, status = zip(*samples)
            count = sum(v is not None for v in values)
            # Estonia has no published capital taxes in this edition.
            if count == 0 and item == "D91" and geo == "EE":
                continue
            if count < 2:
                raise ValueError(f"Insufficient {code} observations for {geo} {item}")
            series.append((title, "% GDP", values))
            flags.append(status)
        row = rec(
            place, name, region, credit, url, note, "Year", YEARS, labels, series,
            overlay=group == "tax_receipts",
        )
        rows.append(with_flags(row, flags))
    return civic.ordered(rows, "EU")


def month_axis(labels):
    return [int(label[:4]) * 12 + int(label[5:]) - 1 for label in labels]


def cents(token):
    if not isinstance(token, str) or not re.fullmatch(r"[0-9]+\.[0-9]{2}", token):
        raise ValueError(f"Invalid Treasury amount {token!r}")
    return int(token.replace(".", ""))


def build_treasury(payload, *, months=None, expected_count=6525):
    months = civic.months(2000) if months is None else months
    data, meta, links = payload["data"], payload["meta"], payload["links"]
    if (
        not len(data) == meta["count"] == meta["total-count"] == expected_count
        or meta["total-pages"] != 1
        or links["prev"] is not None
        or links["next"] is not None
        or any(meta["dataTypes"][field] != "CURRENCY" for field in DEBT)
    ):
        raise ValueError("Incomplete or unexpected Treasury response")

    last = {}
    previous = ""
    for row in data:
        day = row["record_date"]
        if (
            not isinstance(day, str)
            or date.fromisoformat(day).isoformat() != day
            or day <= previous
        ):
            raise ValueError(f"Invalid or unordered Treasury date {day!r}")
        previous = day
        total, public, internal = (row[field] for field in DEBT)
        total = cents(total)
        if public == internal == "null":
            public = internal = None
        else:
            public, internal = cents(public), cents(internal)
            # The published 2011-02-01 total differs by three cents.
            if abs(total - public - internal) > 3:
                raise ValueError(f"Debt components disagree on {day}")
        last[day[:7]] = (total, public, internal)
    if list(last) != months:
        raise ValueError("Incomplete Treasury month coverage")

    _, credit, note, url, *_ = BALANCES["treasury_debt"]
    series = []
    for name, amounts in zip(DEBT.values(), zip(*last.values()), strict=True):
        values = [v / 100_000_000_000 if v is not None else None for v in amounts]
        if sum(v is not None for v in values) < 2:
            raise ValueError(f"Insufficient Treasury coverage for {name}")
        series.append((name, "USD bn", values))
    return rec(
        "US", "United States", "North America", credit, url, note,
        "Month", month_axis(months), months, series, overlay=True,
    )


def parse_ecb(text, keys, months):
    """Keep each published decimal and its metadata together, independent of CSV order."""
    reader = csv.DictReader(io.StringIO(text), strict=True)
    headers = reader.fieldnames or []
    required = {
        "KEY", "FREQ", "CURRENCY", "CURRENCY_DENOM", "EXR_TYPE", "EXR_SUFFIX",
        "TIME_PERIOD", "OBS_VALUE", "OBS_STATUS", "OBS_CONF", "TIME_FORMAT",
        "COLLECTION", "UNIT", "UNIT_MULT", "UNIT_INDEX_BASE", "SOURCE_AGENCY",
        "TITLE", "TITLE_COMPL", "DECIMALS",
    }
    if not required.issubset(headers) or len(headers) != len(set(headers)):
        raise ValueError("Invalid ECB header")
    metadata = {}
    samples = {key: {} for key in keys}
    for row in reader:
        if None in row or None in row.values():
            raise ValueError(f"Malformed ECB row {reader.line_num}")
        key = row["KEY"]
        month = row.pop("TIME_PERIOD")
        token = row.pop("OBS_VALUE")
        status = row.pop("OBS_STATUS")
        if key not in samples or month in samples[key] or status not in {"A", "P"}:
            raise ValueError(f"Unexpected or duplicate ECB row {key} {month} {status}")
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", token):
            raise ValueError(f"Invalid ECB value {token!r}")
        value = float(token)
        if (
            not math.isfinite(value)
            or value <= 0
            or Decimal(str(value)) != Decimal(token)
        ):
            raise ValueError(f"Cannot preserve ECB value {token!r}")
        if metadata.setdefault(key, row) != row:
            raise ValueError(f"Inconsistent ECB metadata for {key}")
        samples[key][month] = (value, "p" if status == "P" else "")

    result = {}
    for key, observations in samples.items():
        if observations.keys() != set(months):
            raise ValueError(f"Unexpected ECB month coverage for {key}")
        info = metadata[key]
        _, freq, currency, denom, kind, suffix = key.split(".")
        expected = {
            "FREQ": freq, "CURRENCY": currency, "CURRENCY_DENOM": denom,
            "EXR_TYPE": kind, "EXR_SUFFIX": suffix, "TIME_FORMAT": "P1M",
            "COLLECTION": "A", "OBS_CONF": "F", "UNIT_MULT": "0",
            "UNIT_INDEX_BASE": "99Q1=100",
            "UNIT": "POINTS" if key in EFFECTIVE else currency,
            "SOURCE_AGENCY": "DE2" if key in EFFECTIVE else "4F0",
            "DECIMALS": {"GBP": "5", "JPY": "2"}.get(currency, "4"),
        }
        if not expected.items() <= info.items() or not all(
            info[k].strip() for k in ("TITLE", "TITLE_COMPL")
        ):
            raise ValueError(f"Unexpected ECB series metadata for {key}")
        values, flags = zip(*(observations[month] for month in months))
        result[key] = info, values, flags
    return result


def build_exchange(effective, bilateral, *, months=None):
    months = civic.months(1999) if months is None else months
    _, credit, *_ = BALANCES["euro_exchange"]
    data = parse_ecb(effective, EFFECTIVE, months)
    data.update(parse_ecb(bilateral, BILATERAL, months))
    places = {"EER-40": EFFECTIVE}
    places.update({code: {key: code} for key, code in BILATERAL.items()})
    rows = []
    for place, fields in places.items():
        first = next(iter(fields))
        index = place == "EER-40"
        name = "Euro EER-40" if index else data[first][0]["TITLE"]
        unit = "1999 Q1=100" if index else place + "/EUR"
        series, flags, details = [], [], []
        for key, label in fields.items():
            info, values, status = data[key]
            details.append(f"{info['TITLE']} ({key})")
            series.append((label, unit, values))
            flags.append(status)
        scale = unit if index else f"{place} per euro"
        note = f"Monthly averages ({scale}). " + ". ".join(details) + "."
        row = rec(
            place, name, "Euro exchange rates", credit, ECB_DATA + "/" + first,
            note, "Month", month_axis(months), months, series, overlay=index,
        )
        for field, key, status in zip(row["series"], fields, flags, strict=True):
            field["source_metadata"] = data[key][0]
            field["source_status"] = ["P" if flag == "p" else "A" for flag in status]
        rows.append(with_flags(row, flags))
    return rows


def main():
    for group, (code, _) in ACCOUNTS.items():
        url = civic.API + code + "?lang=EN&freq=A&sector=S13&unit=PC_GDP"
        if group == "fiscal_balance":
            url += "&na_item=B9&na_item=GD"
        table = json.loads(get(f"es-{code}.json", url).read_bytes())
        emit(group, build_accounts(group, table))
    payload = json.loads(get("treasury-debt.json", TREASURY_URL).read_bytes())
    emit("treasury_debt", [build_treasury(payload)])
    effective = get("ecb-effective.csv", ECB_API + "E03.EUR.EN00+ERC0.A" + ECB_PERIOD)
    fx = get("ecb-fx.csv", ECB_API + "+".join(CURRENCIES) + ".EUR.SP00.A" + ECB_PERIOD)
    rows = build_exchange(
        effective.read_text(encoding="utf-8-sig"), fx.read_text(encoding="utf-8-sig")
    )
    emit("euro_exchange", rows)


if __name__ == "__main__":
    main()
