import datetime as dt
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
            self.app.create_block(self.block(locked=True, title="PAS ZAMKNIĘTY", color="#2563eb"))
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
        updated = self.app.update_block(second["id"], {"title": "TWO UPDATED", "start": "09:00", "end": "10:00"})
        self.assertEqual(updated["title"], "TWO UPDATED")
        self.app.delete_block(first["id"])
        self.assertEqual(len(self.app.list_blocks("2026-08-18")), 1)

    def test_config_update_and_backup(self):
        updated = self.app.update_config({"opening_hours": {"start": "07:00", "end": "20:00"}, "capacity": {"ifr": 1, "vfr": 4}})
        self.assertEqual(updated["capacity"], {"ifr": 1, "vfr": 4})
        self.app.maybe_backup(force=True)
        self.assertTrue(list((Path(self.temp.name) / "backups").glob("tower-*.db")))


if __name__ == "__main__":
    unittest.main()
