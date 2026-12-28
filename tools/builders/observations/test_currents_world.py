"""Offline unit tests for tools/builders/observations/currents_world.py."""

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

import currents_world
import prices
from annual import YEARS, AnnualArchive
from io_data import FIXTURES

EXPECTED_GROUPS = [
    (
        "GENDER_PARITY",
        "SWE",
        [
            ("SL.TLF.CACT.FE.ZS", "FemLFP", False, "Female labor participation", "%"),
            ("SL.TLF.CACT.MA.ZS", "MaleLFP", False, "Male labor participation", "%"),
            ("SL.TLF.CACT.FM.ZS", "F/M LFP", False, "Female-to-male labor ratio", "%"),
            (
                "SE.ENR.PRSC.FM.ZS",
                "SchlGPI",
                False,
                "Primary & secondary school GPI",
                "GPI",
            ),
            ("SG.GEN.PARL.ZS", "ParlWom", False, "Women in national parliaments", "%"),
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


class CurrentsWorldTests(unittest.TestCase):
    def test_group_contract_and_short_labels(self):
        parsed = currents_world.parse_currents_groups()
        self.assertEqual(len(parsed), 1)
        for (key, default, caveat, entries), (exp_key, exp_default, exp_series) in zip(
            parsed, EXPECTED_GROUPS, strict=True
        ):
            self.assertEqual(key, exp_key)
            self.assertEqual(default, exp_default)
            self.assertTrue(caveat.strip() and caveat.isprintable())
            self.assertEqual(entries, exp_series)
            for _, short, *_ in entries:
                self.assertLessEqual(len(short), 7)

        caveat = parsed[0][2]
        self.assertIn("modeled ILO", caveat)
        self.assertIn("administrative and survey", caveat)
        self.assertIn("GPI=1.0 is parity", caveat)

        bad_spec = (
            "@GENDER_PARITY SWE\n"
            "Caveat.\n"
            "AA.BB.CC TOOLONG8 | Label | unit\n"
        )
        with self.assertRaisesRegex(ValueError, "TOOLONG8"):
            currents_world.parse_currents_groups(bad_spec)

        two_groups = (
            "@GENDER_PARITY SWE\n"
            "Caveat.\n"
            "AA.BB.CC Short1 | Label | unit\n"
            "@EXTRA USA\n"
            "Caveat.\n"
            "DD.EE.FF Short2 | Label | unit\n"
        )
        with self.assertRaisesRegex(ValueError, "Expected exactly 1"):
            currents_world.parse_currents_groups(two_groups)

    def test_zero_overlap_against_all_prior_wdi_chunks_including_pulse_world(self):
        docs_codes, tourism_codes, indicator_codes, price_codes, pulse_codes = (
            currents_world.prior_wdi_chunks()
        )
        self.assertEqual(len(docs_codes), 104)
        self.assertEqual(len(tourism_codes), 6)
        self.assertEqual(len(indicator_codes), 84)
        self.assertEqual(len(price_codes), 5)
        self.assertEqual(len(pulse_codes), 10)

        chunks = [docs_codes, tourism_codes, indicator_codes, price_codes, pulse_codes]
        for i in range(len(chunks)):
            for j in range(i + 1, len(chunks)):
                self.assertFalse(set(chunks[i]) & set(chunks[j]))

        prior = currents_world.used_wdi_codes()
        self.assertEqual(len(prior), 209)
        currents_codes = [
            code
            for *_, entries in currents_world.parse_currents_groups()
            for code, *_ in entries
        ]
        self.assertEqual(len(currents_codes), 5)
        prices.check_no_duplicates(currents_codes, prior)

        for offending in (
            "NY.GDP.PCAP.CD",
            "ST.INT.ARVL",
            "SI.POV.GINI",
            "PA.NUS.GDP.PLI",
            "SH.XPD.CHEX.PC.CD",
            "SP.ADO.TFRT",
        ):
            with self.subTest(offending=offending):
                with self.assertRaisesRegex(ValueError, re.escape(offending)):
                    prices.check_no_duplicates([offending], prior)
        with self.assertRaisesRegex(ValueError, re.escape("SL.TLF.CACT.FE.ZS")):
            prices.check_no_duplicates(
                ["SL.TLF.CACT.FE.ZS", "SL.TLF.CACT.FE.ZS"], prior
            )

    def test_build_checks_edition_date_and_license(self):
        codes = [code for _, _, series in EXPECTED_GROUPS for code, *_ in series]
        sample_values = {(code, "SWE", 2024): 60.0 for code in codes}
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
                currents_world.build(zip_path=bad_date, out=out)

            bad_license = tmp_path / "bad-license.zip"
            write_wdi_zip(
                bad_license,
                codes,
                licenses={"SL.TLF.CACT.FE.ZS": "CC BY-NC-4.0"},
                values=sample_values,
            )
            with self.assertRaisesRegex(ValueError, "Missing or unlicensed"):
                currents_world.build(zip_path=bad_license, out=out)

            missing = tmp_path / "missing.zip"
            write_wdi_zip(
                missing,
                codes,
                omit_series=("SG.GEN.PARL.ZS",),
                values=sample_values,
            )
            with self.assertRaisesRegex(ValueError, "Missing or unlicensed"):
                currents_world.build(zip_path=missing, out=out)

    def test_prior_flags_len_and_build_outputs_align(self):
        world_inc = (FIXTURES / "atlas/world.inc").read_text(encoding="utf-8")
        economies = re.findall(r'^\s*economy!\("([A-Z0-9]+)"', world_inc, re.MULTILINE)
        stride = (len(economies) + 1) * len(YEARS)
        annual_len = (
            len(zlib.decompress((FIXTURES / "atlas/annual.z").read_bytes())) // 8
        )
        obs = FIXTURES / "observations"
        expected_prior = sum(
            len(zlib.decompress((obs / fname).read_bytes()))
            for fname in (
                "flags.z",
                "indicators-flags.z",
                "prices-flags.z",
                "pulse-world-flags.z",
            )
        )
        self.assertEqual(currents_world.prior_flags_len(FIXTURES), expected_prior)
        self.assertEqual(annual_len + expected_prior, 1_828_584)

        codes = [code for _, _, series in EXPECTED_GROUPS for code, *_ in series]
        values = {}
        for idx, code in enumerate(codes):
            values[(code, "SWE", 2024)] = 70.0 + idx
            values[(code, "WLD", 2024)] = 50.0 + idx

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            zip_path = tmp_path / "atlas-wdi-20261218.zip"
            out = tmp_path / "out"
            write_wdi_zip(zip_path, codes, values=values)

            currents_world.build(zip_path=zip_path, out=out)

            for name in (
                "currents-world.inc",
                "currents-world.z",
                "currents-world-flags.z",
                "currents-series.md",
            ):
                self.assertTrue((out / name).is_file(), name)

            inc = (out / "currents-world.inc").read_text(encoding="utf-8")
            self.assertIn("pub(super) const GENDER_PARITY: Group = {", inc)
            self.assertIn(
                "#[cfg(test)]\nconst CURRENTS_WORLD_GROUPS: &[Group] = &[GENDER_PARITY];",
                inc,
            )

            metrics = re.findall(
                r'Metric \{ label:"([^"]+)",short:"([^"]+)",unit:"([^"]+)",signed:(true|false),offset:(\d+) \}',
                inc,
            )
            self.assertEqual(len(metrics), 5)
            expected_labels = [
                label for _, _, series in EXPECTED_GROUPS for _, _, _, label, _ in series
            ]
            expected_shorts = [
                short for _, _, series in EXPECTED_GROUPS for _, short, *_ in series
            ]
            expected_units = [
                unit for _, _, series in EXPECTED_GROUPS for _, _, _, _, unit in series
            ]
            self.assertEqual([label for label, *_ in metrics], expected_labels)
            self.assertEqual([short for _, short, *_ in metrics], expected_shorts)
            self.assertEqual([unit for _, _, unit, *_ in metrics], expected_units)
            self.assertEqual([signed for _, _, _, signed, _ in metrics], ["false"] * 5)
            offsets = [int(offset) for *_, offset in metrics]
            self.assertEqual(offsets, [1_828_584 + i * stride for i in range(5)])
            for _, short, *_ in metrics:
                self.assertLessEqual(len(short), 7)

            raw_vals = zlib.decompress((out / "currents-world.z").read_bytes())
            raw_flags = zlib.decompress((out / "currents-world-flags.z").read_bytes())
            self.assertEqual(len(raw_vals), 5 * stride * 8)
            self.assertEqual(len(raw_flags), 5 * stride)
            self.assertEqual(set(raw_flags), {ord(" ")})

            vals = struct.unpack(f"<{len(raw_vals) // 8}d", raw_vals)
            swe = economies.index("SWE")
            wld = len(economies)
            y2024 = 2024 - 1990
            y2023 = 2023 - 1990
            self.assertAlmostEqual(vals[0 * stride + swe * len(YEARS) + y2024], 70.0)
            self.assertAlmostEqual(vals[2 * stride + swe * len(YEARS) + y2024], 72.0)
            self.assertAlmostEqual(vals[4 * stride + wld * len(YEARS) + y2024], 54.0)
            self.assertTrue(math.isnan(vals[0 * stride + swe * len(YEARS) + y2023]))

            md = (out / "currents-series.md").read_text(encoding="utf-8")
            self.assertIn("CC BY 4.0", md)
            self.assertIn(currents_world.GENDER_PARITY_CAVEAT, md)
            self.assertTrue(md.endswith("\n"))
            for code in codes:
                self.assertIn(f"`{code}`", md)
                self.assertIn(f"https://data.worldbank.org/indicator/{code}", md)

    def test_full_217_economy_coverage_and_default_swe(self):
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

            currents_world.build(zip_path=zip_path, out=out)

            inc = (out / "currents-world.inc").read_text(encoding="utf-8")
            match = re.search(
                r"pub\(super\) const GENDER_PARITY: Group = \{\n"
                r"\s*const SITES: \[usize;(\d+)\] = \[([^\]]+)\];",
                inc,
            )
            self.assertIsNotNone(match)
            self.assertEqual(int(match.group(1)), 217)
            sites = [int(tok.strip()) for tok in match.group(2).split(",")]
            self.assertEqual(len(sites), 217)
            self.assertEqual(len(set(sites)), 217)
            self.assertEqual(set(sites), set(range(217)))
            default_idx = economies.index("SWE")
            self.assertEqual(sites[0], default_idx)
            self.assertEqual(economies[sites[0]], "SWE")
            self.assertEqual(sites[1:], [i for i in range(217) if i != default_idx])

            raw_vals = zlib.decompress((out / "currents-world.z").read_bytes())
            stride = (len(economies) + 1) * len(YEARS)
            self.assertEqual(len(raw_vals), len(codes) * stride * 8)
            vals = struct.unpack(f"<{len(raw_vals) // 8}d", raw_vals)
            y2024 = 2024 - 1990
            self.assertAlmostEqual(vals[0 * stride + 0 * len(YEARS) + y2024], 1.0)
            self.assertAlmostEqual(
                vals[0 * stride + 216 * len(YEARS) + y2024], 1.0 + 216 * 0.01
            )
            self.assertAlmostEqual(
                vals[2 * stride + default_idx * len(YEARS) + y2024],
                3.0 + default_idx * 0.01,
            )
            self.assertAlmostEqual(
                vals[4 * stride + len(economies) * len(YEARS) + y2024], 54.0
            )


if __name__ == "__main__":
    unittest.main()
