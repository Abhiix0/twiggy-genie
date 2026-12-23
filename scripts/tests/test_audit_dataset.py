import csv
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.audit_dataset import SOURCE, audit


class AuditDatasetTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / SOURCE.name
        shutil.copytree(SOURCE, self.source)

    def change_dish(self, **fields):
        path = self.source / "dishes.json"
        rows = json.loads(path.read_text(encoding="utf-8"))
        rows[0].update(fields)
        path.write_text(json.dumps(rows), encoding="utf-8")

    def test_supplied_data(self):
        result = audit(self.source)
        self.assertEqual((result["restaurants"], result["dishes"], result["intents"]), (120, 3000, 40))
        self.assertEqual(result["spice_levels"], list(range(6)))
        self.assertEqual(len(result["untrusted_description_ids"]), 8)
        self.assertEqual(set(result["intent_anomalies"]), {"5", "6"})
        self.assertIsNone(result["archive_sha256"])

    def test_duplicate_id(self):
        self.change_dish(id="D0002")
        with self.assertRaisesRegex(ValueError, "duplicate ID"):
            audit(self.source)

    def test_unknown_restaurant(self):
        self.change_dish(restaurant_id="R121")
        with self.assertRaisesRegex(ValueError, "unknown restaurant reference"):
            audit(self.source)

    def test_parity_mismatch(self):
        path = self.source / "restaurants.csv"
        with path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        rows[1][1] = "Changed restaurant name"
        with path.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows(rows)
        with self.assertRaisesRegex(ValueError, "JSON/CSV mismatch"):
            audit(self.source)

    def test_archive_hash_mismatch(self):
        archive = self.source.parent / "other.zip"
        archive.write_bytes(b"wrong archive")
        with self.assertRaisesRegex(ValueError, "archive SHA-256 differs"):
            audit(self.source, archive)
