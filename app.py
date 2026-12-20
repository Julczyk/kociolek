#!/usr/bin/env python3
"""Kociołek airport tower timeline server.

The application deliberately uses only Python's standard library and SQLite so it
can run on a Raspberry Pi without a JavaScript or Python package toolchain.
"""

from __future__ import annotations

import argparse
import datetime as dt
from contextlib import closing, contextmanager
import http.cookies
import http.server
import json
import logging
from logging.handlers import RotatingFileHandler
import re
import secrets
from zoneinfo import ZoneInfo
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse


BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
DEFAULT_CONFIG = {
    "server": {"host": "0.0.0.0", "port": 8080},
    "timezone": "UTC",
    "opening_hours": {"start": "06:00", "end": "22:00"},
    "capacity": {"ifr": 2, "vfr": 3},
    "add_on_timeline_click": False,
    "edit_pin": "1234",
    "data_dir": "data",
    "backup_dir": "backups",
    "log_dir": "logs",
    "backup_interval_hours": 24,
    "backup_retention_days": 30,
    "colors": ["#2563eb", "#059669", "#d97706", "#7c3aed", "#db2777", "#0891b2", "#dc2626"],
}
LOCK_COLOR = "#dc2626"
DEFAULT_TRACK_COLORS = {"ifr": "#2563eb", "vfr": "#059669"}


