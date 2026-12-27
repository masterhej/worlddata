#!/bin/sh
set -eu

cd "$(dirname "$0")/.."

python3 tools/validate_catalog.py --strict --report
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
