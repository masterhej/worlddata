# WorldData

Application-independent, machine-readable catalog, taxonomy, logical ordering engine, normalized models, and data-source acquisition crates shared across differently licensed products — including open-source **CyberCenter** (`AGPL-3.0-or-later`) and commercial **WorldCenter**.

## License

All code, schemas, and catalog manifests in this repository are dual-licensed under **`MIT OR Apache-2.0`** ([LICENSE-MIT](LICENSE-MIT), [LICENSE-APACHE](LICENSE-APACHE)) with **no CLA** (Inbound = Outbound — see [CONTRIBUTING.md](CONTRIBUTING.md)).

Third-party upstream data providers and bundled scientific/economic datasets retain their respective upstream licenses and attributions tracked in `manifest/providers.toml` and compiled into [DATA_NOTICE.md](DATA_NOTICE.md).

## Repository Layout

- `manifest/` — Canonical machine-readable TOML manifests (`domains.toml`, `topics.toml`, `collections.toml`, `providers.toml`, `channels/*.toml`), JSON Schema (`manifest/schema/catalog.schema.json`), and deterministic compiled JSON (`manifest/generated/catalog.json`).
- `assets/` — Shared vector map layers (`borders.txt`, `coastlines.txt`, `countries.txt`, `plates.txt`, `locator-land.z`, `locator-region.z`) consumed directly by both CyberCenter (`worlddata-assets`) and WorldCenter (`tools/atlas.py`).
- `fixtures/` — Bundled offline scientific, oceanographic, atmospheric, astronomical, and economic archive datasets (54 MB) compressed at build time by `worlddata-assets`.
- `crates/worlddata-assets` — Build-time asset & fixture compressor (`links = "worlddata_assets"`) exporting `DEP_WORLDDATA_ASSETS_{ASSETS,FIXTURES,COMPRESSED}` and shared map slices (`pub mod map`).
- `crates/worlddata-catalog` — Zero-UI, zero-network Rust catalog crate compiling all channels from `manifest/*.toml` with multi-axis logical ordering (`Logical`, `ByDomain`, `Alphabetical`), capability facets (`Live`, `Local`, `Archive`, `Mapped`, `Visual`), commercial-tier tracking (`open`, `commercial_api_plan`, `non_commercial_free_api`), provider attribution lookup, and ranked search.
- `crates/worlddata-capi` — [C99 API](crates/worlddata-capi/include/worlddata_capi.h) for the catalog, places, maps and read-only snapshot views. Build with `cargo build --release -p worlddata-capi`.
- `crates/worlddata-model` — Normalized app-independent domain types, orbital propagation (`orbit`), solar/lunar/aurora geometry (`astro`), configuration validators (`config`), place catalogs (`place`), and panic-free zlib codecs (`codec`).
- `crates/worlddata-sources` — Complete app-independent provider suite (all 54 live/hybrid/local provider modules), dual `FeedProfile::Community` / `FeedProfile::Commercial` routing (including CC BY 4.0 **MET Norway Locationforecast 2.0** weather and Public Domain **NOAA/IEM NEXRAD** radar, plus operator-supplied custom endpoints / API keys), cross-platform host/GPU telemetry (`metrics/`), custom HTTP/JSON probe (`probe`), tectonic plates & country geometry (`plates`, `geo`), station place catalogs (`places/`), `Snapshot`/`ExtPayload`, standalone 50-channel `SourceRegistry`, and `ArchivePack`.
- `tools/` — `validate_catalog.py`, `add_source.py` (with `--scaffold-provider` and atomic rollback), `export_from_cybercenter.py`, and `tools/builders/` (50+ reproducible dataset generators and observation scripts).

## Offline public finance and exchange rates

The `public_accounts` collection reads published measurements from the bundled `balances` archive without a network connection or API key. Coverage extends through 2025, but individual series can have gaps or end earlier. Sweden’s last capital tax reading is from 2014.

- **Eurostat / European Union** — `fiscal_balance` compares annual net lending (+) or borrowing (−) with year-end government debt. `tax_receipts` shows overlapping tax and contribution totals and tax categories. Both cover the EU and reporting countries from 1995 in % of GDP. These selections adapt [gov_10dd_edpt1](https://ec.europa.eu/eurostat/databrowser/view/gov_10dd_edpt1/default/table?lang=en) and [gov_10a_taxag](https://ec.europa.eu/eurostat/databrowser/view/gov_10a_taxag/default/table?lang=en), accessed 2026-12-31. Eurostat bears no responsibility for these adaptations. [Eurostat reuse notice](https://ec.europa.eu/eurostat/help/copyright-notice)
- **US Treasury, Bureau of the Fiscal Service** — `treasury_debt` shows Debt to the Penny totals and holdings in nominal USD billions on the last reported day of each month from 2000. [Treasury Fiscal Data reuse terms](https://fiscaldata.treasury.gov/api-documentation/)
- **Source: ECB statistics** — `euro_exchange` provides monthly averages from 1999. The default page shows nominal and CPI-deflated real EER-40 indices (1999 Q1=100). Select USD, GBP, JPY, CHF, CAD or AUD for units per euro. Retain the original statistics, titles, identifiers and metadata under the [ESCB reuse policy](https://www.ecb.europa.eu/stats/ecb_statistics/governance_and_quality_framework/html/usage_policy.en.html).

In `WD_MODE_DEMO`, pass place index `0` or a result from `wd_place_search` for the same channel to `wd_channel_snapshot_acquire`. Use `wd_snapshot_line` for credits and each series’ latest value and date. Qualifier lines name the series and list the dates the source marks as provisional (`p`), estimated (`e`) or imputed (`i`). The numeric series from `wd_snapshot_series` omit missing readings, so align observations by `x` (year or `12 * year + month - 1`). Call `wd_snapshot_release` after reading the borrowed views.

The [offline research index](manifest/research/README.md) links leads from [historical measurement ideas (#1)](https://github.com/kuzkicom/worlddata/issues/1) and [machine-readable feeds (#2)](https://github.com/kuzkicom/worlddata/issues/2). Index entries stay outside the compiled catalog and require separate data and license review.

To verify the archive against publisher inputs, run `python3 tools/builders/observations/rebuild.py --edition balances`. Append `--write` to regenerate the archive, index and input hashes after review.

## Add a Source

```bash
python3 tools/add_source.py \
  --key example_feed --title "Example Feed" --short "EXM" \
  --domain earth --collection forecast --provider open_meteo \
  --source feed --tier standard --cadence hourly \
  --description "One-line summary" --scaffold-provider
python3 tools/validate_catalog.py --strict --report
cargo test --workspace
```

## Validate & Test

```bash
./scripts/check.sh
```

(Runs `python3 tools/validate_catalog.py --strict --report`, `cargo fmt --all -- --check`, `cargo clippy --workspace --all-targets -- -D warnings`, and `cargo test --workspace` — mirrored by `.github/workflows/ci.yml`.)