class ValidationError(ValueError):
    """An input cannot be accepted as a valid booking."""


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(base))
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def atomic_json_write(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def parse_clock(value: str, *, end=False) -> int:
    if end and value == "24:00":
        return 1440
    try:
        hours, minutes = value.split(":")
        hours_i, minutes_i = int(hours), int(minutes)
    except (AttributeError, ValueError):
        raise ValidationError("Czas musi mieć format HH:MM")
    if not (0 <= hours_i <= 23 and minutes_i in (0, 15, 30, 45)):
        raise ValidationError("Czas musi być w krokach 15 minut")
    return hours_i * 60 + minutes_i


def clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def intervals_overlap(first_start: int, first_end: int, second_start: int, second_end: int) -> bool:
    return first_start < second_end and second_start < first_end


class TowerApp:
    def __init__(self, config_path: str | Path = "config.json", db_path: str | Path | None = None):
        self.base_dir = BASE_DIR
        self.config_path = Path(config_path)
        if not self.config_path.is_absolute():
            self.config_path = self.base_dir / self.config_path
        if self.config_path.exists():
            try:
                supplied = json.loads(self.config_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"Nieprawidłowy plik konfiguracji: {exc}") from exc
            self.config = deep_merge(DEFAULT_CONFIG, supplied)
        else:
            self.config = json.loads(json.dumps(DEFAULT_CONFIG))
            atomic_json_write(self.config_path, self.config)

        data_dir = Path(self.config.get("data_dir", "data"))
        if not data_dir.is_absolute():
            data_dir = self.base_dir / data_dir
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path) if db_path else self.data_dir / "tower.db"
        if not self.db_path.is_absolute():
            self.db_path = self.base_dir / self.db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir = self._config_path("backup_dir")
        self.log_dir = self._config_path("log_dir")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger("tower")
        if not self.logger.handlers:
            handler = RotatingFileHandler(self.log_dir / "app.log", maxBytes=2_000_000, backupCount=4, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)
        self.sessions: dict[str, float] = {}
        self.session_lock = threading.Lock()
        self.failed_logins: dict[str, list[float]] = {}
        self._backup_lock = threading.Lock()
        self.initialize_database()

    def _config_path(self, key: str) -> Path:
        value = Path(self.config.get(key, key))
        return value if value.is_absolute() else self.base_dir / value

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def transaction(self, write=False):
        with closing(self.connect()) as connection, connection:
            if write:
                # Reserve the writer before reading availability or current values.
                connection.execute("BEGIN IMMEDIATE")
            yield connection

    def initialize_database(self) -> None:
        with self.transaction() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS blocks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date TEXT NOT NULL,
                    track TEXT NOT NULL CHECK(track IN ('ifr', 'vfr', 'global')),
                    start_minute INTEGER NOT NULL,
                    end_minute INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    color TEXT NOT NULL,
                    locked INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_blocks_date ON blocks(date);
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    action TEXT NOT NULL,
                    block_id INTEGER,
                    details TEXT NOT NULL DEFAULT ''
                );
                """
            )

            connection.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(blocks)")}
            if "width" not in columns:
                rows = connection.execute("SELECT * FROM blocks").fetchall()
                if rows:
                    self.backup_dir.mkdir(parents=True, exist_ok=True)
                    backup = self.backup_dir / f"before-utc-{time.time_ns()}.db"
                    with closing(self.connect()) as source, closing(sqlite3.connect(backup)) as dest:
                        source.backup(dest)
                    self._convert_times(connection, rows)
                connection.execute("ALTER TABLE blocks ADD COLUMN width INTEGER NOT NULL DEFAULT 1")
                connection.execute("ALTER TABLE blocks ADD COLUMN aircraft_type TEXT NOT NULL DEFAULT ''")
        self.config["timezone"] = "UTC"

    def _convert_times(self, connection, rows):
        zone = ZoneInfo(self.config["timezone"])

        def utc_time(row, field):
            local = dt.datetime.fromisoformat(row["date"]) + dt.timedelta(minutes=row[field])
            aware = local.replace(tzinfo=zone)
            if aware.utcoffset() != aware.replace(fold=1).utcoffset():
                raise RuntimeError(f"Zmiana czasu w bloku {row['id']}. Sprawdź godzinę przed migracją.")
            return aware.astimezone(dt.timezone.utc)

        for row in rows:
            start = utc_time(row, "start_minute")
            end = utc_time(row, "end_minute")
            midnight = start.replace(hour=0, minute=0) + dt.timedelta(days=1)
            connection.execute(
                "UPDATE blocks SET date=?, start_minute=?, end_minute=? WHERE id=?",
                (start.date().isoformat(), start.hour * 60 + start.minute,
                 1440 if end >= midnight else end.hour * 60 + end.minute, row["id"]),
            )
            if end > midnight:
                connection.execute(
                    """INSERT INTO blocks(date, track, start_minute, end_minute, title, color, locked,
                       notes, created_at, updated_at)
                       SELECT ?, track, 0, ?, title, color, locked, notes, created_at, updated_at
                       FROM blocks WHERE id=?""",
                    (end.date().isoformat(), end.hour * 60 + end.minute, row["id"]),
                )

    def utc_now(self) -> dt.datetime:
        return dt.datetime.now(dt.timezone.utc)

    def log_action(self, connection, action: str, block_id: int | None = None, details: str = "") -> None:
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        connection.execute(
            "INSERT INTO audit_log(created_at, action, block_id, details) VALUES (?, ?, ?, ?)",
            (now, action, block_id, details),
        )
        self.logger.info("%s block=%s %s", action, block_id or "-", details)

    def maybe_backup(self, force: bool = False) -> None:
        with self._backup_lock:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            today = self.utc_now().date().isoformat()
            daily = self.backup_dir / f"tower-{today}.db"
            interval = max(1, float(self.config["backup_interval_hours"])) * 3600
            if force or not daily.exists() or time.time() - daily.stat().st_mtime >= interval:
                temporary = daily.with_suffix(".db.tmp")
                with closing(self.connect()) as source, closing(sqlite3.connect(temporary)) as destination:
                    source.backup(destination)
                temporary.replace(daily)
                self.logger.info("Utworzono kopię %s", daily)
            cutoff = self.utc_now().date() - dt.timedelta(days=int(self.config.get("backup_retention_days", 30)))
            for path in self.backup_dir.glob("tower-*.db"):
                try:
                    backup_date = dt.date.fromisoformat(path.stem.removeprefix("tower-"))
                except ValueError:
                    continue
                if backup_date < cutoff:
                    path.unlink(missing_ok=True)

    def backup_loop(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.maybe_backup()
            except (OSError, sqlite3.Error, ValueError, TypeError):
                self.logger.exception("Błąd kopii zapasowej")
            stop.wait(60)

    def opening_range(self) -> tuple[int, int]:
        start = parse_clock(self.config["opening_hours"]["start"])
        end = parse_clock(self.config["opening_hours"]["end"], end=True)
        if start >= end:
            raise ValidationError("Godzina otwarcia musi być wcześniejsza niż zamknięcia")
        return start, end

    def normal_colors(self) -> list[str]:
        return [
            str(color)
            for color in self.config.get("colors", [])
            if str(color).lower() != LOCK_COLOR
        ]

    def default_block_color(self, track: str) -> str:
        colors = self.normal_colors()
        preferred = DEFAULT_TRACK_COLORS.get(track)
        if preferred in colors:
            return preferred
        if colors:
            return colors[0]
        raise ValidationError("W konfiguracji nie ma dostępnego koloru bloku")

    def normalize_block(self, payload: dict[str, Any], existing: sqlite3.Row | None = None) -> dict[str, Any]:
        def value(name: str, default: Any = None) -> Any:
            if name in payload:
                return payload[name]
            if existing is not None and name in existing.keys():
                return existing[name]
            return default

        date_value = value("date")
        try:
            date_obj = dt.date.fromisoformat(str(date_value))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Data musi mieć format YYYY-MM-DD") from exc
        track = str(value("track", "ifr")).lower()
        if "locked" in payload and not isinstance(payload["locked"], bool):
            raise ValidationError("Blokada wymaga wartości logicznej")
        locked = bool(value("locked", False))
        # Legacy clients send locked=true without an explicit width for global locks.
        if locked and "width" not in payload and (existing is None or not existing["locked"]):
            track = "global"
        if track not in {"ifr", "vfr"} and not (locked and track == "global"):
            raise ValidationError("Nieprawidłowa oś czasu")
        start_value = value("start", clock(existing["start_minute"]) if existing else None)
        end_value = value("end", clock(existing["end_minute"]) if existing else None)
        start = parse_clock(str(start_value))
        end = parse_clock(str(end_value), end=True)
        opening_start, opening_end = self.opening_range()
        if start >= end:
            raise ValidationError("Początek musi być wcześniejszy niż koniec")
        if start < opening_start or end > opening_end:
            raise ValidationError(
                f"Blok musi mieścić się w godzinach otwarcia ({clock(opening_start)}–{clock(opening_end)})"
            )
        title = value("title", "")
        notes = value("notes", "")
        width = value("width", 1) if locked and track != "global" else 1
        if type(width) is not int or width < 1 or (track != "global" and width > self.config["capacity"][track]):
            raise ValidationError("Szerokość musi mieścić się w pojemności osi")
        aircraft = "" if locked else value("aircraft_type", "")
        if not isinstance(aircraft, str) or not re.fullmatch(r"[a-zA-Z0-9]{0,6}", aircraft):
            raise ValidationError("A/C Type może zawierać do 6 liter lub cyfr")
        if not isinstance(title, str) or not title.strip():
            raise ValidationError("Podaj nazwę lub callsign")
        title = title.strip()
        legacy = existing is not None and existing["title"] == title and existing["locked"] == locked
        if not legacy:
            if locked and (len(title) > 10 or not all(c.isalnum() or c in " -" for c in title)):
                raise ValidationError("Nazwa do 10 znaków, użyj liter, cyfr, spacji lub myślnika")
            if not locked and not re.fullmatch(r"(?=.*[A-Za-z0-9])[A-Za-z0-9-]{1,10}", title):
                raise ValidationError("Callsign do 10 znaków, użyj liter A–Z, cyfr lub myślnika")
        if not isinstance(notes, str) or (len(notes) > 255 and (existing is None or existing["notes"] != notes)):
            raise ValidationError("Uwagi mogą zawierać do 255 znaków")
        if "color" in payload:
            color = str(payload["color"])
        elif existing is not None and existing["locked"] == locked:
            color = str(existing["color"])
        else:
            color = LOCK_COLOR if locked else self.default_block_color(track)
        if locked:
            color = LOCK_COLOR
        if not locked and color.lower() == LOCK_COLOR:
            raise ValidationError("Czerwony kolor jest zarezerwowany dla blokad")
        if color not in self.normal_colors() and color != LOCK_COLOR:
            raise ValidationError("Wybrany kolor nie jest dostępny w konfiguracji")
        return {
            "date": date_obj.isoformat(),
            "track": track,
            "start_minute": start,
            "end_minute": end,
            "title": title,
            "color": color,
            "locked": 1 if locked else 0,
            "notes": notes.strip(),
            "width": width,
            "aircraft_type": aircraft.upper(),
        }

    def _rows_for_date(self, connection: sqlite3.Connection, date_value: str) -> list[sqlite3.Row]:
        return list(connection.execute("SELECT * FROM blocks WHERE date = ? ORDER BY start_minute, id", (date_value,)))

    def _assert_no_conflict(self, connection: sqlite3.Connection, candidate: dict[str, Any], exclude_id: int | None) -> None:
        rows = self._rows_for_date(connection, candidate["date"])
        rows = [row for row in rows if row["id"] != exclude_id]
        overlapping = [
            row
            for row in rows
            if intervals_overlap(candidate["start_minute"], candidate["end_minute"], row["start_minute"], row["end_minute"])
        ]
        if candidate["track"] == "global":
            if overlapping:
                raise ValidationError("Blokada globalna nie może nakładać się na istniejący blok")
            return
        if any(row["track"] == "global" for row in overlapping):
            raise ValidationError("W tym czasie istnieje globalna blokada")
        same_track = [row for row in overlapping if row["track"] == candidate["track"]]
        capacity = int(self.config["capacity"][candidate["track"]])
        points: list[tuple[int, int]] = [(candidate["start_minute"], candidate["width"]), (candidate["end_minute"], -candidate["width"])]
        for row in same_track:
            points.extend(((max(candidate["start_minute"], row["start_minute"]), row["width"]),
                           (min(candidate["end_minute"], row["end_minute"]), -row["width"])))
        active = 0
        for _, delta in sorted(points):
            active += delta
            if active > capacity:
                raise ValidationError(f"Brak wolnego miejsca na osi {candidate['track'].upper()} (limit {capacity})")

    def _serialize(self, row: sqlite3.Row, lane: int = 0) -> dict[str, Any]:
        return {
            "id": row["id"],
            "date": row["date"],
            "track": row["track"],
            "start": clock(row["start_minute"]),
            "end": clock(row["end_minute"]),
            "title": row["title"],
            "color": row["color"],
            "locked": bool(row["locked"]),
            "notes": row["notes"],
            "lane": lane,
            "width": row["width"],
            "aircraft_type": row["aircraft_type"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_blocks(self, date_value: str) -> list[dict[str, Any]]:
        try:
            date_value = dt.date.fromisoformat(date_value).isoformat()
        except ValueError as exc:
            raise ValidationError("Nieprawidłowa data") from exc
        with self.transaction() as connection:
            rows = self._rows_for_date(connection, date_value)
        return self._assign_lanes(rows)

    def _assign_lanes(self, rows):
        # Prefer continuous rows. Fragmented space can still accommodate a
        # multi-place lock, so expose its actual rows to the renderer.
        ends = {track: [0] * limit for track, limit in self.config["capacity"].items()}
        result = []
        for row in rows:
            block = self._serialize(row)
            if row["track"] != "global":
                occupied = ends[row["track"]]
                free = [i for i, end in enumerate(occupied) if end <= row["start_minute"]]
                width = row["width"]
                while len(free) < width:
                    free.append(len(occupied))
                    occupied.append(0)
                lanes = free[:width]
                for i in range(len(free) - width + 1):
                    if free[i + width - 1] == free[i] + width - 1:
                        lanes = free[i:i + width]
                        break
                for lane in lanes:
                    occupied[lane] = row["end_minute"]
                block.update(lane=lanes[0], lanes=lanes)
            result.append(block)
        return result

    def create_block(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.transaction(write=True) as connection:
            candidate = self.normalize_block(payload)
            now = dt.datetime.now(dt.timezone.utc).isoformat()
            self._assert_no_conflict(connection, candidate, None)
            cursor = connection.execute(
                """INSERT INTO blocks(date, track, start_minute, end_minute, title, color, locked, notes, width, aircraft_type, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    candidate["date"], candidate["track"], candidate["start_minute"], candidate["end_minute"],
                    candidate["title"], candidate["color"], candidate["locked"], candidate["notes"],
                    candidate["width"], candidate["aircraft_type"], now, now,
                ),
            )
            block_id = cursor.lastrowid
            self.log_action(connection, "create", block_id, candidate["title"])
            rows = self._rows_for_date(connection, candidate["date"])
            return next(block for block in self._assign_lanes(rows) if block["id"] == block_id)

    def get_block_row(self, block_id: int) -> sqlite3.Row | None:
        with self.transaction() as connection:
            return connection.execute("SELECT * FROM blocks WHERE id = ?", (block_id,)).fetchone()

    def update_block(self, block_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        with self.transaction(write=True) as connection:
            existing = connection.execute("SELECT * FROM blocks WHERE id = ?", (block_id,)).fetchone()
            if existing is None:
                raise KeyError(block_id)
            if payload.get("updated_at", existing["updated_at"]) != existing["updated_at"]:
                raise ValidationError("Blok został zmieniony. Zamknij panel i otwórz go ponownie.")
            candidate = self.normalize_block(payload, existing)
            now = dt.datetime.now(dt.timezone.utc).isoformat()
            self._assert_no_conflict(connection, candidate, block_id)
            connection.execute(
                """UPDATE blocks SET date=?, track=?, start_minute=?, end_minute=?, title=?, color=?, locked=?, notes=?, width=?, aircraft_type=?, updated_at=?
                   WHERE id=?""",
                (
                    candidate["date"], candidate["track"], candidate["start_minute"], candidate["end_minute"],
                    candidate["title"], candidate["color"], candidate["locked"], candidate["notes"],
                    candidate["width"], candidate["aircraft_type"], now, block_id,
                ),
            )
            self.log_action(connection, "update", block_id, candidate["title"])
            rows = self._rows_for_date(connection, candidate["date"])
            return next(block for block in self._assign_lanes(rows) if block["id"] == block_id)

    def delete_block(self, block_id: int, version=None) -> None:
        with self.transaction(write=True) as connection:
            if version is not None:
                row = connection.execute("SELECT updated_at FROM blocks WHERE id=?", (block_id,)).fetchone()
                if row and row["updated_at"] != version:
                    raise ValidationError("Blok został zmieniony. Sprawdź go przed usunięciem.")
            cursor = connection.execute("DELETE FROM blocks WHERE id = ?", (block_id,))
            if cursor.rowcount == 0:
                raise KeyError(block_id)
            self.log_action(connection, "delete", block_id)

    def public_config(self) -> dict[str, Any]:
        return {
            "timezone": self.config["timezone"],
            "opening_hours": self.config["opening_hours"],
            "capacity": self.config["capacity"],
            "add_on_timeline_click": self.config["add_on_timeline_click"],
            "colors": self.normal_colors(),
            "lock_color": LOCK_COLOR,
            "default_colors": DEFAULT_TRACK_COLORS,
            "server": self.config["server"],
            "edit_pin_required": True,
        }

    def update_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.transaction(write=True) as connection:
            opening = payload.get("opening_hours", self.config["opening_hours"])
            capacity = payload.get("capacity", self.config["capacity"])
            add_on_timeline_click = payload.get("add_on_timeline_click", self.config["add_on_timeline_click"])
            if not isinstance(opening, dict) or not isinstance(capacity, dict) or type(add_on_timeline_click) is not bool:
                raise ValidationError("Nieprawidłowy format ustawień")
            start = parse_clock(str(opening.get("start")))
            end = parse_clock(str(opening.get("end")), end=True)
            if start >= end:
                raise ValidationError("Godzina otwarcia musi być wcześniejsza niż zamknięcia")
            try:
                if any(type(capacity[k]) is not int or not 1 <= capacity[k] <= 10 for k in ("ifr", "vfr")):
                    raise ValueError
            except (KeyError, TypeError, ValueError) as exc:
                raise ValidationError("Pojemność musi być liczbą od 1 do 10") from exc
            settings = {
                "opening_hours": {"start": clock(start), "end": clock(end)},
                "capacity": {"ifr": capacity["ifr"], "vfr": capacity["vfr"]},
                "add_on_timeline_click": add_on_timeline_click,
            }
            updated = dict(self.config, **settings)
            atomic_json_write(self.config_path, updated)
            self.config = updated
            self.log_action(connection, "config", details=json.dumps(settings))
        return self.public_config()


class TowerHandler(http.server.BaseHTTPRequestHandler):
    server_version = "Kociolek/1.0"

    @property
    def tower(self) -> TowerApp:
        return self.server.tower_app  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        self.tower.logger.info("%s - %s", self.address_string(), format % args)

    def send_json(self, payload: Any, status: int = 200, headers: dict[str, str] | None = None) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(encoded)

    def send_error_json(self, status: int, message: str) -> None:
        self.send_json({"error": message}, status)

    def read_json(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 100_000:
                raise ValidationError("Żądanie jest zbyt duże")
            body = self.rfile.read(length)
            value = json.loads(body.decode("utf-8")) if body else {}
            if not isinstance(value, dict):
                raise ValueError
            return value
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError("Nieprawidłowy JSON") from exc

    def session_cookie(self) -> str:
        cookies = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return cookies["tower_session"].value if "tower_session" in cookies else ""

    def login(self, supplied) -> str | None:
        pin = str(self.tower.config.get("edit_pin", ""))
        address = self.client_address[0]
        with self.tower.session_lock:
            now = time.monotonic()
            failures = self.tower.failed_logins
            for key in list(failures):
                failures[key] = [t for t in failures[key] if now - t < 60]
                if not failures[key]:
                    del failures[key]
            if len(failures.get(address, [])) >= 5:
                status, error = 429, "Zbyt wiele prób. Spróbuj ponownie za minutę."
            elif not pin or not secrets.compare_digest(str(supplied).encode(), pin.encode()):
                failures.setdefault(address, []).append(now)
                status, error = 401, "Nieprawidłowy PIN"
            else:
                failures.pop(address, None)
                token = secrets.token_urlsafe(32)
                sessions = self.tower.sessions
                for key in list(sessions):
                    if sessions[key] <= now:
                        del sessions[key]
                sessions.pop(self.session_cookie(), None)
                sessions[token] = now + 28800
                return token
        self.send_error_json(status, error)
        return None

    def authenticated(self) -> bool:
        with self.tower.session_lock:
            return self.tower.sessions.get(self.session_cookie(), 0) > time.monotonic()

    def require_auth(self) -> bool:
        if not self.authenticated():
            self.send_error_json(401, "Tryb edycji wymaga PIN-u")
            return False
        return True

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self.send_json({"status": "ok", "time": self.tower.utc_now().isoformat()})
            return
        if parsed.path == "/api/config":
            self.send_json(self.tower.public_config())
            return
        if parsed.path == "/api/blocks":
            date_value = parse_qs(parsed.query).get("date", [self.tower.utc_now().date().isoformat()])[0]
            try:
                self.send_json({"blocks": self.tower.list_blocks(date_value)})
            except ValidationError as exc:
                self.send_error_json(400, str(exc))
            return
        self.serve_static(parsed.path)

    def serve_static(self, path: str) -> None:
        relative = "index.html" if path in {"", "/"} else path.removeprefix("/")
        candidate = (STATIC_DIR / relative).resolve()
        if STATIC_DIR not in candidate.parents and candidate != STATIC_DIR:
            self.send_error(403)
            return
        if not candidate.is_file():
            self.send_error(404)
            return
        content_type = {
            ".html": "text/html; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".js": "text/javascript; charset=utf-8",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
            ".png": "image/png",
        }.get(candidate.suffix, "application/octet-stream")
        content = candidate.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            payload = self.read_json()
            if parsed.path == "/api/session":
                token = self.login(payload.get("pin"))
                if token:
                    self.send_json({"ok": True}, headers={
                        "Set-Cookie": f"tower_session={token}; HttpOnly; SameSite=Strict; Max-Age=28800"
                    })
                return
            if parsed.path == "/api/blocks":
                if not self.require_auth():
                    return
                self.send_json(self.tower.create_block(payload), 201)
                return
            self.send_error_json(404, "Nie znaleziono zasobu")
        except ValidationError as exc:
            self.send_error_json(400, str(exc))
        except Exception:
            self.tower.logger.exception("Błąd obsługi POST")
            self.send_error_json(500, "Wewnętrzny błąd serwera")

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        try:
            if not self.require_auth():
                return
            payload = self.read_json()
            if parsed.path == "/api/config":
                self.send_json(self.tower.update_config(payload))
                return
            if parsed.path.startswith("/api/blocks/"):
                block_id = int(parsed.path.rsplit("/", 1)[1])
                self.send_json(self.tower.update_block(block_id, payload))
                return
            self.send_error_json(404, "Nie znaleziono zasobu")
        except ValidationError as exc:
            self.send_error_json(400, str(exc))
        except (KeyError, ValueError):
            self.send_error_json(404, "Nie znaleziono bloku")
        except Exception:
            self.tower.logger.exception("Błąd obsługi PUT")
            self.send_error_json(500, "Wewnętrzny błąd serwera")

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/api/session":
            with self.tower.session_lock:
                self.tower.sessions.pop(self.session_cookie(), None)
            self.send_json({"ok": True}, headers={"Set-Cookie": "tower_session=; Max-Age=0; HttpOnly; SameSite=Strict"})
            return
        if not self.require_auth():
            return
        try:
            if parsed.path.startswith("/api/blocks/"):
                self.tower.delete_block(int(parsed.path.rsplit("/", 1)[1]), self.headers.get("If-Match"))
                self.send_json({"ok": True})
                return
            self.send_error_json(404, "Nie znaleziono zasobu")
        except ValidationError as exc:
            self.send_error_json(400, str(exc))
        except (KeyError, ValueError):
            self.send_error_json(404, "Nie znaleziono bloku")
        except Exception:
            self.tower.logger.exception("Błąd obsługi DELETE")
            self.send_error_json(500, "Wewnętrzny błąd serwera")


class ThreadingTowerServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], tower_app: TowerApp):
        super().__init__(address, TowerHandler)
        self.tower_app = tower_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Oś czasu Kociołka")
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--db", help="Opcjonalna ścieżka do bazy SQLite")
    args = parser.parse_args()
    app = TowerApp(args.config, args.db)
    host = args.host or app.config["server"]["host"]
    port = args.port or int(app.config["server"]["port"])
    server = ThreadingTowerServer((host, port), app)
    stop = threading.Event()
    backups = threading.Thread(target=app.backup_loop, args=(stop,), daemon=True)
    backups.start()
    app.logger.info("Serwer uruchomiony na http://%s:%s", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
        backups.join(timeout=5)


if __name__ == "__main__":
    main()
