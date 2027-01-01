"""Offline parser and packed record tests for Balances."""

import json
import re
import unittest
import zlib

import balances_records as records
import pack
import rebuild
from io_data import FIXTURES


def accounts():
    # Deliberately reverse the item order and put an excluded aggregate first.
    dims = {
        "freq": ["A"], "unit": ["PC_GDP"], "sector": ["S13"],
        "geo": ["EA20", "DE", "EU27_2020"], "na_item": ["GD", "B9"],
        "time": list(map(str, range(1995, 2026))),
    }
    dimension = {k: {"category": {"index": v}} for k, v in dims.items()}
    dimension["geo"]["category"]["label"] = {
        "EA20": "Euro area", "DE": "Germany", "EU27_2020": "European Union",
    }
    return {
        "source": "ESTAT", "extension": {"id": "GOV_10DD_EDPT1"},
        "updated": "2026-10-21T11:00:00+0200",
        "id": list(dims), "size": list(map(len, dims.values())), "dimension": dimension,
        "value": ([70, 71] + [None] * 29 + [-3, 2, 0, 1, 4, 5] + [None] * 25) * 3,
        "status": dict(zip(map(str, range(155, 161)), ["e", "p", "i", "pe", "b", "|C"])),
    }


def tax_accounts():
    table = accounts()
    table["extension"]["id"] = "GOV_10A_TAXAG"
    table["updated"] = "2026-11-05T23:00:00+0100"
    items = ["D2", "D5", "D91", "D2_D5_D91", "D61", records.TAX_AND_CONTRIBUTIONS]
    table["dimension"]["na_item"]["category"]["index"] = items
    table["size"][4] = len(items)
    table["status"] = {}
    table["value"] = [v for v in [10, 11, 0, 21, 17, 37] for _ in range(31)] * 3
    return table


class AccountsTests(unittest.TestCase):
    def test_signed_flows_flags_gaps_and_selection(self):
        eu, de = records.build_accounts("fiscal_balance", accounts())
        pack.validate(dict(eu, shape="Signal"))
        self.assertEqual((eu["id"], de["id"]), ("EU", "DE"))
        self.assertEqual(eu["x"], list(range(1995, 2026)))
        self.assertEqual(eu["labels"][-1], "2025")
        self.assertFalse(eu["overlay"])
        flow, debt = eu["series"]
        self.assertEqual(flow["unit"], "% GDP")
        self.assertEqual(flow["values"][:7], [-3, 2, 0, 1, None, None, None])
        self.assertEqual(flow["flags"][:7], ("e", "p", "i", "ep", "", "", ""))
        self.assertEqual(debt["values"][:2], [70, 71])

    def test_tax_selection_excludes_other_aggregates(self):
        table = tax_accounts()
        eu, _ = records.build_accounts("tax_receipts", table)
        self.assertTrue(eu["overlay"])
        self.assertEqual([s["values"][0] for s in eu["series"]], [21, 37, 10, 11, 0])
        table["value"][-1] = -1
        with self.assertRaises(ValueError):
            records.build_accounts("tax_receipts", table)

    def test_only_estonia_can_omit_capital_taxes(self):
        table = tax_accounts()
        items = table["dimension"]["na_item"]["category"]["index"]
        start = (len(items) + items.index("D91")) * 31
        table["value"][start : start + 31] = [None] * 31
        with self.assertRaisesRegex(ValueError, "DE D91"):
            records.build_accounts("tax_receipts", table)
        geo = table["dimension"]["geo"]["category"]
        geo["index"][1] = "EE"
        del geo["label"]["DE"]
        geo["label"]["EE"] = "Estonia"
        eu, ee = records.build_accounts("tax_receipts", table)
        self.assertEqual((len(eu["series"]), len(ee["series"])), (5, 4))

    def test_rejects_other_eurostat_editions(self):
        tables = {"fiscal_balance": accounts(), "tax_receipts": tax_accounts()}
        for group, table in tables.items():
            for updated in (None, "2026-12-01T11:00:00+0100"):
                with self.subTest(group=group, updated=updated), self.assertRaisesRegex(
                    ValueError, "Unexpected Eurostat update"
                ):
                    records.build_accounts(group, dict(table, updated=updated))

    def test_invalid_dimensions_and_debt(self):
        for axis, wrong in (
            ("unit", "MIO_EUR"), ("freq", "Q"), ("sector", "S1311"),
            ("time", "1996"), ("time", "1995-Q1"), ("na_item", "B9"),
        ):
            table = accounts()
            table["dimension"][axis]["category"]["index"][0] = wrong
            with self.subTest(axis=axis, wrong=wrong), self.assertRaises(ValueError):
                records.build_accounts("fiscal_balance", table)
        for value in (-1, True, float("nan")):
            table = accounts()
            table["value"][124] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                records.build_accounts("fiscal_balance", table)


