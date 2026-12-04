import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from watermark.server import WatermarkServer

FAKE = Path(__file__).with_name("fake_audiowmark.py")


class ModelHandler(BaseHTTPRequestHandler):
    seen_tools = []
    tool_name = "propose"

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode())
        names = [tool["function"]["name"] for tool in body.get("tools", [])]
        ModelHandler.seen_tools.append(names)
        if any(message.get("role") == "tool" for message in body["messages"]):
            message = {"role": "assistant", "content": "已给出草案"}
        else:
            if ModelHandler.tool_name == "propose_rebind":
                arguments = {
                    "message": body["messages"][-1]["content"],
                    "new_message": "ab" * 16,
                    "new_key_id": "other",
                }
            else:
                arguments = {
                    "message": body["messages"][-1]["content"],
                    "changes": {"artist": "草案"},
                }
            message = {
                "role": "assistant",
                "content": "",
                "tool_calls": [{
                    "id": "call-1",
                    "type": "function",
                    "function": {
                        "name": ModelHandler.tool_name,
                        "arguments": json.dumps(arguments),
                    },
                }],
            }
        self._json({"choices": [{"message": message}]})

    def _json(self, payload):
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        return


class AiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.catalog_path = root / "catalog.json"
        self.ai_path = root / "ai.json"
        os.environ["AUDIOWMARK_LOG"] = str(root / "calls.log")
        os.environ["AUDIOWMARK_GET_JSON"] = str(root / "get.json")
        os.environ.pop("AUDIOWMARK_FAIL", None)
        self.server = WatermarkServer(root, [sys.executable, str(FAKE)], browse=lambda kind, initial="": "")
        self.server.start()
        self.post("/api/keys", {"key_id": "studio"})

    def tearDown(self):
        self.server.stop()
        self.temporary.cleanup()

    def test_get_settings_returns_saved_values(self):
        path = Path(self.temporary.name) / "ai.json"
        path.write_text(json.dumps({
            "base_url": "https://api.deepseek.com/v1",
            "model": "deepseek-chat",
            "api_key": "secret",
        }, ensure_ascii=False), encoding="utf-8")

        status, body = self.get("/api/ai")

        self.assertEqual(status, 200)
        self.assertEqual(body["base_url"], "https://api.deepseek.com/v1")
        self.assertEqual(body["model"], "deepseek-chat")
        self.assertEqual(body["api_key"], "secret")

    def test_missing_model_config_reports_reason_without_writing(self):
        _, created = self.post("/api/embed", self.embed_body())
        before = self.catalog_path.read_text(encoding="utf-8")

        status, body = self.post("/api/ai", {"instruction": "解释这条记录"})
        _, records = self.get("/api/records")

        self.assertEqual(status, 200)
        self.assertIn("未配置模型接口", body["error"])
        self.assertFalse(self.ai_path.exists())
        self.assertEqual(self.catalog_path.read_text(encoding="utf-8"), before)
        self.assertEqual(len(records["records"]), 1)
        self.assertEqual(records["records"][0]["message"], created["record"]["message"])

    def test_propose_tool_does_not_write_catalog(self):
        _, created = self.post("/api/embed", self.embed_body())
        message = created["record"]["message"]
        before = self.catalog_path.read_text(encoding="utf-8")
        model = self.start_model()

        status, saved = self.post("/api/ai/settings", {
            "base_url": model["url"] + "/v1",
            "model": "fake",
            "api_key": "test",
        })
        self.assertEqual(status, 200)
        self.assertEqual(saved["model"], "fake")
        self.assertTrue(self.ai_path.exists())

        status, body = self.post("/api/ai", {
            "instruction": message,
            "base_url": "http://127.0.0.1:1",
            "model": "ignored",
            "api_key": "ignored",
        })

        self.assertEqual(status, 200)
        self.assertEqual(body["reply"], "已给出草案")
        self.assertEqual(body["proposal"]["changes"]["artist"], "草案")
        self.assertEqual(self.catalog_path.read_text(encoding="utf-8"), before)
        self.assertEqual(
            json.loads(self.ai_path.read_text(encoding="utf-8")),
            {
                "base_url": model["url"] + "/v1",
                "model": "fake",
                "api_key": "test",
            },
        )
        self.assertNotIn("save", ModelHandler.seen_tools[0])
        self.assertNotIn("rebind", ModelHandler.seen_tools[0])
        model["httpd"].shutdown()
        model["httpd"].server_close()

    def test_propose_rebind_tool_validates_but_does_not_write(self):
        _, created = self.post("/api/embed", self.embed_body())
        message = created["record"]["message"]
        self.post("/api/keys", {"key_id": "other"})
        before = self.catalog_path.read_text(encoding="utf-8")
        model = self.start_model("propose_rebind")

        self.post("/api/ai/settings", {
            "base_url": model["url"] + "/v1",
            "model": "fake",
            "api_key": "test",
        })
        status, body = self.post("/api/ai", {
            "instruction": message,
        })

        self.assertEqual(status, 200)
        self.assertEqual(body["proposal"]["message"], message)
        self.assertEqual(body["proposal"]["new_message"], "ab" * 16)
        self.assertEqual(body["proposal"]["new_key_id"], "other")
        self.assertTrue(body["proposal"]["rebind"])
        self.assertEqual(self.catalog_path.read_text(encoding="utf-8"), before)
        tools = set(ModelHandler.seen_tools[0])
        self.assertNotIn("save", tools)
        self.assertNotIn("rebind", tools)
        model["httpd"].shutdown()
        model["httpd"].server_close()

    def test_save_settings_requires_string_fields_and_allows_clearing(self):
        status, body = self.post(
            "/api/ai/settings",
            {"base_url": "https://example.test", "model": "fake"},
        )
        self.assertEqual(status, 400)
        self.assertIn("接口密钥", body["error"])

        status, body = self.post(
            "/api/ai/settings",
            {"base_url": "https://example.test", "model": 3, "api_key": "x"},
        )
        self.assertEqual(status, 400)
        self.assertIn("模型", body["error"])

        status, body = self.post(
            "/api/ai/settings",
            {"base_url": "", "model": "", "api_key": ""},
        )
        self.assertEqual(status, 200)
        self.assertEqual(body, {"base_url": "", "model": "", "api_key": ""})
        status, saved = self.get("/api/ai")
        self.assertEqual(status, 200)
        self.assertEqual(saved, {"base_url": "", "model": "", "api_key": ""})

    def start_model(self, tool_name="propose"):
        ModelHandler.seen_tools = []
        ModelHandler.tool_name = tool_name
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        port = httpd.server_address[1]
        return {"httpd": httpd, "url": f"http://127.0.0.1:{port}"}

    def embed_body(self):
        return {
            "source": "in.wav",
            "output": str(Path(self.temporary.name) / "out.wav"),
            "artist": "甲",
            "title": "曲",
            "user": "用户",
            "key_id": "studio",
        }

    def post(self, path, body):
        return self.request("POST", path, body)

    def get(self, path):
        return self.request("GET", path, None)

    def request(self, method, path, body):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.server.url + path, data=data, method=method)
        if body is not None:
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
