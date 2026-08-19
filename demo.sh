#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

DEMO_DIR="${DEMO_DIR:-demo-data}"
DEMO_CONFIG="${DEMO_CONFIG:-demo-config.json}"
python3 seed_demo.py --data-dir "$DEMO_DIR" --config "$DEMO_CONFIG"
exec python3 app.py --config "$DEMO_CONFIG" --db "$DEMO_DIR/tower-demo.db" "$@"
