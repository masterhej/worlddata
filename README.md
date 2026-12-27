# WorldData

Application-independent, machine-readable catalog, taxonomy, logical ordering engine, normalized models, and data-source acquisition crates shared across differently licensed products — including open-source **CyberCenter** (`AGPL-3.0-or-later`) and commercial **WorldCenter**.

## License

All code, schemas, and catalog manifests in this repository are dual-licensed under **`MIT OR Apache-2.0`** ([LICENSE-MIT](LICENSE-MIT), [LICENSE-APACHE](LICENSE-APACHE)) with **no CLA** (Inbound = Outbound — see [CONTRIBUTING.md](CONTRIBUTING.md)).

Third-party upstream data providers and bundled scientific/economic datasets retain their respective upstream licenses and attributions tracked in `manifest/providers.toml` and compiled into [DATA_NOTICE.md](DATA_NOTICE.md).

## Repository Layout

- `manifest/` — Canonical machine-readable TOML manifests (`domains.toml`, `topics.toml`, `collections.toml`, `providers.toml`, `channels/*.toml`), JSON Schema (`manifest/schema/catalog.schema.json`), and deterministic compiled JSON (`manifest/generated/catalog.json`).
- `crates/worlddata-catalog` — Zero-UI, zero-network Rust catalog crate compiled from `manifest/*.toml` with multi-axis logical ordering (`Logical`, `ByDomain`, `Alphabetical`), capability facets (`Live`, `Local`, `Archive`, `Mapped`, `Visual`), provider attribution lookup, and ranked search.
- `crates/worlddata-model` — Normalized app-independent domain types (`Place`, `TreasuryCurve`, `AirQualityReport`, `Observation`) and shared zlib asset codecs.
- `crates/worlddata-sources` — App-independent `DataSource` trait, bounded HTTP helpers, migrated live providers (`treasury`, `air`), and reusable `ArchivePack` loader blueprint.
- `tools/` — `validate_catalog.py`, `add_source.py`, and `export_from_cybercenter.py`.

## Validate & Test

```bash
python3 tools/validate_catalog.py --strict --report
cargo test --workspace
```
