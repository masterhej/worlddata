"""Offline unit tests for tools/builders/observations/pulse_records.py and pulse_books.py."""

import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

import pack
import pulse_books
import pulse_records
import rebuild
import society_records


def _validate_group(group, rows):
    shape = pulse_books.PULSE[group][0]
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


def _hadcrut5_csv(offset=0.0):
    lines = [
        "Time,Anomaly (deg C),Lower confidence limit (2.5%),Upper confidence limit (97.5%)"
    ]
    for y in range(1850, 2027):
        anom = round(-0.35 + (y - 1850) * 0.009 + offset, 3)
        lines.append(f"{y},{anom:.3f},{anom - 0.12:.3f},{anom + 0.12:.3f}")
    return "\n".join(lines) + "\n"


def _noaa_globaltemp_csv(offset=0.0):
    lines = [
        "# Global Land and Ocean Temperature Anomalies",
        "# Units: Degrees Celsius",
        "# Base Period: 1901-2000",
        "Year,Departure from Average",
    ]
    for y in range(1850, 2026):
        val = "-999.0" if y == 1860 else f"{-0.25 + (y - 1850) * 0.008 + offset:.3f}"
        lines.append(f"{y},{val}")
    return "\n".join(lines) + "\n"


def _nasa_gistemp_csv(offset=0.0):
    lines = [
        "Land-Ocean: Global Means",
        "Year,Jan,Feb,Mar,Apr,May,Jun,Jul,Aug,Sep,Oct,Nov,Dec,J-D,D-N,DJF,MAM,JJA,SON",
    ]
    for y in range(1880, 2027):
        base = -0.2 + (y - 1880) * 0.009 + offset
        jd = f"{base:.2f}"
        djf = "***" if y == 1880 else f"{base - 0.05:.2f}"
        jja = f"{base + 0.04:.2f}"
        months = ",".join(f"{base:.2f}" for _ in range(12))
        lines.append(f"{y},{months},{jd},{jd},{djf},{jd},{jja},{jd}")
    return "\n".join(lines) + "\n"


def _noaa_aggi_csv():
    lines = [
        ",Radiative Forcing (W m-2),,,,,,,CO2-eq,AGGI,AGGI",
        "Year,CO2,CH4,N2O,CFC*,HCFCs,HFCs*,Total,Total,1990 = 1,change *",
    ]
    for i, y in enumerate(range(1979, 2026)):
        co2 = 1.02 + i * 0.025
        ch4 = 0.42 + i * 0.003
        n2o = 0.11 + i * 0.002
        cfcs = 0.18 + min(i, 15) * 0.01
        hcfcs = 0.01 + i * 0.001
        hfcs = 0.001 + i * 0.001
        total_w = co2 + ch4 + n2o + cfcs + hcfcs + hfcs
        co2eq = 375.0 + i * 3.2
        aggi = 0.78 + i * 0.016
        yoy = "" if y == 1979 else f"{1.2 + (i % 4) * 0.3:.2f}"
        lines.append(
            f"{y},{co2:.3f},{ch4:.3f},{n2o:.3f},{cfcs:.3f},{hcfcs:.3f},"
            f"{hfcs:.3f},{total_w:.3f},{co2eq:.1f},{aggi:.3f},{yoy}"
        )
    lines.append("*CFCs include CFC-11 and CFC-12.")
    return "\n".join(lines) + "\n"


def _nsidc_csv(month, region_code, offset=0.0):
    lines = ["year, mo,source_dataset, region, extent,   area"]
    for y in range(1979, 2027):
        if y == 1987 and month == 12:
            ext, area = "-9999", "-9999"
        elif y == 1988 and month == 1:
            ext, area = "-999.0", "-999.0"
        else:
            val = 10.5 + offset + (month % 6) * 0.4 - (y - 1979) * 0.03
            ext = f"{val:.2f}"
            area = f"{val - 1.2:.2f}"
        lines.append(f"{y}, {month:02d}, GSFC, {region_code}, {ext}, {area}")
    return "\n".join(lines) + "\n"


