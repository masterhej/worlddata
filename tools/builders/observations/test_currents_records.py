"""Offline unit tests for tools/builders/observations/currents_records.py and currents_books.py."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import currents_books
import currents_records
import pack
import rebuild


def _validate_group(group, rows):
    shape = currents_books.CURRENTS[group][0]
    for row in rows:
        pack.validate(dict(row, shape=shape))


def _make_jsonstat(dims, geo_labels, entries, status=None):
    dim_ids = list(dims)
    dimension = {}
    index_map = {}
    for axis in dim_ids:
        keys = list(dims[axis])
        index_map[axis] = {key: i for i, key in enumerate(keys)}
        category = {"index": index_map[axis]}
        if axis == "geo":
            category["label"] = dict(geo_labels)
        dimension[axis] = {"category": category}
    strides = {}
    stride = 1
    for axis in reversed(dim_ids):
        strides[axis] = stride
        stride *= len(dims[axis])
    values = {}
    flags = {}
    for coords, value in entries:
        offset = sum(index_map[axis][coords[axis]] * strides[axis] for axis in dim_ids)
        key = str(offset)
        values[key] = value
        if status:
            tkey = tuple(coords[axis] for axis in dim_ids)
            if tkey in status:
                flags[key] = status[tkey]
    table = {
        "id": dim_ids,
        "size": [len(dims[axis]) for axis in dim_ids],
        "dimension": dimension,
        "value": values,
    }
    if flags:
        table["status"] = flags
    return table


def _semester_range(start_year, end_year, *, include_2026_s1=True):
    out = [f"{y}-S{s}" for y in range(start_year, end_year + 1) for s in (1, 2)]
    if include_2026_s1:
        out.append("2026-S1")
    return out


def _energy_fixture(
    table_code,
    siec,
    nrg_cons,
    *,
    base_price,
    include_gas_for_is=True,
    mt_limit=4,
):
    times = _semester_range(1985, 2025, include_2026_s1=True)
    active_times = _semester_range(2007, 2025, include_2026_s1=True)
    geos = {
        "DE": "Germany",
        "EU27_2020": "European Union - 27 countries (from 2020)",
        "EA": "Euro area (EA11-1999, EA12-2001, EA20-2023)",
        "EA20": "Euro area - 20 countries (from 2023)",
        "IS": "Iceland",
        "MT": "Malta",
        "CY": "Cyprus",
    }
    taxes = ["X_TAX", "I_TAX"]
    entries = []
    status = {}
    kept_flags = {0: "e", 1: "p", 2: "pe", 3: "d", 4: "i"}
    blank_flags = {5: "b", 6: "be", 7: "c", 8: "|C", 9: "u"}

    for idx, sem in enumerate(active_times):
        for tax in taxes:
            tax_bump = 0.08 if tax == "I_TAX" else 0.0
            for geo, geo_bump in (
                ("DE", 0.05),
                ("EU27_2020", 0.02),
                ("EA", 0.03),
                ("EA20", 0.03),
            ):
                val = round(base_price + tax_bump + geo_bump + idx * 0.002, 4)
                entries.append(
                    (
                        {
                            "freq": "S",
                            "siec": siec,
                            "nrg_cons": nrg_cons,
                            "unit": "KWH",
                            "tax": tax,
                            "currency": "EUR",
                            "geo": geo,
                            "time": sem,
                        },
                        val,
                    )
                )
                if table_code == "nrg_pc_204" and geo == "DE" and tax == "I_TAX":
                    skey = ("S", siec, nrg_cons, "KWH", tax, "EUR", geo, sem)
                    if idx in kept_flags:
                        status[skey] = kept_flags[idx]
                    elif idx in blank_flags:
                        status[skey] = blank_flags[idx]
            if include_gas_for_is or idx == 0:
                entries.append(
                    (
                        {
                            "freq": "S",
                            "siec": siec,
                            "nrg_cons": nrg_cons,
                            "unit": "KWH",
                            "tax": tax,
                            "currency": "EUR",
                            "geo": "IS",
                            "time": sem,
                        },
                        round(base_price + tax_bump + 0.01 + idx * 0.001, 4),
                    )
                )
            # MT gets mt_limit semesters per table (4 + 4 + 2 = 10 total primary observations).
            if idx < mt_limit:
                entries.append(
                    (
                        {
                            "freq": "S",
                            "siec": siec,
                            "nrg_cons": nrg_cons,
                            "unit": "KWH",
                            "tax": tax,
                            "currency": "EUR",
                            "geo": "MT",
                            "time": sem,
                        },
                        round(base_price + tax_bump + 0.005 + idx * 0.001, 4),
                    )
                )
            # CY gets only 3 semesters per table (3 + 3 + 3 = 9 total primary observations < 10).
            if idx < 3:
                entries.append(
                    (
                        {
                            "freq": "S",
                            "siec": siec,
                            "nrg_cons": nrg_cons,
                            "unit": "KWH",
                            "tax": tax,
                            "currency": "EUR",
                            "geo": "CY",
                            "time": sem,
                        },
                        round(base_price + tax_bump + idx * 0.001, 4),
                    )
                )

    return _make_jsonstat(
        {
            "freq": ["S"],
            "siec": [siec],
            "nrg_cons": [nrg_cons],
            "unit": ["KWH"],
            "tax": taxes,
            "currency": ["EUR"],
            "geo": list(geos),
            "time": times,
        },
        geos,
        entries,
        status,
    )


def _air_fixture():
    times = [f"{y}-Q{q}" for y in range(1993, 2026) for q in range(1, 5)] + [
        "2026-Q1",
        "2026-Q2",
        "2026-Q3",
    ]
    active_times = [f"{y}-Q{q}" for y in range(2004, 2026) for q in range(1, 5)] + [
        "2026-Q1",
        "2026-Q2",
        "2026-Q3",
    ]
    schedules = ["TOTAL", "SCHED", "NSCHED", "UNK"]
    geos = {
        "DE": "Germany",
        "ES": "Spain",
        "EU27_2020": "European Union - 27 countries (from 2020)",
        "EA19": "Euro area - 19 countries",
        "LU": "Luxembourg",
        "MT": "Malta",
    }
    entries = []
    status = {}
    kept_flags = {0: "e", 1: "p", 2: "pe", 3: "d", 4: "i"}
    blank_flags = {5: "b", 6: "c", 7: "u", 8: "|C"}

    for idx, qtr in enumerate(active_times):
        for geo, scale in (("DE", 1_000_000), ("ES", 850_000), ("EU27_2020", 4_500_000)):
            total = scale + idx * 10_000
            sched = int(total * 0.9)
            nsched = int(total * 0.09)
            unk = total - sched - nsched
            for sch, val in (
                ("TOTAL", total),
                ("SCHED", sched),
                ("NSCHED", nsched),
                ("UNK", unk),
            ):
                entries.append(
                    (
                        {
                            "freq": "Q",
                            "unit": "PAS",
                            "tra_meas": "PAS_CRD",
                            "tra_cov": "TOTAL",
                            "schedule": sch,
                            "geo": geo,
                            "time": qtr,
                        },
                        val,
                    )
                )
            if geo == "DE":
                skey = ("Q", "PAS", "PAS_CRD", "TOTAL", "TOTAL", "DE", qtr)
                if idx in kept_flags:
                    status[skey] = kept_flags[idx]
                elif idx in blank_flags:
                    status[skey] = blank_flags[idx]

        # LU has >= 12 quarters for TOTAL and SCHED, only 1 observation for NSCHED -> drop NSCHED.
        if idx < 20:
            for sch, val in (("TOTAL", 250_000 + idx * 500), ("SCHED", 240_000 + idx * 500)):
                entries.append(
                    (
                        {
                            "freq": "Q",
                            "unit": "PAS",
                            "tra_meas": "PAS_CRD",
                            "tra_cov": "TOTAL",
                            "schedule": sch,
                            "geo": "LU",
                            "time": qtr,
                        },
                        val,
                    )
                )
            if idx == 0:
                entries.append(
                    (
                        {
                            "freq": "Q",
                            "unit": "PAS",
                            "tra_meas": "PAS_CRD",
                            "tra_cov": "TOTAL",
                            "schedule": "NSCHED",
                            "geo": "LU",
                            "time": qtr,
                        },
                        5_000,
                    )
                )

        # MT has only 10 quarters in TOTAL -> excluded (< 12).
        if idx < 10:
            entries.append(
                (
                    {
                        "freq": "Q",
                        "unit": "PAS",
                        "tra_meas": "PAS_CRD",
                        "tra_cov": "TOTAL",
                        "schedule": "TOTAL",
                        "geo": "MT",
                        "time": qtr,
                    },
                    120_000 + idx * 1_000,
                )
            )

        # EA19 should be skipped because it is not EU27_2020 or a 2-letter geo.
        entries.append(
            (
                {
                    "freq": "Q",
                    "unit": "PAS",
                    "tra_meas": "PAS_CRD",
                    "tra_cov": "TOTAL",
                    "schedule": "TOTAL",
                    "geo": "EA19",
                    "time": qtr,
                },
                3_000_000,
            )
        )

    return _make_jsonstat(
        {
            "freq": ["Q"],
            "unit": ["PAS"],
            "tra_meas": ["PAS_CRD"],
            "tra_cov": ["TOTAL"],
            "schedule": schedules,
            "geo": list(geos),
            "time": times,
        },
        geos,
        entries,
        status,
    )


def _noaa_gml_csv(
    start_y,
    start_m,
    base_ppb,
    step_ppb,
    *,
    sentinel_ym=None,
    omit_ym=None,
    zero_unc_ym=None,
):
    lines = [
        "# NOAA Global Monitoring Laboratory",
        "# Dry-air mole fraction in ppb; -9.99 indicates missing value",
        "",
        "year,month,decimal,average,average_unc,trend,trend_unc",
    ]
    idx = 0
    for y in range(start_y, 2027):
        m_lo = start_m if y == start_y else 1
        m_hi = 8 if y == 2026 else 12
        for m in range(m_lo, m_hi + 1):
            if omit_ym == (y, m):
                idx += 1
                continue
            dec = y + (m - 0.5) / 12.0
            mean_val = base_ppb + idx * step_ppb
            trend_val = mean_val - 0.5
            unc_val = 0.0 if zero_unc_ym == (y, m) else 1.25
            if sentinel_ym == (y, m):
                mean_s, unc_s, trend_s = "-9.99", "-9.00", "-9.99"
            else:
                mean_s = f"{mean_val:.2f}"
                unc_s = f"{unc_val:.2f}"
                trend_s = f"{trend_val:.2f}"
            lines.append(f"{y},{m},{dec:.3f},{mean_s},{unc_s},{trend_s},0.85")
            idx += 1
    return "\n".join(lines) + "\n"


class CurrentsRecordsTests(unittest.TestCase):
    def test_currents_books_and_rebuild_contract(self):
        expected_shapes = {
            "energy_prices": "Signal",
            "air_transport": "Signal",
            "methane_nitrous": "Signal",
        }
        self.assertEqual(set(currents_books.CURRENTS), set(expected_shapes))
        for key, shape in expected_shapes.items():
            entry = currents_books.CURRENTS[key]
            self.assertGreaterEqual(len(entry), 4)
            self.assertEqual(entry[0], shape)
            self.assertTrue(entry[1].strip() and entry[1].isprintable())
            self.assertTrue(entry[2].strip() and entry[2].isprintable())
            for url in entry[3:]:
                self.assertTrue(url.startswith("https://"), url)
                self.assertNotIn(" ", url)

        self.assertIn("EUR/kWh", currents_books.CURRENTS["energy_prices"][2])
        self.assertIn("2025-S2", currents_books.CURRENTS["energy_prices"][2])
        self.assertIn("k pax", currents_books.CURRENTS["air_transport"][2])
        self.assertIn("2025-Q4", currents_books.CURRENTS["air_transport"][2])
        self.assertIn("distinct from radiative forcing", currents_books.CURRENTS["methane_nitrous"][2])
        self.assertIn("-9.99", currents_books.CURRENTS["methane_nitrous"][2])

        self.assertIn("currents", rebuild.EDITIONS)
        builders, outputs, groups, name, manifest = rebuild.edition_spec("currents")
        self.assertEqual(builders, ("currents_records", "currents_world"))
        self.assertEqual(
            outputs,
            (
                "currents.inc",
                "currents.z",
                "currents-world.inc",
                "currents-world.z",
                "currents-world-flags.z",
                "currents-series.md",
                "currents-inputs.sha256",
            ),
        )
        self.assertIs(groups, currents_books.CURRENTS)
        self.assertEqual(name, "currents")
        self.assertEqual(manifest, "currents-inputs.sha256")

    def test_energy_prices_combines_tables_flags_aggregates_and_omission(self):
        elec_hh = currents_records.JsonStatCube(
            "nrg_pc_204",
            _energy_fixture(
                "nrg_pc_204", "E7000", "KWH2500-4999", base_price=0.22, mt_limit=4
            ),
        )
        gas_hh = currents_records.JsonStatCube(
            "nrg_pc_202",
            _energy_fixture(
                "nrg_pc_202",
                "G3000",
                "GJ20-199",
                base_price=0.07,
                include_gas_for_is=False,
                mt_limit=4,
            ),
        )
        elec_non_hh = currents_records.JsonStatCube(
            "nrg_pc_205",
            _energy_fixture(
                "nrg_pc_205", "E7000", "MWH500-1999", base_price=0.14, mt_limit=2
            ),
        )

        rows = currents_records.build_energy_prices(elec_hh, gas_hh, elec_non_hh)
        _validate_group("energy_prices", rows)

        self.assertEqual([r["id"] for r in rows], ["DE", "EA", "EU", "IS", "MT"])
        by_id = {r["id"]: r for r in rows}

        self.assertEqual(by_id["EU"]["name"], "European Union")
        self.assertEqual(by_id["EA"]["name"], "Euro area")
        self.assertNotIn("EA20", by_id)
        # CY has 3 + 3 + 3 = 9 total non-null primary observations -> excluded (< 10).
        self.assertNotIn("CY", by_id)
        # MT has 4 + 4 + 2 = 10 total non-null primary observations across 4 semesters -> included.
        mt = by_id["MT"]
        self.assertEqual(mt["labels"], ["2007-S1", "2007-S2", "2008-S1", "2008-S2"])
        self.assertEqual(len(mt["series"]), 6)
        self.assertEqual(
            sum(
                v is not None
                for s in mt["series"]
                if s["name"].endswith("incl. tax")
                for v in s["values"]
            ),
            10,
        )

        de = by_id["DE"]
        self.assertTrue(de["overlay"])
        self.assertEqual(de["axis"], "Half-year")
        self.assertEqual(de["labels"][0], "2007-S1")
        self.assertEqual(de["labels"][-1], "2025-S2")
        self.assertNotIn("2026-S1", de["labels"])
        self.assertEqual(len(de["x"]), 38)
        self.assertEqual(de["x"][0], 2007 * 2)
        self.assertEqual(de["x"][1], 2007 * 2 + 1)
        self.assertEqual(de["x"][-1], 2025 * 2 + 1)
        self.assertEqual(
            [(s["name"], s["unit"]) for s in de["series"]],
            [
                ("Elec HH incl. tax", "EUR/kWh"),
                ("Elec HH ex-tax", "EUR/kWh"),
                ("Gas HH incl. tax", "EUR/kWh"),
                ("Gas HH ex-tax", "EUR/kWh"),
                ("Elec non-HH incl. tax", "EUR/kWh"),
                ("Elec non-HH ex-tax", "EUR/kWh"),
            ],
        )

        primary = de["series"][0]
        self.assertEqual(primary["flags"][:5], ("e", "p", "ep", "", "i"))
        self.assertTrue(all(v is None for v in primary["values"][5:10]))
        self.assertTrue(all(f == "" for f in primary["flags"][5:10]))

        # Iceland had only 1 gas reading -> both gas series omitted (<2 non-null).
        iceland = by_id["IS"]
        self.assertEqual(
            [s["name"] for s in iceland["series"]],
            [
                "Elec HH incl. tax",
                "Elec HH ex-tax",
                "Elec non-HH incl. tax",
                "Elec non-HH ex-tax",
            ],
        )

        bad_table = _energy_fixture("nrg_pc_204", "E7000", "KWH2500-4999", base_price=-0.5)
        bad_cube = currents_records.JsonStatCube("nrg_pc_204", bad_table)
        with self.assertRaises(ValueError):
            currents_records.build_energy_prices(bad_cube, gas_hh, elec_non_hh)

    def test_air_transport_scaling_flags_series_omission_and_2026_exclusion(self):
        cube = currents_records.JsonStatCube("avia_paoc", _air_fixture())
        rows = currents_records.build_air_transport(cube)
        _validate_group("air_transport", rows)

        self.assertEqual([r["id"] for r in rows], ["DE", "EU", "LU", "ES"])
        by_id = {r["id"]: r for r in rows}

        self.assertEqual(by_id["EU"]["name"], "European Union")
        self.assertNotIn("EA19", by_id)
        self.assertNotIn("MT", by_id)

        de = by_id["DE"]
        self.assertTrue(de["overlay"])
        self.assertEqual(de["axis"], "Quarter")
        self.assertEqual(de["labels"][0], "2004-Q1")
        self.assertEqual(de["labels"][-1], "2025-Q4")
        self.assertTrue(all(not lbl.startswith("2026") for lbl in de["labels"]))
        self.assertEqual(len(de["x"]), 88)
        self.assertEqual(de["x"][0], 2004 * 4)
        self.assertEqual(de["x"][-1], 2025 * 4 + 3)
        self.assertEqual(
            [(s["name"], s["unit"]) for s in de["series"]],
            [
                ("Total carried", "k pax"),
                ("Scheduled", "k pax"),
                ("Non-scheduled", "k pax"),
            ],
        )
        # Raw 1,000,000 passengers -> 1000.0 k pax.
        self.assertAlmostEqual(de["series"][0]["values"][0], 1000.0)
        self.assertAlmostEqual(de["series"][1]["values"][0], 900.0)
        self.assertAlmostEqual(de["series"][2]["values"][0], 90.0)

        total = de["series"][0]
        self.assertEqual(total["flags"][:5], ("e", "p", "ep", "", "i"))
        self.assertTrue(all(v is None for v in total["values"][5:9]))
        self.assertTrue(all(f == "" for f in total["flags"][5:9]))

        # Luxembourg has only 1 Non-scheduled reading -> dropped.
        lu = by_id["LU"]
        self.assertEqual(
            [s["name"] for s in lu["series"]],
            ["Total carried", "Scheduled"],
        )

    def test_methane_nitrous_sentinels_2026_exclusion_and_scales(self):
        ch4_csv = _noaa_gml_csv(
            1983,
            7,
            1625.0,
            0.6,
            sentinel_ym=(1984, 2),
            zero_unc_ym=(1983, 7),
        )
        n2o_csv = _noaa_gml_csv(
            2001,
            1,
            316.0,
            0.08,
            sentinel_ym=(2005, 6),
            omit_ym=(2005, 7),
        )

        ch4 = currents_records.parse_noaa_gml_monthly(
            ch4_csv,
            "global-ch4",
            "Global Methane (CH4)",
            "CH4",
            currents_records.NOAA_CH4_URL,
            start_ym=currents_records.CH4_START_YM,
        )
        n2o = currents_records.parse_noaa_gml_monthly(
            n2o_csv,
            "global-n2o",
            "Global Nitrous Oxide (N2O)",
            "N2O",
            currents_records.NOAA_N2O_URL,
            start_ym=currents_records.N2O_START_YM,
        )
        _validate_group("methane_nitrous", [ch4, n2o])

        self.assertFalse(ch4["overlay"])
        self.assertEqual(ch4["id"], "global-ch4")
        self.assertEqual(ch4["name"], "Global Methane (CH4)")
        self.assertEqual(ch4["region"], "Global marine boundary layer")
        self.assertEqual(ch4["axis"], "Month")
        self.assertEqual(len(ch4["x"]), 510)
        self.assertEqual(ch4["x"][0], 1983 * 12 + 6)
        self.assertEqual(ch4["x"][-1], 2025 * 12 + 11)
        self.assertEqual(ch4["labels"][0], "1983-07")
        self.assertEqual(ch4["labels"][-1], "2025-12")
        self.assertTrue(all(not lbl.startswith("2026") for lbl in ch4["labels"]))
        self.assertEqual(
            [(s["name"], s["unit"]) for s in ch4["series"]],
            [
                ("CH4 mean", "ppb"),
                ("CH4 trend", "ppb"),
                ("CH4 1-sigma unc.", "ppb"),
            ],
        )
        # 1983-07 unc = 0.0 is preserved, not treated as missing.
        self.assertEqual(ch4["series"][2]["values"][0], 0.0)
        # 1984-02 sentinels (-9.99 and -9.00 <= -9.0) -> None across all 3 series.
        idx_sentinel = ch4["labels"].index("1984-02")
        for s in ch4["series"]:
            self.assertIsNone(s["values"][idx_sentinel])

        self.assertFalse(n2o["overlay"])
        self.assertEqual(n2o["id"], "global-n2o")
        self.assertEqual(n2o["name"], "Global Nitrous Oxide (N2O)")
        self.assertEqual(n2o["region"], "Global marine boundary layer")
        self.assertEqual(len(n2o["x"]), 300)
        self.assertEqual(n2o["x"][0], 2001 * 12)
        self.assertEqual(n2o["x"][-1], 2025 * 12 + 11)
        self.assertEqual(n2o["labels"][0], "2001-01")
        self.assertEqual(n2o["labels"][-1], "2025-12")
        self.assertEqual(
            [(s["name"], s["unit"]) for s in n2o["series"]],
            [
                ("N2O mean", "ppb"),
                ("N2O trend", "ppb"),
                ("N2O 1-sigma unc.", "ppb"),
            ],
        )
        # Sentinel 2005-06 and omitted row 2005-07 both become None gaps.
        for gap_lbl in ("2005-06", "2005-07"):
            gap_idx = n2o["labels"].index(gap_lbl)
            for s in n2o["series"]:
                self.assertIsNone(s["values"][gap_idx])

        # Error cases: duplicate month, invalid month, missing columns.
        dup_csv = (
            "year,month,decimal,average,average_unc,trend,trend_unc\n"
            "2010,1,2010.042,1800.0,1.0,1799.0,0.8\n"
            "2010,1,2010.042,1801.0,1.0,1800.0,0.8\n"
        )
        with self.assertRaises(ValueError):
            currents_records.parse_noaa_gml_monthly(
                dup_csv, "global-ch4", "CH4", "CH4", currents_records.NOAA_CH4_URL, start_ym=(1983, 7)
            )
        bad_month = (
            "year,month,decimal,average,average_unc,trend,trend_unc\n"
            "2010,13,2010.042,1800.0,1.0,1799.0,0.8\n"
        )
        with self.assertRaises(ValueError):
            currents_records.parse_noaa_gml_monthly(
                bad_month, "global-ch4", "CH4", "CH4", currents_records.NOAA_CH4_URL, start_ym=(1983, 7)
            )
        with self.assertRaises(ValueError):
            currents_records.parse_noaa_gml_monthly(
                "year,month,average\n2010,1,1800.0\n",
                "global-ch4",
                "CH4",
                "CH4",
                currents_records.NOAA_CH4_URL,
                start_ym=(1983, 7),
            )

    def test_main_emits_all_three_currents_groups_and_exact_cache_files(self):
        expected_urls = {
            "es-nrg_pc_204.json": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/nrg_pc_204?format=JSON&lang=EN&currency=EUR&unit=KWH&nrg_cons=KWH2500-4999&tax=I_TAX&tax=X_TAX",
            "es-nrg_pc_202.json": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/nrg_pc_202?format=JSON&lang=EN&currency=EUR&unit=KWH&nrg_cons=GJ20-199&tax=I_TAX&tax=X_TAX",
            "es-nrg_pc_205.json": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/nrg_pc_205?format=JSON&lang=EN&currency=EUR&unit=KWH&nrg_cons=MWH500-1999&tax=I_TAX&tax=X_TAX",
            "es-avia_paoc.json": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/avia_paoc?format=JSON&lang=EN&freq=Q&unit=PAS&tra_meas=PAS_CRD&tra_cov=TOTAL",
            "noaa-ch4-mm-gl.csv": "https://gml.noaa.gov/webdata/ccgg/trends/ch4/ch4_mm_gl.csv",
            "noaa-n2o-mm-gl.csv": "https://gml.noaa.gov/webdata/ccgg/trends/n2o/n2o_mm_gl.csv",
        }
        payloads = {
            "es-nrg_pc_204.json": json.dumps(
                _energy_fixture("nrg_pc_204", "E7000", "KWH2500-4999", base_price=0.22)
            ),
            "es-nrg_pc_202.json": json.dumps(
                _energy_fixture("nrg_pc_202", "G3000", "GJ20-199", base_price=0.07)
            ),
            "es-nrg_pc_205.json": json.dumps(
                _energy_fixture("nrg_pc_205", "E7000", "MWH500-1999", base_price=0.14)
            ),
            "es-avia_paoc.json": json.dumps(_air_fixture()),
            "noaa-ch4-mm-gl.csv": _noaa_gml_csv(1983, 7, 1625.0, 0.6),
            "noaa-n2o-mm-gl.csv": _noaa_gml_csv(2001, 1, 316.0, 0.08),
        }

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fetched = {}

            def fake_get(name, url):
                fetched[name] = url
                p = tmp_path / name
                if not p.exists():
                    p.write_text(payloads[name], encoding="utf-8")
                return p

            emitted = {}
            with (
                mock.patch.object(currents_records, "get", side_effect=fake_get),
                mock.patch.object(
                    currents_records, "emit", side_effect=emitted.__setitem__
                ),
            ):
                currents_records.main()

        self.assertEqual(fetched, expected_urls)
        pack.check_groups(set(emitted), currents_books.CURRENTS)
        for group, rows in emitted.items():
            self.assertTrue(rows, group)
            _validate_group(group, rows)


if __name__ == "__main__":
    unittest.main()
