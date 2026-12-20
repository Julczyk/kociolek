#!/usr/bin/env python3
"""Create a repeatable demo database covering the last two weeks and December."""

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
    busy_day = dt.date(today.year, 12, 18)
    dates = {today - dt.timedelta(days=days_ago) for days_ago in range(15)}
    dates.update(dt.date(today.year, 12, day) for day in range(1, 32))
    for day in sorted(dates):
        date_value = day.isoformat()
        days_ago = abs((today - day).days)
        samples.extend([
            {"date": date_value, "track": "ifr", "aircraft_type": "DA42", "start": "07:00", "end": "08:00", "title": f"IFR-{days_ago:02d}", "color": "#2563eb", "notes": "Podejście szkoleniowe"},
            {"date": date_value, "track": "vfr", "aircraft_type": "C172", "start": "08:30", "end": "10:00", "title": f"SP-V{days_ago:02d}", "color": "#059669", "notes": "Krąg nadlotniskowy"},
            {"date": date_value, "track": "ifr", "aircraft_type": "DA42", "start": "10:30", "end": "12:00", "title": f"IFR-OPS-{days_ago:02d}", "color": "#7c3aed"},
            {"date": date_value, "track": "vfr", "aircraft_type": "C172", "start": "13:00", "end": "14:30", "title": f"VFR-{days_ago:02d}", "color": "#d97706"},
        ])
        samples.append({"date": date_value, "track": "vfr", "locked": True, "width": 2, "start": "09:00", "end": "10:30", "title": "TRENING"})
        if day == busy_day or days_ago % 3 == 0:
            samples.append({"date": date_value, "locked": True, "start": "16:00", "end": "17:00", "title": "KOSZENIE", "color": "#dc2626", "notes": "Przykładowa blokada globalna"})
        if days_ago % 2 == 0:
            samples.append({"date": date_value, "track": "vfr", "aircraft_type": "C172", "start": "18:00", "end": "20:00", "title": f"TRAIN-{days_ago:02d}", "color": "#db2777", "notes": "Lot treningowy"})
    for hour in range(6, 22):
        for track, aircraft_type in (("ifr", "DA42"), ("vfr", "C172")):
            # Leave room for the standard VFR flight plus the two-lane lock.
            if track == "vfr" and hour == 9:
                continue
            # The global closure occupies both tracks.
            if hour == 16:
                continue
            samples.append({
                "date": busy_day.isoformat(), "track": track, "aircraft_type": aircraft_type,
                "start": f"{hour:02d}:00", "end": f"{hour:02d}:45",
                "title": f"{track.upper()}-{hour:02d}", "color": "#0891b2",
            })
    for sample in samples:
        app.create_block(sample)
    print(f"Demo gotowe: {db_path} ({len(samples)} bloków, zakres {min(dates)}–{max(dates)})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", default="demo-data")
    parser.add_argument("--config", default="demo-config.json")
    args = parser.parse_args()
    seed(args.data_dir, args.config)
