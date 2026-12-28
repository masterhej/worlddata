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
- `crates/worlddata-catalog` — Zero-UI, zero-network Rust catalog crate compiling all 224 channels from `manifest/*.toml` with multi-axis logical ordering (`Logical`, `ByDomain`, `Alphabetical`), capability facets (`Live`, `Local`, `Archive`, `Mapped`, `Visual`), commercial-tier tracking (`open`, `commercial_api_plan`, `non_commercial_free_api`), provider attribution lookup, and ranked search.
- `crates/worlddata-model` — Normalized app-independent domain types, orbital propagation (`orbit`), solar/lunar/aurora geometry (`astro`), configuration validators (`config`), place catalogs (`place`), and panic-free zlib codecs (`codec`).
- `crates/worlddata-sources` — Complete app-independent provider suite (all 54 live/hybrid/local provider modules), dual `FeedProfile::Community` / `FeedProfile::Commercial` routing (including CC BY 4.0 **MET Norway Locationforecast 2.0** weather and Public Domain **NOAA/IEM NEXRAD** radar, plus operator-supplied custom endpoints / API keys), cross-platform host/GPU telemetry (`metrics/`), custom HTTP/JSON probe (`probe`), tectonic plates & country geometry (`plates`, `geo`), station place catalogs (`places/`), `Snapshot`/`ExtPayload`, standalone 50-channel `SourceRegistry`, and `ArchivePack`.
- `tools/` — `validate_catalog.py`, `add_source.py` (with `--scaffold-provider` and atomic rollback), `export_from_cybercenter.py`, and `tools/builders/` (50+ reproducible dataset generators and observation scripts).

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