def _hot_aloha_txt():
    header = "\t".join(
        [
            "cruise",
            "days",
            "date",
            "temp",
            "sal",
            "phos",
            "sil",
            "DIC",
            "TA",
            "nDIC",
            "nTA",
            "pHmeas_25C",
            "pHmeas_insitu",
            "pHcalc_25C",
            "pHcalc_insitu",
            "pCO2calc_insitu",
            "pCO2calc_20C",
            "aragsatcalc_insitu",
            "calcsatcalc_insitu",
            "freeCO2_insitu",
            "carbonate_insitu",
            "notes",
        ]
    )
    rows = [
        "Hawaii Ocean Time-series (HOT) Station ALOHA Surface CO2",
        "Citation: Dore et al.",
        "Line 3",
        "Line 4",
        "Line 5",
        "Line 6",
        "Line 7",
        "Missing value = -999",
        header,
        # Intentionally out of order + duplicate day 4114 + -999 sentinels.
        "111\t4114\t6-Jan-00\t24.1\t35.10\t0.05\t1.1\t1970.5\t2305.0\t1965\t2298\t7.99\t8.081\t7.98\t8.079\t355.2\t300\t3.65\t5.5\t10.1\t220\t",
        "111\t4114\t6-Jan-00\t29.9\t39.99\t0.05\t1.1\t9999.0\t9999.0\t1965\t2298\t7.99\t7.111\t7.98\t7.111\t999.0\t300\t1.00\t5.5\t10.1\t220\tdup",
        "1\t30\t31-Oct-88\t25.2\t34.95\t0.04\t1.0\t1960.0\t2301.0\t1960\t2300\t8.01\t-999\t8.00\t8.102\t330.4\t280\t3.85\t5.8\t9.5\t230\t",
        "243\t8658\t15-Jun-12\t25.8\t35.22\t0.06\t1.2\t-999\t2310.0\t1975\t2305\t7.96\t8.058\t7.95\t8.055\t382.0\t320\t3.50\t5.3\t10.9\t212\t",
        "353\t13229\t20-Dec-24\t24.6\t35.30\t0.07\t1.3\t2015.0\t2315.0\t1995\t2308\t7.93\t8.031\t7.92\t8.028\t415.6\t345\t3.32\t5.0\t11.8\t201\t",
    ]
    return "\n".join(rows) + "\n"


def _renewable_fixture():
    years = [str(y) for y in range(2004, 2026)]
    bals = ["REN", "REN_ELC", "REN_HEAT_CL", "REN_TRA"]
    geos = {
        "SE": "Sweden",
        "DE": "Germany",
        "MT": "Malta",
        "EU27_2020": "European Union",
    }
    entries = []
    status = {}
    kept_flags = {0: "e", 1: "p", 2: "pe", 3: "d", 4: "i"}
    blank_flags = {5: "b", 6: "|C", 7: "u", 8: "c"}
    for i, year in enumerate(years):
        for bal in bals:
            val = 38.0 + i * 1.1 if bal == "REN" else 20.0 + i * 0.8
            entries.append(
                (
                    {"freq": "A", "nrg_bal": bal, "unit": "PC", "geo": "SE", "time": year},
                    val,
                )
            )
            if bal == "REN":
                key = ("A", bal, "PC", "SE", year)
                if i in kept_flags:
                    status[key] = kept_flags[i]
                elif i in blank_flags:
                    status[key] = blank_flags[i]
            entries.append(
                (
                    {"freq": "A", "nrg_bal": bal, "unit": "PC", "geo": "DE", "time": year},
                    10.0 + i * 0.7,
                )
            )
            entries.append(
                (
                    {
                        "freq": "A",
                        "nrg_bal": bal,
                        "unit": "PC",
                        "geo": "EU27_2020",
                        "time": year,
                    },
                    18.0 + i * 0.5,
                )
            )
            if i < 7:
                entries.append(
                    (
                        {
                            "freq": "A",
                            "nrg_bal": bal,
                            "unit": "PC",
                            "geo": "MT",
                            "time": year,
                        },
                        5.0 + i * 0.3,
                    )
                )
    return _make_jsonstat(
        {"freq": ["A"], "nrg_bal": bals, "unit": ["PC"], "geo": list(geos), "time": years},
        geos,
        entries,
        status,
    )


