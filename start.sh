#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [[ ! -f config.json ]]; then
  cp config.example.json config.json
  echo "Utworzono config.json z wartościami przykładowymi. Zmień edit_pin przed użyciem produkcyjnym."
fi

exec python3 app.py --config config.json "$@"
