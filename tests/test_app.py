import sqlite3
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json
import tempfile
import unittest
from pathlib import Path

from app import TowerApp, ValidationError


class TowerAppTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        config = root / "config.json"
        config.write_text(json.dumps({
            "data_dir": str(root / "data"),
            "backup_dir": str(root / "backups"),
            "log_dir": str(root / "logs"),
            "edit_pin": "9999",
        }), encoding="utf-8")
        self.app = TowerApp(config, root / "data" / "test.db")

    def tearDown(self):
        self.temp.cleanup()

    def block(self, **overrides):
        payload = {
            "date": "2026-08-18",
            "track": "ifr",
            "start": "08:00",
            "end": "09:00",
            "title": "SP-ABC",
            "color": "#2563eb",
        }
        payload.update(overrides)
        return payload

    def test_ifr_capacity_is_independent_from_vfr(self):
        self.app.create_block(self.block(title="IFR-1"))
        self.app.create_block(self.block(title="IFR-2"))
        self.app.create_block(self.block(track="vfr", title="VFR-1", color="#059669"))
        with self.assertRaisesRegex(ValidationError, "Brak wolnego miejsca"):
            self.app.create_block(self.block(title="IFR-3"))
        self.assertEqual(len(self.app.list_blocks("2026-08-18")), 3)

    def test_half_open_intervals_allow_adjacent_blocks(self):
        self.app.create_block(self.block(title="FIRST"))
        created = self.app.create_block(self.block(start="09:00", end="10:00", title="SECOND"))
        self.assertEqual(created["start"], "09:00")

    def test_track_defaults_and_lock_color_are_enforced(self):
        ifr_payload = self.block()
        ifr_payload.pop("color")
        ifr = self.app.create_block(ifr_payload)
        vfr_payload = self.block(track="vfr", title="VFR")
        vfr_payload.pop("color")
        vfr = self.app.create_block(vfr_payload)
        self.assertEqual(ifr["color"], "#2563eb")
        self.assertEqual(vfr["color"], "#059669")
        with self.assertRaisesRegex(ValidationError, "zarezerwowany"):
            self.app.create_block(self.block(start="10:00", end="11:00", color="#dc2626"))
        lock = self.app.create_block(self.block(locked=True, start="12:00", end="13:00", color="#2563eb"))
        self.assertEqual(lock["color"], "#dc2626")
        self.assertNotIn("#dc2626", self.app.public_config()["colors"])

    def test_global_lock_blocks_both_tracks(self):
        self.app.create_block(self.block(track="vfr", title="VFR", color="#059669"))
        with self.assertRaisesRegex(ValidationError, "globalna"):
            self.app.create_block(self.block(locked=True, title="PAS CLOSED", color="#2563eb"))
        self.app.delete_block(1)
        lock = self.app.create_block(self.block(locked=True, title="PRACE", color="#2563eb"))
        with self.assertRaisesRegex(ValidationError, "globalna"):
            self.app.create_block(self.block(track="ifr", title="IFR", color="#2563eb"))
        self.assertEqual(lock["track"], "global")

    def test_hours_and_quarter_hour_are_validated(self):
        with self.assertRaisesRegex(ValidationError, "krokach 15"):
            self.app.create_block(self.block(start="08:10"))
        with self.assertRaisesRegex(ValidationError, "godzinach otwarcia"):
            self.app.create_block(self.block(start="05:00", end="06:00"))

    def test_crud_and_lane_assignment(self):
        first = self.app.create_block(self.block(title="ONE"))
        second = self.app.create_block(self.block(title="TWO"))
        self.assertEqual(first["lane"], 0)
        self.assertEqual(second["lane"], 1)
        updated = self.app.update_block(second["id"], {"title": "TWO-NEW", "start": "09:00", "end": "10:00"})
        self.assertEqual(updated["title"], "TWO-NEW")
        self.app.delete_block(first["id"])
        self.assertEqual(len(self.app.list_blocks("2026-08-18")), 1)

    def test_concurrent_bookings_respect_capacity(self):
        ready = Barrier(8)

        def reserve(number):
            ready.wait(timeout=5)
            try:
                return self.app.create_block(self.block(title=str(number)))["lane"]
            except ValidationError as error:
                self.assertIn("Brak wolnego miejsca", str(error))
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            lanes = list(pool.map(reserve, range(8)))
        self.assertEqual(sorted(lane for lane in lanes if lane is not None), [0, 1])
        with self.app.transaction() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0], 2)

    def test_partial_update_preserves_times(self):
        item = self.app.create_block(self.block())
        updated = self.app.update_block(item["id"], {"notes": "Zmiana"})
        self.assertEqual((updated["start"], updated["end"]), ("08:00", "09:00"))

    def test_invalid_inputs(self):
        for changes in ({"locked": "false"}, {"track": "global"}, {"title": None}, {"notes": "a" * 501}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.app.create_block(self.block(**changes))
        for changes in ({"opening_hours": None}, {"capacity": {"ifr": 1.5, "vfr": 2}}):
            with self.assertRaises(ValidationError):
                self.app.update_config(changes)

    def test_vfr_limit_and_adjacent_at_full_capacity(self):
        for _ in range(3):
            self.app.create_block(self.block(track="vfr"))
        with self.assertRaises(ValidationError):
            self.app.create_block(self.block(track="vfr"))
        self.app.create_block(self.block(track="vfr", start="09:00", end="09:15"))

    def test_partial_lock_uses_only_selected_places(self):
        lock = self.app.create_block(self.block(track="vfr", locked=True, width=2))
        self.assertEqual(lock["lanes"], [0, 1])
        self.assertEqual(lock["color"], "#dc2626")
        self.assertEqual(self.app.create_block(self.block(track="vfr"))["lane"], 2)
        self.app.create_block(self.block())
        with self.assertRaisesRegex(ValidationError, "Brak wolnego"):
            self.app.create_block(self.block(track="vfr"))
        with self.assertRaisesRegex(ValidationError, "Brak wolnego"):
            self.app.update_block(lock["id"], {"width": 3})
        self.app.create_block(self.block(track="vfr", locked=True, width=3, start="09:00", end="10:00"))

    def test_fragmented_lock_stays_inside_track(self):
        self.app.create_block(self.block(track="vfr", end="08:30"))
        self.app.create_block(self.block(track="vfr"))
        lock = self.app.create_block(self.block(track="vfr", locked=True, width=2, start="08:30"))
        self.assertEqual(lock["lanes"], [0, 2])

    def test_zulu_and_last_quarter(self):
        self.assertEqual(self.app.public_config()["timezone"], "UTC")
        self.app.update_config({"opening_hours": {"start": "00:00", "end": "24:00"}})
        flight = self.app.create_block(self.block(start="23:45", end="24:00", aircraft_type="c172"))
        self.assertEqual(flight["aircraft_type"], "C172")
        self.assertEqual(flight["end"], "24:00")
        with self.assertRaises(ValidationError):
            self.app.create_block(self.block(start="24:00"))

    def test_draft_limits(self):
        for changes in ({"title": "01234567890"}, {"title": "ABC!"}, {"notes": "x"*256},
                        {"aircraft_type": "B-737"}, {"aircraft_type": "1234567"},
                        {"locked": True, "width": 0}, {"locked": True, "width": 3},
                        {"locked": True, "width": 1.5}):
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.app.create_block(self.block(**changes))

    def test_stale_edit_and_delete(self):
        flight = self.app.create_block(self.block())
        self.app.update_block(flight["id"], {"title": "SP-NEW"})
        with self.assertRaises(ValidationError):
            self.app.update_block(flight["id"], flight)
        with self.assertRaises(ValidationError):
            self.app.delete_block(flight["id"], flight["updated_at"])

    def test_legacy_migration_splits_midnight_once(self):
        path = self.app.db_path.with_name("old.db")
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TABLE blocks(id INTEGER PRIMARY KEY, date, track, start_minute,
                    end_minute, title, color, locked, notes, created_at, updated_at);
                INSERT INTO blocks VALUES(1,'2026-07-10','ifr',60,180,'SP-ABC',
                    '#2563eb',0,'','','');
            """)
        config = self.app.config_path
        config.write_text(json.dumps(dict(self.app.config, timezone="Europe/Warsaw")))
        for _ in range(2):
            app = TowerApp(config, path)
            first, = app.list_blocks("2026-07-09")
            second, = app.list_blocks("2026-07-10")
            self.assertEqual((first["start"], first["end"]), ("23:00", "24:00"))
            self.assertEqual((second["start"], second["end"]), ("00:00", "01:00"))
        self.assertEqual(len(list(app.backup_dir.glob("before-utc-*.db"))), 1)

    def test_config_update_and_backup(self):
        updated = self.app.update_config({"opening_hours": {"start": "07:00", "end": "20:00"}, "capacity": {"ifr": 1, "vfr": 4}})
        self.assertEqual(updated["capacity"], {"ifr": 1, "vfr": 4})
        self.app.maybe_backup(force=True)
        self.assertTrue(list((Path(self.temp.name) / "backups").glob("tower-*.db")))

    def test_timeline_click_is_disabled_for_existing_config(self):
        # setUp supplies an older config without the newly introduced option.
        self.assertIs(self.app.public_config()["add_on_timeline_click"], False)

    def test_timeline_click_setting_survives_reload_and_partial_update(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                result = self.app.update_config({"add_on_timeline_click": enabled})
                self.assertIs(result["add_on_timeline_click"], enabled)
                stored = json.loads(self.app.config_path.read_text(encoding="utf-8"))
                self.assertIs(stored["add_on_timeline_click"], enabled)
                restarted = TowerApp(self.app.config_path, self.app.db_path)
                self.assertIs(restarted.public_config()["add_on_timeline_click"], enabled)
                result = restarted.update_config({"capacity": {"ifr": 2, "vfr": 4}})
                self.assertIs(result["add_on_timeline_click"], enabled)
                self.app = restarted

    def test_invalid_timeline_click_setting_does_not_change_config_or_audit(self):
        self.app.update_config({"add_on_timeline_click": True})
        before = self.app.config_path.read_bytes()
        with self.app.transaction() as connection:
            audit_count = connection.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
        for value in (None, 0, 1, "false", "true", [], {}):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                self.app.update_config({"add_on_timeline_click": value})
            self.assertEqual(self.app.config_path.read_bytes(), before)
            self.assertIs(self.app.public_config()["add_on_timeline_click"], True)
        with self.app.transaction() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0], audit_count)

    def test_timeline_click_setting_keeps_blocks_and_server_conflict_validation(self):
        first = self.app.create_block(self.block(title="ONE"))
        second = self.app.create_block(self.block(title="TWO"))
        before = self.app.list_blocks(first["date"])
        for enabled in (True, False):
            with self.subTest(enabled=enabled):
                self.app.update_config({"add_on_timeline_click": enabled})
                self.assertEqual(self.app.list_blocks(first["date"]), before)
                with self.assertRaisesRegex(ValidationError, "Brak wolnego miejsca"):
                    self.app.create_block(self.block(title="THREE"))
        self.assertNotEqual(first["id"], second["id"])


if __name__ == "__main__":
    unittest.main()
