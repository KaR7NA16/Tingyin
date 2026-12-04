import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from watermark.catalog import Catalog
from watermark.engine import OutputExists, WatermarkEngine
from watermark.keys import AudiowmarkFailed, KeyStore

FAKE = Path(__file__).with_name("fake_audiowmark.py")
MISS = "ffffffffffffffffffffffffffffffff"


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.log = root / "calls.log"
        self.get_json = root / "get.json"
        os.environ["AUDIOWMARK_LOG"] = str(self.log)
        os.environ["AUDIOWMARK_GET_JSON"] = str(self.get_json)
        os.environ.pop("AUDIOWMARK_FAIL", None)
        self.catalog = Catalog(root / "catalog.json")
        self.keys = KeyStore(root / "keys", self.command())
        self.engine = WatermarkEngine(self.command(), self.catalog, self.keys)
        self.source = root / "in.wav"
        self.source.write_text("in", encoding="utf-8")
        self.output = root / "out.wav"

    def tearDown(self):
        os.environ.pop("AUDIOWMARK_FAIL", None)
        self.temporary.cleanup()

    def test_missing_program_is_reported(self):
        missing = KeyStore(Path(self.temporary.name) / "other-keys", [str(Path(self.temporary.name) / "missing.exe")])

        with self.assertRaises(AudiowmarkFailed) as caught:
            missing.generate("studio")

        self.assertIn("找不到 audiowmark", str(caught.exception))

    def test_generate_key_writes_named_file(self):
        created = self.keys.generate("studio")

        self.assertEqual(created["key_id"], "studio")
        self.assertTrue(self.keys.path_for("studio").is_file())
        self.assertEqual(self.calls()[0][:3], ["gen-key", "--name", "studio"])

    def test_generate_key_stages_in_work_dir(self):
        work_dir = Path(self.temporary.name) / "output"
        keys = KeyStore(
            Path(self.temporary.name) / "staged-keys",
            self.command(),
            work_dir=work_dir,
        )

        created = keys.generate("staged")

        self.assertFalse(Path(created["path"]).parent == work_dir)
        self.assertTrue(keys.path_for("staged").is_file())
        staged_path = Path(self.calls()[0][3])
        self.assertEqual(staged_path.parent, work_dir)
        self.assertFalse(staged_path.exists())

    def test_embed_uses_strength_10_and_stores_message(self):
        self.keys.generate("studio")

        record = self.engine.embed(
            str(self.source),
            str(self.output),
            "甲",
            "曲",
            "用户",
            "studio",
        )

        add = self.calls()[-1]
        self.assertEqual(add[add.index("--strength") + 1], "10")
        self.assertEqual(add[add.index("--key") + 1], str(self.keys.path_for("studio")))
        self.assertIn(record["message"], add)
        self.assertEqual(self.catalog.get(record["message"])["artist"], "甲")
        self.assertTrue(self.output.is_file())


    def test_embed_blank_output_uses_library_dir(self):
        library = Path(self.temporary.name) / "output"
        self.engine.library_dir = library
        self.keys.generate("studio")

        record = self.engine.embed(
            str(self.source),
            "",
            "甲",
            "曲",
            "用户",
            "studio",
        )

        dest = Path(record["output"])
        self.assertEqual(dest.parent, library)
        self.assertTrue(dest.is_file())
        self.assertEqual(dest.suffix, ".wav")
        self.assertEqual(self.catalog.get(record["message"])["output"], str(dest))

    def test_embed_refuses_existing_output_without_calling_add(self):
        self.keys.generate("studio")
        self.output.write_text("already", encoding="utf-8")

        with self.assertRaises(OutputExists):
            self.engine.embed(str(self.source), str(self.output), "甲", "曲", "用户", "studio")

        self.assertNotIn("add", [call[0] for call in self.calls()])

    def test_embed_returns_audiowmark_error_and_skips_catalog(self):
        self.keys.generate("studio")
        os.environ["AUDIOWMARK_FAIL"] = "1"

        with self.assertRaises(AudiowmarkFailed) as caught:
            self.engine.embed(str(self.source), str(self.output), "甲", "曲", "用户", "studio")

        self.assertIn("unsupported format", str(caught.exception))
        self.assertEqual(self.catalog.list_records(), [])

    def test_detect_keeps_all_and_clip_patterns(self):
        self.keys.generate("studio")
        self.engine.library_dir = Path(self.temporary.name) / "output"
        stored = self.catalog.create(
            "甲", "曲", "用户", "studio", "in.wav", embedded_at="2026-12-04T00:00:00+08:00"
        )
        self.get_json.write_text(json.dumps({
            "matches": [
                self.match(stored["message"], "ALL", 1.25, 0.125),
                self.match(MISS, "CLIP-A", 0.2, 0.9),
            ]
        }), encoding="utf-8")

        rows = self.engine.detect(str(self.source), "studio")

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["type"], "ALL")
        self.assertEqual(rows[0]["quality"], 1.25)
        self.assertEqual(rows[0]["error"], 0.125)
        self.assertEqual(rows[0]["artist"], "甲")
        self.assertTrue(rows[0]["hit"])
        self.assertEqual(rows[1]["type"], "CLIP-A")
        self.assertFalse(rows[1]["hit"])
        self.assertEqual(rows[1]["status"], "解码错误")
        get = self.calls()[-1]
        self.assertEqual(get[get.index("--key") + 1], str(self.keys.path_for("studio")))
        json_path = Path(get[get.index("--json") + 1])
        self.assertEqual(json_path.parent, self.engine.library_dir)
        self.assertFalse(json_path.exists())

    def command(self):
        return [sys.executable, str(FAKE)]

    def calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def match(self, bits, pattern_type, quality, error):
        return {"bits": bits, "type": pattern_type, "quality": quality, "error": error}


if __name__ == "__main__":
    unittest.main()
