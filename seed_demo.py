#!/usr/bin/env python3
"""Create a repeatable demo database covering the last two weeks."""

from __future__ import annotations

import argparse
import copy
import datetime as dt
from pathlib import Path

from app import DEFAULT_CONFIG, TowerApp, atomic_json_write


def seed(data_dir: str, config_path: str) -> None:
    config = copy.deepcopy(DEFAULT_CONFIG)
    config["data_dir"] = data_dir
    config["backup_dir"] = str(Path(data_dir) / "backups")
    config["log_dir"] = str(Path(data_dir) / "logs")
    config["edit_pin"] = "1234"
    config_file = Path(config_path)
    atomic_json_write(config_file, config)
    db_path = Path(data_dir) / "tower-demo.db"
    app = TowerApp(config_file, db_path)
    with app.transaction() as connection:
        connection.execute("DELETE FROM blocks")
        connection.execute("DELETE FROM audit_log")
    today = app.utc_now().date()
    samples = []
    # Keep every day represented so the demo is useful when navigating through
    # the calendar, while several blocks per day make both tracks easy to see.
    for days_ago in range(14, -1, -1):
        date_value = (today - dt.timedelta(days=days_ago)).isoformat()
        samples.extend([
            {"date": date_value, "track": "ifr", "aircraft_type": "DA42", "start": "07:00", "end": "08:00", "title": f"IFR-{days_ago:02d}", "color": "#2563eb", "notes": "Podejście szkoleniowe"},
            {"date": date_value, "track": "vfr", "aircraft_type": "C172", "start": "08:30", "end": "10:00", "title": f"SP-V{days_ago:02d}", "color": "#059669", "notes": "Krąg nadlotniskowy"},
            {"date": date_value, "track": "ifr", "aircraft_type": "DA42", "start": "10:30", "end": "12:00", "title": f"IFR-OPS-{days_ago:02d}", "color": "#7c3aed"},
            {"date": date_value, "track": "vfr", "aircraft_type": "C172", "start": "13:00", "end": "14:30", "title": f"VFR-{days_ago:02d}", "color": "#d97706"},
        ])
        samples.append({"date": date_value, "track": "vfr", "locked": True, "width": 2, "start": "09:00", "end": "10:30", "title": "TRENING"})
        if days_ago % 3 == 0:
            samples.append({"date": date_value, "locked": True, "start": "16:00", "end": "17:00", "title": "KOSZENIE", "color": "#dc2626", "notes": "Przykładowa blokada globalna"})
        if days_ago % 2 == 0:
            samples.append({"date": date_value, "track": "vfr", "aircraft_type": "C172", "start": "18:00", "end": "20:00", "title": f"TRAIN-{days_ago:02d}", "color": "#db2777", "notes": "Lot treningowy"})
    for sample in samples:
        app.create_block(sample)
    print(f"Demo gotowe: {db_path} ({len(samples)} bloków, zakres {today - dt.timedelta(days=14)}–{today})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="demo-data")
    parser.add_argument("--config", default="demo-config.json")
    args = parser.parse_args()
    seed(args.data_dir, args.config)