def _waste_fixture():
    years = [str(y) for y in range(1995, 2025)]
    ops = ["GEN", "RCY_M", "RCY_C_D", "DSP_I_RCV_E", "DSP_L_OTH"]
    geos = {"DE": "Germany", "FR": "France", "CY": "Cyprus"}
    entries = []
    status = {}
    for i, year in enumerate(years):
        for j, op in enumerate(ops):
            if i < 15:
                entries.append(
                    (
                        {
                            "freq": "A",
                            "wst_oper": op,
                            "unit": "KG_HAB",
                            "geo": "DE",
                            "time": year,
                        },
                        550.0 - j * 80.0 + i,
                    )
                )
                if op == "GEN" and i == 2:
                    status[("A", op, "KG_HAB", "DE", year)] = "b"
            if i < 10:
                entries.append(
                    (
                        {
                            "freq": "A",
                            "wst_oper": op,
                            "unit": "KG_HAB",
                            "geo": "FR",
                            "time": year,
                        },
                        500.0 - j * 70.0 + i,
                    )
                )
            if i < 5:
                entries.append(
                    (
                        {
                            "freq": "A",
                            "wst_oper": op,
                            "unit": "KG_HAB",
                            "geo": "CY",
                            "time": year,
                        },
                        480.0 - j * 60.0,
                    )
                )
    return _make_jsonstat(
        {
            "freq": ["A"],
            "wst_oper": ops,
            "unit": ["KG_HAB"],
            "geo": list(geos),
            "time": years,
        },
        geos,
        entries,
        status,
    )


def _rd_fixture():
    years = [str(y) for y in range(1980, 2026)]
    sectors = ["TOTAL", "BES", "HES", "GOV"]
    geos = {"DE": "Germany", "SE": "Sweden", "LU": "Luxembourg"}
    entries = []
    for i, year in enumerate(years):
        for j, sector in enumerate(sectors):
            entries.append(
                (
                    {
                        "freq": "A",
                        "sectperf": sector,
                        "unit": "PC_GDP",
                        "geo": "DE",
                        "time": year,
                    },
                    2.5 - j * 0.5 + (i % 5) * 0.05,
                )
            )
            entries.append(
                (
                    {
                        "freq": "A",
                        "sectperf": sector,
                        "unit": "PC_GDP",
                        "geo": "SE",
                        "time": year,
                    },
                    3.0 - j * 0.6 + (i % 4) * 0.05,
                )
            )
            if 1995 <= int(year) <= 2000:
                entries.append(
                    (
                        {
                            "freq": "A",
                            "sectperf": sector,
                            "unit": "PC_GDP",
                            "geo": "LU",
                            "time": year,
                        },
                        1.2 - j * 0.2,
                    )
                )
    return _make_jsonstat(
        {
            "freq": ["A"],
            "sectperf": sectors,
            "unit": ["PC_GDP"],
            "geo": list(geos),
            "time": years,
        },
        geos,
        entries,
    )


def _census_bds_csv():
    header = (
        "year,firms,estabs,emp,denom,estabs_entry,estabs_entry_rate,"
        "estabs_exit,estabs_exit_rate,job_creation,job_creation_births,"
        "job_creation_continuers,job_creation_rate_births,job_creation_rate,"
        "job_destruction,job_destruction_deaths,job_destruction_continuers,"
        "job_destruction_rate_deaths,job_destruction_rate,net_job_creation,"
        "net_job_creation_rate,reallocation_rate"
    )
    lines = [header]
    for i, y in enumerate(range(1978, 2024)):
        firms = 3_500_000 + i * 40_000
        estabs = 4_200_000 + i * 65_000
        emp = 70_000_000 + i * 1_400_000
        jc = "D" if y == 1978 else str(12_000_000 + i * 150_000)
        jd = 10_000_000 + i * 130_000
        net_rate = -5.4 if y == 2009 else (-3.2 if y == 2020 else 1.8)
        lines.append(
            f"{y},{firms},{estabs},{emp},{emp},450000,10.5,400000,9.4,"
            f"{jc},4000000,8000000,5.2,15.4,{jd},3500000,6500000,4.8,"
            f"13.6,2000000,{net_rate:.1f},27.2"
        )
    return "\n".join(lines) + "\n"


