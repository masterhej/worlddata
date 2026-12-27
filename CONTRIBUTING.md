# Contributing to WorldData

Thank you for helping expand and refine the WorldData source registry and acquisition library!

## License Transparency (No CLA — Inbound = Outbound)

We believe in being completely upfront about how this repository is used and licensed:

- **WorldData is dual-licensed under `MIT OR Apache-2.0`.**
- WorldData is maintained by Aleksandr Oreskin / CyberFracture and powers **both**:
  - **CyberCenter** (open-source terminal dashboard, `AGPL-3.0-or-later`), and
  - **WorldCenter** (commercial native 3D operations console).
- **No Contributor License Agreement (CLA) is required.** Contributions are accepted strictly under **Inbound = Outbound** (`MIT OR Apache-2.0`), which means you, CyberCenter, WorldCenter, and any third-party open-source or commercial project all share the exact same symmetric rights.
- Please include a standard Developer Certificate of Origin sign-off (`git commit -s` / `Signed-off-by: Your Name <you@example.com>`) to confirm you have the right to submit your contribution under `MIT OR Apache-2.0`.

## Adding a New Data Source

1. Use the scaffolder to create a validated manifest entry and optional provider stub:
   ```bash
   python3 tools/add_source.py \
     --key my_source \
     --title "MY SOURCE" \
     --short "MYSOURCE" \
     --domain earth \
     --collection forecast \
     --source feed \
     --tier standard \
     --rank 50 \
     --provider my_provider \
     --description "Concise one-line description"
   ```
2. Declare the upstream provider's real **name**, **URL**, **license**, **attribution**, and **`commercial_ok`** flag in `manifest/providers.toml`.
   - Third-party datasets retain their own upstream licenses and are documented automatically in `DATA_NOTICE.md`.
   - Do **not** commit scraped proprietary data or unattributed fixtures. If an upstream dataset is non-commercial only (e.g. `CC BY-NC`), set `commercial_ok = false` explicitly so commercial consumers can exclude it automatically.
3. Run the strict validator and Rust workspace test suite before opening a PR:
   ```bash
   python3 tools/validate_catalog.py --strict
   cargo test --workspace
   ```
