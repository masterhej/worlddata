#!/bin/sh
set -eu

cd "$(dirname "$0")/.."

python3 tools/validate_catalog.py --strict --report
python3 -m unittest tools/test_triage_atlas.py
python3 -m unittest tools/test_research.py
python3 -m unittest discover -s tools/builders/observations -p "test_*.py"
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
