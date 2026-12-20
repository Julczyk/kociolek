#!/usr/bin/env bash
set -euo pipefail

check_dependencies() {
  if ! command -v python3 >/dev/null; then
    echo "Brakuje polecenia python3." >&2
    return 1
  fi

  python3 - <<'PY'
import sys

if sys.version_info < (3, 10):
    sys.exit("Kociołek wymaga Pythona 3.10 lub nowszego.")

try:
    import sqlite3
    from zoneinfo import ZoneInfo
except ImportError as error:
    sys.exit(f"Brakuje modułu biblioteki standardowej Pythona: {error}")

try:
    with sqlite3.connect(":memory:") as connection:
        connection.execute("SELECT 1").fetchone()
    ZoneInfo("UTC")
    ZoneInfo("Europe/Warsaw")
except (sqlite3.Error, KeyError) as error:
    sys.exit(f"Brakuje działającego SQLite lub danych stref czasowych: {error}")
PY
}

if ! check_dependencies; then
  if ! command -v apt-get >/dev/null; then
    echo "Automatyczna instalacja wymaga apt-get (Raspberry Pi OS lub Debian)." >&2
    exit 1
  fi

  apt=(apt-get)
  if (( EUID != 0 )); then
    if ! command -v sudo >/dev/null; then
      echo "Uruchom skrypt z konta administratora, aby zainstalować pakiety." >&2
      exit 1
    fi
    apt=(sudo apt-get)
  fi

  "${apt[@]}" update
  "${apt[@]}" install python3 tzdata
  if ! check_dependencies; then
    echo "Sprawdź, czy używasz systemowego python3 i wersji Raspberry Pi OS z Pythonem 3.10 lub nowszym." >&2
    exit 1
  fi
fi

echo "Zależności Kociołka są gotowe. Uruchom ./start.sh z katalogu projektu."
