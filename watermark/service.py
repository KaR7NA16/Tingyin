from pathlib import Path

from watermark.catalog import (
    CatalogCorrupt,
    ConfirmationRequired,
    DuplicateMessage,
    InvalidChange,
    InvalidRecord,
    RecordNotFound,
    VersionConflict,
    normalize_message,
)
from watermark.engine import AudiowmarkFailed, MissingKey, OutputExists
from watermark.keys import InvalidKeyId


DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


class WatermarkService:
    def __init__(self, engine, catalog, keys, browse, assistant=None, home=None):
        self.engine = engine
        self.catalog = catalog
        self.keys = keys
        self.browse = browse
        self.assistant = assistant
        self.home = home

    def dispatch(self, method, path, query, body):
        if method == "POST" and path == "/api/embed":
            return self.embed(body)
        if method == "POST" and path == "/api/detect":
            return self.detect(body)
        if method == "GET" and path == "/api/records":
            return self.query(query)
        if method == "POST" and path == "/api/propose":
            return self.propose(body)
        if method == "POST" and path == "/api/propose/rebind":
            return self.propose_rebind(body)
        if method == "POST" and path == "/api/keys":
            return self.generate_key(body)
        if method == "GET" and path == "/api/keys":
            return 200, {"keys": self.keys.list_ids()}
        if method == "GET" and path == "/api/paths":
            return self.paths()
        if method == "POST" and path == "/api/browse":
            return 200, {
                "path": self.browse(
                    body.get("kind", "open"), self._browse_initial(body)
                ) or ""
            }
        if method == "GET" and path == "/api/ai":
            return self.read_settings()
        if method == "POST" and path == "/api/ai/settings":
            return self.save_settings(body)
        if method == "POST" and path == "/api/ai":
            return self.answer(body)
        record_path = "/api/records/"
        if path.startswith(record_path):
            return self._record(method, path[len(record_path):], body)
        return 404, {"error": "没有这个接口"}

    def embed(self, body):
        try:
            record = self.engine.embed(
                body.get("source", ""),
                body.get("output", ""),
                body.get("artist", ""),
                body.get("title", ""),
                body.get("user", ""),
                body.get("key_id", ""),
                None if body.get("strength") in (None, "") else body.get("strength"),
            )
        except InvalidKeyId as exc:
            return 400, {"error": str(exc)}
        except InvalidRecord as exc:
            return 400, {"error": str(exc)}
        except DuplicateMessage as exc:
            return 409, {"error": str(exc)}
        except CatalogCorrupt as exc:
            return 500, {"error": str(exc)}
        except OutputExists:
            return 409, {"error": "输出文件已存在"}
        except MissingKey as exc:
            return 404, {"error": f"没有密钥 {exc}"}
        except AudiowmarkFailed as exc:
            return 422, {"error": str(exc)}
        return 200, {"record": self._detail(record)}

    def detect(self, body):
        try:
            patterns = self.engine.detect(body.get("source", ""), body.get("key_id", ""))
        except InvalidKeyId as exc:
            return 400, {"error": str(exc)}
        except MissingKey as exc:
            return 404, {"error": f"没有密钥 {exc}"}
        except AudiowmarkFailed as exc:
            return 422, {"error": str(exc)}
        except CatalogCorrupt as exc:
            return 500, {"error": str(exc)}
        return 200, {"patterns": patterns}

    def query(self, query):
        try:
            limit = _page_value(
                query.get("limit"),
                default=DEFAULT_PAGE_SIZE,
                minimum=1,
                maximum=MAX_PAGE_SIZE,
                label="每页条数",
            )
            offset = _page_value(
                query.get("offset"),
                default=0,
                minimum=0,
                maximum=None,
                label="分页起点",
            )
            result = self.catalog.search(
                query.get("q", ""),
                limit=limit,
                offset=offset,
            )
        except InvalidChange as exc:
            return 400, {"error": str(exc)}
        except CatalogCorrupt as exc:
            return 500, {"error": str(exc)}
        result["records"] = [self._summary(record) for record in result["records"]]
        return 200, result

    def propose(self, body):
        try:
            message = normalize_message(body.get("message", ""))
            record = self.catalog.get(message)
            if record is None:
                return 404, {"error": "没有这条记录"}
            changes = self.catalog.validate_changes(body.get("changes", {}))

            rebind = body.get("rebind")
            if rebind is not None and not isinstance(rebind, dict):
                raise InvalidChange("重新绑定提议必须是对象")
            rebind = rebind or {}
            new_message = body.get("new_message", rebind.get("new_message"))
            new_key_id = body.get("new_key_id", rebind.get("new_key_id"))
            new_message, new_key_id = self.catalog.validate_rebind_identity(
                new_message, new_key_id
            )

            identity_changed = self._check_proposed_identity(
                record, new_message, new_key_id
            )
            if not changes and not identity_changed:
                raise InvalidChange("没有可提议的修改")
            if new_message == record["message"]:
                new_message = None
            if new_key_id == record["key_id"]:
                new_key_id = None
        except (InvalidChange, InvalidRecord) as exc:
            return 400, {"error": str(exc)}
        except DuplicateMessage as exc:
            return 409, {"error": str(exc)}
        except CatalogCorrupt as exc:
            return 500, {"error": str(exc)}

        proposal = {
            "message": message,
            "changes": changes,
            "new_message": new_message,
            "new_key_id": new_key_id,
            "rebind": identity_changed,
        }
        return 200, {"proposal": proposal}

    def propose_rebind(self, body):
        rebind = body.get("rebind")
        if rebind is not None and not isinstance(rebind, dict):
            return 400, {"error": "重新绑定提议必须是对象"}
        rebind = rebind or {}
        has_identity = any(
            body.get(field, rebind.get(field)) is not None
            for field in ("new_message", "new_key_id")
        )
        if not has_identity:
            return 400, {"error": "重新绑定提议缺少新消息或新密钥"}
        return self.propose(body)

    def read_settings(self):
        if self.assistant is None:
            return 200, {"base_url": "", "model": "", "api_key": ""}
        return 200, self.assistant.stored()

    def save_settings(self, body):
        if self.assistant is None:
            return 400, {"error": "未配置模型接口"}
        settings = {}
        labels = {
            "base_url": "接口地址",
            "model": "模型",
            "api_key": "接口密钥",
        }
        for field, label in labels.items():
            if field not in body or not isinstance(body[field], str):
                return 400, {"error": f"{label}必须是字符串"}
            settings[field] = body[field]
        try:
            self.assistant.store(settings)
        except OSError as exc:
            return 500, {"error": f"保存 AI 设置失败：{exc}"}
        return 200, settings

    def answer(self, body):
        if self.assistant is None:
            return 200, {"error": "未配置模型接口", "reply": "", "proposal": None}
        result = self.assistant.execute(
            body.get("instruction", ""),
            body.get("open_message", ""),
        )
        return 200, result

    def paths(self):
        if self.home is None:
            return 200, {"input": "", "output": ""}
        return 200, {
            "input": str(self.home.input_dir),
            "output": str(self.home.output_dir),
        }

    def _browse_initial(self, body):
        initial = body.get("initial", "")
        if initial:
            return initial
        if self.home is None:
            return ""
        if body.get("kind", "open") == "save":
            return str(self.home.output_dir)
        return str(self.home.input_dir)

    def generate_key(self, body):
        try:
            created = self.keys.generate(body.get("key_id", ""))
        except FileExistsError:
            return 409, {"error": "密钥已存在"}
        except (ValueError, AudiowmarkFailed) as exc:
            return 400, {"error": str(exc)}
        return 200, created

    def _record(self, method, relative, body):
        parts = [part for part in relative.split("/") if part]
        if len(parts) == 1:
            message = parts[0]
            if method == "GET":
                return self._open(message)
            if method == "PATCH":
                return self._save(message, body)
            if method == "POST":
                return 405, {"error": "保存记录请使用 PATCH"}
            return 404, {"error": "没有这个接口"}
        if len(parts) == 2 and parts[1] == "rebind" and method == "POST":
            return self._rebind(parts[0], body)
        return 404, {"error": "没有这个接口"}

    def _open(self, message):
        try:
            record = self.catalog.get(message)
        except CatalogCorrupt as exc:
            return 500, {"error": str(exc)}
        if record is None:
            return 404, {"error": "没有这条记录"}
        return 200, {"record": self._detail(record)}

    def _save(self, message, body):
        try:
            record = self.catalog.save(
                message,
                body.get("changes"),
                body.get("version"),
            )
        except (InvalidChange, InvalidRecord) as exc:
            return 400, {"error": str(exc)}
        except RecordNotFound:
            return 404, {"error": "没有这条记录"}
        except VersionConflict as exc:
            return 409, {
                "error": str(exc),
                "record": self._detail(exc.current),
            }
        except CatalogCorrupt as exc:
            return 500, {"error": str(exc)}
        return 200, {"record": self._detail(record)}

    def _rebind(self, message, body):
        try:
            current = self.catalog.get(message)
            if current is None:
                return 404, {"error": "没有这条记录"}
            new_key_id = body.get("new_key_id")
            if new_key_id is not None:
                _, normalized_key_id = self.catalog.validate_rebind_identity(
                    None, new_key_id
                )
                if (
                    normalized_key_id != current["key_id"]
                    and not self._key_exists(normalized_key_id)
                ):
                    return 400, {"error": f"没有密钥 {normalized_key_id}"}
            record = self.catalog.rebind(
                message,
                body.get("version"),
                new_message=body.get("new_message"),
                new_key_id=new_key_id,
                confirmed=body.get("confirmed") is True,
            )
        except ConfirmationRequired as exc:
            return 400, {"error": str(exc)}
        except (InvalidChange, InvalidRecord) as exc:
            return 400, {"error": str(exc)}
        except RecordNotFound:
            return 404, {"error": "没有这条记录"}
        except DuplicateMessage as exc:
            return 409, {"error": str(exc)}
        except VersionConflict as exc:
            return 409, {
                "error": str(exc),
                "record": self._detail(exc.current),
            }
        except CatalogCorrupt as exc:
            return 500, {"error": str(exc)}
        return 200, {"record": self._detail(record)}

    def _check_proposed_identity(self, record, new_message, new_key_id):
        identity_changed = False
        if new_message is not None and new_message != record["message"]:
            duplicate = self.catalog.get(new_message)
            if duplicate is not None:
                raise DuplicateMessage(new_message)
            identity_changed = True
        if new_key_id is not None and new_key_id != record["key_id"]:
            if not self._key_exists(new_key_id):
                raise InvalidChange(f"没有密钥 {new_key_id}")
            identity_changed = True
        return identity_changed

    def _summary(self, record):
        return {
            "message": record["message"],
            "artist": record["artist"],
            "title": record["title"],
            "user": record["user"],
            "key_id": record["key_id"],
            "embedded_at": record["embedded_at"],
            "version": record["version"],
            "key_exists": self._key_exists(record["key_id"]),
            "source_exists": _path_exists(record["source"]),
            "output_exists": _path_exists(record["output"]),
        }

    def _detail(self, record):
        return {**record, **self._summary(record)}

    def _key_exists(self, key_id):
        try:
            return self.keys.path_for(key_id).is_file()
        except (InvalidKeyId, OSError):
            return False


def _path_exists(text):
    if not text:
        return False
    try:
        return Path(text).is_file()
    except (OSError, ValueError):
        return False


def _page_value(value, default, minimum, maximum, label):
    if value is None or value == "":
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise InvalidChange(f"{label}必须是整数") from exc
    if parsed < minimum or (maximum is not None and parsed > maximum):
        if maximum is None:
            raise InvalidChange(f"{label}不能小于 {minimum}")
        raise InvalidChange(f"{label}必须在 {minimum} 到 {maximum} 之间")
    return parsed
