#!/usr/bin/env python3
"""Kociołek airport tower timeline server.

The application deliberately uses only Python's standard library and SQLite so it
can run on a Raspberry Pi without a JavaScript or Python package toolchain.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import http.cookies
import http.server
import json
import logging
import os
import secrets
import shutil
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
    "timezone": "Europe/Warsaw",
    "opening_hours": {"start": "06:00", "end": "22:00"},
    "capacity": {"ifr": 2, "vfr": 3},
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


def parse_clock(value: str) -> int:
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
            handler = logging.FileHandler(self.log_dir / "app.log", encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
            self.logger.addHandler(handler)
            self.logger.setLevel(logging.INFO)
        self.session_token = secrets.token_urlsafe(32)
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

    def initialize_database(self) -> None:
        with self.connect() as connection:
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

    def local_now(self) -> dt.datetime:
        # ZoneInfo is part of Python's standard library. If a minimal Pi image
        # lacks the zone database, local system time remains a safe fallback.
        try:
            from zoneinfo import ZoneInfo

            return dt.datetime.now(ZoneInfo(self.config.get("timezone", "Europe/Warsaw")))
        except Exception:  # pragma: no cover - only for minimal system images
            return dt.datetime.now().astimezone()

    def log_action(self, action: str, block_id: int | None = None, details: str = "") -> None:
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO audit_log(created_at, action, block_id, details) VALUES (?, ?, ?, ?)",
                (now, action, block_id, details),
            )
        self.logger.info("%s block=%s %s", action, block_id or "-", details)

    def maybe_backup(self, force: bool = False) -> None:
        with self._backup_lock:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            today = self.local_now().date().isoformat()
            daily = self.backup_dir / f"tower-{today}.db"
            if force or not daily.exists():
                temporary = daily.with_suffix(".db.tmp")
                source = self.connect()
                destination = sqlite3.connect(temporary)
                try:
                    source.backup(destination)
                    destination.close()
                    source.close()
                    temporary.replace(daily)
                    self.logger.info("Utworzono kopię %s", daily)
                finally:
                    try:
                        source.close()
                    except Exception:
                        pass
                    try:
                        destination.close()
                    except Exception:
                        pass
            cutoff = self.local_now().date() - dt.timedelta(days=int(self.config.get("backup_retention_days", 30)))
            for path in self.backup_dir.glob("tower-*.db"):
                try:
                    backup_date = dt.date.fromisoformat(path.stem.removeprefix("tower-"))
                except ValueError:
                    continue
                if backup_date < cutoff:
                    path.unlink(missing_ok=True)

    def opening_range(self) -> tuple[int, int]:
        start = parse_clock(self.config["opening_hours"]["start"])
        end = parse_clock(self.config["opening_hours"]["end"])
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
            if existing is not None:
                return existing[name]
            return default

        date_value = value("date")
        try:
            date_obj = dt.date.fromisoformat(str(date_value))
        except (TypeError, ValueError) as exc:
            raise ValidationError("Data musi mieć format YYYY-MM-DD") from exc
        track = str(value("track", "ifr")).lower()
        locked = bool(value("locked", False))
        if locked:
            track = "global"
        if track not in {"ifr", "vfr", "global"}:
            raise ValidationError("Nieprawidłowa oś czasu")
        start_value = value("start", clock(existing["start_minute"]) if existing else None)
        end_value = value("end", clock(existing["end_minute"]) if existing else None)
        start = parse_clock(str(start_value))
        end = parse_clock(str(end_value))
        opening_start, opening_end = self.opening_range()
        if start >= end:
            raise ValidationError("Początek musi być wcześniejszy niż koniec")
        if start < opening_start or end > opening_end:
            raise ValidationError(
                f"Blok musi mieścić się w godzinach otwarcia ({clock(opening_start)}–{clock(opening_end)})"
            )
        title = str(value("title", "")).strip()
        if not title:
            raise ValidationError("Numer lotu lub opis bloku jest wymagany")
        if "color" in payload:
            color = str(payload["color"])
        elif existing is not None:
            color = str(existing["color"])
        else:
            color = LOCK_COLOR if locked else self.default_block_color(track)
        if locked:
            color = LOCK_COLOR
        if not locked and color.lower() == LOCK_COLOR:
            raise ValidationError("Czerwony kolor jest zarezerwowany dla blokad globalnych")
        if color not in self.normal_colors() and color != LOCK_COLOR:
            raise ValidationError("Wybrany kolor nie jest dostępny w konfiguracji")
        notes = str(value("notes", "") or "").strip()
        return {
            "date": date_obj.isoformat(),
            "track": track,
            "start_minute": start,
            "end_minute": end,
            "title": title[:120],
            "color": color,
            "locked": 1 if locked else 0,
            "notes": notes[:500],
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
        points: list[tuple[int, int]] = [(candidate["start_minute"], 1), (candidate["end_minute"], -1)]
        for row in same_track:
            points.extend(((row["start_minute"], 1), (row["end_minute"], -1)))
        active = 0
        for _, delta in sorted(points, key=lambda point: (point[0], 0 if point[1] == -1 else 1)):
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
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_blocks(self, date_value: str) -> list[dict[str, Any]]:
        try:
            dt.date.fromisoformat(date_value)
        except ValueError as exc:
            raise ValidationError("Nieprawidłowa data") from exc
        with self.connect() as connection:
            rows = self._rows_for_date(connection, date_value)
        lanes: dict[str, list[tuple[int, int, int]]] = {"ifr": [], "vfr": []}
        result: list[dict[str, Any]] = []
        for row in rows:
            if row["track"] == "global":
                result.append(self._serialize(row, 0))
                continue
            occupied = lanes[row["track"]]
            lane = 0
            # A lane is reusable only when no existing block in that lane overlaps.
            while any(
                existing_lane == lane
                and intervals_overlap(row["start_minute"], row["end_minute"], start, end)
                for start, end, existing_lane in [(s, e, l) for s, e, l in occupied]
            ):
                lane += 1
            occupied.append((row["start_minute"], row["end_minute"], lane))
            result.append(self._serialize(row, lane))
        return result

    def create_block(self, payload: dict[str, Any]) -> dict[str, Any]:
        candidate = self.normalize_block(payload)
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        with self.connect() as connection:
            self._assert_no_conflict(connection, candidate, None)
            cursor = connection.execute(
                """INSERT INTO blocks(date, track, start_minute, end_minute, title, color, locked, notes, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    candidate["date"], candidate["track"], candidate["start_minute"], candidate["end_minute"],
                    candidate["title"], candidate["color"], candidate["locked"], candidate["notes"], now, now,
                ),
            )
            block_id = cursor.lastrowid
        self.log_action("create", block_id, candidate["title"])
        return next(block for block in self.list_blocks(candidate["date"]) if block["id"] == block_id)

    def get_block_row(self, block_id: int) -> sqlite3.Row | None:
        with self.connect() as connection:
            return connection.execute("SELECT * FROM blocks WHERE id = ?", (block_id,)).fetchone()

    def update_block(self, block_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        existing = self.get_block_row(block_id)
        if existing is None:
            raise KeyError(block_id)
        candidate = self.normalize_block(payload, existing)
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        with self.connect() as connection:
            self._assert_no_conflict(connection, candidate, block_id)
            connection.execute(
                """UPDATE blocks SET date=?, track=?, start_minute=?, end_minute=?, title=?, color=?, locked=?, notes=?, updated_at=?
                   WHERE id=?""",
                (
                    candidate["date"], candidate["track"], candidate["start_minute"], candidate["end_minute"],
                    candidate["title"], candidate["color"], candidate["locked"], candidate["notes"], now, block_id,
                ),
            )
        self.log_action("update", block_id, candidate["title"])
        return next(block for block in self.list_blocks(candidate["date"]) if block["id"] == block_id)

    def delete_block(self, block_id: int) -> None:
        with self.connect() as connection:
            cursor = connection.execute("DELETE FROM blocks WHERE id = ?", (block_id,))
        if cursor.rowcount == 0:
            raise KeyError(block_id)
        self.log_action("delete", block_id)

    def public_config(self) -> dict[str, Any]:
        return {
            "timezone": self.config["timezone"],
            "opening_hours": self.config["opening_hours"],
            "capacity": self.config["capacity"],
            "colors": self.normal_colors(),
            "lock_color": LOCK_COLOR,
            "default_colors": DEFAULT_TRACK_COLORS,
            "server": self.config["server"],
            "edit_pin_required": True,
        }

    def update_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        opening = payload.get("opening_hours", self.config["opening_hours"])
        capacity = payload.get("capacity", self.config["capacity"])
        start = parse_clock(str(opening.get("start")))
        end = parse_clock(str(opening.get("end")))
        if start >= end:
            raise ValidationError("Godzina otwarcia musi być wcześniejsza niż zamknięcia")
        try:
            if not (1 <= int(capacity["ifr"]) <= 10 and 1 <= int(capacity["vfr"]) <= 10):
                raise ValueError
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationError("Pojemność musi być liczbą od 1 do 10") from exc
        self.config["opening_hours"] = {"start": clock(start), "end": clock(end)}
        self.config["capacity"] = {"ifr": int(capacity["ifr"]), "vfr": int(capacity["vfr"])}
        atomic_json_write(self.config_path, self.config)
        self.log_action("config", details=json.dumps({"opening_hours": self.config["opening_hours"], "capacity": self.config["capacity"]}))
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
            if length > 100_000:
                raise ValidationError("Żądanie jest zbyt duże")
            body = self.rfile.read(length)
            value = json.loads(body.decode("utf-8")) if body else {}
            if not isinstance(value, dict):
                raise ValueError
            return value
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError("Nieprawidłowy JSON") from exc

    def authenticated(self) -> bool:
        cookies = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
        return cookies.get("tower_session") is not None and cookies["tower_session"].value == self.tower.session_token

    def require_auth(self) -> bool:
        if not self.authenticated():
            self.send_error_json(401, "Tryb edycji wymaga PIN-u")
            return False
        return True

    def do_GET(self) -> None:
        self.tower.maybe_backup()
        parsed = urlparse(self.path)
        if parsed.path == "/api/health":
            self.send_json({"status": "ok", "time": self.tower.local_now().isoformat()})
            return
        if parsed.path == "/api/config":
            self.send_json(self.tower.public_config())
            return
        if parsed.path == "/api/blocks":
            date_value = parse_qs(parsed.query).get("date", [self.tower.local_now().date().isoformat()])[0]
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
        content_type = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8"}.get(candidate.suffix, "application/octet-stream")
        content = candidate.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_POST(self) -> None:
        self.tower.maybe_backup()
        parsed = urlparse(self.path)
        try:
            payload = self.read_json()
            if parsed.path == "/api/session":
                if secrets.compare_digest(str(payload.get("pin", "")), str(self.tower.config.get("edit_pin", ""))):
                    self.send_json({"ok": True}, headers={"Set-Cookie": f"tower_session={self.tower.session_token}; HttpOnly; SameSite=Strict; Max-Age=28800"})
                else:
                    self.send_error_json(401, "Nieprawidłowy PIN")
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
        self.tower.maybe_backup()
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
        self.tower.maybe_backup()
        parsed = urlparse(self.path)
        if parsed.path == "/api/session":
            self.send_json({"ok": True}, headers={"Set-Cookie": "tower_session=; Max-Age=0; HttpOnly; SameSite=Strict"})
            return
        if not self.require_auth():
            return
        try:
            if parsed.path.startswith("/api/blocks/"):
                self.tower.delete_block(int(parsed.path.rsplit("/", 1)[1]))
                self.send_json({"ok": True})
                return
            self.send_error_json(404, "Nie znaleziono zasobu")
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
    app.logger.info("Serwer uruchomiony na http://%s:%s", host, port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