def treasury():
    rows = [
        ("2000-01-03", "5000000000.00", "3000000000.00", "2000000000.00"),
        ("2000-01-31", "4000000000.00", "null", "null"),
        ("2000-02-29", "5000000000.01", "3000000000.00", "2000000000.04"),
        ("2000-03-30", "6000000000.00", "4000000000.00", "2000000000.00"),
    ]
    return {
        "data": [dict(zip(("record_date", *records.DEBT), row)) for row in rows],
        "meta": {
            "count": 4, "total-count": 4, "total-pages": 1,
            "dataTypes": dict.fromkeys(records.DEBT, "CURRENCY"),
        },
        "links": {"prev": None, "next": None},
    }


class TreasuryTests(unittest.TestCase):
    def build(self, payload):
        return records.build_treasury(
            payload, months=["2000-01", "2000-02", "2000-03"], expected_count=4
        )

    def test_last_day_same_row_and_exact_conversion(self):
        row = self.build(treasury())
        pack.validate(dict(row, shape="Signal"))
        self.assertEqual(row["x"], [24000, 24001, 24002])
        self.assertEqual(row["labels"][-1], "2000-03")
        self.assertEqual([s["unit"] for s in row["series"]], ["USD bn"] * 3)
        self.assertEqual(
            [s["values"] for s in row["series"]],
            [[4, 5.00000000001, 6], [None, 3, 4], [None, 2.00000000004, 2]],
        )

    def test_invalid_dates_amounts_and_partial_pages(self):
        for field, value in (
            ("record_date", None), ("record_date", "20000229"),
            ("record_date", "2000-02-30"), ("record_date", "2000-01-31"),
            ("record_date", "2000-01-01"), ("record_date", "2000-03-01"),
            ("tot_pub_debt_out_amt", "null"), ("tot_pub_debt_out_amt", "NaN"),
            ("debt_held_public_amt", "null"), ("intragov_hold_amt", "-1.00"),
            ("intragov_hold_amt", "2000000000.05"),
        ):
            payload = treasury()
            payload["data"][2][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.build(payload)
        for key, value in (
            ("count", 3), ("total-count", 5), ("total-pages", 2), ("next", "page2"),
        ):
            payload = treasury()
            payload["links" if key == "next" else "meta"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.build(payload)
        with self.assertRaises(ValueError):
            records.build_treasury(treasury())
        payload = treasury()
        payload["meta"]["dataTypes"]["debt_held_public_amt"] = "PERCENTAGE"
        with self.assertRaises(ValueError):
            self.build(payload)


HEADER = (
    "KEY,FREQ,CURRENCY,CURRENCY_DENOM,EXR_TYPE,EXR_SUFFIX,TIME_PERIOD,OBS_VALUE,"
    "OBS_STATUS,OBS_CONF,TIME_FORMAT,COLLECTION,UNIT,UNIT_MULT,UNIT_INDEX_BASE,"
    "SOURCE_AGENCY,TITLE,TITLE_COMPL,DECIMALS\n"
)
USD = (
    "EXR.M.USD.EUR.SP00.A,M,USD,EUR,SP00,A,{},1.1708714285714283,"
    "{},F,P1M,A,USD,0,99Q1=100,4F0,Title,Complete title,4\n"
)
MONTHS = ["2025-11", "2025-12"]


class ExchangeTests(unittest.TestCase):
    def parse(self, csv):
        key = "EXR.M.USD.EUR.SP00.A"
        return records.parse_ecb(csv, [key], MONTHS)[key]

    def test_status_order_and_precision(self):
        info, values, flags = self.parse(
            HEADER + USD.format("2025-12", "A") + USD.format("2025-11", "P")
        )
        self.assertEqual(info["TITLE_COMPL"], "Complete title")
        self.assertEqual(flags, ("p", ""))
        self.assertEqual(values[0], 1.1708714285714283)

    def test_malformed_duplicate_and_partial_series(self):
        one = HEADER + USD.format("2025-11", "A")
        both = one + USD.format("2025-12", "A")
        for text in (
            one, both + USD.format("2025-11", "A"), both.replace("2025-12", "2025-13"),
            both.replace("OBS_CONF", "OBS_STATUS"), both.replace("SP00", "EN00"),
            both.replace(",EUR,", ",USD,"), both.replace(",USD,0", ",GBP,0"),
            both.replace(",F,P1M", ",F,P3M"), both.replace(",A,F,", ",B,F,"),
            both.replace("4F0", "other"), both.replace("Title", "Other", 1),
            both.replace("1.1708714285714283", "1.00000000000000001"),
            both.replace("1.1708714285714283", "NaN"),
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.parse(text)


class ArchiveTests(unittest.TestCase):
    def test_shipped_selections(self):
        _, _, groups, _, _ = rebuild.edition_spec("balances")
        self.assertEqual(
            list(groups),
            ["fiscal_balance", "tax_receipts", "treasury_debt", "euro_exchange"],
        )
        folder = FIXTURES / "observations"
        index = (folder / "balances.inc").read_text(encoding="utf-8")
        data = (folder / "balances.z").read_bytes()
        offsets = json.loads(re.search(r"BALANCES_OFFSETS: &\[usize\] = &(.+);", index)[1])
        self.assertEqual(offsets[-1], len(data))
        places = {}
        for group, block in zip(groups, index.split("pub(super) const ")[1:], strict=True):
            self.assertTrue(block.startswith(group.upper() + ":"))
            start = int(re.search(r"first: (\d+)", block)[1])
            ids = re.findall(r'Place::new\("([^"]+)"', block)
            places[group] = {
                key: json.loads(zlib.decompress(data[offsets[i]:offsets[i + 1]]))
                for i, key in enumerate(ids, start)
            }
        fiscal, taxes, debt, exchange = places.values()
        self.assertEqual(next(iter(fiscal)), "EU")
        self.assertIsNone(fiscal["IT"]["series"][0]["values"][15])
        self.assertEqual(fiscal["DE"]["series"][0]["values"][0], -9.4)
        self.assertEqual(next(iter(taxes)), "EU")
        self.assertEqual(
            [s["values"][-1] for s in taxes["EU"]["series"]],
            [26.3, 39.6, 12.8, 13.2, 0.3],
        )
        self.assertEqual(taxes["DE"]["series"][0]["flags"][-1], "p")
        self.assertEqual(len(taxes["EE"]["series"]), 4)
        self.assertIsNone(debt["US"]["series"][1]["values"][36])
        self.assertEqual(debt["US"]["series"][0]["values"][-1], 38514.00918423272)
        self.assertEqual(
            list(exchange), ["EER-40", "USD", "GBP", "JPY", "CHF", "CAD", "AUD"]
        )
        for place, row in exchange.items():
            index = place == "EER-40"
            keys = records.EFFECTIVE if index else [f"EXR.M.{place}.EUR.SP00.A"]
            self.assertNotIn("FREQ=", row["note"])
            self.assertNotIn("UNIT_MULT=", row["note"])
            for key, field in zip(keys, row["series"], strict=True):
                info = field["source_metadata"]
                self.assertEqual(info["KEY"], key)
                self.assertEqual(info["UNIT_MULT"], "0")
                self.assertEqual(info["UNIT"], "POINTS" if index else place)
                self.assertEqual(info["SOURCE_AGENCY"], "DE2" if index else "4F0")
                self.assertIn(key, row["note"])
                self.assertEqual(row["note"].count(info["TITLE"]), 1)
                self.assertTrue(info["TITLE_COMPL"])
                flags = field.get("flags", [""] * len(row["labels"]))
                statuses = ["P" if f == "p" else "A" for f in flags]
                self.assertEqual(field["source_status"], statuses)
        eer = exchange["EER-40"]
        self.assertEqual((eer["x"][0], eer["x"][-1]), (23988, 24311))
        self.assertEqual(eer["series"][1]["flags"][-3], "p")
        self.assertEqual(eer["series"][0]["unit"], "1999 Q1=100")
        self.assertIn("EXR.M.E03.EUR.ERC0.A", eer["note"])
        self.assertEqual(exchange["USD"]["credit"], "Source: ECB statistics")
        self.assertIn("US dollar/Euro ECB reference exchange rate", exchange["USD"]["note"])
        self.assertEqual(exchange["USD"]["series"][0]["unit"], "USD/EUR")
        self.assertEqual(exchange["USD"]["series"][0]["values"][-1], 1.1708714285714283)


if __name__ == "__main__":
    unittest.main()