class PulseRecordsTests(unittest.TestCase):
    def test_pulse_books_and_rebuild_contract(self):
        expected_shapes = {
            "temp_benchmarks": "Signal",
            "ghg_forcing": "Signal",
            "sea_ice_index": "Seasons",
            "ocean_chemistry": "Signal",
            "renewable_shares": "Signal",
            "municipal_waste": "Volume",
            "rd_intensity": "Signal",
            "business_dynamics": "Signal",
        }
        self.assertEqual(set(pulse_books.PULSE), set(expected_shapes))
        for key, shape in expected_shapes.items():
            entry = pulse_books.PULSE[key]
            self.assertGreaterEqual(len(entry), 4)
            self.assertEqual(entry[0], shape)
            self.assertTrue(entry[1].strip() and entry[1].isprintable())
            self.assertTrue(entry[2].strip() and entry[2].isprintable())
            for url in entry[3:]:
                self.assertTrue(url.startswith("https://"), url)
                self.assertNotIn(" ", url)

        self.assertIn("1961-1990", pulse_books.PULSE["temp_benchmarks"][2])
        self.assertIn("1901-2000", pulse_books.PULSE["temp_benchmarks"][2])
        self.assertIn("1951-1980", pulse_books.PULSE["temp_benchmarks"][2])
        self.assertIn("distinct from annual emissions", pulse_books.PULSE["ghg_forcing"][2])
        self.assertIn("thickness or volume", pulse_books.PULSE["sea_ice_index"][2])
        self.assertIn("logarithmic", pulse_books.PULSE["ocean_chemistry"][2])
        self.assertIn("distinct from establishments", pulse_books.PULSE["business_dynamics"][2])

        self.assertIn("pulse", rebuild.EDITIONS)
        builders, outputs, groups, name, manifest = rebuild.edition_spec("pulse")
        self.assertEqual(builders, ("pulse_records", "pulse_world"))
        self.assertEqual(
            outputs,
            (
                "pulse.inc",
                "pulse.z",
                "pulse-world.inc",
                "pulse-world.z",
                "pulse-world-flags.z",
                "pulse-series.md",
                "pulse-inputs.sha256",
            ),
        )
        self.assertIs(groups, pulse_books.PULSE)
        self.assertEqual(name, "pulse")
        self.assertEqual(manifest, "pulse-inputs.sha256")

    def test_temp_benchmarks_all_nine_views(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fetched = []

            def fake_get(name, url):
                fetched.append((name, url))
                p = tmp_path / name
                if name.startswith("hadcrut5-"):
                    p.write_text(_hadcrut5_csv(), encoding="utf-8")
                elif name.startswith("noaa-globaltemp-"):
                    p.write_text(_noaa_globaltemp_csv(), encoding="utf-8")
                elif name.startswith("nasa-gistemp-"):
                    p.write_text(_nasa_gistemp_csv(), encoding="utf-8")
                else:
                    raise AssertionError(f"Unexpected file {name}")
                return p

            with mock.patch.object(pulse_records, "get", side_effect=fake_get):
                rows = pulse_records.temp_benchmarks()

        self.assertEqual(len(rows), 9)
        self.assertEqual(len(fetched), 9)
        self.assertEqual(
            [r["id"] for r in rows],
            [
                "hadcrut5-global",
                "hadcrut5-nh",
                "hadcrut5-sh",
                "noaa-globaltemp-globe",
                "noaa-globaltemp-nh",
                "noaa-globaltemp-sh",
                "nasa-gistemp-glb",
                "nasa-gistemp-nh",
                "nasa-gistemp-sh",
            ],
        )
        _validate_group("temp_benchmarks", rows)

        # HadCRUT5: 1850..2025 (2026 excluded), 3 series on shared deg C scale
        had = rows[0]
        self.assertTrue(had["overlay"])
        self.assertEqual(had["x"][0], 1850)
        self.assertEqual(had["x"][-1], 2025)
        self.assertEqual(len(had["x"]), 176)
        self.assertEqual(
            [(s["name"], s["unit"]) for s in had["series"]],
            [
                ("Anomaly", "deg C"),
                ("2.5% lower", "deg C"),
                ("97.5% upper", "deg C"),
            ],
        )

        # NOAA GlobalTemp: 1850..2025, # comments skipped, -999 -> None
        noaa = rows[3]
        self.assertEqual(noaa["x"][0], 1850)
        self.assertEqual(noaa["x"][-1], 2025)
        self.assertEqual(
            [(s["name"], s["unit"]) for s in noaa["series"]],
            [("Departure", "deg C")],
        )
        self.assertIsNone(noaa["series"][0]["values"][1860 - 1850])

        # NASA GISTEMP: 1880..2025 (2026 excluded), '***' -> None, overlay=True, hemisphere-neutral DJF/JJA
        for nasa in rows[6:9]:
            self.assertTrue(nasa["overlay"])
            self.assertEqual(nasa["x"][0], 1880)
            self.assertEqual(nasa["x"][-1], 2025)
            self.assertEqual(len(nasa["x"]), 146)
            self.assertEqual(
                [(s["name"], s["unit"]) for s in nasa["series"]],
                [
                    ("Annual (J-D)", "deg C"),
                    ("DJF", "deg C"),
                    ("JJA", "deg C"),
                ],
            )
            for series in nasa["series"]:
                self.assertNotIn("Winter", series["name"])
                self.assertNotIn("Summer", series["name"])
            self.assertIsNone(nasa["series"][1]["values"][0])

    def test_temp_benchmarks_rejects_bad_bounds_and_duplicates(self):
        bad_bounds = (
            "Time,Anomaly (deg C),Lower confidence limit (2.5%),Upper confidence limit (97.5%)\n"
            "2020,0.5,0.6,0.9\n"
            "2021,0.6,0.4,0.8\n"
        )
        with self.assertRaises(ValueError):
            pulse_records.parse_hadcrut5(
                bad_bounds, "h", "H", "Global", "https://example.com/h.csv"
            )
        dup_noaa = "# comment\nYear,Departure from Average\n2020,0.8\n2020,0.9\n"
        with self.assertRaises(ValueError):
            pulse_records.parse_noaa_globaltemp(
                dup_noaa, "n", "N", "Global", "https://example.com/n.csv"
            )
        missing_hdr = "Title only\n1880,0.1\n"
        with self.assertRaises(ValueError):
            pulse_records.parse_nasa_gistemp(
                missing_hdr, "g", "G", "Global", "https://example.com/g.csv"
            )

    def test_ghg_forcing_parses_duplicate_total_and_asterisks(self):
        rows = pulse_records.parse_noaa_aggi(_noaa_aggi_csv())
        self.assertEqual([r["id"] for r in rows], ["radiative-forcing", "aggi-index"])
        _validate_group("ghg_forcing", rows)

        rf, idx = rows
        self.assertTrue(rf["overlay"])
        self.assertEqual(rf["x"], list(range(1979, 2026)))
        self.assertEqual(
            [(s["name"], s["unit"]) for s in rf["series"]],
            [
                ("CO2", "W/m2"),
                ("CH4", "W/m2"),
                ("N2O", "W/m2"),
                ("CFCs", "W/m2"),
                ("HCFCs", "W/m2"),
                ("HFCs", "W/m2"),
            ],
        )
        self.assertFalse(idx["overlay"])
        self.assertEqual(
            [(s["name"], s["unit"]) for s in idx["series"]],
            [
                ("Total forcing", "W/m2"),
                ("CO2-eq", "ppm"),
                ("AGGI (1990=1)", "index"),
                ("YoY change", "%"),
            ],
        )
        # Col 7 (Total W/m2) != Col 8 (CO2-eq ppm)
        self.assertLess(idx["series"][0]["values"][0], 10.0)
        self.assertGreater(idx["series"][1]["values"][0], 300.0)
        # 1979 YoY change is blank -> None; 1980 is finite
        self.assertIsNone(idx["series"][3]["values"][0])
        self.assertIsNotNone(idx["series"][3]["values"][1])

        with self.assertRaises(ValueError):
            pulse_records.parse_noaa_aggi("NotAHeader,foo\n1979,1\n")

    def test_sea_ice_index_seasons_sentinels_and_2026_exclusion(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            fetched = []

            def fake_get(name, url):
                fetched.append((name, url))
                parts = name.split("-")
                hemi = parts[1]
                month = int(parts[2])
                p = tmp_path / name
                p.write_text(
                    _nsidc_csv(month, hemi.upper(), offset=2.0 if hemi == "n" else 0.0),
                    encoding="utf-8",
                )
                return p

            with mock.patch.object(pulse_records, "get", side_effect=fake_get):
                rows = pulse_records.sea_ice_index()

        self.assertEqual(len(fetched), 24)
        self.assertEqual([r["id"] for r in rows], ["arctic-ice", "antarctic-ice"])
        _validate_group("sea_ice_index", rows)

        arctic, antarctic = rows
        self.assertEqual((arctic["lat"], arctic["lon"]), (80.0, 0.0))
        self.assertEqual((antarctic["lat"], antarctic["lon"]), (-75.0, 0.0))
        for row in rows:
            self.assertTrue(row["overlay"])
            self.assertEqual(len(row["x"]), 564)
            self.assertEqual(row["x"], list(range(1979 * 12, 2026 * 12)))
            self.assertEqual(row["labels"][0], "1979-01")
            self.assertEqual(row["labels"][-1], "2025-12")
            self.assertEqual(
                [(s["name"], s["unit"]) for s in row["series"]],
                [("Extent", "M km2"), ("Area", "M km2")],
            )
            by_lbl_ext = dict(zip(row["labels"], row["series"][0]["values"], strict=True))
            by_lbl_area = dict(zip(row["labels"], row["series"][1]["values"], strict=True))
            self.assertIsNone(by_lbl_ext["1987-12"])
            self.assertIsNone(by_lbl_area["1987-12"])
            self.assertIsNone(by_lbl_ext["1988-01"])
            self.assertIsNone(by_lbl_area["1988-01"])
            self.assertIsNotNone(by_lbl_ext["1979-01"])

        dup_csv = (
            "year, mo,source_dataset, region, extent, area\n"
            "1980, 01, GSFC, N, 14.0, 12.0\n"
            "1980, 01, GSFC, N, 14.1, 12.1\n"
        )
        with self.assertRaises(ValueError):
            pulse_records.parse_nsidc_monthly_csv(dup_csv)

    def test_ocean_chemistry_sorts_dedups_and_handles_sentinels(self):
        rows = pulse_records.parse_hot_aloha(_hot_aloha_txt())
        self.assertEqual([r["id"] for r in rows], ["aloha-acidification", "aloha-carbon"])
        _validate_group("ocean_chemistry", rows)

        acid, carbon = rows
        for row in rows:
            self.assertFalse(row["overlay"])
            self.assertEqual((row["lat"], row["lon"]), (22.75, -158.0))
            self.assertEqual(row["x"], [30, 4114, 8658, 13229])
            self.assertEqual(
                row["labels"],
                ["1988-10-31", "2000-01-06", "2012-06-15", "2024-12-20"],
            )
            for day, label in zip(row["x"], row["labels"], strict=True):
                self.assertEqual(
                    (pulse_records.ALOHA_ORIGIN + timedelta(days=day)).isoformat(),
                    label,
                )
        self.assertEqual(
            [(s["name"], s["unit"]) for s in acid["series"]],
            [
                ("pH (calc, in situ)", "pH total"),
                ("pH (meas, in situ)", "pH total"),
                ("pCO2 (calc, in situ)", "uatm"),
                ("Aragonite sat.", "Omega"),
            ],
        )
        # -999 in pHmeas_insitu at first cruise (day 30) -> None
        self.assertIsNone(acid["series"][1]["values"][0])
        # Duplicate day 4114 kept first row (8.081, not 7.111)
        self.assertAlmostEqual(acid["series"][1]["values"][1], 8.081)

        self.assertEqual(
            [(s["name"], s["unit"]) for s in carbon["series"]],
            [
                ("DIC", "umol/kg"),
                ("TA", "umol/kg"),
                ("Temperature", "deg C"),
                ("Salinity", "PSS-78"),
            ],
        )
        # -999 in DIC at day 8658 -> None
        self.assertIsNone(carbon["series"][0]["values"][2])
        self.assertAlmostEqual(carbon["series"][0]["values"][1], 1970.5)

        with self.assertRaises(ValueError):
            pulse_records.parse_hot_aloha("No header here\n1\t2\t3\n")

    def test_ocean_chemistry_excludes_years_outside_1988_2024(self):
        extra_rows = "\n".join(
            [
                "0\t-291\t15-Dec-87\t24.0\t35.00\t0.04\t1.0\t1955.0\t2300.0\t1955\t2299\t8.02\t8.110\t8.01\t8.108\t325.0\t275\t3.90\t5.9\t9.3\t232\tpre-1988",
                "354\t13241\t1-Jan-25\t24.5\t35.31\t0.07\t1.3\t2020.0\t2316.0\t1998\t2309\t7.92\t8.025\t7.91\t8.022\t420.0\t348\t3.30\t4.9\t11.9\t200\tpost-2024",
                "355\t13250\t-999\t24.4\t35.32\t0.07\t1.3\t2021.0\t2317.0\t1999\t2310\t7.92\t8.024\t7.91\t8.021\t421.0\t349\t3.29\t4.9\t12.0\t199\tfallback-2025",
            ]
        )
        rows = pulse_records.parse_hot_aloha(_hot_aloha_txt() + extra_rows + "\n")
        _validate_group("ocean_chemistry", rows)
        for row in rows:
            self.assertEqual(row["x"], [30, 4114, 8658, 13229])
            self.assertEqual(
                row["labels"],
                ["1988-10-31", "2000-01-06", "2012-06-15", "2024-12-20"],
            )
            for label in row["labels"]:
                self.assertGreaterEqual(int(label[:4]), 1988)
                self.assertLessEqual(int(label[:4]), 2024)

    def test_eurostat_groups_flags_ranges_and_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            files = {
                "es-nrg_ind_ren.json": tmp_path / "es-nrg_ind_ren.json",
                "es-env_wasmun.json": tmp_path / "es-env_wasmun.json",
                "es-rd_e_gerdtot.json": tmp_path / "es-rd_e_gerdtot.json",
            }
            files["es-nrg_ind_ren.json"].write_text(
                json.dumps(_renewable_fixture()), encoding="utf-8"
            )
            files["es-env_wasmun.json"].write_text(
                json.dumps(_waste_fixture()), encoding="utf-8"
            )
            files["es-rd_e_gerdtot.json"].write_text(
                json.dumps(_rd_fixture()), encoding="utf-8"
            )
            with mock.patch.object(
                society_records, "get", side_effect=lambda name, _url: files[name]
            ):
                ren_rows = pulse_records.build_renewable_shares(
                    society_records.FilteredCube(
                        "nrg_ind_ren",
                        query=pulse_records.EUROSTAT_QUERIES["nrg_ind_ren"],
                    )
                )
                waste_rows = pulse_records.build_municipal_waste(
                    society_records.FilteredCube(
                        "env_wasmun",
                        query=pulse_records.EUROSTAT_QUERIES["env_wasmun"],
                    )
                )
                rd_rows = pulse_records.build_rd_intensity(
                    society_records.FilteredCube(
                        "rd_e_gerdtot",
                        query=pulse_records.EUROSTAT_QUERIES["rd_e_gerdtot"],
                    )
                )

        # Renewable shares: 2004-2024 (2025 excluded), SE default, flags normalized
        self.assertEqual([r["id"] for r in ren_rows], ["SE", "DE"])
        se = ren_rows[0]
        self.assertTrue(se["overlay"])
        self.assertEqual(se["labels"][0], "2004")
        self.assertEqual(se["labels"][-1], "2024")
        self.assertEqual(len(se["labels"]), 21)
        self.assertEqual(
            [(s["name"], s["unit"]) for s in se["series"]],
            [
                ("Overall", "%"),
                ("Electricity", "%"),
                ("Heating & cooling", "%"),
                ("Transport", "%"),
            ],
        )
        overall = se["series"][0]
        self.assertEqual(overall["flags"][:5], ("e", "p", "ep", "", "i"))
        self.assertTrue(all(v is None for v in overall["values"][5:9]))
        self.assertTrue(all(f == "" for f in overall["flags"][5:9]))
        _validate_group("renewable_shares", ren_rows)

        # Municipal waste: 1995-2024, DE default, Volume shape, break blanked
        self.assertEqual([r["id"] for r in waste_rows], ["DE", "FR"])
        de_waste = waste_rows[0]
        self.assertTrue(de_waste["overlay"])
        self.assertEqual(de_waste["labels"][0], "1995")
        self.assertEqual(de_waste["labels"][-1], "2024")
        self.assertEqual(
            [(s["name"], s["unit"]) for s in de_waste["series"]],
            [
                ("Generated", "kg/cap"),
                ("Material recycling", "kg/cap"),
                ("Composting", "kg/cap"),
                ("Incineration & energy rec.", "kg/cap"),
                ("Landfill", "kg/cap"),
            ],
        )
        self.assertIsNone(de_waste["series"][0]["values"][2])
        _validate_group("municipal_waste", waste_rows)

        # R&D intensity: 1995-2024 (pre-1995 and 2025 excluded), DE default
        self.assertEqual([r["id"] for r in rd_rows], ["DE", "SE"])
        de_rd = rd_rows[0]
        self.assertTrue(de_rd["overlay"])
        self.assertEqual(de_rd["labels"][0], "1995")
        self.assertEqual(de_rd["labels"][-1], "2024")
        self.assertEqual(len(de_rd["labels"]), 30)
        self.assertEqual(
            [(s["name"], s["unit"]) for s in de_rd["series"]],
            [
                ("All sectors", "% GDP"),
                ("Business", "% GDP"),
                ("Higher ed.", "% GDP"),
                ("Government", "% GDP"),
            ],
        )
        _validate_group("rd_intensity", rd_rows)

    def test_business_dynamics_allows_negative_net_rate_and_rejects_negative_counts(self):
        rows = pulse_records.parse_census_bds(_census_bds_csv())
        self.assertEqual([r["id"] for r in rows], ["us-firm-counts", "us-turnover-rates"])
        _validate_group("business_dynamics", rows)

        counts, rates = rows
        self.assertFalse(counts["overlay"])
        self.assertEqual(counts["x"], list(range(1978, 2024)))
        self.assertEqual(
            [(s["name"], s["unit"]) for s in counts["series"]],
            [
                ("Firms", "count"),
                ("Establishments", "count"),
                ("Employment", "jobs"),
                ("Job creation", "jobs"),
                ("Job destruction", "jobs"),
            ],
        )
        # Suppressed 'D' in 1978 job_creation -> None
        self.assertIsNone(counts["series"][3]["values"][0])
        self.assertIsInstance(counts["series"][0]["values"][0], int)

        self.assertTrue(rates["overlay"])
        self.assertEqual(
            [(s["name"], s["unit"]) for s in rates["series"]],
            [
                ("Estab. entry", "%"),
                ("Estab. exit", "%"),
                ("Job creation", "%"),
                ("Job destruction", "%"),
                ("Net job creation", "%"),
                ("Reallocation", "%"),
            ],
        )
        self.assertAlmostEqual(rates["series"][4]["values"][2009 - 1978], -5.4)
        self.assertAlmostEqual(rates["series"][4]["values"][2020 - 1978], -3.2)

        bad_bds = (
            "year,firms,estabs,emp,job_creation,job_destruction,"
            "estabs_entry_rate,estabs_exit_rate,job_creation_rate,"
            "job_destruction_rate,net_job_creation_rate,reallocation_rate\n"
            "2020,-5,10,100,10,8,5.0,4.0,10.0,8.0,2.0,18.0\n"
        )
        with self.assertRaises(ValueError):
            pulse_records.parse_census_bds(bad_bds)

    def test_main_emits_all_eight_pulse_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            def fake_get(name, _url):
                p = tmp_path / name
                if not p.exists():
                    if name.startswith("hadcrut5-"):
                        p.write_text(_hadcrut5_csv(), encoding="utf-8")
                    elif name.startswith("noaa-globaltemp-"):
                        p.write_text(_noaa_globaltemp_csv(), encoding="utf-8")
                    elif name.startswith("nasa-gistemp-"):
                        p.write_text(_nasa_gistemp_csv(), encoding="utf-8")
                    elif name == "noaa-aggi-table.csv":
                        p.write_text(_noaa_aggi_csv(), encoding="utf-8")
                    elif name.startswith("nsidc-"):
                        parts = name.split("-")
                        p.write_text(
                            _nsidc_csv(int(parts[2]), parts[1].upper()),
                            encoding="utf-8",
                        )
                    elif name == "hot-aloha-surface-co2.txt":
                        p.write_text(_hot_aloha_txt(), encoding="utf-8")
                    elif name == "es-nrg_ind_ren.json":
                        p.write_text(json.dumps(_renewable_fixture()), encoding="utf-8")
                    elif name == "es-env_wasmun.json":
                        p.write_text(json.dumps(_waste_fixture()), encoding="utf-8")
                    elif name == "es-rd_e_gerdtot.json":
                        p.write_text(json.dumps(_rd_fixture()), encoding="utf-8")
                    elif name == "census-bds-2023.csv":
                        p.write_text(_census_bds_csv(), encoding="utf-8")
                    else:
                        raise AssertionError(f"Unexpected cache fetch: {name}")
                return p

            emitted = {}
            with (
                mock.patch.object(pulse_records, "get", side_effect=fake_get),
                mock.patch.object(society_records, "get", side_effect=fake_get),
                mock.patch.object(pulse_records, "emit", side_effect=emitted.__setitem__),
            ):
                pulse_records.main()

        pack.check_groups(set(emitted), pulse_books.PULSE)
        for group, rows in emitted.items():
            self.assertTrue(rows, group)
            _validate_group(group, rows)


if __name__ == "__main__":
    unittest.main()
