import json
import urllib.error
import urllib.request
from pathlib import Path

TOOL_ROUND_LIMIT = 4
CONFIG_FIELDS = ("base_url", "model", "api_key")


def _tool(name, description, fields):
    properties = {field: {"type": "string"} for field in fields}
    if name == "propose":
        properties["changes"] = {"type": "object"}
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties},
        },
    }


TOOLS = [
    _tool("embed", "写入水印并新增对照记录", ["source", "output", "artist", "title", "user", "key_id"]),
    _tool("detect", "检出音频中的水印", ["source", "key_id"]),
    _tool("query", "按消息、艺术家、曲名或用户搜索作品库", ["query"]),
    _tool("open", "打开一条对照记录", ["message"]),
    _tool("propose", "提议修改一条对照记录，不保存", ["message", "changes"]),
    _tool(
        "propose_rebind",
        "提议重新绑定消息或密钥，只生成草案，不保存",
        ["message", "new_message", "new_key_id"],
    ),
]


class Assistant:
    def __init__(self, config_path):
        self.config_path = Path(config_path)
        self.actions = {}

    def execute(self, instruction, open_message=""):
        config = self._load()
        if not _ready(config):
            return {"error": "未配置模型接口", "reply": "", "proposal": None}
        messages = [{"role": "user", "content": instruction}]
        if open_message:
            messages.insert(0, {"role": "system", "content": f"当前打开的记录是 {open_message}"})
        return self._rounds(config, messages)

    def _rounds(self, config, messages):
        proposal = None
        for _ in range(TOOL_ROUND_LIMIT):
            try:
                message = self._complete(config, messages)
            except urllib.error.URLError as exc:
                return {"error": str(exc.reason), "reply": "", "proposal": proposal}
            messages.append(message)
            calls = message.get("tool_calls") or []
            if not calls:
                return {"error": "", "reply": message.get("content") or "", "proposal": proposal}
            proposal = self._apply_calls(messages, calls, proposal)
        return {"error": "模型调用次数过多", "reply": "", "proposal": proposal}

    def _apply_calls(self, messages, calls, proposal):
        for call in calls:
            name = call["function"]["name"]
            result = self._call(name, call["function"].get("arguments") or "{}")
            if name in ("propose", "propose_rebind") and "proposal" in result:
                proposal = result["proposal"]
            messages.append({
                "role": "tool",
                "tool_call_id": call.get("id", ""),
                "content": json.dumps(result, ensure_ascii=False),
            })
        return proposal

    def _call(self, name, raw_arguments):
        if name not in self.actions:
            return {"error": "不能调用这个操作"}
        try:
            arguments = (
                json.loads(raw_arguments)
                if isinstance(raw_arguments, str)
                else raw_arguments
            )
        except json.JSONDecodeError:
            return {"error": "工具参数不是有效 JSON"}
        if not isinstance(arguments, dict):
            return {"error": "工具参数必须是对象"}
        return self.actions[name](arguments)

    def _complete(self, config, messages):
        url = config["base_url"].rstrip("/") + "/chat/completions"
        payload = {"model": config["model"], "messages": messages, "tools": TOOLS}
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + config["api_key"],
            },
        )
        with urllib.request.urlopen(request) as response:
            body = json.loads(response.read().decode())
        return body["choices"][0]["message"]

    def stored(self):
        config = self._load()
        return {field: config.get(field, "") for field in CONFIG_FIELDS}

    def _load(self):
        if not self.config_path.exists():
            return {}
        return json.loads(self.config_path.read_text(encoding="utf-8"))

    def store(self, settings):
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        stored = {field: settings.get(field, "") for field in CONFIG_FIELDS}
        self.config_path.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8")


def _ready(config):
    return all(config.get(field) for field in CONFIG_FIELDS)
