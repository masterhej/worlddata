"""Offline unit tests for tools/builders/observations/pulse_world.py and standalone path helpers."""

import csv
import io
import math
import re
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo

import io_data
import prices
import pulse_world
from annual import YEARS, AnnualArchive
from io_data import FIXTURES

EXPECTED_GROUPS = [
    (
        "HEALTH_SPENDING",
        "USA",
        [
            ("SH.XPD.CHEX.PC.CD", "Health$", False, "US$/cap"),
            ("SH.XPD.CHEX.PP.CD", "HlthPPP", False, "PPP $/cap"),
            ("SH.XPD.GHED.CH.ZS", "GovShr", False, "%"),
            ("SH.XPD.OOPC.CH.ZS", "OOPShr", False, "%"),
            ("SH.XPD.PVTD.CH.ZS", "PrivShr", False, "%"),
        ],
    ),
    (
        "AGE_DEPENDENCY",
        "JPN",
        [
            ("SP.POP.DPND.YG", "YngDep", False, "%"),
            ("SP.POP.DPND.OL", "OldDep", False, "%"),
            ("SP.DYN.TO65.FE.ZS", "Surv65F", False, "%"),
            ("SP.DYN.TO65.MA.ZS", "Surv65M", False, "%"),
            ("SP.ADO.TFRT", "AdolFrt", False, "/1k"),
        ],
    ),
]


def write_wdi_zip(
    path,
    codes,
    *,
    date_time=(2026, 12, 18, 0, 0, 0),
    licenses=None,
    omit_series=(),
    values=None,
):
    licenses = licenses or {}
    omit_series = set(omit_series)
    values = values or {}

    series_buf = io.StringIO(newline="")
    series_writer = csv.writer(series_buf, lineterminator="\n")
    series_writer.writerow(["Series Code", "Indicator Name", "Source", "License Type"])
    for code in codes:
        if code in omit_series:
            continue
        series_writer.writerow(
            [
                code,
                f"Name for {code}",
                f"World Bank\nSource for {code}",
                licenses.get(code, "CC BY-4.0"),
            ]
        )

    csv_buf = io.StringIO(newline="")
    csv_writer = csv.writer(csv_buf, lineterminator="\n")
    csv_writer.writerow(["Country Code", "Indicator Code", *(str(y) for y in YEARS)])
    grouped = {}
    for (code, country, year), val in values.items():
        grouped.setdefault((code, country), {})[year] = val
    for (code, country), by_year in grouped.items():
        row = [country, code] + [
            "" if y not in by_year else str(by_year[y]) for y in YEARS
        ]
        csv_writer.writerow(row)

    with ZipFile(path, "w") as archive:
        archive.writestr(
            ZipInfo("WDISeries.csv", date_time=date_time),
            series_buf.getvalue().encode("utf-8"),
        )
        archive.writestr(
            ZipInfo("WDICSV.csv", date_time=date_time),
            csv_buf.getvalue().encode("utf-8"),
        )


