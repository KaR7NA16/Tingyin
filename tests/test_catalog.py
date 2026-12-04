import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from watermark.catalog import (
    Catalog,
    CatalogCorrupt,
    ConfirmationRequired,
    DuplicateMessage,
    InvalidChange,
    InvalidRecord,
    VersionConflict,
)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "catalog.json"
        self.catalog = Catalog(self.path)

    def tearDown(self):
        self.temporary.cleanup()

    def test_create_writes_schema_envelope_and_record_version(self):
        record = self._create("2026-12-04T00:00:00+08:00")

        self.assertRegex(record["message"], r"^[0-9a-f]{32}$")
        self.assertEqual(record["version"], 1)
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema"], 1)
        self.assertEqual(stored["records"][record["message"]]["version"], 1)
        self.assertEqual(stored["records"][record["message"]]["artist"], "原艺术家")

    def test_same_fields_receive_different_messages(self):
        first = self._create("2026-12-04T00:00:00+08:00")
        second = self._create("2026-12-04T00:00:01+08:00")

        self.assertNotEqual(first["message"], second["message"])
        self.assertEqual(first["artist"], second["artist"])

    def test_metadata_save_needs_no_confirmation_and_increments_version(self):
        record = self._create("2026-12-04T00:00:00+08:00")

        saved = self.catalog.save(
            record["message"],
            {"artist": "改后", "embedded_at": "2026-12-04T00:00:00.987+08:00"},
            version=1,
        )

        self.assertEqual(saved["message"], record["message"])
        self.assertEqual(saved["artist"], "改后")
        self.assertEqual(saved["embedded_at"], "2026-12-04T00:00:00+08:00")
        self.assertEqual(saved["version"], 2)

    def test_save_rejects_identity_fields_and_unknown_fields(self):
        record = self._create("2026-12-04T00:00:00+08:00")

        with self.assertRaises(InvalidChange):
            self.catalog.save(record["message"], {"key_id": "other"}, 1)
        with self.assertRaises(InvalidChange):
            self.catalog.save(record["message"], {"unknown": "x"}, 1)
        with self.assertRaises(InvalidChange):
            self.catalog.save(record["message"], {}, 1)
        self.assertEqual(self.catalog.get(record["message"])["version"], 1)

    def test_version_conflict_returns_current_record(self):
        record = self._create("2026-12-04T00:00:00+08:00")
        self.catalog.save(record["message"], {"artist": "第一次"}, 1)

        with self.assertRaises(VersionConflict) as caught:
            self.catalog.save(record["message"], {"artist": "第二次"}, 1)

        self.assertEqual(caught.exception.current["message"], record["message"])
        self.assertEqual(caught.exception.current["artist"], "第一次")
        self.assertEqual(caught.exception.current["version"], 2)

    def test_rebind_requires_confirmation_and_changes_both_identities(self):
        first = self._create("2026-12-04T00:00:00+08:00")
        new_message = "ab" * 16

        with self.assertRaises(ConfirmationRequired):
            self.catalog.rebind(
                first["message"],
                version=1,
                new_message=new_message,
                confirmed=False,
            )

        rebound = self.catalog.rebind(
            first["message"],
            version=1,
            new_message=new_message,
            new_key_id="other",
            confirmed=True,
        )

        self.assertEqual(rebound["message"], new_message)
        self.assertEqual(rebound["key_id"], "other")
        self.assertEqual(rebound["version"], 2)
        self.assertIsNone(self.catalog.get(first["message"]))
        self.assertEqual(self.catalog.get(new_message)["version"], 2)

    def test_rebind_rejects_duplicate_message_and_empty_change(self):
        first = self._create("2026-12-04T00:00:00+08:00")
        second = self._create("2026-12-04T00:00:01+08:00", artist="另一位")

        with self.assertRaises(DuplicateMessage):
            self.catalog.rebind(
                first["message"],
                version=1,
                new_message=second["message"],
                confirmed=True,
            )
        with self.assertRaises(InvalidChange):
            self.catalog.rebind(
                first["message"],
                version=1,
                new_message=first["message"],
                confirmed=True,
            )

    def test_legacy_flat_catalog_is_read_without_rewriting(self):
        message = "12" * 16
        legacy = {
            message: {
                "artist": "旧艺术家",
                "title": "旧曲",
                "user": "旧用户",
                "key_id": "studio",
                "embedded_at": "2026-12-04T00:00:00+08:00",
                "source": "in.wav",
            }
        }
        original = json.dumps(legacy, ensure_ascii=False, indent=2)
        self.path.write_text(original, encoding="utf-8")

        record = self.catalog.get(message)

        self.assertEqual(record["version"], 1)
        self.assertEqual(record["output"], "")
        self.assertEqual(self.path.read_text(encoding="utf-8"), original)

    def test_legacy_format_is_upgraded_on_next_write(self):
        message = "34" * 16
        self.path.write_text(
            json.dumps({
                message: {
                    "artist": "旧艺术家",
                    "title": "旧曲",
                    "user": "旧用户",
                    "key_id": "studio",
                    "embedded_at": "2026-12-04T00:00:00+08:00",
                    "source": "in.wav",
                    "output": "",
                }
            }, ensure_ascii=False),
            encoding="utf-8",
        )

        self.catalog.save(message, {"title": "新曲"}, version=1)

        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(stored["schema"], 1)
        self.assertEqual(stored["records"][message]["version"], 2)

    def test_corrupt_and_unsupported_catalogs_raise_without_auto_fix(self):
        bad = "{not json"
        self.path.write_text(bad, encoding="utf-8")
        with self.assertRaises(CatalogCorrupt):
            self.catalog.list_records()
        self.assertEqual(self.path.read_text(encoding="utf-8"), bad)

        self.path.write_text(
            json.dumps({"schema": 2, "records": {}}),
            encoding="utf-8",
        )
        with self.assertRaises(CatalogCorrupt):
            self.catalog.list_records()

    def test_search_matches_names_and_paginates(self):
        first = self._create("2026-12-04T00:00:00+08:00", artist="Alpha")
        second = self._create("2026-12-04T00:00:01+08:00", artist="Beta")
        third = self._create("2026-12-04T00:00:02+08:00", artist="alpha two")

        result = self.catalog.search("ALPHA", limit=1, offset=0)
        next_page = self.catalog.search("ALPHA", limit=1, offset=1)

        self.assertFalse(result["exact"])
        self.assertEqual(result["total"], 2)
        self.assertEqual(len(result["records"]), 1)
        self.assertEqual(len(next_page["records"]), 1)
        self.assertNotEqual(
            result["records"][0]["message"],
            next_page["records"][0]["message"],
        )
        self.assertIn(first["message"], {result["records"][0]["message"], next_page["records"][0]["message"]})
        self.assertIn(third["message"], {result["records"][0]["message"], next_page["records"][0]["message"]})
        self.assertNotIn(second["message"], {result["records"][0]["message"], next_page["records"][0]["message"]})

    def test_exact_message_search_is_normalized_and_exclusive(self):
        record = self._create("2026-12-04T00:00:00+08:00")

        result = self.catalog.search(record["message"].upper(), limit=20, offset=0)

        self.assertTrue(result["exact"])
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["records"][0]["message"], record["message"])

    def test_newer_records_sort_first_and_message_breaks_ties(self):
        older = self._create("2026-12-04T00:00:00+08:00")
        first = self._create("2026-12-04T00:00:02+08:00", artist="同时间 A")
        second = self._create("2026-12-04T00:00:02+08:00", artist="同时间 B")

        messages = [row["message"] for row in self.catalog.list_records()]

        self.assertEqual(messages[-1], older["message"])
        self.assertEqual(messages[:2], sorted([first["message"], second["message"]]))

    def test_key_id_rejects_path_components_on_write(self):
        with self.assertRaises(InvalidRecord):
            self.catalog.create(
                artist="",
                title="",
                user="",
                key_id="../escape",
                source="in.wav",
                embedded_at="2026-12-04T00:00:00+08:00",
            )

    def test_write_leaves_no_temporary_file(self):
        self._create("2026-12-04T00:00:00+08:00")

        temporary_files = list(self.path.parent.glob("*.tmp"))

        self.assertEqual(temporary_files, [])

    def _create(self, embedded_at, artist="原艺术家"):
        return self.catalog.create(
            artist=artist,
            title="曲",
            user="用户",
            key_id="studio",
            source="in.wav",
            embedded_at=embedded_at,
        )


if __name__ == "__main__":
    unittest.main()
