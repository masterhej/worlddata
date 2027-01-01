#!/usr/bin/env python3
"""Offline unit tests for tools/triage_atlas.py and Wave 4 manifest governance."""
from __future__ import annotations

import csv
import datetime
import io
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import triage_atlas  # noqa: E402
import validate_catalog  # noqa: E402


class TestTriageAtlas(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.governance = triage_atlas.load_governance()

    def test_wave4_anchors_verified_against_manifest(self) -> None:
        self.assertEqual(len(triage_atlas.WAVE4_ANCHORS), 10)
        errors = triage_atlas.verify_wave4_anchors()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.governance["channels"]), 228)

    def test_balances_readiness_and_exact_atlas_matches(self) -> None:
        expected = {
            "fiscal_balance": ["eurostat:gov_10dd_edpt1"],
            "tax_receipts": ["eurostat:gov_10a_taxag"],
            "treasury_debt": ["treasury:debt_to_penny"],
            "euro_exchange": [
                "ecb:EXR.M.E03.EUR.EN00.A",
                "ecb:EXR.M.E03.EUR.ERC0.A",
                "ecb:EXR.M.USD.EUR.SP00.A",
                "ecb:EXR.M.GBP.EUR.SP00.A",
                "ecb:EXR.M.JPY.EUR.SP00.A",
                "ecb:EXR.M.CHF.EUR.SP00.A",
                "ecb:EXR.M.CAD.EUR.SP00.A",
                "ecb:EXR.M.AUD.EUR.SP00.A",
            ],
        }
        families = self.governance["families"].values()
        self.assertEqual(sum(f["status"] == "implemented" for f in families), 28)
        balances = [f for f in families if f["wave"] == "balances"]
        self.assertCountEqual([f["channel"] for f in balances], expected.keys())
        for family in balances:
            key = family["channel"]
            channel = self.governance["channels"][key]
            self.assertEqual(family["domain"], "economy")
            self.assertEqual(family["status"], "implemented")
            self.assertEqual(family["grade"], "R1")
            self.assertIs(family["commercial_ok"], True)
            self.assertEqual(family["provider"], channel["provider"])
            self.assertEqual(family["atlas_ids"], expected[key])
            self.assertEqual(channel["atlas_ids"], expected[key])
            for atlas_id in expected[key]:
                with self.subTest(atlas_id=atlas_id):
                    result = triage_atlas.triage_record({"id": atlas_id}, self.governance)
                    self.assertEqual(result["matched_channel"], key)
                    self.assertEqual(result["status"], "implemented")
                    self.assertTrue(result["commercial_ok"])
        for other in ("ecb:EXR.M.NZD.EUR.SP00.A", "ecb:EXR.M.EUR.USD.SP00.A"):
            result = triage_atlas.triage_record({"id": other}, self.governance)
            self.assertIsNone(result["matched_channel"])
            self.assertFalse(result["commercial_ok"])

    def test_ecb_reuse_policy_is_provider_specific(self) -> None:
        provider = self.governance["providers"]["ecb"]
        policy = provider["license"]
        self.assertEqual(policy, "ESCB public statistics reuse policy")
        self.assertEqual(
            validate_catalog.PROVIDER_OPEN_LICENSE_ALLOWLIST["ecb"], {policy.lower()}
        )
        self.assertEqual(
            validate_catalog.classify_provider_license(policy, provider_id="ecb"),
            (True, "provider_allowlist_commercial_ok"),
        )
        for pid in (None, "ecb ", "eurostat", "scientific_archives"):
            self.assertFalse(validate_catalog.validate_provider_license(policy, provider_id=pid))
        for license_text in (None, "ESCB", policy + " with exceptions", policy + " / CC BY-NC"):
            self.assertFalse(
                validate_catalog.provider_is_commercial_ok({**provider, "license": license_text})
            )
        self.assertFalse(triage_atlas.classify_license(policy)[0])
        record = {"id": "ecb:EXR.M.USD.EUR.SP00.A", "license": policy, "commercial_ok": True}
        self.assertFalse(triage_atlas.triage_record(record, self.governance)["commercial_ok"])

        data = validate_catalog.load_all(validate_catalog.MANIFEST)
        atlas = validate_catalog.load_atlas(validate_catalog.MANIFEST)
        notice = validate_catalog.build_notice(data, atlas)
        self.assertIn("Source: ECB statistics", notice)
        self.assertIn(
            "https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/"
            "html/usage_policy.en.html",
            notice,
        )
        self.assertIn("original series identifiers and titles", notice)
        self.assertIn("statistics and metadata unmodified", notice)
        self.assertIn("exclude third-party data", notice)
        self.assertIn("https://ec.europa.eu/eurostat/help/copyright-notice", notice)
        self.assertIn("https://fiscaldata.treasury.gov/api-documentation/", notice)

        ecb = next(p for p in data["providers"] if p["id"] == "ecb")
        ecb["license"] = policy + " / third-party terms"
        self.assertTrue(any("Provider ecb cannot" in e for e in validate_catalog.validate(data)))
        self.assertFalse(validate_catalog.effective_channel_commercial_map(data, atlas)["euro_exchange"])

    def test_governance_holds_and_exclusions_loaded(self) -> None:
        holds = self.governance["holds"]
        self.assertEqual(
            set(holds.keys()),
            {"faroe_statbank", "lithuania_osp", "uis_legacy_sdmx", "soilgrids_beta_rest"},
        )
        self.assertEqual(holds["faroe_statbank"]["effective_date"], "2026-12-23")
        self.assertEqual(holds["lithuania_osp"]["effective_date"], "2027-01-01")

        excluded = self.governance["excluded"]
        self.assertGreaterEqual(len(excluded), 11)
        for wave4_excl in ("nasa_ozonewatch", "ceda_ar6_water", "noaa_gml_webdata", "oecd_time_use"):
            self.assertIn(wave4_excl, excluded)

    def test_license_classification(self) -> None:
        for lic in (
            "CC BY 4.0",
            "CC BY 3.0",
            "CC0 1.0",
            "U.S. Government Public Domain",
            "Open Government Licence v3.0 (OGL v3.0)",
            "Eurostat Reuse Notice",
        ):
            ok, code = triage_atlas.classify_license(lic)
            self.assertTrue(ok, f"Expected commercial_ok for {lic!r}, got {code}")

        for lic in (
            "",
            "CC BY-NC 4.0",
            "Non-Commercial Free API",
            "Academic Only License",
            "Proprietary Vendor Terms",
        ):
            ok, _ = triage_atlas.classify_license(lic)
            self.assertFalse(ok, f"Expected non-commercial for {lic!r}")

    def test_triage_wave4_implemented_anchors(self) -> None:
        samples = [
            ({"id": "hadobs:hadcrut5", "title": "HadCRUT5", "license": "OGL v3.0"}, "temp_benchmarks"),
            ({"id": "noaa_gml:aggi", "title": "NOAA AGGI", "license": "Public Domain"}, "ghg_forcing"),
            ({"id": "nsidc:g02135", "title": "NSIDC Sea Ice Index v4", "license": "Public Domain"}, "sea_ice_index"),
            ({"id": "hot:aloha_surface_co2", "title": "Station ALOHA CO2", "license": "CC BY 4.0"}, "ocean_chemistry"),
            ({"id": "eurostat:nrg_ind_ren", "title": "Renewables", "license": "CC BY 4.0"}, "renewable_shares"),
            ({"id": "eurostat:env_wasmun", "title": "Municipal Waste", "license": "CC BY 4.0"}, "municipal_waste"),
            ({"id": "eurostat:rd_e_gerdtot", "title": "GERD R&D", "license": "CC BY 4.0"}, "rd_intensity"),
            ({"id": "census:bds2023", "title": "US Census BDS 2023", "license": "Public Domain"}, "business_dynamics"),
            ({"id": "wdi:SH.XPD.CHEX.PC.CD", "title": "Health spending", "license": "CC BY 4.0"}, "health_spending"),
            ({"id": "wdi:SP.POP.DPND.OL", "title": "Old-age dependency", "license": "CC BY 4.0"}, "age_dependency"),
        ]
        for rec, expected_channel in samples:
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "implemented")
            self.assertEqual(res["grade"], "R1")
            self.assertTrue(res["commercial_ok"])
            self.assertEqual(res["matched_channel"], expected_channel)

    def test_triage_holds_exclusions_and_candidates(self) -> None:
        held = triage_atlas.triage_record(
            {
                "id": "fo_trade_01",
                "publisher": "Statistics Faroe Islands",
                "url": "https://statbank.hagstova.fo/api/v1/en/table",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(held["status"], "held")
        self.assertEqual(held["matched_hold"], "faroe_statbank")

        excl = triage_atlas.triage_record(
            {
                "id": "ozone_watch_sh",
                "title": "NASA Ozone Watch",
                "url": "https://ozonewatch.gsfc.nasa.gov/data/",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(excl["status"], "excluded")
        self.assertEqual(excl["matched_exclusion"], "nasa_ozonewatch")

        queued_r2 = triage_atlas.triage_record(
            {
                "id": "unhcr:population_annual",
                "title": "UNHCR Refugee & Forcibly Displaced Population Time Series",
                "url": "https://api.unhcr.org/population/v1/population/",
                "license": "CC BY 4.0",
                "frequency": "annual",
            },
            self.governance,
        )
        self.assertEqual(queued_r2["status"], "queued")
        self.assertEqual(queued_r2["grade"], "R2")
        self.assertTrue(queued_r2["commercial_ok"])
        self.assertEqual(queued_r2["matched_family"], "queue_unhcr_displacement")

        ready = triage_atlas.triage_record(
            {
                "id": "eurostat:demo_pjan",
                "title": "Population on 1 January",
                "url": "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/demo_pjan",
                "license": "CC BY 4.0",
                "frequency": "annual",
            },
            self.governance,
        )
        self.assertEqual(ready["status"], "ready_r1")
        self.assertEqual(ready["grade"], "R1")
        self.assertTrue(ready["commercial_ok"])

        r2 = triage_atlas.triage_record(
            {
                "id": "eia:hourly_grid",
                "title": "EIA Hourly Grid",
                "url": "https://api.eia.gov/v2/electricity/",
                "license": "Public Domain",
                "requires_key": True,
            },
            self.governance,
        )
        self.assertEqual(r2["status"], "candidate_r2")
        self.assertEqual(r2["grade"], "R2")

        nc = triage_atlas.triage_record(
            {
                "id": "vendor:nc_feed",
                "title": "Non-Commercial Feed",
                "url": "https://example.org/nc",
                "license": "CC BY-NC 4.0",
            },
            self.governance,
        )
        self.assertEqual(nc["status"], "non_commercial")
        self.assertFalse(nc["commercial_ok"])

        cross_section = triage_atlas.triage_record(
            {
                "id": "survey:snapshot",
                "title": "Cross-Sectional Survey",
                "url": "https://example.org/survey.csv",
                "license": "CC BY 4.0",
                "frequency": "cross_section",
            },
            self.governance,
        )
        self.assertEqual(cross_section["status"], "rejected")
        self.assertIn("no_time_axis", cross_section["reasons"])

    def test_full_10513_record_scale_triage(self) -> None:
        records = []
        # 10 Wave 4 implemented anchors
        for anchor in triage_atlas.WAVE4_ANCHORS.values():
            records.append(
                {
                    "id": anchor["atlas_ids"][0],
                    "title": anchor["family_id"],
                    "license": "CC BY 4.0",
                    "url": "https://example.org/data",
                }
            )
        # 4 publisher holds
        for hold_id in ("faroe_statbank", "lithuania_osp", "uis_legacy_sdmx", "soilgrids_beta_rest"):
            records.append({"id": hold_id, "title": hold_id, "license": "CC BY 4.0"})
        # 4 Wave 4 live-probe exclusions
        for excl_id in ("nasa_ozonewatch", "ceda_ar6_water", "noaa_gml_webdata", "oecd_time_use"):
            records.append({"id": excl_id, "title": excl_id, "license": "Public Domain"})
        # Remaining records up to 10,513 total
        remaining = triage_atlas.ATLAS_TOTAL_RECORDS - len(records)
        for i in range(remaining):
            if i % 3 == 0:
                records.append(
                    {
                        "id": f"atlas:open_{i}",
                        "title": f"Open Series {i}",
                        "license": "CC BY 4.0",
                        "url": f"https://data.example.org/{i}.csv",
                        "frequency": "annual",
                    }
                )
            elif i % 3 == 1:
                records.append(
                    {
                        "id": f"atlas:nc_{i}",
                        "title": f"Non-Commercial Series {i}",
                        "license": "CC BY-NC 4.0",
                        "url": f"https://nc.example.org/{i}.csv",
                    }
                )
            else:
                records.append(
                    {
                        "id": f"atlas:key_{i}",
                        "title": f"Keyed Open Series {i}",
                        "license": "Public Domain",
                        "url": f"https://api.example.org/{i}",
                        "requires_key": True,
                    }
                )

        report = triage_atlas.triage_catalog(records, self.governance, include_items=False)
        self.assertEqual(report["total_records"], 10_513)
        self.assertEqual(report["counts_by_status"]["implemented"], 10)
        self.assertEqual(report["counts_by_status"]["held"], 4)
        self.assertEqual(report["counts_by_status"]["excluded"], 4)
        self.assertEqual(len(report["implemented_channels_matched"]), 10)

    def test_loaders_and_cli_verify_anchors(self) -> None:
        sample = [
            {"id": "noaa_gml:aggi", "title": "AGGI", "license": "Public Domain", "url": "https://gml.noaa.gov/aggi/"},
            {"id": "open:1", "title": "Open 1", "license": "CC BY 4.0", "url": "https://example.org/1.csv"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)

            json_path = tmp_path / "atlas.json"
            json_path.write_text(json.dumps({"records": sample}), encoding="utf-8")
            self.assertEqual(len(triage_atlas.load_atlas_records(json_path)), 2)

            jsonl_path = tmp_path / "atlas.jsonl"
            jsonl_path.write_text("\n".join(json.dumps(r) for r in sample) + "\n", encoding="utf-8")
            self.assertEqual(len(triage_atlas.load_atlas_records(jsonl_path)), 2)

            csv_path = tmp_path / "atlas.csv"
            with csv_path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=["id", "title", "license", "url"])
                writer.writeheader()
                writer.writerows(sample)
            self.assertEqual(len(triage_atlas.load_atlas_records(csv_path)), 2)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = triage_atlas.main(["--verify-anchors", "--json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["wave4_anchors_verified"], 10)
            self.assertEqual(payload["total_channels"], 228)

    def test_precedence_holds_exclusions_queued_and_non_commercial_before_keywords(self) -> None:
        # Non-commercial license (CC BY-NC) must NOT match an implemented channel via keywords.
        cc_nc_keyword = triage_atlas.triage_record(
            {
                "id": "mirror:aloha_nc",
                "title": "Station ALOHA Surface CO2 Mirror (HOT_surface_CO2)",
                "url": "https://example.org/aloha_nc.csv",
                "license": "CC BY-NC 4.0",
            },
            self.governance,
        )
        self.assertEqual(cc_nc_keyword["status"], "non_commercial")
        self.assertEqual(cc_nc_keyword["grade"], "R3")
        self.assertFalse(cc_nc_keyword["commercial_ok"])
        self.assertIsNone(cc_nc_keyword["matched_channel"])

        # Explicit commercial_ok=false (boolean or CSV string) must block implemented matching.
        flag_nc = triage_atlas.triage_record(
            {
                "id": "hadobs:hadcrut5",
                "title": "HadCRUT5",
                "license": "OGL v3.0",
                "commercial_ok": "false",
            },
            self.governance,
        )
        self.assertEqual(flag_nc["status"], "non_commercial")
        self.assertFalse(flag_nc["commercial_ok"])
        self.assertIsNone(flag_nc["matched_channel"])

        # Excluded noaa_gml_webdata endpoint must be excluded even with Wave 4 AGGI keywords.
        gml_excl = triage_atlas.triage_record(
            {
                "id": "noaa_gml:legacy_aggi_mirror",
                "title": "NOAA GML Radiative Forcing AGGI_Table mirror",
                "url": "https://gml.noaa.gov/webdata/ccgg/AGGI_Table.csv",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(gml_excl["status"], "excluded")
        self.assertEqual(gml_excl["grade"], "EXCLUDED")
        self.assertFalse(gml_excl["commercial_ok"])
        self.assertEqual(gml_excl["matched_exclusion"], "noaa_gml_webdata")
        self.assertIsNone(gml_excl["matched_channel"])

        # Queued R2 readiness entry (imf:weo_historical) must honor readiness.toml grade & commercial_ok=false.
        imf_queued = triage_atlas.triage_record(
            {
                "id": "imf:weo_historical",
                "title": "IMF World Economic Outlook Historical Macro Aggregates",
                "url": "https://www.imf.org/external/pubs/ft/weo/data/",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(imf_queued["status"], "queued")
        self.assertEqual(imf_queued["grade"], "R2")
        self.assertFalse(imf_queued["commercial_ok"])
        self.assertEqual(imf_queued["matched_family"], "queue_imf_weo_macro")
        self.assertIsNone(imf_queued["matched_channel"])

    def test_csv_vs_json_boolean_parity(self) -> None:
        json_records = [
            {
                "id": "open:bool_false_key",
                "title": "Open Direct No Key",
                "license": "CC BY 4.0",
                "url": "https://example.org/a.csv",
                "requires_key": False,
                "commercial_ok": True,
                "has_time_axis": True,
            },
            {
                "id": "open:bool_true_key",
                "title": "Open Keyed Series",
                "license": "Public Domain",
                "url": "https://example.org/b.csv",
                "requires_key": True,
                "commercial_ok": True,
                "has_time_axis": True,
            },
            {
                "id": "open:bool_nc_override",
                "title": "Commercial False Override",
                "license": "CC BY 4.0",
                "url": "https://example.org/c.csv",
                "requires_key": False,
                "commercial_ok": False,
                "has_time_axis": True,
            },
            {
                "id": "open:bool_no_time",
                "title": "Snapshot Without Time Axis",
                "license": "CC BY 4.0",
                "url": "https://example.org/d.csv",
                "requires_key": False,
                "has_time_axis": False,
            },
        ]
        csv_rows = [
            {
                "id": "open:bool_false_key",
                "title": "Open Direct No Key",
                "license": "CC BY 4.0",
                "url": "https://example.org/a.csv",
                "requires_key": "false",
                "commercial_ok": "yes",
                "has_time_axis": "1",
            },
            {
                "id": "open:bool_true_key",
                "title": "Open Keyed Series",
                "license": "Public Domain",
                "url": "https://example.org/b.csv",
                "requires_key": "1",
                "commercial_ok": "true",
                "has_time_axis": "yes",
            },
            {
                "id": "open:bool_nc_override",
                "title": "Commercial False Override",
                "license": "CC BY 4.0",
                "url": "https://example.org/c.csv",
                "requires_key": "no",
                "commercial_ok": "0",
                "has_time_axis": "true",
            },
            {
                "id": "open:bool_no_time",
                "title": "Snapshot Without Time Axis",
                "license": "CC BY 4.0",
                "url": "https://example.org/d.csv",
                "requires_key": "0",
                "commercial_ok": "",
                "has_time_axis": "no",
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            json_path = tmp_path / "parity.json"
            csv_path = tmp_path / "parity.csv"
            json_path.write_text(json.dumps(json_records), encoding="utf-8")
            fieldnames = ["id", "title", "license", "url", "requires_key", "commercial_ok", "has_time_axis"]
            with csv_path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(csv_rows)

            json_report = triage_atlas.triage_catalog(
                triage_atlas.load_atlas_records(json_path), self.governance
            )
            csv_report = triage_atlas.triage_catalog(
                triage_atlas.load_atlas_records(csv_path), self.governance
            )
            self.assertEqual(csv_report, json_report)
            self.assertEqual(
                [it["status"] for it in csv_report["items"]],
                ["ready_r1", "candidate_r2", "non_commercial", "rejected"],
            )

        # Direct triage_record calls with raw string booleans must also normalize cleanly.
        direct = triage_atlas.triage_record(csv_rows[0], self.governance)
        self.assertEqual(direct["status"], "ready_r1")
        self.assertTrue(direct["commercial_ok"])

    def test_verify_wave4_anchors_detects_commercial_ok_and_id_mismatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)

            # Mutate readiness.toml: mark a Wave 4 family commercial_ok = false.
            readiness_path = tmp_manifest / "atlas" / "readiness.toml"
            orig_readiness = readiness_path.read_text(encoding="utf-8")
            mutated_comm = orig_readiness.replace(
                'id = "pulse_ghg_forcing"\n'
                'title = "NOAA Annual Greenhouse Gas Index & Radiative Forcing (AGGI)"\n'
                'channel = "ghg_forcing"\n'
                'provider = "noaa_gml"\n'
                'domain = "earth"\n'
                'wave = "pulse"\n'
                'status = "implemented"\n'
                'grade = "R1"\n'
                'commercial_ok = true',
                'id = "pulse_ghg_forcing"\n'
                'title = "NOAA Annual Greenhouse Gas Index & Radiative Forcing (AGGI)"\n'
                'channel = "ghg_forcing"\n'
                'provider = "noaa_gml"\n'
                'domain = "earth"\n'
                'wave = "pulse"\n'
                'status = "implemented"\n'
                'grade = "R1"\n'
                'commercial_ok = false',
                1,
            )
            self.assertNotEqual(mutated_comm, orig_readiness)
            readiness_path.write_text(mutated_comm, encoding="utf-8")
            errs_comm = triage_atlas.verify_wave4_anchors(tmp_manifest)
            self.assertTrue(
                any("pulse_ghg_forcing" in e and "commercial_ok" in e for e in errs_comm),
                f"Expected commercial_ok error, got {errs_comm}",
            )

            # Restore readiness.toml and mutate atlas_ids in earth.toml & readiness.toml.
            readiness_path.write_text(orig_readiness, encoding="utf-8")
            earth_path = tmp_manifest / "channels" / "earth.toml"
            orig_earth = earth_path.read_text(encoding="utf-8")
            mutated_earth = orig_earth.replace('atlas_ids = ["noaa_gml:aggi"]', 'atlas_ids = ["noaa_gml:wrong"]', 1)
            self.assertNotEqual(mutated_earth, orig_earth)
            earth_path.write_text(mutated_earth, encoding="utf-8")
            errs_ch_id = triage_atlas.verify_wave4_anchors(tmp_manifest)
            self.assertTrue(
                any("ghg_forcing" in e and "atlas_ids mismatch" in e for e in errs_ch_id),
                f"Expected channel atlas_ids mismatch error, got {errs_ch_id}",
            )

            earth_path.write_text(orig_earth, encoding="utf-8")
            mutated_fam_id = orig_readiness.replace(
                'atlas_ids = ["noaa_gml:aggi"]', 'atlas_ids = ["noaa_gml:other"]', 1
            )
            self.assertNotEqual(mutated_fam_id, orig_readiness)
            readiness_path.write_text(mutated_fam_id, encoding="utf-8")
            errs_fam_id = triage_atlas.verify_wave4_anchors(tmp_manifest)
            self.assertTrue(
                any("pulse_ghg_forcing" in e and "atlas_ids mismatch" in e for e in errs_fam_id),
                f"Expected readiness atlas_ids mismatch error, got {errs_fam_id}",
            )

    def test_validate_catalog_effective_date_calendar_validation(self) -> None:
        data = validate_catalog.load_all(validate_catalog.MANIFEST)
        base_atlas = {
            "holds": [
                {
                    "id": "valid_date_obj",
                    "publisher": "Test Publisher",
                    "status": "temporary_hold",
                    "effective_date": datetime.date(2026, 12, 23),
                    "reason": "Date object from TOML literal",
                },
                {
                    "id": "invalid_calendar_date",
                    "publisher": "Test Publisher",
                    "status": "temporary_hold",
                    "effective_date": "2026-02-31",
                    "reason": "Impossible February calendar date",
                },
            ],
            "families": [
                {
                    "id": "valid_family_placeholder",
                    "title": "Valid Placeholder Family",
                    "provider": "eurostat",
                    "domain": "economy",
                    "wave": "wave5_candidate",
                    "status": "queued",
                    "grade": "R2",
                    "commercial_ok": False,
                    "atlas_ids": ["eurostat:placeholder_valid"],
                }
            ],
            "excluded": [],
            "missing_files": [],
        }
        errs = validate_catalog.validate_atlas(base_atlas, data)
        self.assertEqual(len(errs), 1, f"Expected exactly 1 calendar date error, got {errs}")
        self.assertIn("invalid_calendar_date", errs[0])
        self.assertIn("2026-02-31", errs[0])

    def test_license_urls_unverified_keywords_and_null_url(self) -> None:
        # CC non-commercial URLs must classify as non-commercial alongside text forms.
        for nc_lic in (
            "https://creativecommons.org/licenses/by-nc/4.0/",
            "https://creativecommons.org/licenses/by-nc-sa/4.0/",
            "https://creativecommons.org/licenses/by-nc-nd/3.0/",
            "by-nc/4.0",
        ):
            ok, code = triage_atlas.classify_license(nc_lic)
            self.assertFalse(ok, f"Expected non-commercial for {nc_lic!r}")
            self.assertEqual(code, "non_commercial_or_restricted")

        ok_ccby, _ = triage_atlas.classify_license(
            "https://creativecommons.org/licenses/by/4.0/"
        )
        self.assertTrue(ok_ccby)

        # Keyword matches must NEVER grant commercial_ok=True for by-nc URLs or unverified licenses.
        by_nc_url_rec = triage_atlas.triage_record(
            {
                "id": "thirdparty:aloha_mirror",
                "title": "Station ALOHA Surface CO2 (HOT_surface_CO2)",
                "url": "https://example.org/aloha.csv",
                "license": "https://creativecommons.org/licenses/by-nc/4.0/",
            },
            self.governance,
        )
        self.assertEqual(by_nc_url_rec["status"], "non_commercial")
        self.assertEqual(by_nc_url_rec["grade"], "R3")
        self.assertFalse(by_nc_url_rec["commercial_ok"])
        self.assertIsNone(by_nc_url_rec["matched_channel"])

        for unverified_lic in ("Custom Vendor License", ""):
            unverified_kw = triage_atlas.triage_record(
                {
                    "id": "thirdparty:sea_ice_copy",
                    "title": "Sea Ice Index derivative (G02135)",
                    "url": "https://example.org/sea_ice.csv",
                    "license": unverified_lic,
                },
                self.governance,
            )
            self.assertEqual(unverified_kw["status"], "non_commercial")
            self.assertEqual(unverified_kw["grade"], "R3")
            self.assertFalse(unverified_kw["commercial_ok"])
            self.assertIsNone(unverified_kw["matched_channel"])

        # url=None (JSON url:null) must be treated identically to empty string -> candidate_r2.
        null_url = triage_atlas.triage_record(
            {
                "id": "open:null_url_series",
                "title": "Open Annual Series Without Direct URL",
                "license": "CC BY 4.0",
                "url": None,
                "frequency": "annual",
            },
            self.governance,
        )
        self.assertEqual(null_url["status"], "candidate_r2")
        self.assertEqual(null_url["grade"], "R2")
        self.assertTrue(null_url["commercial_ok"])
        self.assertIn("missing_direct_url", null_url["reasons"])

        empty_url = triage_atlas.triage_record(
            {
                "id": "open:null_url_series",
                "title": "Open Annual Series Without Direct URL",
                "license": "CC BY 4.0",
                "url": "",
                "frequency": "annual",
            },
            self.governance,
        )
        self.assertEqual(null_url, empty_url)

    def test_implemented_datasets_and_negated_exclusion_phrases(self) -> None:
        channels = self.governance["channels"]

        # Exact implemented datasets carrying their real measurement notes must NOT be falsely excluded.
        implemented_cases = [
            (
                "ncei:pages2k_neukom2019",
                "common_era",
                "Public Domain",
                channels["common_era"]["measurement_note"],
            ),
            (
                "eurostat:prc_hicp_manr",
                "consumer_prices",
                "CC BY 4.0",
                channels["consumer_prices"]["measurement_note"],
            ),
            (
                "wgms:amce_2026",
                "glacier_regions",
                "CC BY 4.0",
                channels["glacier_regions"]["measurement_note"],
            ),
        ]
        for aid, expected_channel, lic, note in implemented_cases:
            res = triage_atlas.triage_record(
                {
                    "id": aid,
                    "title": channels[expected_channel]["title"],
                    "license": lic,
                    "notes": note,
                },
                self.governance,
            )
            self.assertEqual(res["status"], "implemented", f"{aid}: {res}")
            self.assertEqual(res["grade"], "R1")
            self.assertTrue(res["commercial_ok"])
            self.assertEqual(res["matched_channel"], expected_channel)
            self.assertIsNone(res["matched_exclusion"])

        # Non-exact records with negated exclusion phrases must also avoid exclusion false-positives.
        negated_notes = [
            channels["common_era"]["measurement_note"],
            "Proxy-only Common Era reconstruction with no instrumental splice.",
            channels["consumer_prices"]["measurement_note"],
            "Legacy basket that excludes ECOICOP v2.",
            "Regional glacier mass series that omits derived mmsle.",
            "Glacier mass balance series where derived mmsle is omitted.",
        ]
        for idx, note in enumerate(negated_notes):
            res = triage_atlas.triage_record(
                {
                    "id": f"open:negated_{idx}",
                    "title": f"Open Series {idx}",
                    "url": f"https://example.org/open_{idx}.csv",
                    "license": "CC BY 4.0",
                    "notes": note,
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"False exclusion on {note!r}: {res}")
            self.assertIsNone(res["matched_exclusion"])

        # Affirmative (unnegated) exclusion phrases must still be excluded.
        positive_exclusions = [
            (
                "pages2k:spliced",
                "Common Era series with instrumental splice after 1850",
                "horizon_common_era_instrumental_splice",
            ),
            (
                "eurostat:hicp_v2",
                "Reclassified ECOICOP v2 inflation series",
                "horizon_eurostat_ecoicop_v2",
            ),
            (
                "wgms:derived_sle",
                "WGMS derived sea-level equivalent (mmsle)",
                "horizon_wgms_mmsle",
            ),
        ]
        for rec_id, notes, expected_excl in positive_exclusions:
            res = triage_atlas.triage_record(
                {
                    "id": rec_id,
                    "title": notes,
                    "url": "https://example.org/excluded.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "excluded", f"{rec_id}: {res}")
            self.assertEqual(res["matched_exclusion"], expected_excl)

        # Queued oecd:meicli must carry commercial_ok=False until commercial verification completes.
        oecd_cli = triage_atlas.triage_record(
            {
                "id": "oecd:meicli",
                "title": "OECD Composite Leading Indicators",
                "url": "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_CLI/",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(oecd_cli["status"], "queued")
        self.assertEqual(oecd_cli["grade"], "R2")
        self.assertFalse(oecd_cli["commercial_ok"])
        self.assertEqual(oecd_cli["matched_family"], "queue_oecd_cli_monthly")

    def test_validate_catalog_readiness_atlas_ids_validation(self) -> None:
        data = validate_catalog.load_all(validate_catalog.MANIFEST)
        base_fam = {
            "title": "Test Queued Family",
            "provider": "eurostat",
            "domain": "economy",
            "wave": "wave5_candidate",
            "status": "queued",
            "grade": "R2",
            "commercial_ok": False,
        }
        atlas = {
            "holds": [],
            "families": [
                {**base_fam, "id": "valid_list", "atlas_ids": ["eurostat:test_a", "eurostat:test_b"]},
                {**base_fam, "id": "bare_string", "atlas_ids": "eurostat:test_bare"},
                {**base_fam, "id": "empty_item", "atlas_ids": ["eurostat:ok", "   "]},
                {**base_fam, "id": "dup_items", "atlas_ids": ["eurostat:dup", "eurostat:dup"]},
            ],
            "excluded": [],
            "missing_files": [],
        }
        errs = validate_catalog.validate_atlas(atlas, data)
        self.assertEqual(len(errs), 3, f"Expected 3 atlas_ids errors, got {errs}")
        self.assertTrue(any("bare_string" in e and "list of non-empty strings" in e for e in errs))
        self.assertTrue(any("empty_item" in e and "list of non-empty strings" in e for e in errs))
        self.assertTrue(any("dup_items" in e and "duplicates" in e for e in errs))

    def test_unicode_dashes_unverified_fail_closed_and_odbl_consistency(self) -> None:
        # Unicode hyphens/dashes/minus (U+2010..U+2015, U+2212) must normalize before license checks.
        for dash in ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212"):
            lic = f"CC BY{dash}NC 4.0"
            ok, code = triage_atlas.classify_license(lic)
            self.assertFalse(ok, f"Expected non-commercial for {lic!r}")
            self.assertEqual(code, "non_commercial_or_restricted")

        en_dash_rec = triage_atlas.triage_record(
            {
                "id": "mirror:aloha_endash",
                "title": "Station ALOHA Surface CO2 (HOT_surface_CO2)",
                "url": "https://example.org/aloha.csv",
                "license": "CC BY\u2013NC 4.0",
            },
            self.governance,
        )
        self.assertEqual(en_dash_rec["status"], "non_commercial")
        self.assertEqual(en_dash_rec["grade"], "R3")
        self.assertFalse(en_dash_rec["commercial_ok"])
        self.assertIsNone(en_dash_rec["matched_channel"])

        # Unverified/unknown/custom/ND licenses must fail CLOSED and never promote via keywords.
        for bad_lic in (
            "Custom Vendor License",
            "Eurostat - license unverified",
            "World Bank - unknown license",
            "CC BY-ND 4.0",
            "CC BY\u2013ND 4.0",
            "https://creativecommons.org/licenses/by-nd/4.0/",
        ):
            ok, code = triage_atlas.classify_license(bad_lic)
            self.assertFalse(ok, f"Expected fail-closed for {bad_lic!r}, got {code}")
            res = triage_atlas.triage_record(
                {
                    "id": "thirdparty:eurostat_ren_copy",
                    "title": "Eurostat nrg_ind_ren renewable energy shares",
                    "url": "https://example.org/nrg_ind_ren.csv",
                    "license": bad_lic,
                },
                self.governance,
            )
            self.assertEqual(res["status"], "non_commercial", f"{bad_lic!r}: {res}")
            self.assertEqual(res["grade"], "R3")
            self.assertFalse(res["commercial_ok"])
            self.assertIsNone(res["matched_channel"])

        # ODbL 1.0 / DbCL 1.0 (plus BSD/Apache/MIT/NLOD/World Bank) must be commercial_ok=True.
        for open_lic in (
            "ODbL 1.0 / DbCL 1.0",
            "MIT",
            "Apache 2.0",
            "BSD 3-Clause",
            "NLOD 2.0",
            "World Bank Open Data",
        ):
            ok, code = triage_atlas.classify_license(open_lic)
            self.assertTrue(ok, f"Expected commercial_ok for {open_lic!r}, got {code}")

        # cru:cy_v4 must return commercial_ok=True both with and without explicit ODbL/DbCL license.
        cru_without_lic = triage_atlas.triage_record(
            {"id": "cru:cy_v4", "title": "CRU-CY v4.10"},
            self.governance,
        )
        cru_with_odbl = triage_atlas.triage_record(
            {
                "id": "cru:cy_v4",
                "title": "CRU-CY v4.10",
                "license": "ODbL 1.0 / DbCL 1.0",
            },
            self.governance,
        )
        for res in (cru_without_lic, cru_with_odbl):
            self.assertEqual(res["status"], "implemented")
            self.assertEqual(res["grade"], "R1")
            self.assertTrue(res["commercial_ok"])
            self.assertEqual(res["matched_channel"], "country_climate")

    def test_field_scoped_negation_does_not_suppress_cmip6_exclusions(self) -> None:
        # id='NO' must NEVER negate a term in another field such as title.
        id_no_cmip6 = triage_atlas.triage_record(
            {
                "id": "NO",
                "title": "CMIP6 radiative forcing",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(id_no_cmip6["status"], "excluded")
        self.assertEqual(id_no_cmip6["grade"], "EXCLUDED")
        self.assertFalse(id_no_cmip6["commercial_ok"])
        self.assertEqual(id_no_cmip6["matched_exclusion"], "horizon_climate_model_runs")

        # Unrelated 'No ...' earlier in the sentence must NOT suppress CMIP6 exclusion.
        no_gaps_cmip6 = triage_atlas.triage_record(
            {
                "id": "x",
                "title": "No gaps in CMIP6 radiative forcing",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(no_gaps_cmip6["status"], "excluded")
        self.assertEqual(no_gaps_cmip6["grade"], "EXCLUDED")
        self.assertFalse(no_gaps_cmip6["commercial_ok"])
        self.assertEqual(no_gaps_cmip6["matched_exclusion"], "horizon_climate_model_runs")

    def test_holds_match_declared_endpoint_hosts_and_identity_not_geography(self) -> None:
        # Every declared hold URL and endpoint_host in manifest/atlas/source_holds.toml must return held.
        holds = self.governance["holds"]
        for hold_id, hold in holds.items():
            urls_to_check = [hold["url"]] + [
                f"https://{host}/dataset" for host in hold.get("endpoint_hosts", [])
            ]
            for idx, url in enumerate(urls_to_check):
                res = triage_atlas.triage_record(
                    {
                        "id": f"probe:endpoint_{idx}",
                        "title": "Open Statistical Dataset",
                        "license": "CC BY 4.0",
                        "url": url,
                    },
                    self.governance,
                )
                self.assertEqual(res["status"], "held", f"{hold_id} ({url}): {res}")
                self.assertEqual(res["grade"], "HOLD")
                self.assertFalse(res["commercial_ok"])
                self.assertEqual(res["matched_hold"], hold_id)

        # Explicit check for UIS API portal URL with CC BY 4.0.
        uis_portal = triage_atlas.triage_record(
            {
                "id": "edu:enrol",
                "title": "Education enrollment",
                "license": "CC BY 4.0",
                "url": "https://apiportal.uis.unesco.org/",
            },
            self.governance,
        )
        self.assertEqual(uis_portal["status"], "held")
        self.assertEqual(uis_portal["matched_hold"], "uis_legacy_sdmx")

        # Explicit publisher/provider identifiers still match holds when URL is absent.
        for pub, expected_hold in (
            ("Hagstova Foroya", "faroe_statbank"),
            ("UNESCO UIS", "uis_legacy_sdmx"),
            ("Lithuania OSP", "lithuania_osp"),
            ("ISRIC SoilGrids", "soilgrids_beta_rest"),
        ):
            res = triage_atlas.triage_record(
                {
                    "id": "pub:series",
                    "publisher": pub,
                    "title": "Statistical series",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "held", f"{pub}: {res}")
            self.assertEqual(res["matched_hold"], expected_hold)

        # Geography mentions in non-held publishers must NEVER trigger publisher holds.
        wdi_faroe = triage_atlas.triage_record(
            {
                "id": "wdi:SP.POP.TOTL",
                "title": "Faroe Islands population",
                "license": "CC BY 4.0",
                "url": "https://data.worldbank.org/indicator/SP.POP.TOTL",
            },
            self.governance,
        )
        self.assertNotEqual(wdi_faroe["status"], "held")
        self.assertIsNone(wdi_faroe["matched_hold"])
        self.assertTrue(wdi_faroe["commercial_ok"])

        eurostat_lithuania = triage_atlas.triage_record(
            {
                "id": "eurostat:demo_lt",
                "title": "Lithuania population demographic table",
                "license": "CC BY 4.0",
                "url": "https://ec.europa.eu/eurostat/data/demo_lt",
            },
            self.governance,
        )
        self.assertNotEqual(eurostat_lithuania["status"], "held")
        self.assertIsNone(eurostat_lithuania["matched_hold"])
        self.assertEqual(eurostat_lithuania["status"], "ready_r1")

    def test_contradictory_commercial_ok_never_overrides_rejected_or_missing_license(self) -> None:
        # Unverified/custom/ND/non-commercial licenses MUST fail closed even when commercial_ok=True/'yes'.
        rejected_cases = [
            {
                "id": "vendor:sea_ice_custom",
                "title": "Sea Ice Index",
                "license": "Custom Vendor License",
                "commercial_ok": True,
                "url": "https://example.org/ice.csv",
            },
            {
                "id": "vendor:sea_ice_nd",
                "title": "Sea Ice Index",
                "license": "CC BY-ND 4.0",
                "commercial_ok": "yes",
                "url": "https://example.org/ice_nd.csv",
            },
            {
                "id": "vendor:sea_ice_nc",
                "title": "Sea Ice Index",
                "license": "CC BY-NC 4.0",
                "commercial_ok": True,
                "url": "https://example.org/ice_nc.csv",
            },
            {
                "id": "vendor:open_missing_lic",
                "title": "Sea Ice Index",
                "commercial_ok": True,
                "url": "https://example.org/ice_unlicensed.csv",
            },
            {
                "id": "open:custom_r1_attempt",
                "title": "Generic Open Series",
                "license": "Custom Vendor License",
                "commercial_ok": True,
                "url": "https://example.org/generic.csv",
            },
        ]
        for rec in rejected_cases:
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "non_commercial", f"{rec}: {res}")
            self.assertEqual(res["grade"], "R3", f"{rec}: {res}")
            self.assertFalse(res["commercial_ok"], f"{rec}: {res}")
            self.assertIsNone(res["matched_channel"], f"{rec}: {res}")

        # Queued R2 family with a contradictory custom/ND license + commercial_ok=True must fail closed.
        for bad_lic, comm_flag in (
            ("Custom Vendor License", True),
            ("CC BY-ND 4.0", "yes"),
        ):
            queued_bad = triage_atlas.triage_record(
                {
                    "id": "unhcr:population_annual",
                    "license": bad_lic,
                    "commercial_ok": comm_flag,
                },
                self.governance,
            )
            self.assertEqual(queued_bad["status"], "queued", f"{bad_lic}: {queued_bad}")
            self.assertEqual(queued_bad["grade"], "R3", f"{bad_lic}: {queued_bad}")
            self.assertFalse(queued_bad["commercial_ok"], f"{bad_lic}: {queued_bad}")
            self.assertEqual(queued_bad["matched_family"], "queue_unhcr_displacement")

    def test_suffix_negation_requires_passive_predicate_not_active_verb(self) -> None:
        # Active verb 'CMIP6 omitted ...' must NOT suppress the CMIP6 exclusion or promote to ghg_forcing.
        # Use a neutral ID so the test genuinely exercises title exclusion matching.
        for title in (
            "CMIP6 omitted volcanic radiative forcing",
            "CMIP6 excluded volcanic radiative forcing",
        ):
            res = triage_atlas.triage_record(
                {
                    "id": "rec:volcanic_test",
                    "title": title,
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "excluded", f"{title}: {res}")
            self.assertEqual(res["grade"], "EXCLUDED")
            self.assertFalse(res["commercial_ok"])
            self.assertEqual(res["matched_exclusion"], "horizon_climate_model_runs")
            self.assertIsNone(res["matched_channel"])

        # Explicit passive predicates and 'non-' prefix continue to suppress false-positive exclusions.
        for note in (
            "Glacier mass balance series where derived mmsle is omitted.",
            "Glacier mass balance series where derived mmsle is excluded.",
            "Observed climate series where CMIP6 is omitted.",
            "Regional glacier series where mmsle are excluded.",
            "Non-CMIP6 observation archive.",
        ):
            res = triage_atlas.triage_record(
                {
                    "id": "open:negation_ok",
                    "title": "Observation Series",
                    "url": "https://example.org/obs.csv",
                    "license": "CC BY 4.0",
                    "notes": note,
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{note}: {res}")
            self.assertIsNone(res["matched_exclusion"])

    def test_protocol_relative_and_malformed_urls(self) -> None:
        # Protocol-relative hold URL must resolve hostname cleanly and return held.
        proto_rel_hold = triage_atlas.triage_record(
            {
                "id": "uis:proto_rel",
                "title": "Education Series",
                "url": "//apiportal.uis.unesco.org/",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(proto_rel_hold["status"], "held")
        self.assertEqual(proto_rel_hold["grade"], "HOLD")
        self.assertFalse(proto_rel_hold["commercial_ok"])
        self.assertEqual(proto_rel_hold["matched_hold"], "uis_legacy_sdmx")

        # Malformed URLs must never raise uncaught ValueError and must degrade safely.
        for bad_url in ("https://[missing", "//[missing", "http://[::1"):
            res = triage_atlas.triage_record(
                {
                    "id": "open:malformed_url",
                    "title": "Open Annual Series",
                    "url": bad_url,
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "candidate_r2", f"{bad_url}: {res}")
            self.assertEqual(res["grade"], "R2")
            self.assertTrue(res["commercial_ok"])
            self.assertIn("missing_direct_url", res["reasons"])

    def test_csv_embedded_newline_parity_with_json(self) -> None:
        records = [
            {
                "id": "x",
                "title": "CMIP6\nradiative forcing",
                "license": "CC BY 4.0",
                "url": "https://example.org/cmip6.csv",
            },
            {
                "id": "y",
                "title": "Proxy series\nwithout\ninstrumental\nsplice",
                "license": "CC BY 4.0",
                "url": "https://example.org/proxy.csv",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            json_path = tmp_path / "multiline.json"
            csv_path = tmp_path / "multiline.csv"
            json_path.write_text(json.dumps(records), encoding="utf-8")
            with csv_path.open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=["id", "title", "license", "url"])
                writer.writeheader()
                writer.writerows(records)

            loaded_csv = triage_atlas.load_atlas_records(csv_path)
            self.assertEqual(loaded_csv[0]["title"], "CMIP6\nradiative forcing")

            json_report = triage_atlas.triage_catalog(
                triage_atlas.load_atlas_records(json_path), self.governance
            )
            csv_report = triage_atlas.triage_catalog(loaded_csv, self.governance)
            self.assertEqual(csv_report, json_report)
            self.assertEqual(csv_report["items"][0]["status"], "excluded")
            self.assertEqual(
                csv_report["items"][0]["matched_exclusion"], "horizon_climate_model_runs"
            )
            self.assertEqual(csv_report["items"][1]["status"], "ready_r1")

    def test_tight_fail_closed_license_classification(self) -> None:
        # Compact CC BY-NC/ND forms and contradictory/custom/negated-open strings must fail closed.
        for bad_lic in (
            "CC BY-NC4.0",
            "CC BY-ND4.0",
            "CC BY_NC4.0",
            "CC BY\u2013NC4.0",
            "CC BY-NC-SA4.0",
            "Eurostat - Custom Vendor License",
            "Not public domain",
            "Not open",
            "Not commercial",
            "World Bank - proprietary",
            "Eurostat - restricted",
            "Public Domain - all rights reserved",
            "Eurostat - unverified",
            "World Bank - unknown",
            "Eurostat - TBD",
        ):
            ok, code = triage_atlas.classify_license(bad_lic)
            self.assertFalse(ok, f"Expected fail-closed for {bad_lic!r}, got {code}")

            res = triage_atlas.triage_record(
                {
                    "id": "rec:tight_lic_check",
                    "title": "Sea Ice Index",
                    "license": bad_lic,
                    "commercial_ok": True,
                    "url": "https://example.org/series.csv",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "non_commercial", f"{bad_lic!r}: {res}")
            self.assertEqual(res["grade"], "R3", f"{bad_lic!r}: {res}")
            self.assertFalse(res["commercial_ok"], f"{bad_lic!r}: {res}")
            self.assertIsNone(res["matched_channel"], f"{bad_lic!r}: {res}")

        # Queued unhcr:population_annual with contradictory custom/negated-open license + commercial_ok=True.
        for bad_lic in (
            "Eurostat - Custom Vendor License",
            "Not public domain",
            "CC BY-NC4.0",
            "CC BY-ND4.0",
        ):
            queued = triage_atlas.triage_record(
                {
                    "id": "unhcr:population_annual",
                    "license": bad_lic,
                    "commercial_ok": True,
                },
                self.governance,
            )
            self.assertEqual(queued["status"], "queued", f"{bad_lic!r}: {queued}")
            self.assertEqual(queued["grade"], "R3", f"{bad_lic!r}: {queued}")
            self.assertFalse(queued["commercial_ok"], f"{bad_lic!r}: {queued}")
            self.assertEqual(queued["matched_family"], "queue_unhcr_displacement")

    def test_narrow_prefix_negation_and_double_negation_rejection(self) -> None:
        # Past-tense 'omitted'/'excluded' and double-negation forms must return excluded.
        excluded_titles = (
            "Previously omitted CMIP6 radiative forcing",
            "Previously excluded CMIP6 radiative forcing",
            "We did not exclude CMIP6 radiative forcing",
            "This series does not exclude CMIP6 radiative forcing",
            "We do not exclude CMIP6 radiative forcing",
            "Records not exclude CMIP6 radiative forcing",
            "Records not omit CMIP6 radiative forcing",
            "Archive never excluded CMIP6 radiative forcing",
            "Archive never omitted CMIP6 radiative forcing",
            "Archive never excludes CMIP6 radiative forcing",
            "We did not omit derived sea-level equivalent (mmsle)",
        )
        for idx, title in enumerate(excluded_titles):
            res = triage_atlas.triage_record(
                {
                    "id": f"rec:neg_edge_{idx}",
                    "title": title,
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "excluded", f"{title!r}: {res}")
            self.assertEqual(res["grade"], "EXCLUDED", f"{title!r}: {res}")
            self.assertFalse(res["commercial_ok"], f"{title!r}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title!r}: {res}")

    def test_strict_url_hostname_and_port_validation(self) -> None:
        # Whitespace, invalid ports, and invalid/non-DNS hostnames must degrade to candidate_r2.
        invalid_urls = (
            "https://exa mple.org/",
            "https://data.example.org/with space.csv",
            "https://data.example.org:bad/",
            "https://data.example.org:99999/",
            "https://data.example.org:0/",
            "https://data.example.org:/",
            "https://example..org/",
            "https://.example.org/",
            "https://example.org./",
            "https://localhost/data.csv",
            "https://bad_host.org/data.csv",
            "https://-bad.example.org/data.csv",
            "https://bad-.example.org/data.csv",
        )
        for bad_url in invalid_urls:
            res = triage_atlas.triage_record(
                {
                    "id": "open:strict_url_test",
                    "title": "Open Annual Series",
                    "url": bad_url,
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "candidate_r2", f"{bad_url!r}: {res}")
            self.assertEqual(res["grade"], "R2", f"{bad_url!r}: {res}")
            self.assertTrue(res["commercial_ok"], f"{bad_url!r}: {res}")
            self.assertIn("missing_direct_url", res["reasons"], f"{bad_url!r}: {res}")

        # Valid URLs with explicit valid ports continue to qualify for ready_r1.
        valid_port = triage_atlas.triage_record(
            {
                "id": "open:valid_port_test",
                "title": "Open Annual Series",
                "url": "https://data.example.org:8443/series.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(valid_port["status"], "ready_r1")
        self.assertEqual(valid_port["grade"], "R1")
        self.assertTrue(valid_port["commercial_ok"])

    def test_structural_fail_closed_license_parser(self) -> None:
        # Restriction/negation tokens anywhere and vague 'Open Science' must fail closed.
        rejected_licenses = (
            "CC BY 4.0 - no commercial use",
            "Not CC BY 4.0",
            "World Bank - not verified",
            "Open Science",
            "CC BY 4.0; permission required",
            "MIT - no redistribution",
            "CC BY 4.0 (noncommercial)",
            "CC BY 4.0 - research only",
            "CC BY 4.0 - academic only",
            "Eurostat - extra vendor terms",
            "World Bank - third party agreement",
            "Eurostat",
            "World Bank Copyright",
            "World Bank Reuse Notice",
            "U.S. Government Internal Use Only",
        )
        for bad_lic in rejected_licenses:
            ok, code = triage_atlas.classify_license(bad_lic)
            self.assertFalse(ok, f"Expected fail-closed for {bad_lic!r}, got {code}")

            res = triage_atlas.triage_record(
                {
                    "id": "rec:structural_lic_test",
                    "title": "Sea Ice Index",
                    "license": bad_lic,
                    "commercial_ok": True,
                    "url": "https://example.org/data.csv",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "non_commercial", f"{bad_lic!r}: {res}")
            self.assertEqual(res["grade"], "R3", f"{bad_lic!r}: {res}")
            self.assertFalse(res["commercial_ok"], f"{bad_lic!r}: {res}")
            self.assertIsNone(res["matched_channel"], f"{bad_lic!r}: {res}")

        for bad_lic in (
            "CC BY 4.0 - no commercial use",
            "Not CC BY 4.0",
            "World Bank - not verified",
            "Open Science",
        ):
            queued = triage_atlas.triage_record(
                {
                    "id": "unhcr:population_annual",
                    "license": bad_lic,
                    "commercial_ok": True,
                },
                self.governance,
            )
            self.assertEqual(queued["status"], "queued", f"{bad_lic!r}: {queued}")
            self.assertEqual(queued["grade"], "R3", f"{bad_lic!r}: {queued}")
            self.assertFalse(queued["commercial_ok"], f"{bad_lic!r}: {queued}")
            self.assertEqual(queued["matched_family"], "queue_unhcr_displacement")

        # Legally recognized open commercial tokens and standalone Eurostat/World Bank clauses pass.
        for good_lic in (
            "CC0 1.0",
            "CC BY 4.0",
            "CC BY-SA 4.0",
            "Public Domain",
            "U.S. Government Public Domain",
            "OGL v3.0",
            "ODbL 1.0",
            "DbCL 1.0",
            "NLOD 2.0",
            "MIT",
            "Apache 2.0",
            "BSD 3-Clause",
            "Eurostat Reuse Notice",
            "Eurostat Copyright Notice",
            "World Bank",
            "World Bank Open Data",
        ):
            ok, code = triage_atlas.classify_license(good_lic)
            self.assertTrue(ok, f"Expected commercial_ok for {good_lic!r}, got {code}")

        # Typographic apostrophes normalize to ASCII apostrophe.
        self.assertEqual(
            triage_atlas._normalize_license_text("Publisher\u2019s \u2018custom\u2019 terms"),
            "Publisher's 'custom' terms",
        )

    def test_fail_closed_missing_provider_and_atlas_cli_governance_check(self) -> None:
        # Missing provider metadata must fail closed (commercial_ok=False) on both exact & keyword matches.
        broken_gov = dict(self.governance)
        broken_gov["providers"] = {
            k: v for k, v in self.governance["providers"].items() if k != "noaa_gml"
        }

        exact_missing = triage_atlas.triage_record(
            {
                "id": "noaa_gml:aggi",
                "title": "NOAA AGGI",
                "license": "Public Domain",
            },
            broken_gov,
        )
        self.assertEqual(exact_missing["status"], "implemented")
        self.assertEqual(exact_missing["matched_channel"], "ghg_forcing")
        self.assertFalse(exact_missing["commercial_ok"])

        kw_missing = triage_atlas.triage_record(
            {
                "id": "rec:aggi_kw",
                "title": "Annual Greenhouse Gas Index (AGGI_Table)",
                "license": "Public Domain",
            },
            broken_gov,
        )
        self.assertEqual(kw_missing["status"], "implemented")
        self.assertEqual(kw_missing["matched_channel"], "ghg_forcing")
        self.assertFalse(kw_missing["commercial_ok"])

        # CLI --atlas MUST enforce governance/anchor validation and exit non-zero on invalid manifests.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tmp_manifest = tmp_path / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)

            readiness_path = tmp_manifest / "atlas" / "readiness.toml"
            orig = readiness_path.read_text(encoding="utf-8")
            mutated = orig.replace(
                'id = "pulse_ghg_forcing"\n'
                'title = "NOAA Annual Greenhouse Gas Index & Radiative Forcing (AGGI)"\n'
                'channel = "ghg_forcing"\n'
                'provider = "noaa_gml"\n'
                'domain = "earth"\n'
                'wave = "pulse"\n'
                'status = "implemented"\n'
                'grade = "R1"\n'
                'commercial_ok = true',
                'id = "pulse_ghg_forcing"\n'
                'title = "NOAA Annual Greenhouse Gas Index & Radiative Forcing (AGGI)"\n'
                'channel = "ghg_forcing"\n'
                'provider = "noaa_gml"\n'
                'domain = "earth"\n'
                'wave = "pulse"\n'
                'status = "implemented"\n'
                'grade = "R1"\n'
                'commercial_ok = false',
                1,
            )
            self.assertNotEqual(mutated, orig)
            readiness_path.write_text(mutated, encoding="utf-8")

            atlas_path = tmp_path / "atlas.json"
            atlas_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "open:valid",
                            "title": "Open Series",
                            "license": "CC BY 4.0",
                            "url": "https://data.example.org/series.csv",
                        }
                    ]
                ),
                encoding="utf-8",
            )

            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = triage_atlas.main(
                    ["--manifest-dir", str(tmp_manifest), "--atlas", str(atlas_path), "--json"]
                )
            self.assertNotEqual(rc, 0)
            self.assertEqual(out_buf.getvalue(), "")
            self.assertIn("ERROR:", err_buf.getvalue())

    def test_parsed_hostname_path_exclusion_with_explicit_port(self) -> None:
        # URL-based exclusions must match normalized (hostname, path) even with explicit ports.
        for url in (
            "https://gml.noaa.gov:443/webdata/ccgg/AGGI_Table.csv",
            "https://GML.NOAA.GOV:8443/WebData/ccgg/AGGI_Table.csv",
            "//gml.noaa.gov:443/webdata/ccgg/AGGI_Table.csv",
            "https://gml.noaa.gov/webdata/ccgg/AGGI_Table.csv",
        ):
            res = triage_atlas.triage_record(
                {
                    "id": "rec:gml_port_excl",
                    "title": "NOAA GML AGGI_Table mirror",
                    "url": url,
                    "license": "Public Domain",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "excluded", f"{url}: {res}")
            self.assertEqual(res["grade"], "EXCLUDED", f"{url}: {res}")
            self.assertFalse(res["commercial_ok"], f"{url}: {res}")
            self.assertEqual(res["matched_exclusion"], "noaa_gml_webdata", f"{url}: {res}")
            self.assertIsNone(res["matched_channel"], f"{url}: {res}")

        ozone_port = triage_atlas.triage_record(
            {
                "id": "rec:ozone_port",
                "title": "Polar Ozone Table",
                "url": "https://ozonewatch.gsfc.nasa.gov:443/data/sh_ozone.txt",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(ozone_port["status"], "excluded")
        self.assertEqual(ozone_port["matched_exclusion"], "nasa_ozonewatch")

        # Valid primary AGGI URL with explicit port must NOT be excluded.
        primary_aggi = triage_atlas.triage_record(
            {
                "id": "noaa_gml:aggi",
                "title": "NOAA AGGI",
                "url": "https://gml.noaa.gov:443/aggi/AGGI_Table.csv",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(primary_aggi["status"], "implemented")
        self.assertEqual(primary_aggi["matched_channel"], "ghg_forcing")
        self.assertTrue(primary_aggi["commercial_ok"])

    def test_removed_parenthetical_negation_and_typographic_apostrophe_double_negation(self) -> None:
        excluded_cases = (
            "We didn\u2019t exclude CMIP6 radiative forcing",
            "We didn\u2018t exclude CMIP6 radiative forcing",
            "This archive doesn\u2019t omit CMIP6 radiative forcing",
            "We don\u2019t exclude CMIP6 radiative forcing",
            "We exclude land data (CMIP6 radiative forcing included)",
            "Dataset omits coastal stations (CMIP6 radiative forcing included)",
        )
        for idx, title in enumerate(excluded_cases):
            res = triage_atlas.triage_record(
                {
                    "id": f"rec:fix26_{idx}",
                    "title": title,
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "excluded", f"{title!r}: {res}")
            self.assertEqual(res["grade"], "EXCLUDED", f"{title!r}: {res}")
            self.assertFalse(res["commercial_ok"], f"{title!r}: {res}")
            self.assertEqual(res["matched_exclusion"], "horizon_climate_model_runs", f"{title!r}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title!r}: {res}")

    def test_rfc1035_dns_hostname_and_label_length_limits(self) -> None:
        # Label > 63 chars and total hostname > 253 chars must degrade to candidate_r2.
        overlong_label_url = "https://" + ("a" * 64) + ".org/"
        overlong_host_url = (
            "https://"
            + ".".join(["a" * 63, "b" * 63, "c" * 63, "d" * 58, "org"])
            + "/"
        )
        self.assertEqual(len(".".join(["a" * 63, "b" * 63, "c" * 63, "d" * 58, "org"])), 254)

        for bad_url in (overlong_label_url, overlong_host_url):
            res = triage_atlas.triage_record(
                {
                    "id": "open:rfc1035_invalid",
                    "title": "Open Annual Series",
                    "url": bad_url,
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "candidate_r2", f"{bad_url}: {res}")
            self.assertEqual(res["grade"], "R2", f"{bad_url}: {res}")
            self.assertTrue(res["commercial_ok"], f"{bad_url}: {res}")
            self.assertIn("missing_direct_url", res["reasons"], f"{bad_url}: {res}")

        # Boundary valid 63-char label and 253-char hostname qualify for ready_r1.
        max_label_url = "https://" + ("a" * 63) + ".org/"
        max_host = ".".join(["a" * 63, "b" * 63, "c" * 63, "d" * 57, "org"])
        self.assertEqual(len(max_host), 253)
        max_host_url = f"https://{max_host}/"

        for ok_url in (max_label_url, max_host_url):
            res = triage_atlas.triage_record(
                {
                    "id": "open:rfc1035_valid",
                    "title": "Open Annual Series",
                    "url": ok_url,
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{ok_url}: {res}")
            self.assertEqual(res["grade"], "R1", f"{ok_url}: {res}")
            self.assertTrue(res["commercial_ok"], f"{ok_url}: {res}")

    def test_strict_fullmatch_canonical_license_grammar(self) -> None:
        # Canonical single and compound/dual open commercial licenses pass strict fullmatch.
        canonical_open = (
            "CC0",
            "CC0-1.0",
            "CC0 1.0 Universal",
            "CC BY",
            "CC BY 2.0",
            "CC BY 2.5",
            "CC BY 3.0",
            "CC BY 4.0",
            "CC-BY-4.0",
            "CC BY-SA 4.0",
            "CC-BY-SA-4.0",
            "https://creativecommons.org/licenses/by/4.0/",
            "https://creativecommons.org/licenses/by-sa/4.0/",
            "https://creativecommons.org/publicdomain/zero/1.0/",
            "Public Domain",
            "U.S. Government Public Domain",
            "U.S. Government Public Domain (NOAA)",
            "Public Domain (NASA)",
            "Public Domain (USGS)",
            "U.S. Government Public Domain (US Census)",
            "OGL",
            "OGL v3",
            "OGL v3.0",
            "Open Government Licence v3.0",
            "UK Open Government Licence v3.0",
            "Open Government Licence v3.0 (OGL v3.0)",
            "ODbL 1.0",
            "DbCL 1.0",
            "ODbL 1.0 / DbCL 1.0",
            "ODbL 1.0 and DbCL 1.0",
            "NLOD 2.0",
            "CC BY 4.0 / NLOD 2.0",
            "MIT",
            "Apache-2.0",
            "Apache 2.0",
            "MIT OR Apache-2.0",
            "BSD-2-Clause",
            "BSD-3-Clause",
            "CC BY 4.0; MIT",
            "https://creativecommons.org/licenses/by/4.0/ OR MIT",
            "Eurostat Copyright Notice",
            "Eurostat Reuse Notice",
            "Eurostat Open Data",
            "World Bank Open Data",
        )
        for lic in canonical_open:
            ok, code = triage_atlas.classify_license(lic)
            self.assertTrue(ok, f"Expected canonical commercial_ok for {lic!r}, got {code}")
            self.assertEqual(code, "open_commercial_ok")

        # Any extra, adversarial, or contradictory text MUST fail fullmatch (zero substring approval).
        adversarial = (
            "CC BY 4.0 - commercial use prohibited",
            "CC BY 4.0 - research use only",
            "Not a public domain work",
            "CC BY 4.0 - internal review required",
            "CC BY 4.0 - for hobbyists only",
            "Public Domain (commercial use prohibited)",
            "Public Domain (Private Corp)",
            "CC BY 4.0 OR Private Addendum",
            "CC BY 4.0 / ",
            "MIT - internal addendum",
            "Eurostat Reuse Notice - commercial addendum",
            "https://creativecommons.org/licenses/by/4.0/ - extra terms",
        )
        for bad_lic in adversarial:
            ok, code = triage_atlas.classify_license(bad_lic)
            self.assertFalse(ok, f"Expected fullmatch rejection for {bad_lic!r}, got {code}")

            kw_res = triage_atlas.triage_record(
                {
                    "id": "rec:fullmatch_kw",
                    "title": "Sea Ice Index",
                    "license": bad_lic,
                    "commercial_ok": True,
                    "url": "https://example.org/data.csv",
                },
                self.governance,
            )
            self.assertEqual(kw_res["status"], "non_commercial", f"{bad_lic!r}: {kw_res}")
            self.assertEqual(kw_res["grade"], "R3", f"{bad_lic!r}: {kw_res}")
            self.assertFalse(kw_res["commercial_ok"], f"{bad_lic!r}: {kw_res}")
            self.assertIsNone(kw_res["matched_channel"], f"{bad_lic!r}: {kw_res}")

            queued_res = triage_atlas.triage_record(
                {
                    "id": "unhcr:population_annual",
                    "license": bad_lic,
                    "commercial_ok": True,
                },
                self.governance,
            )
            self.assertEqual(queued_res["status"], "queued", f"{bad_lic!r}: {queued_res}")
            self.assertEqual(queued_res["grade"], "R3", f"{bad_lic!r}: {queued_res}")
            self.assertFalse(queued_res["commercial_ok"], f"{bad_lic!r}: {queued_res}")
            self.assertEqual(queued_res["matched_family"], "queue_unhcr_displacement")

    def test_full_governance_schema_validation_before_lookup_construction(self) -> None:
        # In-memory queued entry with string "false" must still fail closed in triage_record.
        synthetic_gov = dict(self.governance)
        bad_queued = dict(self.governance["families"]["queue_imf_weo_macro"])
        bad_queued["commercial_ok"] = "false"
        synthetic_gov["atlas_id_to_queued"] = {"imf:weo_historical": bad_queued}
        in_mem_res = triage_atlas.triage_record(
            {
                "id": "imf:weo_historical",
                "title": "IMF WEO",
                "license": "CC BY 4.0",
            },
            synthetic_gov,
        )
        self.assertEqual(in_mem_res["status"], "queued")
        self.assertFalse(in_mem_res["commercial_ok"])

        mutations = (
            (
                "queued_string_bool",
                Path("atlas") / "readiness.toml",
                'id = "queue_imf_weo_macro"\n'
                'title = "IMF World Economic Outlook Historical Macro Aggregates"\n'
                'provider = "scientific_archives"\n'
                'domain = "economy"\n'
                'wave = "wave5_candidate"\n'
                'status = "queued"\n'
                'grade = "R2"\n'
                'commercial_ok = false',
                'id = "queue_imf_weo_macro"\n'
                'title = "IMF World Economic Outlook Historical Macro Aggregates"\n'
                'provider = "scientific_archives"\n'
                'domain = "economy"\n'
                'wave = "wave5_candidate"\n'
                'status = "queued"\n'
                'grade = "R2"\n'
                'commercial_ok = "false"',
                "commercial_ok must be a boolean",
            ),
            (
                "queued_bare_atlas_ids",
                Path("atlas") / "readiness.toml",
                'atlas_ids = ["imf:weo_historical"]',
                'atlas_ids = "imf:weo_historical"',
                "atlas_ids must be a list of non-empty strings",
            ),
            (
                "queued_unknown_provider",
                Path("atlas") / "readiness.toml",
                'id = "queue_imf_weo_macro"\n'
                'title = "IMF World Economic Outlook Historical Macro Aggregates"\n'
                'provider = "scientific_archives"',
                'id = "queue_imf_weo_macro"\n'
                'title = "IMF World Economic Outlook Historical Macro Aggregates"\n'
                'provider = "nonexistent_provider"',
                "unknown provider",
            ),
            (
                "implemented_unknown_channel",
                Path("atlas") / "readiness.toml",
                'channel = "ghg_forcing"',
                'channel = "nonexistent_channel"',
                "unknown channel",
            ),
            (
                "hold_invalid_iso_date",
                Path("atlas") / "source_holds.toml",
                'effective_date = "2026-12-23"',
                'effective_date = "2026-02-31"',
                "effective_date",
            ),
            (
                "excluded_missing_reason",
                Path("atlas") / "excluded.toml",
                'id = "oecd_time_use"\n'
                'name = "OECD Time Use Survey Cross-Section"\n'
                'wave = "pulse"\n'
                'category = "no_time_axis"\n'
                'reason = "Published as a single-year cross-section without a multi-year time axis, incompatible with WorldData longitudinal time-series archives"',
                'id = "oecd_time_use"\n'
                'name = "OECD Time Use Survey Cross-Section"\n'
                'wave = "pulse"\n'
                'category = "no_time_axis"\n'
                'reason = ""',
                "missing required field reason",
            ),
        )

        for label, rel_path, old, new, expected_fragment in mutations:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                tmp_manifest = tmp_path / "manifest"
                shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)

                target = tmp_manifest / rel_path
                orig_text = target.read_text(encoding="utf-8")
                updated = orig_text.replace(old, new, 1)
                self.assertNotEqual(updated, orig_text, f"Mutation {label} did not apply")
                target.write_text(updated, encoding="utf-8")

                # load_governance must fail BEFORE building lookup maps.
                with self.assertRaises(ValueError, msg=f"{label}: expected ValueError") as ctx:
                    triage_atlas.load_governance(tmp_manifest)
                self.assertIn(expected_fragment, str(ctx.exception), f"{label}: {ctx.exception}")

                # verify_wave4_anchors must report the schema error.
                errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
                self.assertTrue(
                    any(expected_fragment in e for e in errs),
                    f"{label}: expected {expected_fragment!r} in {errs}",
                )

                # CLI --atlas must exit non-zero and emit nothing to stdout.
                atlas_path = tmp_path / "atlas.json"
                atlas_path.write_text(
                    json.dumps(
                        [
                            {
                                "id": "open:valid",
                                "title": "Open Series",
                                "license": "CC BY 4.0",
                                "url": "https://data.example.org/series.csv",
                            }
                        ]
                    ),
                    encoding="utf-8",
                )
                out_buf = io.StringIO()
                err_buf = io.StringIO()
                with redirect_stdout(out_buf), redirect_stderr(err_buf):
                    rc = triage_atlas.main(
                        ["--manifest-dir", str(tmp_manifest), "--atlas", str(atlas_path), "--json"]
                    )
                self.assertNotEqual(rc, 0, f"{label}: expected non-zero exit")
                self.assertEqual(out_buf.getvalue(), "", f"{label}: unexpected stdout")
                self.assertIn("ERROR:", err_buf.getvalue(), f"{label}: missing stderr error")

    def test_canonical_url_normpath_host_scoped_exclusions_and_has_time_axis_guard(self) -> None:
        # Dot-segment traversal into gml.noaa.gov/webdata must resolve via posixpath.normpath and exclude.
        for traversal_url in (
            "https://gml.noaa.gov:443/aggi/../webdata/ccgg/AGGI_Table.csv",
            "https://gml.noaa.gov/./aggi/../webdata/./ccgg/AGGI_Table.csv",
            "https://gml.noaa.gov//webdata/ccgg/AGGI_Table.csv",
            "https://gml.noaa.gov/../../webdata/ccgg/AGGI_Table.csv",
        ):
            res = triage_atlas.triage_record(
                {
                    "id": "noaa_gml:aggi",
                    "title": "NOAA AGGI_Table",
                    "url": traversal_url,
                    "license": "Public Domain",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "excluded", f"{traversal_url}: {res}")
            self.assertEqual(res["grade"], "EXCLUDED", f"{traversal_url}: {res}")
            self.assertFalse(res["commercial_ok"], f"{traversal_url}: {res}")
            self.assertEqual(res["matched_exclusion"], "noaa_gml_webdata", f"{traversal_url}: {res}")
            self.assertIsNone(res["matched_channel"], f"{traversal_url}: {res}")

        # Traversing OUT of /webdata to /aggi resolves cleanly to /aggi/AGGI_Table.csv (not excluded).
        escaped_to_primary = triage_atlas.triage_record(
            {
                "id": "noaa_gml:aggi",
                "title": "NOAA AGGI",
                "url": "https://gml.noaa.gov:443/webdata/../aggi/AGGI_Table.csv",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(escaped_to_primary["status"], "implemented")
        self.assertEqual(escaped_to_primary["matched_channel"], "ghg_forcing")
        self.assertTrue(escaped_to_primary["commercial_ok"])

        # Unrelated hosts sharing /ccgg/webdata must NOT be falsely excluded (host-scoped only).
        for unrelated_url in (
            "https://example.org/ccgg/webdata",
            "https://example.org/ccgg/webdata/series.csv",
        ):
            res = triage_atlas.triage_record(
                {
                    "id": "open:unrelated_host",
                    "title": "Unrelated Open Series",
                    "url": unrelated_url,
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{unrelated_url}: {res}")
            self.assertEqual(res["grade"], "R1", f"{unrelated_url}: {res}")
            self.assertTrue(res["commercial_ok"], f"{unrelated_url}: {res}")
            self.assertIsNone(res["matched_exclusion"], f"{unrelated_url}: {res}")

        # Explicit has_time_axis=false (bool or CSV string) must NOT be overridden by keyword-only matches.
        for time_axis_val in (False, "false", "0", "no"):
            snap = triage_atlas.triage_record(
                {
                    "id": "rec:sea_ice_snapshot",
                    "title": "Sea Ice Index Single-Year Snapshot (G02135)",
                    "url": "https://example.org/sea_ice_snapshot.csv",
                    "license": "Public Domain",
                    "has_time_axis": time_axis_val,
                },
                self.governance,
            )
            self.assertEqual(snap["status"], "rejected", f"{time_axis_val!r}: {snap}")
            self.assertEqual(snap["grade"], "R3", f"{time_axis_val!r}: {snap}")
            self.assertIsNone(snap["matched_channel"], f"{time_axis_val!r}: {snap}")
            self.assertIn("no_time_axis", snap["reasons"], f"{time_axis_val!r}: {snap}")

        cross_sec_kw = triage_atlas.triage_record(
            {
                "id": "rec:aggi_cross_section",
                "title": "Annual Greenhouse Gas Index Cross-Section (AGGI_Table)",
                "url": "https://example.org/aggi_snapshot.csv",
                "license": "Public Domain",
                "frequency": "cross_section",
            },
            self.governance,
        )
        self.assertEqual(cross_sec_kw["status"], "rejected")
        self.assertEqual(cross_sec_kw["grade"], "R3")
        self.assertIsNone(cross_sec_kw["matched_channel"])
        self.assertIn("no_time_axis", cross_sec_kw["reasons"])

    def test_exact_canonical_license_allowlist_fix31(self) -> None:
        # Reject OGL v2.0, NLOD 1.0, and World Bank Copyright / non-allowlisted variants.
        for rejected in (
            "World Bank Copyright",
            "World Bank Reuse Notice",
            "OGL v2.0",
            "OGL v2",
            "OGL 2.0",
            "Open Government Licence v2.0",
            "Open Government Licence v2.0 (OGL v2.0)",
            "NLOD 1.0",
            "NLOD v1.0",
            "Norwegian Licence for Open Government Data 1.0",
        ):
            ok, code = triage_atlas.classify_license(rejected)
            self.assertFalse(ok, f"Expected False for {rejected!r}, got ({ok}, {code})")

        # Accept closed allowlist variants.
        for accepted in (
            "OGL v3",
            "OGL v3.0",
            "OGL 3.0",
            "Open Government Licence v3.0",
            "Open Government Licence 3.0",
            "NLOD 2.0",
            "World Bank",
            "World Bank Open Data",
        ):
            ok, code = triage_atlas.classify_license(accepted)
            self.assertTrue(ok, f"Expected True for {accepted!r}, got ({ok}, {code})")
            self.assertEqual(code, "open_commercial_ok")

    def test_complete_readiness_governance_enforcement_fix32(self) -> None:
        data = validate_catalog.load_all(validate_catalog.MANIFEST)
        base_fam = {
            "title": "Test Family",
            "provider": "eurostat",
            "domain": "economy",
            "wave": "wave5_candidate",
            "status": "queued",
            "grade": "R2",
            "commercial_ok": False,
        }

        # (a) Reject absent or empty atlas_ids in validate_catalog.py.
        atlas_missing_empty = {
            "holds": [],
            "families": [
                {**base_fam, "id": "missing_atlas_ids"},
                {**base_fam, "id": "empty_atlas_ids", "atlas_ids": []},
            ],
            "excluded": [],
            "missing_files": [],
        }
        errs_me = validate_catalog.validate_atlas(atlas_missing_empty, data)
        self.assertEqual(len(errs_me), 2, f"Expected 2 errors, got {errs_me}")
        self.assertTrue(any("missing_atlas_ids" in e for e in errs_me))
        self.assertTrue(any("empty_atlas_ids" in e for e in errs_me))

        # (b) Reject duplicate case-folded/normalized atlas_ids across readiness families in validate_catalog.py.
        atlas_cross_dup = {
            "holds": [],
            "families": [
                {**base_fam, "id": "fam_first", "atlas_ids": ["EUROSTAT:Dup_Code"]},
                {**base_fam, "id": "fam_second", "atlas_ids": [" eurostat:dup_code "]},
            ],
            "excluded": [],
            "missing_files": [],
        }
        errs_dup = validate_catalog.validate_atlas(atlas_cross_dup, data)
        self.assertEqual(len(errs_dup), 1, f"Expected 1 cross-family duplicate error, got {errs_dup}")
        self.assertIn("fam_first", errs_dup[0])
        self.assertIn("fam_second", errs_dup[0])

        # (a) & (b) Enforced identically in triage_atlas.load_governance() and verify_wave4_anchors().
        triage_mutations = (
            (
                "missing_atlas_ids",
                'atlas_ids = ["imf:weo_historical"]\n',
                "",
                "missing required atlas_ids",
            ),
            (
                "empty_atlas_ids",
                'atlas_ids = ["imf:weo_historical"]',
                "atlas_ids = []",
                "must not be empty",
            ),
            (
                "cross_family_casefolded_dup",
                'atlas_ids = ["imf:weo_historical"]',
                'atlas_ids = [" EUROSTAT:AVIA_PAOC "]',
                "Duplicate atlas_id",
            ),
        )
        for label, old, new, expected_fragment in triage_mutations:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_manifest = Path(tmp) / "manifest"
                shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
                rpath = tmp_manifest / "atlas" / "readiness.toml"
                orig = rpath.read_text(encoding="utf-8")
                updated = orig.replace(old, new, 1)
                self.assertNotEqual(updated, orig, f"{label} mutation did not apply")
                rpath.write_text(updated, encoding="utf-8")

                with self.assertRaises(ValueError, msg=label) as ctx:
                    triage_atlas.load_governance(tmp_manifest)
                self.assertIn(expected_fragment, str(ctx.exception), f"{label}: {ctx.exception}")

                errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
                self.assertTrue(
                    any(expected_fragment in e for e in errs),
                    f"{label}: expected {expected_fragment!r} in {errs}",
                )

        # (c) Blocked readiness families fail closed (status="blocked", commercial_ok=False),
        #     never falling through to keyword matching or ready_r1.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            rpath.write_text(
                rpath.read_text(encoding="utf-8")
                + '\n[[families]]\n'
                + 'id = "blocked_test_series"\n'
                + 'title = "Blocked Test Family"\n'
                + 'provider = "eurostat"\n'
                + 'domain = "economy"\n'
                + 'wave = "wave5_candidate"\n'
                + 'status = "blocked"\n'
                + 'grade = "R1"\n'
                + 'commercial_ok = true\n'
                + 'atlas_ids = ["blocked:sea_ice_override"]\n'
                + 'notes = "Explicitly blocked pending upstream schema review"\n',
                encoding="utf-8",
            )
            gov_with_blocked = triage_atlas.load_governance(tmp_manifest)
            blocked_res = triage_atlas.triage_record(
                {
                    "id": "BLOCKED:Sea_Ice_Override",
                    "title": "Sea Ice Index (G02135)",
                    "url": "https://example.org/blocked.csv",
                    "license": "CC BY 4.0",
                    "commercial_ok": True,
                },
                gov_with_blocked,
            )
            self.assertEqual(blocked_res["status"], "blocked")
            self.assertEqual(blocked_res["grade"], "R3")
            self.assertFalse(blocked_res["commercial_ok"])
            self.assertEqual(blocked_res["matched_family"], "blocked_test_series")
            self.assertIsNone(blocked_res["matched_channel"])
            self.assertIn("blocked_readiness:blocked_test_series", blocked_res["reasons"])

            cat = triage_atlas.triage_catalog(
                [
                    {
                        "id": "blocked:sea_ice_override",
                        "title": "Sea Ice Index",
                        "url": "https://example.org/blocked.csv",
                        "license": "CC BY 4.0",
                    }
                ],
                gov_with_blocked,
            )
            self.assertEqual(cat["counts_by_status"], {"blocked": 1})
            self.assertEqual(cat["blocked_families_matched"], {"blocked_test_series": 1})
            self.assertEqual(cat["queued_families_matched"], {})

        # (d) Setting commercial_ok = false on an implemented readiness family cannot be ignored.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            orig = rpath.read_text(encoding="utf-8")
            mutated = orig.replace(
                'id = "pulse_ghg_forcing"\n'
                'title = "NOAA Annual Greenhouse Gas Index & Radiative Forcing (AGGI)"\n'
                'channel = "ghg_forcing"\n'
                'provider = "noaa_gml"\n'
                'domain = "earth"\n'
                'wave = "pulse"\n'
                'status = "implemented"\n'
                'grade = "R1"\n'
                'commercial_ok = true',
                'id = "pulse_ghg_forcing"\n'
                'title = "NOAA Annual Greenhouse Gas Index & Radiative Forcing (AGGI)"\n'
                'channel = "ghg_forcing"\n'
                'provider = "noaa_gml"\n'
                'domain = "earth"\n'
                'wave = "pulse"\n'
                'status = "implemented"\n'
                'grade = "R1"\n'
                'commercial_ok = false',
                1,
            )
            self.assertNotEqual(mutated, orig)
            rpath.write_text(mutated, encoding="utf-8")
            gov_impl_false = triage_atlas.load_governance(tmp_manifest)

            exact_impl = triage_atlas.triage_record(
                {
                    "id": "noaa_gml:aggi",
                    "title": "NOAA AGGI",
                    "license": "Public Domain",
                },
                gov_impl_false,
            )
            self.assertEqual(exact_impl["status"], "implemented")
            self.assertEqual(exact_impl["matched_channel"], "ghg_forcing")
            self.assertFalse(exact_impl["commercial_ok"])
            self.assertIn("readiness_non_commercial", exact_impl["reasons"])

            kw_impl = triage_atlas.triage_record(
                {
                    "id": "rec:aggi_kw_check",
                    "title": "Annual Greenhouse Gas Index (AGGI_Table)",
                    "license": "Public Domain",
                },
                gov_impl_false,
            )
            self.assertEqual(kw_impl["status"], "implemented")
            self.assertEqual(kw_impl["matched_channel"], "ghg_forcing")
            self.assertFalse(kw_impl["commercial_ok"])
            self.assertIn("readiness_non_commercial", kw_impl["reasons"])

    def test_scoped_exclusion_ids_and_endpoint_urls_fix33(self) -> None:
        # Exclusion IDs in URL query strings or prose MUST NOT trigger exclusions.
        non_excluded_records = [
            {
                "id": "open:query_excl_id",
                "title": "Open Atmospheric Series",
                "url": "https://example.org/?label=noaa_gml_webdata",
                "license": "CC BY 4.0",
            },
            {
                "id": "open:prose_excl_id",
                "title": "Open Atmospheric Series",
                "url": "https://example.org/series.csv",
                "notes": "Replaces legacy noaa_gml_webdata ingestion path.",
                "license": "CC BY 4.0",
            },
            {
                "id": "open:prose_endpoint_gml",
                "title": "NOAA Primary Series",
                "url": "https://example.org/primary.csv",
                "notes": "Previously mirrored at gml.noaa.gov/webdata before TLS reset.",
                "license": "Public Domain",
            },
            {
                "id": "open:prose_endpoint_ozone",
                "title": "Stratospheric Diagnostics",
                "url": "https://example.org/strat.csv",
                "description": "Cross-checked with ozonewatch.gsfc.nasa.gov documentation.",
                "license": "Public Domain",
            },
            {
                "id": "open:query_endpoint",
                "title": "Open Reference Series",
                "url": "https://example.org/data.csv?ref=gml.noaa.gov/webdata",
                "license": "CC BY 4.0",
            },
        ]
        for rec in non_excluded_records:
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "ready_r1", f"{rec['id']}: {res}")
            self.assertIsNone(res["matched_exclusion"], f"{rec['id']}: {res}")
            self.assertTrue(res["commercial_ok"], f"{rec['id']}: {res}")

        # Exact exclusion ID in record id and endpoint URL in parsed (host, normpath) still exclude.
        by_id = triage_atlas.triage_record(
            {
                "id": "noaa_gml_webdata",
                "title": "Unrelated Title",
                "url": "https://example.org/data.csv",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(by_id["status"], "excluded")
        self.assertEqual(by_id["matched_exclusion"], "noaa_gml_webdata")

        by_url = triage_atlas.triage_record(
            {
                "id": "open:real_webdata",
                "title": "Unrelated Title",
                "url": "https://gml.noaa.gov/webdata/ccgg/co2.txt",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(by_url["status"], "excluded")
        self.assertEqual(by_url["matched_exclusion"], "noaa_gml_webdata")

    def test_wave4_provider_licenses_and_ocean_chemistry_keyword_scoping_fix34(self) -> None:
        providers = self.governance["providers"]
        self.assertEqual(providers["nsidc"]["license"], "U.S. Government Public Domain")

        # Every Wave 4 provider license in manifest/providers.toml must pass classify_license().
        wave4_provider_ids = {anchor["provider"] for anchor in triage_atlas.WAVE4_ANCHORS.values()}
        for pid in sorted(wave4_provider_ids):
            lic = providers[pid]["license"]
            ok, code = triage_atlas.classify_license(lic)
            self.assertTrue(
                ok,
                f"Wave 4 provider {pid!r} license {lic!r} failed classify_license ({code})",
            )

        # Station ALOHA sediment-trap particle_flux or non-chemistry records must NOT match ocean_chemistry.
        non_chemistry_aloha = [
            {
                "id": "hot:aloha_particle_flux",
                "title": "Station ALOHA Sediment Trap Particle Flux",
                "url": "https://hahana.soest.hawaii.edu/hot/flux/particle_flux.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "hot:aloha_hydrography",
                "title": "Station ALOHA Chlorophyll and Physical Hydrography",
                "url": "https://hahana.soest.hawaii.edu/hot/hydro.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "hot:aloha_periodic_traps",
                "title": "Station ALOHA Periodic Particle Flux Measurements",
                "url": "https://hahana.soest.hawaii.edu/hot/traps.csv",
                "license": "CC BY 4.0",
            },
        ]
        for rec in non_chemistry_aloha:
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "ready_r1", f"{rec['id']}: {res}")
            self.assertIsNone(res["matched_channel"], f"{rec['id']}: {res}")

        # Station ALOHA records with chemistry-specific terms DO match ocean_chemistry.
        for term in ("pH", "pCO2", "alkalinity", "acidification", "DIC", "CO2SYS", "carbonate"):
            res = triage_atlas.triage_record(
                {
                    "id": f"hot:aloha_{term.lower()}",
                    "title": f"Station ALOHA Surface Seawater {term}",
                    "url": f"https://hahana.soest.hawaii.edu/hot/{term.lower()}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "implemented", f"{term}: {res}")
            self.assertEqual(res["matched_channel"], "ocean_chemistry", f"{term}: {res}")
            self.assertTrue(res["commercial_ok"], f"{term}: {res}")

    def test_nlod_version_exclusion_id_and_keyword_prose_scoping_fix35(self) -> None:
        # Explicit version 2.0 required on NLOD (reject bare NLOD).
        for rejected_nlod in (
            "NLOD",
            "nlod",
            "CC BY 4.0 / NLOD",
            "Norwegian Licence for Open Government Data",
            "NLOD 2",
        ):
            ok, code = triage_atlas.classify_license(rejected_nlod)
            self.assertFalse(ok, f"Expected False for {rejected_nlod!r}, got ({ok}, {code})")

        for accepted_nlod in (
            "NLOD 2.0",
            "NLOD-2.0",
            "NLOD2.0",
            "NLOD v2.0",
            "Norwegian Licence for Open Government Data 2.0",
            "Norwegian Licence for Open Government Data v2.0",
        ):
            ok, code = triage_atlas.classify_license(accepted_nlod)
            self.assertTrue(ok, f"Expected True for {accepted_nlod!r}, got ({ok}, {code})")
            self.assertEqual(code, "open_commercial_ok")

        # Exclusion IDs match ONLY against record.get("id"), never atlas_id.
        for rec in (
            {
                "id": "open:non_excl_id",
                "atlas_id": "noaa_gml_webdata",
                "title": "Open Atmospheric Series",
                "url": "https://example.org/series.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "",
                "atlas_id": "noaa_gml_webdata",
                "title": "Open Atmospheric Series",
                "url": "https://example.org/series.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "open:non_excl_oecd",
                "atlas_id": "oecd_time_use",
                "title": "Open Annual Series",
                "url": "https://example.org/annual.csv",
                "license": "CC BY 4.0",
            },
        ):
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "ready_r1", f"{rec}: {res}")
            self.assertIsNone(res["matched_exclusion"], f"{rec}: {res}")
            self.assertTrue(res["commercial_ok"], f"{rec}: {res}")

        # Keyword matching searches ONLY prose fields (never URL query strings) and ignores negated chemistry terms.
        non_matching_keyword_records = [
            {
                "id": "hot:aloha_flux_query_ph",
                "title": "Station ALOHA Sediment Trap Particle Flux",
                "url": "https://hahana.soest.hawaii.edu/hot/flux/particle_flux.csv?ref=ph",
                "license": "CC BY 4.0",
            },
            {
                "id": "open:url_query_tokens",
                "title": "Unrelated Marine Transect",
                "url": "https://example.org/data.csv?ref=g02135&alt=hot_surface_co2",
                "license": "CC BY 4.0",
            },
            {
                "id": "hot:aloha_no_ph",
                "title": "Station ALOHA CTD Hydrography (no pH)",
                "url": "https://hahana.soest.hawaii.edu/hot/ctd.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "hot:aloha_without_ph",
                "title": "Station ALOHA Hydrography",
                "notes": "Physical temperature and salinity cast without pH measurements.",
                "url": "https://hahana.soest.hawaii.edu/hot/ctd2.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "hot:aloha_without_multi",
                "title": "Station ALOHA Trap Series",
                "description": "Flux observations with no pH, alkalinity, or DIC measurements.",
                "url": "https://hahana.soest.hawaii.edu/hot/ctd3.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "hot:aloha_without_surface_ph",
                "title": "Station ALOHA Hydrography without surface pH",
                "url": "https://hahana.soest.hawaii.edu/hot/ctd4.csv",
                "license": "CC BY 4.0",
            },
        ]
        for rec in non_matching_keyword_records:
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "ready_r1", f"{rec['id']}: {res}")
            self.assertIsNone(res["matched_channel"], f"{rec['id']}: {res}")

        # Positive prose metadata (and double-negated chemistry term) still match ocean_chemistry.
        for rec in (
            {
                "id": "hot:aloha_notes_ph",
                "title": "Station ALOHA Bottle Series",
                "notes": "Surface seawater pH and total alkalinity bottle measurements.",
                "url": "https://hahana.soest.hawaii.edu/hot/bottles.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "hot:aloha_double_neg_ph",
                "title": "Station ALOHA Bottle Series",
                "description": "Bottle sampling did not exclude pH observations.",
                "url": "https://hahana.soest.hawaii.edu/hot/bottles2.csv",
                "license": "CC BY 4.0",
            },
        ):
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "implemented", f"{rec['id']}: {res}")
            self.assertEqual(res["matched_channel"], "ocean_chemistry", f"{rec['id']}: {res}")
            self.assertTrue(res["commercial_ok"], f"{rec['id']}: {res}")

    def test_atlas_top_level_keys_and_queued_provider_commercial_ok_fix36(self) -> None:
        data = validate_catalog.load_all(validate_catalog.MANIFEST)

        top_level_mutations = (
            (
                "excluded_wrong_key_exclusions",
                Path("atlas") / "excluded.toml",
                '[[exclusions]]\nid = "bad_key"\nname = "Bad"\nwave = "pulse"\ncategory = "test"\nreason = "test"\n',
                "excluded",
            ),
            (
                "excluded_extra_unexpected_key",
                Path("atlas") / "excluded.toml",
                None,  # append unexpected [[exclusions]] alongside valid [[excluded]]
                "unexpected top-level keys",
            ),
            (
                "holds_extra_top_level_key",
                Path("atlas") / "source_holds.toml",
                None,
                "unexpected top-level keys",
            ),
            (
                "readiness_missing_families_key",
                Path("atlas") / "readiness.toml",
                "# empty readiness file without families list\n",
                "missing required top-level key 'families'",
            ),
            (
                "holds_non_list_value",
                Path("atlas") / "source_holds.toml",
                'holds = "not_a_list"\n',
                "must be a list",
            ),
        )

        for label, rel_path, replacement, expected_fragment in top_level_mutations:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                tmp_manifest = tmp_path / "manifest"
                shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
                target = tmp_manifest / rel_path

                if replacement is not None:
                    target.write_text(replacement, encoding="utf-8")
                elif label == "excluded_extra_unexpected_key":
                    target.write_text(
                        target.read_text(encoding="utf-8")
                        + '\n[[exclusions]]\nid = "extra"\nname = "Extra"\nwave = "pulse"\ncategory = "test"\nreason = "test"\n',
                        encoding="utf-8",
                    )
                else:
                    target.write_text(
                        'extra_key = true\n' + target.read_text(encoding="utf-8"),
                        encoding="utf-8",
                    )

                # Enforced in validate_catalog.py
                vc_atlas = validate_catalog.load_atlas(tmp_manifest)
                vc_errs = validate_catalog.validate_atlas(vc_atlas, data)
                self.assertTrue(
                    any(expected_fragment in e for e in vc_errs),
                    f"{label} (validate_catalog): expected {expected_fragment!r} in {vc_errs}",
                )

                # Enforced in triage_atlas.py (load_governance + verify_wave4_anchors + CLI --atlas)
                with self.assertRaises(ValueError, msg=label) as ctx:
                    triage_atlas.load_governance(tmp_manifest)
                self.assertIn(expected_fragment, str(ctx.exception), f"{label}: {ctx.exception}")

                ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
                self.assertTrue(
                    any(expected_fragment in e for e in ta_errs),
                    f"{label} (verify_wave4_anchors): expected {expected_fragment!r} in {ta_errs}",
                )

        # Queued readiness family referencing a non-commercial provider in providers.toml must NOT get commercial_ok=True.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            rpath.write_text(
                rpath.read_text(encoding="utf-8")
                + '\n[[families]]\n'
                + 'id = "queue_open_meteo_noncomm_provider"\n'
                + 'title = "Queued Open-Meteo Family"\n'
                + 'provider = "open_meteo"\n'
                + 'domain = "earth"\n'
                + 'wave = "wave5_candidate"\n'
                + 'status = "queued"\n'
                + 'grade = "R1"\n'
                + 'commercial_ok = true\n'
                + 'atlas_ids = ["open_meteo:queued_test"]\n'
                + 'notes = "Test queued family with non-commercial provider in providers.toml"\n',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as ctx:
                triage_atlas.load_governance(tmp_manifest)
            self.assertIn("queue_open_meteo_noncomm_provider", str(ctx.exception))
            self.assertIn("open_meteo", str(ctx.exception))

            gov_nc_prov = triage_atlas._build_governance(
                triage_atlas._load_raw_governance(tmp_manifest)
            )
            res = triage_atlas.triage_record(
                {
                    "id": "open_meteo:queued_test",
                    "title": "Open-Meteo Queued Series",
                    "url": "https://api.open-meteo.com/v1/forecast",
                    "license": "CC BY 4.0",
                },
                gov_nc_prov,
            )
            self.assertEqual(res["status"], "queued")
            self.assertEqual(res["matched_family"], "queue_open_meteo_noncomm_provider")
            self.assertFalse(res["commercial_ok"])
            self.assertIn("provider_not_commercial_ok", res["reasons"])

    def test_hold_identity_field_scoping_and_conflicting_id_atlas_id_fix37(self) -> None:
        # Publisher-hold identity matching must NEVER inspect title.
        wdi_faroe_title = triage_atlas.triage_record(
            {
                "id": "wdi:SP.POP.TOTL",
                "title": "Population statistics Faroe Islands",
                "publisher": "World Bank",
                "license": "CC BY 4.0",
                "url": "https://data.worldbank.org/indicator/SP.POP.TOTL",
            },
            self.governance,
        )
        self.assertNotEqual(wdi_faroe_title["status"], "held")
        self.assertIsNone(wdi_faroe_title["matched_hold"])
        self.assertTrue(wdi_faroe_title["commercial_ok"])

        open_title_mention = triage_atlas.triage_record(
            {
                "id": "open:benchmark_compare",
                "title": "Comparison against UNESCO UIS and ISRIC SoilGrids baselines",
                "publisher": "World Bank",
                "license": "CC BY 4.0",
                "url": "https://data.worldbank.org/indicator/SE.PRM.ENRR",
            },
            self.governance,
        )
        self.assertEqual(open_title_mention["status"], "ready_r1")
        self.assertIsNone(open_title_mention["matched_hold"])
        self.assertTrue(open_title_mention["commercial_ok"])

        # Explicit source / organization / provider fields still trigger holds.
        for field, value, expected_hold in (
            ("source", "Statistics Faroe Islands", "faroe_statbank"),
            ("organization", "UNESCO UIS", "uis_legacy_sdmx"),
            ("provider", "ISRIC SoilGrids", "soilgrids_beta_rest"),
        ):
            held = triage_atlas.triage_record(
                {
                    "id": f"rec:hold_{field}",
                    "title": "Open Dataset",
                    field: value,
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(held["status"], "held", f"{field}={value}: {held}")
            self.assertEqual(held["matched_hold"], expected_hold)
            self.assertFalse(held["commercial_ok"])

        # Conflicting id and atlas_id governance entries MUST fail closed (commercial_ok=False, approving neither).
        conflict_cases = [
            {
                "id": "imf:weo_historical",
                "atlas_id": "unhcr:population_annual",
                "title": "Conflicting Queued Pair",
                "url": "https://example.org/data.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "unhcr:population_annual",
                "atlas_id": "imf:weo_historical",
                "title": "Conflicting Queued Pair Reversed",
                "url": "https://example.org/data.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "hadobs:hadcrut5",
                "atlas_id": "noaa_gml:aggi",
                "title": "Conflicting Implemented Channels",
                "url": "https://example.org/data.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "noaa_gml:aggi",
                "atlas_id": "unhcr:population_annual",
                "title": "Conflicting Implemented vs Queued",
                "url": "https://example.org/data.csv",
                "license": "CC BY 4.0",
            },
        ]
        for rec in conflict_cases:
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "rejected", f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertEqual(res["grade"], "R3", f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertFalse(res["commercial_ok"], f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertIsNone(res["matched_channel"], f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertIsNone(res["matched_family"], f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertIn("conflicting_governance_ids", res["reasons"])

        # Non-conflicting pairs (same channel/family, or local ID + canonical atlas_id) still succeed.
        same_channel = triage_atlas.triage_record(
            {
                "id": "hadobs:hadcrut5",
                "atlas_id": "ncei:globaltemp_v6",
                "title": "Global Temperature Benchmarks",
                "license": "OGL v3.0",
            },
            self.governance,
        )
        self.assertEqual(same_channel["status"], "implemented")
        self.assertEqual(same_channel["matched_channel"], "temp_benchmarks")
        self.assertTrue(same_channel["commercial_ok"])

        local_plus_atlas = triage_atlas.triage_record(
            {
                "id": "local:row_42",
                "atlas_id": "unhcr:population_annual",
                "title": "UNHCR Displaced Population",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(local_plus_atlas["status"], "queued")
        self.assertEqual(local_plus_atlas["matched_family"], "queue_unhcr_displacement")
        self.assertTrue(local_plus_atlas["commercial_ok"])

    def test_impl_family_id_conflicts_channel_all_scoping_and_negative_suffixes_fix38(self) -> None:
        # (a1) Implemented readiness family IDs (e.g. pulse_ghg_forcing) participate in conflict detection.
        for rec in (
            {
                "id": "pulse_ghg_forcing",
                "atlas_id": "unhcr:population_annual",
                "title": "Conflicting Implemented Family ID vs Queued",
                "url": "https://example.org/conflict.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "unhcr:population_annual",
                "atlas_id": "pulse_ghg_forcing",
                "title": "Conflicting Queued vs Implemented Family ID",
                "url": "https://example.org/conflict2.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "pulse_ghg_forcing",
                "atlas_id": "pulse_sea_ice_index",
                "title": "Conflicting Implemented Family IDs",
                "url": "https://example.org/conflict3.csv",
                "license": "Public Domain",
            },
        ):
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "rejected", f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertEqual(res["grade"], "R3", f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertFalse(res["commercial_ok"], f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertIsNone(res["matched_channel"], f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertIsNone(res["matched_family"], f"{rec['id']}/{rec['atlas_id']}: {res}")
            self.assertIn("conflicting_governance_ids", res["reasons"])

        # Consistent implemented family ID + its own atlas_id is NOT a conflict.
        consistent_impl = triage_atlas.triage_record(
            {
                "id": "pulse_ghg_forcing",
                "atlas_id": "noaa_gml:aggi",
                "title": "NOAA AGGI",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(consistent_impl["status"], "implemented")
        self.assertEqual(consistent_impl["matched_channel"], "ghg_forcing")
        self.assertTrue(consistent_impl["commercial_ok"])

        # (a2) Channel-level _implemented_readiness_commercial_ok computes all(...) across ALL
        # implemented families for a channel in an order-independent way (never last-write-wins).
        extra_noncomm_block = (
            '\n[[families]]\n'
            'id = "pulse_ghg_forcing_noncomm_extra"\n'
            'title = "NOAA AGGI Supplementary Non-Commercial Subset"\n'
            'channel = "ghg_forcing"\n'
            'provider = "noaa_gml"\n'
            'domain = "earth"\n'
            'wave = "pulse"\n'
            'status = "implemented"\n'
            'grade = "R1"\n'
            'commercial_ok = false\n'
            'atlas_ids = ["noaa_gml:aggi_extra_nc"]\n'
            'notes = "Secondary implemented family with commercial_ok=false for order-independence check"\n'
        )
        for placement in ("prepend", "append"):
            with tempfile.TemporaryDirectory() as tmp:
                tmp_manifest = Path(tmp) / "manifest"
                shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
                rpath = tmp_manifest / "atlas" / "readiness.toml"
                orig = rpath.read_text(encoding="utf-8")
                if placement == "prepend":
                    rpath.write_text(extra_noncomm_block + "\n" + orig, encoding="utf-8")
                else:
                    rpath.write_text(orig + "\n" + extra_noncomm_block, encoding="utf-8")
                gov_multi = triage_atlas.load_governance(tmp_manifest)

                for rec in (
                    {
                        "id": "noaa_gml:aggi",
                        "title": "NOAA AGGI",
                        "license": "Public Domain",
                    },
                    {
                        "id": "noaa_gml:aggi_extra_nc",
                        "title": "NOAA AGGI Extra",
                        "license": "Public Domain",
                    },
                    {
                        "id": "rec:aggi_kw_multi",
                        "title": "Annual Greenhouse Gas Index (AGGI_Table)",
                        "license": "Public Domain",
                    },
                ):
                    res = triage_atlas.triage_record(rec, gov_multi)
                    self.assertEqual(res["status"], "implemented", f"{placement}/{rec['id']}: {res}")
                    self.assertEqual(res["matched_channel"], "ghg_forcing", f"{placement}/{rec['id']}: {res}")
                    self.assertFalse(res["commercial_ok"], f"{placement}/{rec['id']}: {res}")
                    self.assertIn("readiness_non_commercial", res["reasons"], f"{placement}/{rec['id']}: {res}")

        # (b) atlas_id is excluded from HOLD_IDENTITY_FIELDS so comparison:soilgrids is NOT held.
        self.assertEqual(
            triage_atlas.HOLD_IDENTITY_FIELDS,
            ("id", "publisher", "provider", "source", "organization"),
        )
        not_held_atlas_id = triage_atlas.triage_record(
            {
                "id": "wdi:SP.POP.TOTL",
                "atlas_id": "comparison:soilgrids",
                "title": "World Population Total",
                "publisher": "World Bank",
                "url": "https://data.worldbank.org/indicator/SP.POP.TOTL",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertNotEqual(not_held_atlas_id["status"], "held")
        self.assertIsNone(not_held_atlas_id["matched_hold"])
        self.assertTrue(not_held_atlas_id["commercial_ok"])

        # (c) Exclusion phrase tokens must NEVER run against atlas_id (only prose fields),
        # while exact exclusion IDs still match record["id"] only.
        not_excluded_atlas_id = triage_atlas.triage_record(
            {
                "id": "local:42",
                "atlas_id": "horizon_wgms_mmsle",
                "title": "Regional Glacier Mass Balance",
                "url": "https://example.org/glacier.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(not_excluded_atlas_id["status"], "ready_r1")
        self.assertIsNone(not_excluded_atlas_id["matched_exclusion"])
        self.assertTrue(not_excluded_atlas_id["commercial_ok"])

        not_excluded_publisher_or_atlas_id = triage_atlas.triage_record(
            {
                "id": "local:43",
                "atlas_id": "cmip6:ref_tag",
                "title": "Observed Climate Series",
                "publisher": "CMIP6 Comparison Working Group",
                "url": "https://example.org/climate.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(not_excluded_publisher_or_atlas_id["status"], "ready_r1")
        self.assertIsNone(not_excluded_publisher_or_atlas_id["matched_exclusion"])
        self.assertTrue(not_excluded_publisher_or_atlas_id["commercial_ok"])

        exact_id_still_excluded = triage_atlas.triage_record(
            {
                "id": "horizon_wgms_mmsle",
                "title": "Regional Glacier Mass Balance",
                "url": "https://example.org/glacier.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(exact_id_still_excluded["status"], "excluded")
        self.assertEqual(exact_id_still_excluded["matched_exclusion"], "horizon_wgms_mmsle")

        # (d) Negative suffix statements on chemistry terms (pH not measured / not reported / absent)
        # must prevent false-positive ocean_chemistry keyword matches.
        for idx, title in enumerate(
            (
                "Station ALOHA particle flux (pH not measured)",
                "Station ALOHA particle flux (pH not reported)",
                "Station ALOHA particle flux (pH absent)",
                "Station ALOHA particle flux (pH is not measured)",
                "Station ALOHA particle flux (pH and alkalinity not measured)",
                "Station ALOHA sediment trap: pH - unavailable",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"hot:aloha_neg_suffix_{idx}",
                    "title": title,
                    "url": f"https://hahana.soest.hawaii.edu/hot/trap_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{title}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title}: {res}")

        # Positive controls: measured pH (even when another term is not measured) still matches ocean_chemistry.
        for idx, title in enumerate(
            (
                "Station ALOHA surface pH measured by spectrophotometry",
                "Station ALOHA surface pH (alkalinity not measured)",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"hot:aloha_pos_suffix_{idx}",
                    "title": title,
                    "url": f"https://hahana.soest.hawaii.edu/hot/chem_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "implemented", f"{title}: {res}")
            self.assertEqual(res["matched_channel"], "ocean_chemistry", f"{title}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title}: {res}")

    def test_unified_dispatch_namespace_readiness_provider_superior_ice_and_coord_suffix_fix39(
        self,
    ) -> None:
        # (a) Unified _resolve_governance_target dispatch handles implemented family IDs directly,
        # so id="pulse_ghg_forcing_noncomm_extra" with CC BY 4.0 + URL returns implemented/commercial_ok=False
        # and NEVER falls through to ready_r1.
        extra_noncomm_block = (
            '\n[[families]]\n'
            'id = "pulse_ghg_forcing_noncomm_extra"\n'
            'title = "NOAA AGGI Supplementary Non-Commercial Subset"\n'
            'channel = "ghg_forcing"\n'
            'provider = "noaa_gml"\n'
            'domain = "earth"\n'
            'wave = "pulse"\n'
            'status = "implemented"\n'
            'grade = "R1"\n'
            'commercial_ok = false\n'
            'atlas_ids = ["noaa_gml:aggi_extra_nc"]\n'
            'notes = "Secondary implemented family with commercial_ok=false"\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            rpath.write_text(
                rpath.read_text(encoding="utf-8") + extra_noncomm_block,
                encoding="utf-8",
            )
            gov_extra = triage_atlas.load_governance(tmp_manifest)

            res_fam_id = triage_atlas.triage_record(
                {
                    "id": "pulse_ghg_forcing_noncomm_extra",
                    "title": "Generic External Wrapper",
                    "url": "https://example.org/extra.csv",
                    "license": "CC BY 4.0",
                },
                gov_extra,
            )
            self.assertEqual(res_fam_id["status"], "implemented")
            self.assertEqual(res_fam_id["matched_channel"], "ghg_forcing")
            self.assertFalse(res_fam_id["commercial_ok"])
            self.assertIn("readiness_non_commercial", res_fam_id["reasons"])

        # Normal implemented family ID with URL also dispatches directly to implemented.
        res_impl_id = triage_atlas.triage_record(
            {
                "id": "pulse_ghg_forcing",
                "title": "Generic Wrapper",
                "url": "https://example.org/aggi.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(res_impl_id["status"], "implemented")
        self.assertEqual(res_impl_id["matched_channel"], "ghg_forcing")
        self.assertTrue(res_impl_id["commercial_ok"])

        # (b) Single unified case-folded identifier namespace across all readiness family ids & atlas_ids
        # in BOTH validate_catalog.py and triage_atlas.py.
        data = validate_catalog.load_all(validate_catalog.MANIFEST)
        collision_mutations = (
            (
                "copernicus_id_collides_with_imf_atlas_id",
                'id = "queue_copernicus_era5_monthly"',
                'id = "imf:weo_historical"',
                "collision",
            ),
            (
                "copernicus_id_collides_casefolded",
                'id = "queue_copernicus_era5_monthly"',
                'id = "IMF:WEO_HISTORICAL"',
                "collision",
            ),
            (
                "earlier_family_id_collides_with_later_atlas_id",
                'id = "pulse_temp_benchmarks"',
                'id = "imf:weo_historical"',
                "collision",
            ),
            (
                "casefolded_duplicate_family_id",
                'id = "queue_copernicus_era5_monthly"',
                'id = "QUEUE_IMF_WEO_MACRO"',
                "Duplicate atlas readiness id",
            ),
        )
        for label, old, new, expected_fragment in collision_mutations:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_manifest = Path(tmp) / "manifest"
                shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
                rpath = tmp_manifest / "atlas" / "readiness.toml"
                orig = rpath.read_text(encoding="utf-8")
                updated = orig.replace(old, new, 1)
                self.assertNotEqual(updated, orig, f"{label} mutation did not apply")
                rpath.write_text(updated, encoding="utf-8")

                vc_atlas = validate_catalog.load_atlas(tmp_manifest)
                vc_errs = validate_catalog.validate_atlas(vc_atlas, data)
                self.assertTrue(
                    any(expected_fragment in e for e in vc_errs),
                    f"{label} (validate_catalog): expected {expected_fragment!r} in {vc_errs}",
                )

                with self.assertRaises(ValueError, msg=label) as ctx:
                    triage_atlas.load_governance(tmp_manifest)
                self.assertIn(expected_fragment, str(ctx.exception), f"{label}: {ctx.exception}")

                ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
                self.assertTrue(
                    any(expected_fragment in e for e in ta_errs),
                    f"{label} (verify_wave4_anchors): expected {expected_fragment!r} in {ta_errs}",
                )

        # (c) Changing horizon_glacier_regions.provider to open_meteo yields commercial_ok=False
        # in triage_record AND fails validate_catalog.validate_atlas.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            orig = rpath.read_text(encoding="utf-8")
            old_block = (
                'id = "horizon_glacier_regions"\n'
                'title = "WGMS Annual Global & Regional Glacier Mass-Change Estimates (AMCE)"\n'
                'channel = "glacier_regions"\n'
                'provider = "wgms"'
            )
            new_block = (
                'id = "horizon_glacier_regions"\n'
                'title = "WGMS Annual Global & Regional Glacier Mass-Change Estimates (AMCE)"\n'
                'channel = "glacier_regions"\n'
                'provider = "open_meteo"'
            )
            updated = orig.replace(old_block, new_block, 1)
            self.assertNotEqual(updated, orig)
            rpath.write_text(updated, encoding="utf-8")

            with self.assertRaises(ValueError) as ctx:
                triage_atlas.load_governance(tmp_manifest)
            self.assertIn("horizon_glacier_regions", str(ctx.exception))
            self.assertIn("open_meteo", str(ctx.exception))

            gov_nc_impl_prov = triage_atlas._build_governance(
                triage_atlas._load_raw_governance(tmp_manifest)
            )
            for rec in (
                {
                    "id": "wgms:amce_2026",
                    "title": "WGMS AMCE",
                    "license": "CC BY 4.0",
                },
                {
                    "id": "horizon_glacier_regions",
                    "title": "WGMS AMCE",
                    "url": "https://example.org/amce.csv",
                    "license": "CC BY 4.0",
                },
            ):
                res = triage_atlas.triage_record(rec, gov_nc_impl_prov)
                self.assertEqual(res["status"], "implemented", f"{rec['id']}: {res}")
                self.assertEqual(res["matched_channel"], "glacier_regions", f"{rec['id']}: {res}")
                self.assertFalse(res["commercial_ok"], f"{rec['id']}: {res}")
                self.assertIn("readiness_non_commercial", res["reasons"], f"{rec['id']}: {res}")

            vc_atlas = validate_catalog.load_atlas(tmp_manifest)
            vc_errs = validate_catalog.validate_atlas(vc_atlas, data)
            self.assertTrue(
                any("horizon_glacier_regions" in e and "open_meteo" in e for e in vc_errs),
                f"Expected validate_catalog provider commercial_ok error, got {vc_errs}",
            )

        # (d) superior_ice reassigned to nsidc and nsidc attribution cites NOAA GLERL / NSIDC G10029.
        self.assertEqual(self.governance["channels"]["superior_ice"]["provider"], "nsidc")
        nsidc_prov = self.governance["providers"]["nsidc"]
        self.assertEqual(nsidc_prov["license"], "U.S. Government Public Domain")
        self.assertIn("G10029", nsidc_prov["attribution"])
        self.assertIn("GLERL", nsidc_prov["attribution"])

        # (e) Coordinated negative suffix handling prevents false-positive ocean_chemistry match
        # when coordinated noun phrases include modifiers like "total alkalinity".
        for idx, title in enumerate(
            (
                "Station ALOHA particle flux (pH and total alkalinity not measured)",
                "Station ALOHA particle flux (pH, surface pCO2, and total alkalinity not measured)",
                "Station ALOHA particle flux (pH and total alkalinity are not reported)",
                "Station ALOHA particle flux (carbonate chemistry and pH absent)",
                "Station ALOHA particle flux without pH and total alkalinity",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"hot:aloha_coord_neg_{idx}",
                    "title": title,
                    "url": f"https://hahana.soest.hawaii.edu/hot/coord_trap_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{title}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title}: {res}")

        # Positive controls with coordinated/semi-colon/parenthetical clauses still match ocean_chemistry.
        for idx, title in enumerate(
            (
                "Station ALOHA surface pH and total alkalinity measured",
                "Station ALOHA surface pH (total alkalinity not measured)",
                "Station ALOHA surface pH; total alkalinity not measured",
                "Station ALOHA surface pH measured and total alkalinity not measured",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"hot:aloha_coord_pos_{idx}",
                    "title": title,
                    "url": f"https://hahana.soest.hawaii.edu/hot/coord_chem_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "implemented", f"{title}: {res}")
            self.assertEqual(res["matched_channel"], "ocean_chemistry", f"{title}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title}: {res}")

    def test_cascadia_shared_validate_atlas_report_intersection_and_ampersand_fix40(
        self,
    ) -> None:
        # (a) cascadia_gps reassigned from usgs_smithsonian to usgs_water_geodesy (NGL CC BY 4.0)
        # and generated catalog.json / DATA_NOTICE.md match validate_catalog.py --strict byte-for-byte.
        self.assertEqual(
            self.governance["channels"]["cascadia_gps"]["provider"], "usgs_water_geodesy"
        )
        geodesy_prov = self.governance["providers"]["usgs_water_geodesy"]
        self.assertIn("Nevada Geodetic Laboratory", geodesy_prov["attribution"])
        self.assertIn("CC BY 4.0", geodesy_prov["license"])

        data = validate_catalog.load_all(validate_catalog.MANIFEST)
        atlas = validate_catalog.load_atlas(validate_catalog.MANIFEST)
        self.assertEqual(validate_catalog.validate(data) + validate_catalog.validate_atlas(atlas, data), [])
        self.assertTrue(validate_catalog.write_outputs(data, atlas, strict=True))

        # (b)(i) Shared validate_atlas rejects readiness family id or atlas_id colliding (case-folded)
        # with a channel atlas_id belonging to a DIFFERENT channel in BOTH tools.
        channel_collision_mutations = (
            (
                "glacier_id_collides_with_wdi_pop_totl",
                'id = "horizon_glacier_regions"',
                'id = "wdi:SP.POP.TOTL"',
                "collision",
            ),
            (
                "glacier_id_collides_casefolded",
                'id = "horizon_glacier_regions"',
                'id = "WDI:sp.pop.totl"',
                "collision",
            ),
            (
                "glacier_atlas_id_collides_with_different_channel",
                'atlas_ids = ["wgms:amce_2026"]',
                'atlas_ids = ["wgms:amce_2026", "wdi:SP.POP.TOTL"]',
                "collision",
            ),
            (
                "queued_atlas_id_collides_with_channel_atlas_id",
                'atlas_ids = ["c3s:era5_monthly"]',
                'atlas_ids = ["wdi:SP.POP.TOTL"]',
                "collision",
            ),
        )
        for label, old, new, expected_fragment in channel_collision_mutations:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_manifest = Path(tmp) / "manifest"
                shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
                rpath = tmp_manifest / "atlas" / "readiness.toml"
                orig = rpath.read_text(encoding="utf-8")
                updated = orig.replace(old, new, 1)
                self.assertNotEqual(updated, orig, f"{label} mutation did not apply")
                rpath.write_text(updated, encoding="utf-8")

                vc_atlas = validate_catalog.load_atlas(tmp_manifest)
                vc_errs = validate_catalog.validate_atlas(vc_atlas, data)
                self.assertTrue(
                    any(expected_fragment in e and "population_atlas" in e for e in vc_errs),
                    f"{label} (validate_catalog): expected collision with population_atlas in {vc_errs}",
                )

                with self.assertRaises(ValueError, msg=label) as ctx:
                    triage_atlas.load_governance(tmp_manifest)
                self.assertIn(expected_fragment, str(ctx.exception), f"{label}: {ctx.exception}")
                self.assertIn("population_atlas", str(ctx.exception), f"{label}: {ctx.exception}")

                ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
                self.assertTrue(
                    any(expected_fragment in e and "population_atlas" in e for e in ta_errs),
                    f"{label} (verify_wave4_anchors): expected collision in {ta_errs}",
                )

        # (b)(ii) endpoint_hosts in source_holds.toml must be a list of non-empty strings
        # (never a bare string) in BOTH tools.
        endpoint_host_mutations = (
            (
                "bare_string_endpoint_hosts",
                'endpoint_hosts = ["osp.stat.gov.lt"]',
                'endpoint_hosts = "osp.stat.gov.lt"',
                "endpoint_hosts must be a list of non-empty strings",
            ),
            (
                "blank_item_endpoint_hosts",
                'endpoint_hosts = ["osp.stat.gov.lt"]',
                'endpoint_hosts = ["osp.stat.gov.lt", "   "]',
                "endpoint_hosts must be a list of non-empty strings",
            ),
        )
        for label, old, new, expected_fragment in endpoint_host_mutations:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_manifest = Path(tmp) / "manifest"
                shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
                hpath = tmp_manifest / "atlas" / "source_holds.toml"
                orig = hpath.read_text(encoding="utf-8")
                updated = orig.replace(old, new, 1)
                self.assertNotEqual(updated, orig, f"{label} mutation did not apply")
                hpath.write_text(updated, encoding="utf-8")

                vc_atlas = validate_catalog.load_atlas(tmp_manifest)
                vc_errs = validate_catalog.validate_atlas(vc_atlas, data)
                self.assertTrue(
                    any(expected_fragment in e for e in vc_errs),
                    f"{label} (validate_catalog): expected {expected_fragment!r} in {vc_errs}",
                )

                with self.assertRaises(ValueError, msg=label) as ctx:
                    triage_atlas.load_governance(tmp_manifest)
                self.assertIn(expected_fragment, str(ctx.exception), f"{label}: {ctx.exception}")

                ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
                self.assertTrue(
                    any(expected_fragment in e for e in ta_errs),
                    f"{label} (verify_wave4_anchors): expected {expected_fragment!r} in {ta_errs}",
                )

        # (c) validate_catalog.py --report intersects channel commercial_ok with implemented
        # readiness family commercial_ok so both tools report identical commercial eligibility.
        base_buf = io.StringIO()
        with redirect_stdout(base_buf):
            validate_catalog.print_report(data, atlas)
        self.assertIn("224/228 commercial_ok", base_buf.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            orig = rpath.read_text(encoding="utf-8")
            mutated = orig.replace(
                'id = "pulse_ghg_forcing"\n'
                'title = "NOAA Annual Greenhouse Gas Index & Radiative Forcing (AGGI)"\n'
                'channel = "ghg_forcing"\n'
                'provider = "noaa_gml"\n'
                'domain = "earth"\n'
                'wave = "pulse"\n'
                'status = "implemented"\n'
                'grade = "R1"\n'
                'commercial_ok = true',
                'id = "pulse_ghg_forcing"\n'
                'title = "NOAA Annual Greenhouse Gas Index & Radiative Forcing (AGGI)"\n'
                'channel = "ghg_forcing"\n'
                'provider = "noaa_gml"\n'
                'domain = "earth"\n'
                'wave = "pulse"\n'
                'status = "implemented"\n'
                'grade = "R1"\n'
                'commercial_ok = false',
                1,
            )
            self.assertNotEqual(mutated, orig)
            rpath.write_text(mutated, encoding="utf-8")

            vc_atlas = validate_catalog.load_atlas(tmp_manifest)
            self.assertEqual(validate_catalog.validate_atlas(vc_atlas, data), [])
            comm_map = validate_catalog.effective_channel_commercial_map(data, vc_atlas)
            self.assertFalse(comm_map["ghg_forcing"])

            rep_buf = io.StringIO()
            with redirect_stdout(rep_buf):
                validate_catalog.print_report(data, vc_atlas)
            self.assertIn("223/228 commercial_ok", rep_buf.getvalue())

            gov_nc = triage_atlas.load_governance(tmp_manifest)
            res_nc = triage_atlas.triage_record(
                {"id": "noaa_gml:aggi", "title": "NOAA AGGI", "license": "Public Domain"},
                gov_nc,
            )
            self.assertEqual(res_nc["commercial_ok"], comm_map["ghg_forcing"])
            self.assertFalse(res_nc["commercial_ok"])

        # Also verify provider commercial_ok intersection in validate_catalog.print_report.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            orig = rpath.read_text(encoding="utf-8")
            mutated = orig.replace(
                'id = "horizon_glacier_regions"\n'
                'title = "WGMS Annual Global & Regional Glacier Mass-Change Estimates (AMCE)"\n'
                'channel = "glacier_regions"\n'
                'provider = "wgms"',
                'id = "horizon_glacier_regions"\n'
                'title = "WGMS Annual Global & Regional Glacier Mass-Change Estimates (AMCE)"\n'
                'channel = "glacier_regions"\n'
                'provider = "open_meteo"',
                1,
            )
            self.assertNotEqual(mutated, orig)
            rpath.write_text(mutated, encoding="utf-8")

            vc_atlas = validate_catalog.load_atlas(tmp_manifest)
            comm_map = validate_catalog.effective_channel_commercial_map(data, vc_atlas)
            self.assertFalse(comm_map["glacier_regions"])
            rep_buf = io.StringIO()
            with redirect_stdout(rep_buf):
                validate_catalog.print_report(data, vc_atlas)
            self.assertIn("223/228 commercial_ok", rep_buf.getvalue())

        # (d) Support '&' alongside 'and'/'or' in coordinated chemistry suffix and prefix negation.
        for idx, title in enumerate(
            (
                "Station ALOHA particle flux (pH & total alkalinity not measured)",
                "Station ALOHA particle flux (pH&total alkalinity not measured)",
                "Station ALOHA particle flux (pH, surface pCO2 & total alkalinity not measured)",
                "Station ALOHA particle flux (pH, surface pCO2, & total alkalinity not measured)",
                "Station ALOHA particle flux (carbonate & pH absent)",
                "Station ALOHA particle flux without pH & total alkalinity",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"hot:aloha_amp_neg_{idx}",
                    "title": title,
                    "url": f"https://hahana.soest.hawaii.edu/hot/amp_trap_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{title}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title}: {res}")

        for idx, title in enumerate(
            (
                "Station ALOHA surface pH & total alkalinity measured",
                "Station ALOHA surface pH measured & total alkalinity not measured",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"hot:aloha_amp_pos_{idx}",
                    "title": title,
                    "url": f"https://hahana.soest.hawaii.edu/hot/amp_chem_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "implemented", f"{title}: {res}")
            self.assertEqual(res["matched_channel"], "ocean_chemistry", f"{title}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title}: {res}")

    def test_fix41_air_quality_channel_dups_governance_boundaries_and_licenses(
        self,
    ) -> None:
        # (a) air_quality measurement_note describes US AQI, PM2.5, and PM10 only (no O3/NO2).
        aq_note = self.governance["channels"]["air_quality"]["measurement_note"]
        self.assertIn("PM2.5", aq_note)
        self.assertIn("PM10", aq_note)
        self.assertIn("US AQI", aq_note)
        self.assertNotIn("O3", aq_note)
        self.assertNotIn("NO2", aq_note)

        # (b) Shared validate_atlas rejects case-folded duplicate atlas_ids across distinct channels
        # in BOTH validate_catalog.py and triage_atlas.py (load_governance, verify_wave4_anchors, --atlas CLI).
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tmp_manifest = tmp_path / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            space_path = tmp_manifest / "channels" / "space.toml"
            orig_space = space_path.read_text(encoding="utf-8")
            mutated_space = orig_space.replace(
                'atlas_ids = ["spitzer:irs_stellar_atlas"]',
                'atlas_ids = ["spitzer:irs_stellar_atlas", "CAMS:air_quality_hourly"]',
                1,
            )
            self.assertNotEqual(mutated_space, orig_space)
            space_path.write_text(mutated_space, encoding="utf-8")

            mut_data = validate_catalog.load_all(tmp_manifest)
            mut_atlas = validate_catalog.load_atlas(tmp_manifest)
            vc_errs = validate_catalog.validate_atlas(mut_atlas, mut_data)
            self.assertTrue(
                any(
                    "Duplicate channel atlas_id" in e
                    and "air_quality" in e
                    and "stellar_spectra" in e
                    for e in vc_errs
                ),
                f"Expected duplicate channel atlas_id error in validate_catalog, got {vc_errs}",
            )

            with self.assertRaises(ValueError) as ctx:
                triage_atlas.load_governance(tmp_manifest)
            self.assertIn("Duplicate channel atlas_id", str(ctx.exception))
            self.assertIn("air_quality", str(ctx.exception))
            self.assertIn("stellar_spectra", str(ctx.exception))

            ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
            self.assertTrue(
                any("Duplicate channel atlas_id" in e for e in ta_errs),
                f"Expected duplicate channel atlas_id in verify_wave4_anchors, got {ta_errs}",
            )

            atlas_path = tmp_path / "atlas.json"
            atlas_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "open:valid",
                            "title": "Open Series",
                            "license": "CC BY 4.0",
                            "url": "https://data.example.org/series.csv",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = triage_atlas.main(
                    ["--manifest-dir", str(tmp_manifest), "--atlas", str(atlas_path), "--json"]
                )
            self.assertNotEqual(rc, 0)
            self.assertEqual(out_buf.getvalue(), "")
            self.assertIn("Duplicate channel atlas_id", err_buf.getvalue())

        # (c)(i) Enforce ALL validate_atlas errors (including readiness provider commercial_ok mismatch)
        # in load_governance, verify_wave4_anchors, and --atlas CLI.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tmp_manifest = tmp_path / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            orig = rpath.read_text(encoding="utf-8")
            mutated = orig.replace(
                'id = "horizon_glacier_regions"\n'
                'title = "WGMS Annual Global & Regional Glacier Mass-Change Estimates (AMCE)"\n'
                'channel = "glacier_regions"\n'
                'provider = "wgms"',
                'id = "horizon_glacier_regions"\n'
                'title = "WGMS Annual Global & Regional Glacier Mass-Change Estimates (AMCE)"\n'
                'channel = "glacier_regions"\n'
                'provider = "open_meteo"',
                1,
            )
            self.assertNotEqual(mutated, orig)
            rpath.write_text(mutated, encoding="utf-8")

            with self.assertRaises(ValueError) as ctx:
                triage_atlas.load_governance(tmp_manifest)
            self.assertIn("horizon_glacier_regions", str(ctx.exception))
            self.assertIn("open_meteo", str(ctx.exception))

            ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
            self.assertTrue(
                any("horizon_glacier_regions" in e and "open_meteo" in e for e in ta_errs),
                f"Expected provider commercial_ok mismatch in verify_wave4_anchors, got {ta_errs}",
            )

            atlas_path = tmp_path / "atlas.json"
            atlas_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "open:valid",
                            "title": "Open Series",
                            "license": "CC BY 4.0",
                            "url": "https://data.example.org/series.csv",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = triage_atlas.main(
                    ["--manifest-dir", str(tmp_manifest), "--atlas", str(atlas_path), "--json"]
                )
            self.assertNotEqual(rc, 0)
            self.assertEqual(out_buf.getvalue(), "")
            self.assertIn("horizon_glacier_regions", err_buf.getvalue())

        # (c)(ii) Adding a secondary non-commercial implemented family to ghg_forcing fails
        # verify_wave4_anchors (and --atlas CLI) via effective_channel_commercial_map.
        extra_noncomm_block = (
            '\n[[families]]\n'
            'id = "pulse_ghg_forcing_noncomm_extra"\n'
            'title = "NOAA AGGI Supplementary Non-Commercial Subset"\n'
            'channel = "ghg_forcing"\n'
            'provider = "noaa_gml"\n'
            'domain = "earth"\n'
            'wave = "pulse"\n'
            'status = "implemented"\n'
            'grade = "R1"\n'
            'commercial_ok = false\n'
            'atlas_ids = ["noaa_gml:aggi_extra_nc"]\n'
            'notes = "Secondary implemented family restricting commercial eligibility"\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tmp_manifest = tmp_path / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            rpath.write_text(
                rpath.read_text(encoding="utf-8") + extra_noncomm_block,
                encoding="utf-8",
            )

            errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
            self.assertTrue(
                any("ghg_forcing" in e and "commercial_ok" in e for e in errs),
                f"Expected effective commercial_ok failure for ghg_forcing, got {errs}",
            )

            atlas_path = tmp_path / "atlas.json"
            atlas_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "open:valid",
                            "title": "Open Series",
                            "license": "CC BY 4.0",
                            "url": "https://data.example.org/series.csv",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = triage_atlas.main(
                    ["--manifest-dir", str(tmp_manifest), "--atlas", str(atlas_path), "--json"]
                )
            self.assertNotEqual(rc, 0)
            self.assertEqual(out_buf.getvalue(), "")
            self.assertIn("ghg_forcing", err_buf.getvalue())

        # (e)(i) Identifier-aware boundaries for exclusion phrase tokens:
        # "Replaces horizon_wgms_mmsle" must NOT match mmsle.
        for rec in (
            {
                "id": "open:replaces_mmsle_title",
                "title": "Replaces horizon_wgms_mmsle",
                "url": "https://example.org/glacier.csv",
                "license": "CC BY 4.0",
            },
            {
                "id": "open:replaces_mmsle_notes",
                "title": "Regional Glacier Mass Balance",
                "notes": "Replaces horizon_wgms_mmsle in Wave 4 inventory.",
                "url": "https://example.org/glacier2.csv",
                "license": "CC BY 4.0",
            },
        ):
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "ready_r1", f"{rec['id']}: {res}")
            self.assertIsNone(res["matched_exclusion"], f"{rec['id']}: {res}")
            self.assertTrue(res["commercial_ok"], f"{rec['id']}: {res}")

        standalone_mmsle = triage_atlas.triage_record(
            {
                "id": "open:standalone_mmsle",
                "title": "WGMS derived sea-level equivalent (mmsle)",
                "url": "https://example.org/mmsle.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(standalone_mmsle["status"], "excluded")
        self.assertEqual(standalone_mmsle["matched_exclusion"], "horizon_wgms_mmsle")

        # (e)(ii) ghg_forcing keywords require greenhouse-gas / AGGI context:
        # Solar and Aerosol radiative forcing must NOT match ghg_forcing.
        for idx, title in enumerate(
            (
                "Solar radiative forcing",
                "Aerosol radiative forcing",
                "Volcanic aerosol radiative forcing",
                "Radiative forcing without greenhouse gases",
                "Aerosol radiative forcing (non-GHG)",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"open:non_ghg_forcing_{idx}",
                    "title": title,
                    "url": f"https://example.org/forcing_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{title}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title}: {res}")

        for idx, title in enumerate(
            (
                "Greenhouse gas radiative forcing",
                "GHG radiative forcing time series",
                "AGGI radiative forcing index",
                "Well-mixed greenhouse-gas radiative forcing",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"open:ghg_forcing_pos_{idx}",
                    "title": title,
                    "url": f"https://example.org/ghg_{idx}.csv",
                    "license": "Public Domain",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "implemented", f"{title}: {res}")
            self.assertEqual(res["matched_channel"], "ghg_forcing", f"{title}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title}: {res}")

        # (f) psmsl_argo, gwosc_nist_spitzer, and ALL Wave 4 commercial_ok=true providers
        # pass classify_license(), and generated outputs match --strict byte-for-byte.
        wave4_and_granular_providers = (
            "noaa_ncei",
            "noaa_ngs",
            "noaa_gml",
            "nsidc",
            "hadobs_metoffice",
            "cru_uea",
            "ceda_ipcc",
            "wgms",
            "psmsl_argo",
            "hot_aloha_bats",
            "pangaea_paleo",
            "us_census_bea_bts",
            "gwosc_nist_spitzer",
            "eccc_ukea_usda",
            "usgs_water_geodesy",
            "faostat",
            "eurostat",
            "world_bank_wdi",
            "scientific_archives",
            "nasa_jpl_gsfc",
        )
        providers = self.governance["providers"]
        for pid in wave4_and_granular_providers:
            prov = providers[pid]
            self.assertTrue(prov["commercial_ok"], f"Expected commercial_ok=True for {pid}")
            ok, code = triage_atlas.classify_license(prov["license"])
            self.assertTrue(
                ok,
                f"Provider {pid!r} license {prov['license']!r} failed classify_license ({code})",
            )

        data = validate_catalog.load_all(validate_catalog.MANIFEST)
        atlas = validate_catalog.load_atlas(validate_catalog.MANIFEST)
        self.assertEqual(
            validate_catalog.validate(data) + validate_catalog.validate_atlas(atlas, data),
            [],
        )
        self.assertTrue(validate_catalog.write_outputs(data, atlas, strict=True))

    def test_fix42_national_open_portals_negated_keywords_and_snow_context(
        self,
    ) -> None:
        # (a) national_open_portals provider, channel assignments, canonical licenses,
        # and DATA_NOTICE.md contains all three national open licenses.
        providers = self.governance["providers"]
        self.assertEqual(len(providers), 44)
        portals = providers["national_open_portals"]
        self.assertTrue(portals["commercial_ok"])
        self.assertEqual(portals["commercial_tier"], "open")
        self.assertIn("Datenlizenz Deutschland 2.0", portals["license"])
        self.assertIn("DATA.GOV.HK Terms", portals["license"])
        self.assertIn("Licence Ouverte 2.0", portals["license"])
        self.assertIn("dl-de/by-2-0", portals["attribution"])

        ok, code = triage_atlas.classify_license(portals["license"])
        self.assertTrue(
            ok, f"national_open_portals license failed classify_license ({code})"
        )
        for lic in (
            "Datenlizenz Deutschland 2.0",
            "Datenlizenz Deutschland 2.0 (dl-de/by-2-0)",
            "dl-de/by-2-0",
            "dl-de/by-2-0 / Licence Ouverte 2.0",
            "DATA.GOV.HK Terms",
            "DATA.GOV.HK",
            "Licence Ouverte 2.0",
            "Etalab Licence Ouverte 2.0",
        ):
            ok_lic, lic_code = triage_atlas.classify_license(lic)
            self.assertTrue(ok_lic, f"Expected {lic!r} to pass classify_license, got {lic_code}")

        for bad_lic in (
            "Datenlizenz Deutschland 1.0",
            "Datenlizenz Deutschland",
            "Licence Ouverte 1.0",
            "Licence Ouverte",
            "Datenlizenz Deutschland 2.0 - commercial use prohibited",
            "DATA.GOV.HK Terms - non-commercial",
            "Licence Ouverte 2.0 - research use only",
        ):
            ok_bad, _ = triage_atlas.classify_license(bad_lic)
            self.assertFalse(ok_bad, f"Expected {bad_lic!r} to fail classify_license")

        self.assertEqual(
            self.governance["channels"]["gamma_lab"]["provider"],
            "national_open_portals",
        )
        self.assertEqual(
            self.governance["channels"]["gatun_replay"]["provider"],
            "national_open_portals",
        )

        notice_text = (validate_catalog.ROOT / "DATA_NOTICE.md").read_text(encoding="utf-8")
        for expected_token in (
            "national_open_portals",
            "Datenlizenz Deutschland 2.0",
            "dl-de/by-2-0",
            "DATA.GOV.HK Terms",
            "Licence Ouverte 2.0",
        ):
            self.assertIn(expected_token, notice_text)

        # (b) Direct keyword matching respects _token_present_unnegated so negated keywords
        # do NOT falsely match ghg_forcing or ocean_chemistry.
        for idx, title in enumerate(
            (
                "Solar radiative forcing without AGGI_Table",
                "Aerosol radiative forcing (not the Annual Greenhouse Gas Index)",
                "Aerosol radiative forcing (not Annual Greenhouse Gas Index)",
                "Station ALOHA sediment trap (not HOT_surface_CO2)",
                "Station ALOHA particle flux without aloha_surface_co2",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"open:negated_kw_{idx}",
                    "title": title,
                    "url": f"https://example.org/neg_kw_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{title}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title}: {res}")

        # Positive direct keyword matches still resolve cleanly.
        for rec, expected_ch in (
            (
                {
                    "id": "open:aggi_pos",
                    "title": "NOAA Annual Greenhouse Gas Index (AGGI_Table)",
                    "url": "https://gml.noaa.gov/aggi/AGGI_Table.csv",
                    "license": "Public Domain",
                },
                "ghg_forcing",
            ),
            (
                {
                    "id": "open:aloha_pos",
                    "title": "Station ALOHA HOT_surface_CO2 bottle archive",
                    "url": "https://hahana.soest.hawaii.edu/hot/hotco2/HOT_surface_CO2.txt",
                    "license": "CC BY 4.0",
                },
                "ocean_chemistry",
            ),
        ):
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "implemented", f"{rec['title']}: {res}")
            self.assertEqual(res["matched_channel"], expected_ch, f"{rec['title']}: {res}")
            self.assertTrue(res["commercial_ok"], f"{rec['title']}: {res}")

        # (c) horizon_noaa_snow_no_greenland requires snow-cover context alongside
        # 'excluding greenland': "Population of Denmark excluding Greenland" must NOT be excluded.
        denmark = triage_atlas.triage_record(
            {
                "id": "statbank:denmark_pop",
                "title": "Population of Denmark excluding Greenland",
                "url": "https://data.example.org/denmark_pop.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(denmark["status"], "ready_r1", f"Denmark pop: {denmark}")
        self.assertIsNone(denmark["matched_exclusion"])
        self.assertTrue(denmark["commercial_ok"])

        snow_excl = triage_atlas.triage_record(
            {
                "id": "noaa:monthly_snow_no_grl",
                "title": "NOAA Monthly Snow Cover Extent Excluding Greenland",
                "url": "https://data.example.org/snow_no_grl.csv",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(snow_excl["status"], "excluded", f"Snow excl: {snow_excl}")
        self.assertEqual(
            snow_excl["matched_exclusion"], "horizon_noaa_snow_no_greenland"
        )
        self.assertFalse(snow_excl["commercial_ok"])

    def test_fix43_provider_license_guards_colon_whitespace_and_portals(self) -> None:
        # (a)(i) Reject any provider with commercial_ok=true whose license matches non-commercial/
        # restricted patterns (e.g. CC BY-NC 4.0 on nsidc or eurostat) in BOTH validate_catalog.py
        # and triage_atlas.py, and ensure effective commercial_ok evaluates to False.
        provider_mutations = (
            (
                "nsidc_cc_by_nc",
                'id = "nsidc"\n'
                'name = "National Snow and Ice Data Center (NSIDC / NOAA@NSIDC)"\n'
                'url = "https://nsidc.org/"\n'
                'license = "U.S. Government Public Domain"',
                'id = "nsidc"\n'
                'name = "National Snow and Ice Data Center (NSIDC / NOAA@NSIDC)"\n'
                'url = "https://nsidc.org/"\n'
                'license = "CC BY-NC 4.0"',
                "nsidc",
                "sea_ice_index",
                {"id": "nsidc:g02135", "title": "Sea Ice Index", "license": "Public Domain"},
            ),
            (
                "eurostat_cc_by_nc_endash",
                'id = "eurostat"\n'
                'name = "Eurostat Official European Statistics"\n'
                'url = "https://ec.europa.eu/eurostat"\n'
                'license = "CC BY 4.0 / Eurostat Reuse Notice"',
                'id = "eurostat"\n'
                'name = "Eurostat Official European Statistics"\n'
                'url = "https://ec.europa.eu/eurostat"\n'
                'license = "CC BY\u2013NC 4.0"',
                "eurostat",
                "renewable_shares",
                {"id": "eurostat:nrg_ind_ren", "title": "Renewables", "license": "CC BY 4.0"},
            ),
        )
        for label, old, new, pid, ch_key, probe_rec in provider_mutations:
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                tmp_manifest = tmp_path / "manifest"
                shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
                ppath = tmp_manifest / "providers.toml"
                orig = ppath.read_text(encoding="utf-8")
                updated = orig.replace(old, new, 1)
                self.assertNotEqual(updated, orig, f"{label}: mutation did not apply")
                ppath.write_text(updated, encoding="utf-8")

                mut_data = validate_catalog.load_all(tmp_manifest)
                mut_atlas = validate_catalog.load_atlas(tmp_manifest)

                vc_errs = validate_catalog.validate(mut_data)
                self.assertTrue(
                    any(pid in e and "non-commercial/restricted license" in e for e in vc_errs),
                    f"{label} (validate_catalog.validate): {vc_errs}",
                )
                va_errs = validate_catalog.validate_atlas(mut_atlas, mut_data)
                self.assertTrue(
                    any(pid in e and "not commercial_ok" in e for e in va_errs),
                    f"{label} (validate_catalog.validate_atlas): {va_errs}",
                )
                comm_map = validate_catalog.effective_channel_commercial_map(
                    mut_data, mut_atlas
                )
                self.assertFalse(comm_map[ch_key], f"{label}: {ch_key} must be commercial_ok=False")

                with self.assertRaises(ValueError, msg=label) as ctx:
                    triage_atlas.load_governance(tmp_manifest)
                self.assertIn(pid, str(ctx.exception))
                self.assertIn("non-commercial/restricted license", str(ctx.exception))

                ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
                self.assertTrue(
                    any(pid in e and "non-commercial/restricted license" in e for e in ta_errs),
                    f"{label} (verify_wave4_anchors): {ta_errs}",
                )

                atlas_path = tmp_path / "atlas.json"
                atlas_path.write_text(json.dumps([probe_rec]), encoding="utf-8")
                out_buf = io.StringIO()
                err_buf = io.StringIO()
                with redirect_stdout(out_buf), redirect_stderr(err_buf):
                    rc = triage_atlas.main(
                        ["--manifest-dir", str(tmp_manifest), "--atlas", str(atlas_path), "--json"]
                    )
                self.assertNotEqual(rc, 0, f"{label}: CLI must fail non-zero")
                self.assertEqual(out_buf.getvalue(), "")
                self.assertIn(pid, err_buf.getvalue())

                # Even when a built governance dict is passed directly to triage_record,
                # restricted provider licenses fail closed to commercial_ok=False.
                gov_raw = triage_atlas._build_governance(
                    triage_atlas._load_raw_governance(tmp_manifest)
                )
                res = triage_atlas.triage_record(probe_rec, gov_raw)
                self.assertEqual(res["status"], "implemented", f"{label}: {res}")
                self.assertFalse(res["commercial_ok"], f"{label}: {res}")

                if pid == "eurostat":
                    impl_res = triage_atlas.triage_record(
                        {
                            "id": "eurostat:avia_paoc",
                            "title": "Air Passenger Transport",
                            "license": "CC BY 4.0",
                        },
                        gov_raw,
                    )
                    self.assertEqual(impl_res["status"], "implemented")
                    self.assertFalse(impl_res["commercial_ok"])
                    self.assertIn("provider_not_commercial_ok", impl_res["reasons"])

        # Verify a still-queued readiness family fails closed when its provider license is restricted.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            ppath = tmp_manifest / "providers.toml"
            orig_p = ppath.read_text(encoding="utf-8")
            mut_p = orig_p.replace(
                'id = "scientific_archives"\n'
                'name = "Multi-Agency Open Science Archives (EHT, CERN, IERS, GFZ, ZTF & Partners)"\n'
                'url = "https://www.ncei.noaa.gov/"\n'
                'license = "Public Domain / CC BY 4.0"',
                'id = "scientific_archives"\n'
                'name = "Multi-Agency Open Science Archives (EHT, CERN, IERS, GFZ, ZTF & Partners)"\n'
                'url = "https://www.ncei.noaa.gov/"\n'
                'license = "CC BY\u2013NC 4.0"',
                1,
            )
            self.assertNotEqual(mut_p, orig_p)
            ppath.write_text(mut_p, encoding="utf-8")
            gov_raw = triage_atlas._build_governance(
                triage_atlas._load_raw_governance(tmp_manifest)
            )
            q_res = triage_atlas.triage_record(
                {
                    "id": "unhcr:population_annual",
                    "title": "UNHCR Refugee & Forcibly Displaced Population Time Series",
                    "license": "CC BY 4.0",
                },
                gov_raw,
            )
            self.assertEqual(q_res["status"], "queued")
            self.assertFalse(q_res["commercial_ok"])
            self.assertIn("provider_not_commercial_ok", q_res["reasons"])

        # (a)(ii) Strict literal isinstance(prov["commercial_ok"], bool) in validate_catalog.py
        # and non-empty readiness["families"] in BOTH validate_catalog.py and triage_atlas.py.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            ppath = tmp_manifest / "providers.toml"
            orig_p = ppath.read_text(encoding="utf-8")
            mut_p = orig_p.replace(
                'id = "nsidc"\n'
                'name = "National Snow and Ice Data Center (NSIDC / NOAA@NSIDC)"\n'
                'url = "https://nsidc.org/"\n'
                'license = "U.S. Government Public Domain"\n'
                'attribution = "NSIDC / NOAA@NSIDC Sea Ice Index v4.0 (G02135), polar sea ice concentration archives, and NOAA GLERL Daily Great Lakes Ice Concentration (NSIDC G10029, doi:10.7265/krkb-f591)"\n'
                'commercial_ok = true',
                'id = "nsidc"\n'
                'name = "National Snow and Ice Data Center (NSIDC / NOAA@NSIDC)"\n'
                'url = "https://nsidc.org/"\n'
                'license = "U.S. Government Public Domain"\n'
                'attribution = "NSIDC / NOAA@NSIDC Sea Ice Index v4.0 (G02135), polar sea ice concentration archives, and NOAA GLERL Daily Great Lakes Ice Concentration (NSIDC G10029, doi:10.7265/krkb-f591)"\n'
                'commercial_ok = "true"',
                1,
            )
            self.assertNotEqual(mut_p, orig_p)
            ppath.write_text(mut_p, encoding="utf-8")

            mut_data = validate_catalog.load_all(tmp_manifest)
            vc_bool_errs = validate_catalog.validate(mut_data)
            self.assertTrue(
                any("nsidc" in e and "commercial_ok must be a boolean" in e for e in vc_bool_errs),
                f"Expected strict bool error in validate_catalog, got {vc_bool_errs}",
            )
            self.assertFalse(
                validate_catalog.effective_channel_commercial_map(mut_data)["sea_ice_index"]
            )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_manifest = Path(tmp) / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            rpath = tmp_manifest / "atlas" / "readiness.toml"
            rpath.write_text("families = []\n", encoding="utf-8")

            base_data = validate_catalog.load_all(tmp_manifest)
            empty_atlas = validate_catalog.load_atlas(tmp_manifest)
            vc_empty_errs = validate_catalog.validate_atlas(empty_atlas, base_data)
            self.assertTrue(
                any("families must not be empty" in e for e in vc_empty_errs),
                f"Expected non-empty families error in validate_catalog, got {vc_empty_errs}",
            )
            with self.assertRaises(ValueError) as ctx:
                triage_atlas.load_governance(tmp_manifest)
            self.assertIn("families must not be empty", str(ctx.exception))
            ta_empty_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
            self.assertTrue(
                any("families must not be empty" in e for e in ta_empty_errs),
                f"Expected non-empty families error in verify_wave4_anchors, got {ta_empty_errs}",
            )

        # (b) Colon identifier boundaries and collapsed whitespace in prose matching.
        for idx, title in enumerate(
            (
                "Station ALOHA sediment trap (not hot:aloha_surface_co2)",
                "Sea ice trends without nsidc:g02135",
                "Station ALOHA\n  sediment trap (not\n  hot:aloha_surface_co2)",
                "Sea ice trends without\n  nsidc:g02135",
                "Station ALOHA\n  particle flux (pH\n  not\n  measured)",
                "Regional glacier series replacing wgms:mmsle",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"open:colon_ws_{idx}",
                    "title": title,
                    "url": f"https://example.org/colon_ws_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{title!r}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title!r}: {res}")
            self.assertIsNone(res["matched_exclusion"], f"{title!r}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title!r}: {res}")

        # Positive unnegated match on full namespaced token still works.
        pos_nsidc = triage_atlas.triage_record(
            {
                "id": "open:pos_nsidc_tok",
                "title": "Sea ice trends using nsidc:g02135",
                "url": "https://example.org/pos_nsidc.csv",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(pos_nsidc["status"], "implemented")
        self.assertEqual(pos_nsidc["matched_channel"], "sea_ice_index")
        self.assertTrue(pos_nsidc["commercial_ok"])

        # Multiline collapsed whitespace triggers horizon_noaa_snow_no_greenland exclusion.
        for idx, title in enumerate(
            (
                "NOAA monthly snow cover excluding\n  Greenland",
                "NOAA  monthly\tsnow  cover\r\n  excluding\n\t  Greenland",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"noaa:multiline_snow_{idx}",
                    "title": title,
                    "url": f"https://example.org/multiline_snow_{idx}.csv",
                    "license": "Public Domain",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "excluded", f"{title!r}: {res}")
            self.assertEqual(
                res["matched_exclusion"],
                "horizon_noaa_snow_no_greenland",
                f"{title!r}: {res}",
            )
            self.assertFalse(res["commercial_ok"], f"{title!r}: {res}")

        # (c) Expanded national_open_portals citations in providers.toml, catalog.json, DATA_NOTICE.md.
        portals = self.governance["providers"]["national_open_portals"]
        self.assertTrue(portals["commercial_ok"])
        ok_lic, lic_code = triage_atlas.classify_license(portals["license"])
        self.assertTrue(
            ok_lic,
            f"national_open_portals license {portals['license']!r} failed classify_license ({lic_code})",
        )
        for required_citation in (
            "Datenlizenz Deutschland 2.0",
            "dl-de/by-2-0",
            "DATA.GOV.HK Terms",
            "Licence Ouverte 2.0",
            "Panama Canal Authority",
            "St. Lawrence Seaway (SLSMC/GLS)",
            "USDA",
            "ESA WorldCover (CC BY 4.0)",
        ):
            self.assertIn(required_citation, portals["attribution"])
            self.assertIn(required_citation, portals["commercial_note"])

        notice_text = (validate_catalog.ROOT / "DATA_NOTICE.md").read_text(encoding="utf-8")
        for required_citation in (
            "Panama Canal Authority",
            "St. Lawrence Seaway (SLSMC/GLS)",
            "USDA",
            "ESA WorldCover (CC BY 4.0)",
            "Datenlizenz Deutschland 2.0",
            "DATA.GOV.HK Terms",
            "Licence Ouverte 2.0",
        ):
            self.assertIn(required_citation, notice_text)

        data = validate_catalog.load_all(validate_catalog.MANIFEST)
        atlas = validate_catalog.load_atlas(validate_catalog.MANIFEST)
        self.assertEqual(
            validate_catalog.validate(data) + validate_catalog.validate_atlas(atlas, data),
            [],
        )
        self.assertTrue(validate_catalog.write_outputs(data, atlas, strict=True))

    def test_fix44_provider_fullmatch_wave4_canonical_ids_missing_provider_and_fintraffic(
        self,
    ) -> None:
        # (a) Canonical fullmatch open-license classification in validate_catalog.py:
        # - All providers in providers.toml validate according to their commercial_ok flag.
        # - Provider-specific strings remain rejected by triage_atlas.classify_license.
        # - Qualified/unrecognized strings like "CC BY 4.0 - commercial use is prohibited" and
        #   "CC BY 4.0 - commercial use not permitted" fail closed in BOTH tools.
        providers = self.governance["providers"]
        self.assertEqual(len(providers), 44)
        for pid, prov in providers.items():
            if prov["commercial_ok"]:
                self.assertTrue(
                    validate_catalog.validate_provider_license(
                        prov["license"], provider_id=pid
                    ),
                    f"Provider {pid!r} license {prov['license']!r} failed validate_provider_license",
                )
                self.assertTrue(validate_catalog.provider_is_commercial_ok(prov), pid)
            else:
                self.assertFalse(validate_catalog.provider_is_commercial_ok(prov), pid)

        for prov_id, non_data_lic in (
            ("rdap_dns_ct", "Public Protocol Data"),
            ("mempool_space", "Open API / Provider Terms"),
            ("local_system", "MIT OR Apache-2.0 (Local Computation)"),
            ("user_probe", "MIT OR Apache-2.0 (User Target)"),
            ("ripe_ioda_ooni", "Open Internet Measurement Data"),
            ("status_releases", "Public Status / Atom Feeds"),
        ):
            self.assertTrue(
                validate_catalog.validate_provider_license(
                    non_data_lic, provider_id=prov_id
                ),
                f"Expected provider allowlist pass for {prov_id!r} / {non_data_lic!r}",
            )
            ok_data, code_data = triage_atlas.classify_license(non_data_lic)
            self.assertFalse(
                ok_data,
                f"External record classify_license must reject non-data string {non_data_lic!r}, got {code_data}",
            )

        qualified_rejections = (
            "CC BY 4.0 - commercial use is prohibited",
            "CC BY 4.0 - commercial use not permitted",
            "Public Domain - commercial use not permitted",
            "Public Protocol Data - extra qualifier",
            "MIT OR Apache-2.0 (Local Computation) - extra terms",
        )
        for bad_lic in qualified_rejections:
            ok_v, _ = validate_catalog.classify_license(bad_lic)
            self.assertFalse(ok_v, f"validate_catalog.classify_license must reject {bad_lic!r}")
            ok_t, _ = triage_atlas.classify_license(bad_lic)
            self.assertFalse(ok_t, f"triage_atlas.classify_license must reject {bad_lic!r}")
            self.assertFalse(
                validate_catalog.validate_provider_license(bad_lic),
                f"validate_provider_license must reject {bad_lic!r}",
            )
            self.assertFalse(
                validate_catalog.provider_is_commercial_ok(
                    {"id": "test", "commercial_ok": True, "license": bad_lic}
                ),
                f"provider_is_commercial_ok must reject {bad_lic!r}",
            )

        for bad_lic in (
            "CC BY 4.0 - commercial use is prohibited",
            "CC BY 4.0 - commercial use not permitted",
        ):
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                tmp_manifest = tmp_path / "manifest"
                shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
                ppath = tmp_manifest / "providers.toml"
                orig = ppath.read_text(encoding="utf-8")
                old = (
                    'id = "nsidc"\n'
                    'name = "National Snow and Ice Data Center (NSIDC / NOAA@NSIDC)"\n'
                    'url = "https://nsidc.org/"\n'
                    'license = "U.S. Government Public Domain"'
                )
                new = (
                    'id = "nsidc"\n'
                    'name = "National Snow and Ice Data Center (NSIDC / NOAA@NSIDC)"\n'
                    'url = "https://nsidc.org/"\n'
                    f'license = "{bad_lic}"'
                )
                updated = orig.replace(old, new, 1)
                self.assertNotEqual(updated, orig)
                ppath.write_text(updated, encoding="utf-8")

                mut_data = validate_catalog.load_all(tmp_manifest)
                mut_atlas = validate_catalog.load_atlas(tmp_manifest)
                vc_errs = validate_catalog.validate(mut_data)
                self.assertTrue(
                    any("nsidc" in e and bad_lic in e for e in vc_errs),
                    f"Expected validate_catalog error for {bad_lic!r}, got {vc_errs}",
                )
                self.assertFalse(
                    validate_catalog.effective_channel_commercial_map(mut_data, mut_atlas)[
                        "sea_ice_index"
                    ]
                )

                with self.assertRaises(ValueError) as ctx:
                    triage_atlas.load_governance(tmp_manifest)
                self.assertIn("nsidc", str(ctx.exception))

                ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
                self.assertTrue(
                    any("nsidc" in e for e in ta_errs),
                    f"Expected verify_wave4_anchors error for {bad_lic!r}, got {ta_errs}",
                )

                gov_raw = triage_atlas._build_governance(
                    triage_atlas._load_raw_governance(tmp_manifest)
                )
                res = triage_atlas.triage_record(
                    {"id": "nsidc:g02135", "title": "Sea Ice Index", "license": "Public Domain"},
                    gov_raw,
                )
                self.assertEqual(res["status"], "implemented")
                self.assertFalse(res["commercial_ok"])

        # (b) Positive unnegated keyword matching covers ALL 10 Wave 4 canonical atlas_ids,
        # while negated forms ("without <id>", "not <id>") do NOT match.
        self.assertEqual(len(triage_atlas.WAVE4_ANCHORS), 10)
        for ch_key, anchor in triage_atlas.WAVE4_ANCHORS.items():
            fam = self.governance["families"][anchor["family_id"]]
            self.assertEqual(list(fam["atlas_ids"]), list(anchor["atlas_ids"]))
            for idx, aid in enumerate(anchor["atlas_ids"]):
                pos_res = triage_atlas.triage_record(
                    {
                        "id": f"open:wave4_pos_{ch_key}_{idx}",
                        "title": f"Using {aid}",
                        "url": f"https://example.org/pos_{ch_key}_{idx}.csv",
                        "license": "CC BY 4.0",
                    },
                    self.governance,
                )
                self.assertEqual(
                    pos_res["status"], "implemented", f"Using {aid} ({ch_key}): {pos_res}"
                )
                self.assertEqual(
                    pos_res["matched_channel"], ch_key, f"Using {aid} ({ch_key}): {pos_res}"
                )
                self.assertTrue(pos_res["commercial_ok"], f"Using {aid} ({ch_key}): {pos_res}")

                for neg_prefix, neg_title in (
                    ("without", f"Regional series without {aid}"),
                    ("not", f"Regional series (not {aid})"),
                    ("leading_not", f"Not {aid}"),
                ):
                    neg_res = triage_atlas.triage_record(
                        {
                            "id": f"open:wave4_neg_{neg_prefix}_{ch_key}_{idx}",
                            "title": neg_title,
                            "url": f"https://example.org/neg_{neg_prefix}_{ch_key}_{idx}.csv",
                            "license": "CC BY 4.0",
                        },
                        self.governance,
                    )
                    self.assertEqual(
                        neg_res["status"], "ready_r1", f"{neg_title!r} ({ch_key}): {neg_res}"
                    )
                    self.assertIsNone(
                        neg_res["matched_channel"], f"{neg_title!r} ({ch_key}): {neg_res}"
                    )
                    self.assertTrue(
                        neg_res["commercial_ok"], f"{neg_title!r} ({ch_key}): {neg_res}"
                    )

        # (c) _readiness_provider_commercial_ok fails closed when a readiness family specifies
        # a non-empty provider that is missing from governance["providers"].
        missing_prov_fam = {
            "id": "queue_missing_provider_test",
            "provider": "deleted_or_unknown_provider",
            "status": "queued",
            "grade": "R1",
            "commercial_ok": True,
            "atlas_ids": ["test:missing_provider_series"],
        }
        self.assertFalse(
            triage_atlas._readiness_provider_commercial_ok(
                missing_prov_fam, self.governance
            )
        )

        gov_missing_q = dict(self.governance)
        gov_missing_q["families"] = dict(self.governance["families"])
        gov_missing_q["families"]["queue_missing_provider_test"] = missing_prov_fam
        gov_missing_q["atlas_id_to_queued"] = dict(self.governance["atlas_id_to_queued"])
        gov_missing_q["atlas_id_to_queued"]["test:missing_provider_series"] = missing_prov_fam
        res_missing_q = triage_atlas.triage_record(
            {
                "id": "test:missing_provider_series",
                "title": "Series With Missing Provider",
                "license": "CC BY 4.0",
            },
            gov_missing_q,
        )
        self.assertEqual(res_missing_q["status"], "queued")
        self.assertFalse(res_missing_q["commercial_ok"])
        self.assertIn("provider_not_commercial_ok", res_missing_q["reasons"])

        gov_missing_impl = dict(self.governance)
        gov_missing_impl["families"] = dict(self.governance["families"])
        bad_impl_fam = dict(self.governance["families"]["pulse_ghg_forcing"])
        bad_impl_fam["provider"] = "missing_provider_id"
        gov_missing_impl["families"]["pulse_ghg_forcing"] = bad_impl_fam
        res_missing_impl = triage_atlas.triage_record(
            {
                "id": "noaa_gml:aggi",
                "title": "NOAA AGGI",
                "license": "Public Domain",
            },
            gov_missing_impl,
        )
        self.assertEqual(res_missing_impl["status"], "implemented")
        self.assertFalse(res_missing_impl["commercial_ok"])
        self.assertIn("readiness_non_commercial", res_missing_impl["reasons"])

        data = validate_catalog.load_all(validate_catalog.MANIFEST)
        atlas = validate_catalog.load_atlas(validate_catalog.MANIFEST)
        mut_atlas_missing = {
            **atlas,
            "families": [
                {**f, "provider": "missing_provider_id"}
                if f.get("id") == "pulse_ghg_forcing"
                else f
                for f in atlas["families"]
            ],
        }
        self.assertFalse(
            validate_catalog.effective_channel_commercial_map(data, mut_atlas_missing)[
                "ghg_forcing"
            ]
        )

        # (d) Finnish rail channels reassigned from scientific_archives to fintraffic_kystverket,
        # fintraffic_kystverket attribution updated, and generated outputs match --strict.
        self.assertEqual(
            self.governance["channels"]["rail_replay"]["provider"],
            "fintraffic_kystverket",
        )
        self.assertEqual(
            self.governance["channels"]["rail_recovery"]["provider"],
            "fintraffic_kystverket",
        )
        fintraffic = providers["fintraffic_kystverket"]
        self.assertTrue(fintraffic["commercial_ok"])
        self.assertIn("Fintraffic Digitraffic", fintraffic["attribution"])
        self.assertIn("rail", fintraffic["attribution"].lower())
        self.assertIn("maritime", fintraffic["attribution"].lower())
        self.assertIn("CC BY 4.0", fintraffic["attribution"])

        notice_text = (validate_catalog.ROOT / "DATA_NOTICE.md").read_text(encoding="utf-8")
        self.assertIn(
            "| Fintraffic Digitraffic, Kystverket & NOAA MarineCadastre | 4 |",
            notice_text,
        )
        self.assertIn(
            "| Multi-Agency Open Science Archives (EHT, CERN, IERS, GFZ, ZTF & Partners) | 11 |",
            notice_text,
        )
        self.assertIn("Fintraffic Digitraffic rail & maritime", notice_text)

        self.assertEqual(
            validate_catalog.validate(data) + validate_catalog.validate_atlas(atlas, data),
            [],
        )
        self.assertTrue(validate_catalog.write_outputs(data, atlas, strict=True))

    def test_fix45_prose_colons_two_pass_wave4_scoped_provider_allowlist_and_uis_hold(
        self,
    ) -> None:
        # (a) Prose colons vs namespaced identifiers:
        # "CMIP6: Greenhouse gas radiative forcing" returns excluded, while
        # "not hot:aloha_surface_co2" and "without nsidc:g02135" still avoid inner-token matches.
        for idx, title in enumerate(
            (
                "CMIP6: Greenhouse gas radiative forcing",
                "Dataset note: CMIP6 radiative forcing ensemble",
                "Global forcing (CMIP6: historical + SSP)",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"open:cmip6_prose_colon_{idx}",
                    "title": title,
                    "url": f"https://example.org/cmip6_colon_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "excluded", f"{title!r}: {res}")
            self.assertEqual(
                res["matched_exclusion"], "horizon_climate_model_runs", f"{title!r}: {res}"
            )
            self.assertFalse(res["commercial_ok"], f"{title!r}: {res}")

        for idx, title in enumerate(
            (
                "Station ALOHA sediment trap (not hot:aloha_surface_co2)",
                "Sea ice trends without nsidc:g02135",
                "Regional glacier series replacing wgms:mmsle",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"open:namespaced_neg_{idx}",
                    "title": title,
                    "url": f"https://example.org/ns_neg_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{title!r}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title!r}: {res}")
            self.assertIsNone(res["matched_exclusion"], f"{title!r}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title!r}: {res}")

        # Prose colon after a canonical token or qualified keyword still matches positively.
        aloha_colon = triage_atlas.triage_record(
            {
                "id": "open:aloha_prose_colon",
                "title": "Station ALOHA: surface pH and alkalinity observations",
                "url": "https://example.org/aloha_colon.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(aloha_colon["status"], "implemented")
        self.assertEqual(aloha_colon["matched_channel"], "ocean_chemistry")
        self.assertTrue(aloha_colon["commercial_ok"])

        # (b) Two-pass Wave 4 keyword matching: canonical atlas_ids across all 10 anchors
        # take priority over generic keywords from earlier anchors.
        for rec, expected_ch in (
            (
                {
                    "id": "open:two_pass_sea_ice",
                    "title": "Using nsidc:g02135",
                    "notes": "Comparison with HadCRUT5",
                    "url": "https://example.org/two_pass_sea_ice.csv",
                    "license": "CC BY 4.0",
                },
                "sea_ice_index",
            ),
            (
                {
                    "id": "open:two_pass_renewables",
                    "title": "Comparison with HadCRUT5 and Sea Ice Index",
                    "notes": "Canonical series eurostat:nrg_ind_ren",
                    "url": "https://example.org/two_pass_ren.csv",
                    "license": "CC BY 4.0",
                },
                "renewable_shares",
            ),
            (
                {
                    "id": "open:two_pass_age_dep",
                    "title": "Cross-check against HadCRUT5",
                    "notes": "Primary indicator wdi:SP.POP.DPND.OL",
                    "url": "https://example.org/two_pass_age.csv",
                    "license": "CC BY 4.0",
                },
                "age_dependency",
            ),
            (
                {
                    "id": "open:two_pass_fallback",
                    "title": "Regional series without nsidc:g02135",
                    "notes": "Comparison with HadCRUT5",
                    "url": "https://example.org/two_pass_fallback.csv",
                    "license": "CC BY 4.0",
                },
                "temp_benchmarks",
            ),
        ):
            res = triage_atlas.triage_record(rec, self.governance)
            self.assertEqual(res["status"], "implemented", f"{rec['id']}: {res}")
            self.assertEqual(res["matched_channel"], expected_ch, f"{rec['id']}: {res}")
            self.assertTrue(res["commercial_ok"], f"{rec['id']}: {res}")

        # (c) PROVIDER_OPEN_LICENSE_ALLOWLIST is strictly scoped per provider_id:
        # "Public Protocol Data" is allowed ONLY on rdap_dns_ct, never on nsidc, local_system,
        # or without a provider_id.
        self.assertIsInstance(validate_catalog.PROVIDER_OPEN_LICENSE_ALLOWLIST, dict)
        self.assertTrue(
            validate_catalog.validate_provider_license(
                "Public Protocol Data", provider_id="rdap_dns_ct"
            )
        )
        self.assertFalse(
            validate_catalog.validate_provider_license("Public Protocol Data")
        )
        self.assertFalse(
            validate_catalog.validate_provider_license(
                "Public Protocol Data", provider_id="nsidc"
            )
        )
        self.assertFalse(
            validate_catalog.validate_provider_license(
                "Public Protocol Data", provider_id="local_system"
            )
        )
        self.assertFalse(
            validate_catalog.validate_provider_license(
                "Open API / Provider Terms", provider_id="rdap_dns_ct"
            )
        )
        self.assertFalse(
            validate_catalog.provider_is_commercial_ok(
                {"id": "nsidc", "commercial_ok": True, "license": "Public Protocol Data"}
            )
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tmp_manifest = tmp_path / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)
            ppath = tmp_manifest / "providers.toml"
            orig = ppath.read_text(encoding="utf-8")
            old = (
                'id = "nsidc"\n'
                'name = "National Snow and Ice Data Center (NSIDC / NOAA@NSIDC)"\n'
                'url = "https://nsidc.org/"\n'
                'license = "U.S. Government Public Domain"'
            )
            new = (
                'id = "nsidc"\n'
                'name = "National Snow and Ice Data Center (NSIDC / NOAA@NSIDC)"\n'
                'url = "https://nsidc.org/"\n'
                'license = "Public Protocol Data"'
            )
            updated = orig.replace(old, new, 1)
            self.assertNotEqual(updated, orig)
            ppath.write_text(updated, encoding="utf-8")

            mut_data = validate_catalog.load_all(tmp_manifest)
            mut_atlas = validate_catalog.load_atlas(tmp_manifest)
            vc_errs = validate_catalog.validate(mut_data)
            self.assertTrue(
                any("nsidc" in e and "Public Protocol Data" in e for e in vc_errs),
                f"Expected validate_catalog error for nsidc Public Protocol Data, got {vc_errs}",
            )
            va_errs = validate_catalog.validate_atlas(mut_atlas, mut_data)
            self.assertTrue(
                any("nsidc" in e and "not commercial_ok" in e for e in va_errs),
                f"Expected validate_atlas error for nsidc, got {va_errs}",
            )
            self.assertFalse(
                validate_catalog.effective_channel_commercial_map(mut_data, mut_atlas)[
                    "sea_ice_index"
                ]
            )

            with self.assertRaises(ValueError) as ctx:
                triage_atlas.load_governance(tmp_manifest)
            self.assertIn("nsidc", str(ctx.exception))

            ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
            self.assertTrue(
                any("nsidc" in e for e in ta_errs),
                f"Expected verify_wave4_anchors error for nsidc, got {ta_errs}",
            )

            atlas_path = tmp_path / "atlas.json"
            atlas_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "nsidc:g02135",
                            "title": "Sea Ice Index",
                            "license": "Public Domain",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = triage_atlas.main(
                    ["--manifest-dir", str(tmp_manifest), "--atlas", str(atlas_path), "--json"]
                )
            self.assertNotEqual(rc, 0)
            self.assertEqual(out_buf.getvalue(), "")
            self.assertIn("nsidc", err_buf.getvalue())

            gov_raw = triage_atlas._build_governance(
                triage_atlas._load_raw_governance(tmp_manifest)
            )
            res = triage_atlas.triage_record(
                {"id": "nsidc:g02135", "title": "Sea Ice Index", "license": "Public Domain"},
                gov_raw,
            )
            self.assertEqual(res["status"], "implemented")
            self.assertFalse(res["commercial_ok"])

        # (d) "unesco institute for statistics" in HOLD_PUBLISHER_IDENTIFIERS["uis_legacy_sdmx"].
        self.assertIn(
            "unesco institute for statistics",
            triage_atlas.HOLD_PUBLISHER_IDENTIFIERS["uis_legacy_sdmx"],
        )
        for field in ("publisher", "provider", "organization"):
            held_res = triage_atlas.triage_record(
                {
                    "id": f"edu:uis_{field}",
                    field: "UNESCO Institute for Statistics",
                    "title": "Adult Literacy Rate",
                    "url": "https://data.example.org/uis_edu.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(held_res["status"], "held", f"{field}: {held_res}")
            self.assertEqual(held_res["grade"], "HOLD", f"{field}: {held_res}")
            self.assertEqual(
                held_res["matched_hold"], "uis_legacy_sdmx", f"{field}: {held_res}"
            )
            self.assertFalse(held_res["commercial_ok"], f"{field}: {held_res}")

        # Mentioning the phrase only in title (not publisher/provider/id/organization) is NOT held.
        title_only_res = triage_atlas.triage_record(
            {
                "id": "wdi:SE.ADT.LITR.ZS",
                "publisher": "World Bank",
                "title": "Literacy rate compiled from UNESCO Institute for Statistics",
                "url": "https://data.worldbank.org/indicator/SE.ADT.LITR.ZS",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertNotEqual(title_only_res["status"], "held")
        self.assertIsNone(title_only_res["matched_hold"])
        self.assertTrue(title_only_res["commercial_ok"])

    def test_fix46_provider_id_regex_agency_negation_and_instrumental_splices(
        self,
    ) -> None:
        # (a) Exact provider ID regex validation in both validate_catalog.py and triage_atlas.py;
        # NEVER strip provider_id before checking PROVIDER_OPEN_LICENSE_ALLOWLIST.
        for bad_pid in (
            "rdap_dns_ct ",
            " rdap_dns_ct",
            "rdap_dns_ct\n",
            "RDAP_DNS_CT",
            "rdap-dns-ct",
            "1rdap_dns_ct",
            "",
        ):
            ok_lic, code_lic = validate_catalog.classify_provider_license(
                "Public Protocol Data", provider_id=bad_pid
            )
            self.assertFalse(ok_lic, f"Expected failure for provider_id={bad_pid!r}")
            self.assertEqual(
                code_lic,
                "invalid_provider_id",
                f"Expected invalid_provider_id for {bad_pid!r}, got {code_lic}",
            )
            self.assertFalse(
                validate_catalog.validate_provider_license(
                    "Public Protocol Data", provider_id=bad_pid
                ),
                f"validate_provider_license must fail for {bad_pid!r}",
            )
            self.assertFalse(
                validate_catalog.provider_is_commercial_ok(
                    {
                        "id": bad_pid,
                        "commercial_ok": True,
                        "license": "Public Protocol Data",
                    }
                ),
                f"provider_is_commercial_ok must fail for {bad_pid!r}",
            )

        self.assertFalse(
            validate_catalog.provider_is_commercial_ok(
                {
                    "id": "nsidc ",
                    "commercial_ok": True,
                    "license": "U.S. Government Public Domain",
                }
            )
        )

        # Mutated manifest with whitespace-padded provider id ("rdap_dns_ct ") fails
        # validation and fails closed in both validate_catalog.py and triage_atlas.py.
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            tmp_manifest = tmp_path / "manifest"
            shutil.copytree(triage_atlas.DEFAULT_MANIFEST, tmp_manifest)

            ppath = tmp_manifest / "providers.toml"
            orig_p = ppath.read_text(encoding="utf-8")
            mut_p = orig_p.replace('id = "rdap_dns_ct"', 'id = "rdap_dns_ct "', 1)
            self.assertNotEqual(mut_p, orig_p)
            ppath.write_text(mut_p, encoding="utf-8")

            opath = tmp_manifest / "channels" / "operations.toml"
            orig_o = opath.read_text(encoding="utf-8")
            mut_o = orig_o.replace(
                'provider = "rdap_dns_ct"', 'provider = "rdap_dns_ct "', 1
            )
            self.assertNotEqual(mut_o, orig_o)
            opath.write_text(mut_o, encoding="utf-8")

            mut_data = validate_catalog.load_all(tmp_manifest)
            mut_atlas = validate_catalog.load_atlas(tmp_manifest)
            vc_errs = validate_catalog.validate(mut_data)
            self.assertTrue(
                any("rdap_dns_ct " in e and "must match" in e for e in vc_errs),
                f"Expected provider id regex error in validate_catalog, got {vc_errs}",
            )
            self.assertFalse(
                validate_catalog.effective_channel_commercial_map(mut_data, mut_atlas)[
                    "whodis"
                ]
            )

            with self.assertRaises(ValueError) as ctx:
                triage_atlas.load_governance(tmp_manifest)
            self.assertIn("rdap_dns_ct ", str(ctx.exception))

            ta_errs = triage_atlas.verify_wave4_anchors(tmp_manifest)
            self.assertTrue(
                any("rdap_dns_ct " in e and "must match" in e for e in ta_errs),
                f"Expected provider id regex error in verify_wave4_anchors, got {ta_errs}",
            )

            atlas_path = tmp_path / "atlas.json"
            atlas_path.write_text(
                json.dumps(
                    [
                        {
                            "id": "open:sample",
                            "title": "Sample Open Series",
                            "url": "https://example.org/sample.csv",
                            "license": "CC BY 4.0",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = triage_atlas.main(
                    [
                        "--manifest-dir",
                        str(tmp_manifest),
                        "--atlas",
                        str(atlas_path),
                        "--json",
                    ]
                )
            self.assertNotEqual(rc, 0)
            self.assertEqual(out_buf.getvalue(), "")
            self.assertIn("rdap_dns_ct ", err_buf.getvalue())

            gov_raw = triage_atlas._build_governance(
                triage_atlas._load_raw_governance(tmp_manifest)
            )
            self.assertFalse(
                triage_atlas._channel_provider_commercial_ok("whodis", gov_raw)
            )

        # Whitespace-padded provider on a readiness family also fails closed.
        self.assertFalse(
            triage_atlas._readiness_provider_commercial_ok(
                {"id": "fam_ws", "provider": "nsidc "}, self.governance
            )
        )
        base_data = validate_catalog.load_all(validate_catalog.MANIFEST)
        base_atlas = validate_catalog.load_atlas(validate_catalog.MANIFEST)
        ws_atlas = {
            **base_atlas,
            "families": [
                {**f, "provider": "nsidc "}
                if f.get("id") == "pulse_sea_ice_index"
                else f
                for f in base_atlas["families"]
            ],
        }
        self.assertFalse(
            validate_catalog.effective_channel_commercial_map(base_data, ws_atlas)[
                "sea_ice_index"
            ]
        )

        # (b) Optional agency modifiers (noaa, nasa, usgs, nsidc, wgms, eurostat, hot)
        # after negation determiners in IMMEDIATE_NEGATION_PREFIX_RE.
        for idx, title in enumerate(
            (
                "Solar radiative forcing without NOAA AGGI_Table",
                "Aerosol radiative forcing (not the NOAA Annual Greenhouse Gas Index)",
                "Global temperature notes without NASA GISTEMP",
                "Sea ice analysis without the NSIDC Sea Ice Index",
                "Energy transitions without Eurostat nrg_ind_ren",
                "Station ALOHA sediment trap (not the HOT surface pH)",
                "Regional glacier series excluding WGMS mmsle",
            )
        ):
            res = triage_atlas.triage_record(
                {
                    "id": f"open:agency_neg_{idx}",
                    "title": title,
                    "url": f"https://example.org/agency_neg_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(res["status"], "ready_r1", f"{title!r}: {res}")
            self.assertIsNone(res["matched_channel"], f"{title!r}: {res}")
            self.assertIsNone(res["matched_exclusion"], f"{title!r}: {res}")
            self.assertTrue(res["commercial_ok"], f"{title!r}: {res}")

        # "No gaps in CMIP6 radiative forcing" MUST remain excluded.
        cmip6_no_gaps = triage_atlas.triage_record(
            {
                "id": "open:cmip6_no_gaps_fix46",
                "title": "No gaps in CMIP6 radiative forcing",
                "url": "https://example.org/cmip6_no_gaps.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(cmip6_no_gaps["status"], "excluded")
        self.assertEqual(
            cmip6_no_gaps["matched_exclusion"], "horizon_climate_model_runs"
        )
        self.assertFalse(cmip6_no_gaps["commercial_ok"])

        # Double negation with an agency modifier still matches / excludes positively.
        dbl_neg_aggi = triage_atlas.triage_record(
            {
                "id": "open:dbl_neg_noaa_aggi",
                "title": "We did not exclude NOAA AGGI_Table",
                "url": "https://example.org/dbl_neg_aggi.csv",
                "license": "Public Domain",
            },
            self.governance,
        )
        self.assertEqual(dbl_neg_aggi["status"], "implemented")
        self.assertEqual(dbl_neg_aggi["matched_channel"], "ghg_forcing")

        dbl_neg_cmip6 = triage_atlas.triage_record(
            {
                "id": "open:dbl_neg_noaa_cmip6",
                "title": "We did not exclude NOAA CMIP6 radiative forcing",
                "url": "https://example.org/dbl_neg_cmip6.csv",
                "license": "CC BY 4.0",
            },
            self.governance,
        )
        self.assertEqual(dbl_neg_cmip6["status"], "excluded")
        self.assertEqual(
            dbl_neg_cmip6["matched_exclusion"], "horizon_climate_model_runs"
        )

        # (c) Plural and thermometer-splice variants in
        # EXCLUSION_MATCHERS["horizon_common_era_instrumental_splice"].
        for phrase in (
            "instrumental splices",
            "instrumental thermometer splice",
            "instrumental thermometer splices",
        ):
            self.assertIn(
                phrase,
                triage_atlas.EXCLUSION_MATCHERS[
                    "horizon_common_era_instrumental_splice"
                ],
            )

        for idx, title in enumerate(
            (
                "Instrumental Thermometer Splices onto PAGES2k Paleoclimate",
                "PAGES2k reconstruction with instrumental thermometer splice",
                "Common Era proxy blend with instrumental splices after 1850",
            )
        ):
            excl_res = triage_atlas.triage_record(
                {
                    "id": f"paleo:splice_excl_{idx}",
                    "title": title,
                    "url": f"https://example.org/splice_excl_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(excl_res["status"], "excluded", f"{title!r}: {excl_res}")
            self.assertEqual(excl_res["grade"], "EXCLUDED", f"{title!r}: {excl_res}")
            self.assertEqual(
                excl_res["matched_exclusion"],
                "horizon_common_era_instrumental_splice",
                f"{title!r}: {excl_res}",
            )
            self.assertFalse(excl_res["commercial_ok"], f"{title!r}: {excl_res}")

        for idx, title in enumerate(
            (
                "Proxy-only Common Era reconstruction without instrumental splices",
                "PAGES2k paleoclimate ensemble (no instrumental thermometer splices)",
            )
        ):
            neg_res = triage_atlas.triage_record(
                {
                    "id": f"paleo:splice_neg_{idx}",
                    "title": title,
                    "url": f"https://example.org/splice_neg_{idx}.csv",
                    "license": "CC BY 4.0",
                },
                self.governance,
            )
            self.assertEqual(neg_res["status"], "ready_r1", f"{title!r}: {neg_res}")
            self.assertIsNone(neg_res["matched_exclusion"], f"{title!r}: {neg_res}")
            self.assertTrue(neg_res["commercial_ok"], f"{title!r}: {neg_res}")


if __name__ == "__main__":
    unittest.main()