class PulseWorldTests(unittest.TestCase):
    def test_io_data_standalone_paths_and_prices_fallback(self):
        expected_root = Path(__file__).resolve().parents[3]
        self.assertEqual(io_data.REPO_ROOT, expected_root)
        self.assertEqual(io_data.FIXTURES, expected_root / "fixtures")
        self.assertEqual(io_data.CACHE, expected_root / "target/atlas-dev/data")
        self.assertEqual(io_data.OUT, expected_root / "target/atlas-dev/rebuilt")
        self.assertTrue((io_data.FIXTURES / "atlas/world.inc").is_file())

        docs_codes, tourism_codes, indicator_codes = prices.prior_wdi_chunks()
        self.assertEqual(len(docs_codes), 104)
        self.assertEqual(len(tourism_codes), 6)
        self.assertEqual(len(indicator_codes), 84)

    def test_group_contract_and_short_labels(self):
        parsed = pulse_world.parse_pulse_groups()
        self.assertEqual(len(parsed), 2)
        for (key, default, caveat, entries), (exp_key, exp_default, exp_series) in zip(
            parsed, EXPECTED_GROUPS, strict=True
        ):
            self.assertEqual(key, exp_key)
            self.assertEqual(default, exp_default)
            self.assertTrue(caveat.strip() and caveat.isprintable())
            self.assertEqual(
                [(code, short, is_signed, unit) for code, short, is_signed, _, unit in entries],
                exp_series,
            )
            for _, short, *_ in entries:
                self.assertLessEqual(len(short), 7)

        self.assertIn("must not be summed", parsed[0][2])
        self.assertIn("15-64", parsed[1][2])

        bad_spec = (
            "@HEALTH_SPENDING USA\n"
            "Caveat.\n"
            "AA.BB.CC TOOLONG8 | Label | unit\n"
            "@AGE_DEPENDENCY JPN\n"
            "Caveat.\n"
            "DD.EE.FF Short | Label | unit\n"
        )
        with self.assertRaisesRegex(ValueError, "TOOLONG8"):
            pulse_world.parse_pulse_groups(bad_spec)

    def test_zero_overlap_against_all_prior_wdi_chunks(self):
        docs_codes, tourism_codes, indicator_codes, price_codes = (
            pulse_world.prior_wdi_chunks()
        )
        self.assertEqual(len(docs_codes), 104)
        self.assertEqual(len(tourism_codes), 6)
        self.assertEqual(len(indicator_codes), 84)
        self.assertEqual(len(price_codes), 5)

        chunks = [docs_codes, tourism_codes, indicator_codes, price_codes]
        for i in range(len(chunks)):
            for j in range(i + 1, len(chunks)):
                self.assertFalse(set(chunks[i]) & set(chunks[j]))

        prior = pulse_world.used_wdi_codes()
        self.assertEqual(len(prior), 199)
        pulse_codes = [
            code
            for *_, entries in pulse_world.parse_pulse_groups()
            for code, *_ in entries
        ]
        self.assertEqual(len(pulse_codes), 10)
        prices.check_no_duplicates(pulse_codes, prior)

        for offending in (
            "NY.GDP.PCAP.CD",
            "ST.INT.ARVL",
            "SI.POV.GINI",
            "PA.NUS.GDP.PLI",
        ):
            with self.subTest(offending=offending):
                with self.assertRaisesRegex(ValueError, re.escape(offending)):
                    prices.check_no_duplicates([offending], prior)
        with self.assertRaisesRegex(ValueError, re.escape("SH.XPD.CHEX.PC.CD")):
            prices.check_no_duplicates(["SH.XPD.CHEX.PC.CD", "SH.XPD.CHEX.PC.CD"], prior)

    def test_build_checks_edition_date_and_license(self):
        codes = [
            code
            for _, _, series in EXPECTED_GROUPS
            for code, *_ in series
        ]
        sample_values = {
            (code, "USA", 2024): 10.0 for code in codes
        }
        sample_values[("SP.POP.DPND.YG", "JPN", 2024)] = 20.0
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out = tmp_path / "out"

            bad_date = tmp_path / "bad-date.zip"
            write_wdi_zip(
                bad_date,
                codes,
                date_time=(2026, 12, 16, 0, 0, 0),
                values=sample_values,
            )
            with self.assertRaisesRegex(ValueError, "WDI edition changed"):
                pulse_world.build(zip_path=bad_date, out=out)

            bad_license = tmp_path / "bad-license.zip"
            write_wdi_zip(
                bad_license,
                codes,
                licenses={"SH.XPD.CHEX.PC.CD": "CC BY-NC-4.0"},
                values=sample_values,
            )
            with self.assertRaisesRegex(ValueError, "Missing or unlicensed"):
                pulse_world.build(zip_path=bad_license, out=out)

            missing = tmp_path / "missing.zip"
            write_wdi_zip(
                missing,
                codes,
                omit_series=("SP.ADO.TFRT",),
                values=sample_values,
            )
            with self.assertRaisesRegex(ValueError, "Missing or unlicensed"):
                pulse_world.build(zip_path=missing, out=out)

    def test_prior_flags_len_and_build_outputs_align(self):
        world_inc = (FIXTURES / "atlas/world.inc").read_text(encoding="utf-8")
        economies = re.findall(r'^\s*economy!\("([A-Z0-9]+)"', world_inc, re.MULTILINE)
        stride = (len(economies) + 1) * len(YEARS)
        annual_len = (
            len(zlib.decompress((FIXTURES / "atlas/annual.z").read_bytes())) // 8
        )
        flags_len = len(
            zlib.decompress((FIXTURES / "observations/flags.z").read_bytes())
        )
        ind_flags_len = len(
            zlib.decompress(
                (FIXTURES / "observations/indicators-flags.z").read_bytes()
            )
        )
        prices_flags_len = len(
            zlib.decompress((FIXTURES / "observations/prices-flags.z").read_bytes())
        )
        expected_prior = flags_len + ind_flags_len + prices_flags_len
        self.assertEqual(pulse_world.prior_flags_len(FIXTURES), expected_prior)
        self.assertEqual(annual_len + expected_prior, 1_750_104)

        codes = [code for _, _, series in EXPECTED_GROUPS for code, *_ in series]
        values = {}
        for idx, code in enumerate(codes):
            values[(code, "USA", 2024)] = 100.0 + idx
            values[(code, "JPN", 2024)] = 50.0 + idx
            values[(code, "WLD", 2024)] = 25.0 + idx

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            zip_path = tmp_path / "atlas-wdi-20261218.zip"
            out = tmp_path / "out"
            write_wdi_zip(zip_path, codes, values=values)

            pulse_world.build(zip_path=zip_path, out=out)

            for name in (
                "pulse-world.inc",
                "pulse-world.z",
                "pulse-world-flags.z",
                "pulse-series.md",
            ):
                self.assertTrue((out / name).is_file(), name)

            inc = (out / "pulse-world.inc").read_text(encoding="utf-8")
            self.assertIn("pub(super) const HEALTH_SPENDING: Group = {", inc)
            self.assertIn("pub(super) const AGE_DEPENDENCY: Group = {", inc)
            self.assertIn(
                "#[cfg(test)]\nconst PULSE_WORLD_GROUPS: &[Group] = &[HEALTH_SPENDING, AGE_DEPENDENCY];",
                inc,
            )

            metrics = re.findall(
                r'Metric \{ label:"([^"]+)",short:"([^"]+)",unit:"([^"]+)",signed:(true|false),offset:(\d+) \}',
                inc,
            )
            self.assertEqual(len(metrics), 10)
            expected_shorts = [
                short for _, _, series in EXPECTED_GROUPS for _, short, _, _ in series
            ]
            expected_units = [
                unit for _, _, series in EXPECTED_GROUPS for _, _, _, unit in series
            ]
            self.assertEqual([short for _, short, *_ in metrics], expected_shorts)
            self.assertEqual([unit for _, _, unit, *_ in metrics], expected_units)
            self.assertEqual([signed for _, _, _, signed, _ in metrics], ["false"] * 10)
            offsets = [int(offset) for *_, offset in metrics]
            self.assertEqual(offsets, [1_750_104 + i * stride for i in range(10)])
            for _, short, *_ in metrics:
                self.assertLessEqual(len(short), 7)

            raw_vals = zlib.decompress((out / "pulse-world.z").read_bytes())
            raw_flags = zlib.decompress((out / "pulse-world-flags.z").read_bytes())
            self.assertEqual(len(raw_vals), 10 * stride * 8)
            self.assertEqual(len(raw_flags), 10 * stride)
            self.assertEqual(set(raw_flags), {ord(" ")})

            vals = struct.unpack(f"<{len(raw_vals) // 8}d", raw_vals)
            usa = economies.index("USA")
            jpn = economies.index("JPN")
            wld = len(economies)
            y2024 = 2024 - 1990
            y2023 = 2023 - 1990
            self.assertAlmostEqual(vals[0 * stride + usa * len(YEARS) + y2024], 100.0)
            self.assertAlmostEqual(vals[5 * stride + jpn * len(YEARS) + y2024], 55.0)
            self.assertAlmostEqual(vals[9 * stride + wld * len(YEARS) + y2024], 34.0)
            self.assertTrue(math.isnan(vals[0 * stride + usa * len(YEARS) + y2023]))

            md = (out / "pulse-series.md").read_text(encoding="utf-8")
            self.assertIn("CC BY 4.0", md)
            self.assertIn(pulse_world.HEALTH_SPENDING_CAVEAT, md)
            self.assertIn(pulse_world.AGE_DEPENDENCY_CAVEAT, md)
            self.assertTrue(md.endswith("\n"))
            for code in codes:
                self.assertIn(f"`{code}`", md)
                self.assertIn(f"https://data.worldbank.org/indicator/{code}", md)

    def test_full_217_economy_coverage_and_defaults(self):
        economies = AnnualArchive.from_atlas().economies
        self.assertEqual(len(economies), 217)
        codes = [code for _, _, series in EXPECTED_GROUPS for code, *_ in series]
        values = {}
        for code_idx, code in enumerate(codes):
            for eco_idx, eco in enumerate(economies):
                values[(code, eco, 2024)] = float(code_idx + 1) + eco_idx * 0.01
            values[(code, "WLD", 2024)] = 50.0 + code_idx

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            zip_path = tmp_path / "atlas-wdi-20261218.zip"
            out = tmp_path / "out"
            write_wdi_zip(zip_path, codes, values=values)

            pulse_world.build(zip_path=zip_path, out=out)

            inc = (out / "pulse-world.inc").read_text(encoding="utf-8")
            for group_name, default_code in (
                ("HEALTH_SPENDING", "USA"),
                ("AGE_DEPENDENCY", "JPN"),
            ):
                match = re.search(
                    rf"pub\(super\) const {group_name}: Group = \{{\n"
                    r"\s*const SITES: \[usize;(\d+)\] = \[([^\]]+)\];",
                    inc,
                )
                self.assertIsNotNone(match, group_name)
                self.assertEqual(int(match.group(1)), 217)
                sites = [int(tok.strip()) for tok in match.group(2).split(",")]
                self.assertEqual(len(sites), 217)
                self.assertEqual(len(set(sites)), 217)
                self.assertEqual(set(sites), set(range(217)))
                default_idx = economies.index(default_code)
                self.assertEqual(sites[0], default_idx)
                self.assertEqual(economies[sites[0]], default_code)
                self.assertEqual(
                    sites[1:], [i for i in range(217) if i != default_idx]
                )

            raw_vals = zlib.decompress((out / "pulse-world.z").read_bytes())
            stride = (len(economies) + 1) * len(YEARS)
            self.assertEqual(len(raw_vals), len(codes) * stride * 8)
            vals = struct.unpack(f"<{len(raw_vals) // 8}d", raw_vals)
            y2024 = 2024 - 1990
            self.assertAlmostEqual(vals[0 * stride + 0 * len(YEARS) + y2024], 1.0)
            self.assertAlmostEqual(
                vals[0 * stride + 216 * len(YEARS) + y2024], 1.0 + 216 * 0.01
            )
            self.assertAlmostEqual(
                vals[5 * stride + economies.index("JPN") * len(YEARS) + y2024],
                6.0 + economies.index("JPN") * 0.01,
            )
            self.assertAlmostEqual(
                vals[9 * stride + len(economies) * len(YEARS) + y2024], 59.0
            )


if __name__ == "__main__":
    unittest.main()
