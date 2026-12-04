import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from watermark.home import program_dir
from watermark.server import WatermarkServer

FAKE = Path(__file__).with_name("fake_audiowmark.py")


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.catalog_path = self.root / "catalog.json"
        self.source = self.root / "in.wav"
        self.source.write_text("in", encoding="utf-8")
        os.environ["AUDIOWMARK_LOG"] = str(self.root / "calls.log")
        os.environ["AUDIOWMARK_GET_JSON"] = str(self.root / "get.json")
        os.environ.pop("AUDIOWMARK_FAIL", None)
        self.server = WatermarkServer(
            self.root,
            [sys.executable, str(FAKE)],
            browse=lambda kind, initial="": "E:/music/in.wav",
        )
        self.server.start()
        self.post("/api/keys", {"key_id": "studio"})
        self.post("/api/keys", {"key_id": "other"})

    def tearDown(self):
        self.server.stop()
        self.temporary.cleanup()

    def test_embed_returns_detail_and_patch_saves_without_confirmation(self):
        message, record = self._embed("out-a.wav", artist="甲")
        self.assertEqual(record["version"], 1)
        self.assertTrue(record["key_exists"])
        self.assertTrue(record["source_exists"])
        self.assertTrue(record["output_exists"])

        status, body = self.patch(
            f"/api/records/{message}",
            {
                "changes": {"artist": "乙", "title": "新曲"},
                "version": 1,
            },
        )

        self.assertEqual(status, 200)
        self.assertEqual(body["record"]["artist"], "乙")
        self.assertEqual(body["record"]["version"], 2)
        self.assertEqual(body["record"]["message"], message)

    def test_rejected_identity_change_and_old_post_route(self):
        message, _ = self._embed("out-a.wav")

        status, body = self.patch(
            f"/api/records/{message}",
            {"changes": {"key_id": "other"}, "version": 1},
        )
        self.assertEqual(status, 400)
        self.assertIn("重新绑定", body["error"])

        status, body = self.post(
            f"/api/records/{message}",
            {"artist": "乙", "confirmed": True},
        )
        self.assertEqual(status, 405)
        self.assertIn("PATCH", body["error"])

    def test_stale_version_returns_conflict_with_current_record(self):
        message, _ = self._embed("out-a.wav")
        self.patch(f"/api/records/{message}", {"changes": {"artist": "第一次"}, "version": 1})

        status, body = self.patch(
            f"/api/records/{message}",
            {"changes": {"artist": "第二次"}, "version": 1},
        )

        self.assertEqual(status, 409)
        self.assertEqual(body["record"]["artist"], "第一次")
        self.assertEqual(body["record"]["version"], 2)

    def test_search_by_name_is_case_insensitive_and_paginates(self):
        first, _ = self._embed("out-a.wav", artist="Alpha")
        second, _ = self._embed("out-b.wav", artist="Beta")
        third, _ = self._embed("out-c.wav", artist="alpha two")

        status, body = self.get("/api/records?q=ALPHA&limit=1&offset=0")
        _, second_page = self.get("/api/records?q=ALPHA&limit=1&offset=1")

        self.assertEqual(status, 200)
        self.assertEqual(body["total"], 2)
        self.assertEqual(body["limit"], 1)
        self.assertEqual(body["offset"], 0)
        self.assertFalse(body["exact"])
        self.assertEqual(len(body["records"]), 1)
        self.assertEqual(len(second_page["records"]), 1)
        messages = {body["records"][0]["message"], second_page["records"][0]["message"]}
        self.assertEqual(messages, {first, third})
        self.assertNotIn(second, messages)

    def test_exact_message_query_returns_only_exact_record_without_auto_select(self):
        message, _ = self._embed("out-a.wav")
        self._embed("out-b.wav")

        status, body = self.get(f"/api/records?q={message.upper()}&limit=20&offset=0")

        self.assertEqual(status, 200)
        self.assertTrue(body["exact"])
        self.assertEqual(body["total"], 1)
        self.assertEqual(len(body["records"]), 1)
        self.assertEqual(body["records"][0]["message"], message)
        self.assertNotIn("selected", body)

    def test_search_matches_message_title_and_user(self):
        first, _ = self._embed(
            "out-a.wav", artist="甲", title="唯一曲名", user="用户甲"
        )
        second, _ = self._embed(
            "out-b.wav", artist="乙", title="普通曲名", user="唯一用户"
        )

        _, title_result = self.get("/api/records?" + urlencode({"q": "唯一曲名"}))
        _, user_result = self.get("/api/records?" + urlencode({"q": "唯一用户"}))
        _, message_result = self.get("/api/records?" + urlencode({"q": first[:10]}))

        self.assertEqual(title_result["total"], 1)
        self.assertEqual(title_result["records"][0]["message"], first)
        self.assertEqual(user_result["total"], 1)
        self.assertEqual(user_result["records"][0]["message"], second)
        self.assertEqual(message_result["total"], 1)
        self.assertEqual(message_result["records"][0]["message"], first)

    def test_invalid_pagination_is_json_400(self):
        for query in ("limit=0", "limit=101", "offset=-1", "limit=abc"):
            status, body = self.get(f"/api/records?{query}")
            self.assertEqual(status, 400, query)
            self.assertTrue(body["error"])

    def test_detail_includes_identity_and_missing_file_statuses(self):
        missing_source = self.root / "missing.wav"
        missing_output = self.root / "missing-output.wav"
        message, _ = self._embed("temporary.wav")
        status, saved = self.patch(
            f"/api/records/{message}",
            {
                "changes": {
                    "source": str(missing_source),
                    "output": str(missing_output),
                },
                "version": 1,
            },
        )
        self.assertEqual(status, 200)
        self.assertFalse(saved["record"]["source_exists"])
        self.assertFalse(saved["record"]["output_exists"])

        status, body = self.get(f"/api/records/{message}")

        self.assertEqual(status, 200)
        self.assertEqual(body["record"]["message"], message)
        self.assertFalse(body["record"]["source_exists"])
        self.assertFalse(body["record"]["output_exists"])
        self.assertTrue(body["record"]["key_exists"])

    def test_rebind_requires_confirmation_and_valid_key(self):
        message, _ = self._embed("out-a.wav")
        new_message = "cd" * 16

        status, _ = self.post(
            f"/api/records/{message}/rebind",
            {
                "new_message": new_message,
                "version": 1,
                "confirmed": False,
            },
        )
        self.assertEqual(status, 400)

        status, body = self.post(
            f"/api/records/{message}/rebind",
            {
                "new_key_id": "missing",
                "version": 1,
                "confirmed": True,
            },
        )
        self.assertEqual(status, 400)
        self.assertIn("没有密钥", body["error"])
        self.assertIsNotNone(self.get(f"/api/records/{message}")[1].get("record"))

    def test_rebind_changes_message_and_key_atomically(self):
        message, _ = self._embed("out-a.wav")
        new_message = "ef" * 16

        status, body = self.post(
            f"/api/records/{message}/rebind",
            {
                "new_message": new_message,
                "new_key_id": "other",
                "version": 1,
                "confirmed": True,
            },
        )

        self.assertEqual(status, 200)
        self.assertEqual(body["record"]["message"], new_message)
        self.assertEqual(body["record"]["key_id"], "other")
        self.assertEqual(body["record"]["version"], 2)
        self.assertEqual(self.get(f"/api/records/{message}")[0], 404)
        self.assertEqual(self.get(f"/api/records/{new_message}")[0], 200)

    def test_rebind_rejects_duplicate_message_and_stale_version(self):
        first, _ = self._embed("out-a.wav")
        second, _ = self._embed("out-b.wav")
        status, body = self.post(
            f"/api/records/{first}/rebind",
            {
                "new_message": second,
                "version": 1,
                "confirmed": True,
            },
        )
        self.assertEqual(status, 409)
        self.assertIn(second, body["error"])

        self.patch(f"/api/records/{first}", {"changes": {"title": "新"}, "version": 1})
        status, body = self.post(
            f"/api/records/{first}/rebind",
            {
                "new_message": "ab" * 16,
                "version": 1,
                "confirmed": True,
            },
        )
        self.assertEqual(status, 409)
        self.assertEqual(body["record"]["version"], 2)

    def test_metadata_proposal_does_not_write_catalog(self):
        message, _ = self._embed("out-a.wav")
        before = self.catalog_path.read_text(encoding="utf-8")

        status, body = self.post(
            "/api/propose",
            {"message": message, "changes": {"artist": "不会写入"}},
        )

        self.assertEqual(status, 200)
        self.assertEqual(body["proposal"]["changes"]["artist"], "不会写入")
        self.assertFalse(body["proposal"]["rebind"])
        self.assertEqual(self.catalog_path.read_text(encoding="utf-8"), before)

    def test_identity_proposal_is_validated_but_not_written(self):
        message, _ = self._embed("out-a.wav")
        new_message = "9a" * 16
        before = self.catalog_path.read_text(encoding="utf-8")

        status, body = self.post(
            "/api/propose",
            {
                "message": message,
                "new_message": new_message,
                "new_key_id": "other",
            },
        )

        self.assertEqual(status, 200)
        self.assertTrue(body["proposal"]["rebind"])
        self.assertEqual(body["proposal"]["new_message"], new_message)
        self.assertEqual(body["proposal"]["new_key_id"], "other")
        self.assertEqual(self.catalog_path.read_text(encoding="utf-8"), before)

    def test_propose_rejects_unknown_identity_field_and_invalid_key(self):
        message, _ = self._embed("out-a.wav")

        status, _ = self.post(
            "/api/propose",
            {"message": message, "changes": {"key_id": "other"}},
        )
        self.assertEqual(status, 400)

        status, _ = self.post(
            "/api/propose",
            {"message": message, "new_key_id": "missing"},
        )
        self.assertEqual(status, 400)

    def test_paths_point_at_input_and_output(self):
        status, body = self.get("/api/paths")

        self.assertEqual(status, 200)
        self.assertEqual(Path(body["input"]), program_dir() / "input")
        self.assertEqual(Path(body["output"]), program_dir() / "output")

    def test_blank_output_is_collected_into_media_output(self):
        media = self.root / "media"
        self.server.stop()
        self.server = WatermarkServer(
            self.root,
            [sys.executable, str(FAKE)],
            browse=lambda kind, initial="": initial,
            media_root=media,
        )
        self.server.start()
        self.post("/api/keys", {"key_id": "studio"})

        status, created = self.post("/api/embed", {
            "source": str(self.source),
            "output": "",
            "artist": "甲",
            "title": "曲",
            "user": "用户",
            "key_id": "studio",
        })

        self.assertEqual(status, 200)
        dest = Path(created["record"]["output"])
        self.assertEqual(dest.parent, media / "output")
        self.assertTrue(dest.is_file())

    def test_browse_returns_dialog_path(self):
        status, body = self.post("/api/browse", {"kind": "open"})

        self.assertEqual(status, 200)
        self.assertEqual(body["path"], "E:/music/in.wav")

    def test_blank_key_returns_json_error(self):
        status, body = self.post("/api/embed", {
            "source": str(self.source),
            "output": str(self.root / "out.wav"),
            "artist": "",
            "title": "",
            "user": "",
            "key_id": "",
        })
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "密钥标识不能为空")

        status, body = self.post("/api/detect", {"source": "in.wav", "key_id": ""})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "密钥标识不能为空")

        status, body = self.post("/api/keys", {"key_id": ""})
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "密钥标识不能为空")

    def test_detect_lists_each_pattern(self):
        message, _ = self._embed("marked.wav", artist="甲")
        payload = {
            "matches": [
                {"bits": message, "type": "ALL", "quality": 1.5, "error": 0.1},
                {"bits": "aa" * 16, "type": "CLIP-B", "quality": 0.2, "error": 0.8},
            ]
        }
        (self.root / "get.json").write_text(json.dumps(payload), encoding="utf-8")

        status, body = self.post(
            "/api/detect", {"source": "marked.wav", "key_id": "studio"}
        )

        self.assertEqual(status, 200)
        self.assertEqual(len(body["patterns"]), 2)
        self.assertTrue(body["patterns"][0]["hit"])
        self.assertEqual(body["patterns"][1]["status"], "解码错误")

    def test_malformed_json_and_non_object_bodies_are_json_400(self):
        status, body = self.request_raw("PATCH", "/api/records/" + "a" * 32, b"{")
        self.assertEqual(status, 400)
        self.assertIn("JSON", body["error"])

        status, body = self.request_raw("POST", "/api/keys", b"[]")
        self.assertEqual(status, 400)
        self.assertIn("对象", body["error"])

    def _embed(self, name, artist="甲", title="曲", user="用户"):
        status, body = self.post("/api/embed", {
            "source": str(self.source),
            "output": str(self.root / name),
            "artist": artist,
            "title": title,
            "user": user,
            "key_id": "studio",
        })
        self.assertEqual(status, 200, body)
        return body["record"]["message"], body["record"]

    def post(self, path, body):
        return self.request("POST", path, body)

    def patch(self, path, body):
        return self.request("PATCH", path, body)

    def get(self, path):
        return self.request("GET", path, None)

    def request(self, method, path, body):
        data = None if body is None else json.dumps(body).encode()
        return self._send(method, path, data)

    def request_raw(self, method, path, data):
        return self._send(method, path, data)

    def _send(self, method, path, data):
        request = urllib.request.Request(self.server.url + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            payload = json.loads(error.read().decode())
            error.close()
            return error.code, payload


if __name__ == "__main__":
    unittest.main()
