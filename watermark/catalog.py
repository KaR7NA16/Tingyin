import json
import os
import re
import secrets
import tempfile
import threading
from datetime import datetime
from pathlib import Path


SCHEMA_VERSION = 1
MESSAGE_PATTERN = re.compile(r"^[0-9a-f]{32}$")
METADATA_FIELDS = ("artist", "title", "user", "embedded_at", "source", "output")
IDENTITY_FIELDS = ("message", "key_id")
RECORD_FIELDS = (*METADATA_FIELDS, "key_id", "version")


class CatalogError(Exception):
    pass


class CatalogCorrupt(CatalogError):
    pass


class ConfirmationRequired(CatalogError):
    pass


class DuplicateMessage(CatalogError):
    def __init__(self, message):
        super().__init__(f"{message} 已属于另一条记录")
        self.message = message


class VersionConflict(CatalogError):
    def __init__(self, current):
        super().__init__("记录已在别处更新，请重新载入")
        self.current = current


class InvalidRecord(CatalogError):
    pass


class InvalidChange(CatalogError):
    pass


class RecordNotFound(CatalogError):
    pass


class Catalog:
    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.RLock()

    def create(self, artist, title, user, key_id, source, embedded_at=None):
        return self.remember(
            self.new_message(), artist, title, user, key_id, source, embedded_at
        )

    def new_message(self):
        with self._lock:
            rows = self._read()
            message = secrets.token_hex(16)
            while message in rows:
                message = secrets.token_hex(16)
            return message

    def remember(self, message, artist, title, user, key_id, source, embedded_at=None, output=""):
        normalized_message = normalize_message(message)
        record = self._record(artist, title, user, key_id, source, embedded_at, output)
        with self._lock:
            rows = self._read()
            if normalized_message in rows:
                raise DuplicateMessage(normalized_message)
            rows[normalized_message] = record
            self._write(rows)
            return self._with_message(normalized_message, record)

    def get(self, message):
        with self._lock:
            rows = self._read()
            record = rows.get(message)
            if record is None:
                return None
            return self._with_message(message, record)

    def list_records(self):
        with self._lock:
            records = [
                self._with_message(message, row)
                for message, row in self._read().items()
            ]
        records.sort(key=_record_sort_key)
        return records

    def search(self, query="", limit=20, offset=0):
        text = str(query or "").strip()
        exact = _valid_message(text)
        if exact is None:
            needle = text.casefold()
            records = [
                row
                for row in self.list_records()
                if not needle
                or any(
                    needle in str(row.get(field, "")).casefold()
                    for field in ("message", "artist", "title", "user")
                )
            ]
        else:
            records = [
                row for row in self.list_records() if row["message"] == exact
            ]
        total = len(records)
        return {
            "records": records[offset:offset + limit],
            "total": total,
            "limit": limit,
            "offset": offset,
            "exact": exact is not None,
        }

    def save(self, message, changes, version):
        normalized_changes = self.validate_changes(changes)
        if not normalized_changes:
            raise InvalidChange("没有可保存的修改")
        with self._lock:
            rows = self._read()
            record = rows.get(message)
            if record is None:
                raise RecordNotFound(message)
            _require_version(record, version, message)
            updated = dict(record)
            updated.update(normalized_changes)
            updated["version"] = record["version"] + 1
            rows[message] = updated
            self._write(rows)
            return self._with_message(message, updated)

    def rebind(
        self,
        message,
        version,
        new_message=None,
        new_key_id=None,
        confirmed=False,
    ):
        if confirmed is not True:
            raise ConfirmationRequired("重新绑定需要明确确认")
        with self._lock:
            rows = self._read()
            record = rows.get(message)
            if record is None:
                raise RecordNotFound(message)
            _require_version(record, version, message)

            target_message = message
            if new_message is not None:
                target_message = normalize_message(new_message, "新消息")

            target_key_id = record["key_id"]
            if new_key_id is not None:
                target_key_id = normalize_key_id(new_key_id, "新密钥标识")

            if target_message == message and target_key_id == record["key_id"]:
                raise InvalidChange("没有可重新绑定的标识")
            if target_message != message and target_message in rows:
                raise DuplicateMessage(target_message)

            updated = dict(record)
            updated["key_id"] = target_key_id
            updated["version"] = record["version"] + 1
            if target_message != message:
                del rows[message]
            rows[target_message] = updated
            self._write(rows)
            return self._with_message(target_message, updated)

    def validate_changes(self, changes):
        if not isinstance(changes, dict):
            raise InvalidChange("修改内容必须是对象")
        unknown = [
            field for field in changes
            if field not in METADATA_FIELDS and field not in IDENTITY_FIELDS
        ]
        if unknown:
            raise InvalidChange("不支持修改字段：" + "、".join(sorted(unknown)))
        identity = [field for field in IDENTITY_FIELDS if field in changes]
        if identity:
            raise InvalidChange("消息与密钥标识只能通过重新绑定修改")

        normalized = {}
        for field in METADATA_FIELDS:
            if field not in changes:
                continue
            value = changes[field]
            if field == "embedded_at":
                normalized[field] = normalize_time(value)
                continue
            if not isinstance(value, str):
                raise InvalidChange(f"{_field_label(field)}必须是文本")
            normalized[field] = value
        return normalized

    def validate_rebind_identity(self, new_message=None, new_key_id=None):
        normalized_message = (
            None if new_message is None else normalize_message(new_message, "新消息")
        )
        normalized_key = (
            None if new_key_id is None else normalize_key_id(new_key_id, "新密钥标识")
        )
        return normalized_message, normalized_key

    def _fresh_message(self):
        return self.new_message()

    def _record(self, artist, title, user, key_id, source, embedded_at, output=""):
        when = (
            normalize_time(embedded_at)
            if embedded_at is not None
            else datetime.now().astimezone().isoformat(timespec="seconds")
        )
        values = {
            "artist": _require_text(artist, "艺术家"),
            "title": _require_text(title, "曲名"),
            "user": _require_text(user, "用户"),
            "key_id": normalize_key_id(key_id),
            "embedded_at": when,
            "source": _require_text(source, "源文件"),
            "output": _require_text(output, "水印文件"),
        }
        values["version"] = 1
        return values

    def _read(self):
        if not self.path.exists():
            return {}
        try:
            raw = self.path.read_text(encoding="utf-8")
        except OSError as exc:
            raise CatalogCorrupt(f"无法读取作品库：{exc}") from exc
        if not raw.strip():
            raise CatalogCorrupt("作品库是空文件，请先修复或恢复备份")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CatalogCorrupt(
                f"作品库 JSON 无法解析（第 {exc.lineno} 行，第 {exc.colno} 列）"
            ) from exc
        if not isinstance(payload, dict):
            raise CatalogCorrupt("作品库顶层必须是对象")

        if "schema" in payload:
            schema = payload["schema"]
            if isinstance(schema, bool) or schema != SCHEMA_VERSION:
                raise CatalogCorrupt(
                    f"不支持的作品库格式版本：{schema!r}，当前支持版本 {SCHEMA_VERSION}"
                )
            if "records" not in payload:
                raise CatalogCorrupt("作品库缺少 records 字段")
            raw_rows = payload["records"]
            if not isinstance(raw_rows, dict):
                raise CatalogCorrupt("作品库 records 字段必须是对象")
        else:
            raw_rows = payload

        rows = {}
        for message, raw_row in raw_rows.items():
            if not isinstance(message, str) or MESSAGE_PATTERN.fullmatch(message) is None:
                raise CatalogCorrupt(f"作品库包含无效消息标识：{message!r}")
            rows[message] = self._read_record(raw_row, message)
        return rows

    def _read_record(self, raw, message):
        if not isinstance(raw, dict):
            raise CatalogCorrupt(f"记录 {message} 必须是对象")

        version = raw.get("version", 1)
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise CatalogCorrupt(f"记录 {message} 的 version 无效")

        record = dict(raw)
        record["version"] = version
        for field in ("artist", "title", "user", "source"):
            if field not in record:
                raise CatalogCorrupt(f"记录 {message} 缺少 {field}")
            if not isinstance(record[field], str):
                raise CatalogCorrupt(f"记录 {message} 的 {field} 必须是文本")
        record.setdefault("output", "")
        if not isinstance(record["output"], str):
            raise CatalogCorrupt(f"记录 {message} 的 output 必须是文本")
        try:
            record["embedded_at"] = normalize_time(record.get("embedded_at"))
            record["key_id"] = normalize_key_id(record.get("key_id"))
        except (InvalidChange, InvalidRecord) as exc:
            raise CatalogCorrupt(f"记录 {message} 无效：{exc}") from exc
        return record

    def _write(self, rows):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"schema": SCHEMA_VERSION, "records": rows}
        handle = None
        temporary = None
        try:
            descriptor, temporary = tempfile.mkstemp(
                prefix=f".{self.path.name}.",
                suffix=".tmp",
                dir=self.path.parent,
            )
            handle = os.fdopen(descriptor, "w", encoding="utf-8", newline="\n")
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            handle = None
            os.replace(temporary, self.path)
            temporary = None
        except OSError as exc:
            raise CatalogCorrupt(f"无法保存作品库：{exc}") from exc
        finally:
            if handle is not None:
                handle.close()
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)

    def _with_message(self, message, row):
        return {"message": message, **row}


def normalize_message(value, label="消息"):
    if not isinstance(value, str):
        raise InvalidChange(f"{label}必须是文本")
    normalized = value.strip().lower()
    if MESSAGE_PATTERN.fullmatch(normalized) is None:
        raise InvalidChange(f"{label}必须是 32 位十六进制")
    return normalized


def normalize_key_id(value, label="密钥标识"):
    if not isinstance(value, str) or not value.strip():
        raise InvalidRecord(f"{label}不能为空")
    if Path(value).name != value or value in (".", ".."):
        raise InvalidRecord(f"{label}不能包含路径")
    return value


def normalize_time(value):
    if not isinstance(value, str) or not value.strip():
        raise InvalidChange("嵌入时间不能为空")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidChange("嵌入时间必须是 ISO 8601 时间") from exc
    return parsed.isoformat(timespec="seconds")


def _require_text(value, label):
    if not isinstance(value, str):
        raise InvalidRecord(f"{label}必须是文本")
    return value


def _field_label(field):
    return {
        "artist": "艺术家",
        "title": "曲名",
        "user": "用户",
        "embedded_at": "嵌入时间",
        "source": "源文件",
        "output": "水印文件",
    }[field]


def _valid_message(value):
    if not isinstance(value, str):
        return None
    normalized = value.strip().lower()
    return normalized if MESSAGE_PATTERN.fullmatch(normalized) else None


def _require_version(record, version, message):
    if isinstance(version, bool) or not isinstance(version, int):
        raise InvalidChange("缺少有效的记录版本")
    if version != record["version"]:
        raise VersionConflict({"message": message, **record})


def _record_sort_key(record):
    parsed = datetime.fromisoformat(record["embedded_at"])
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return (-parsed.timestamp(), record["message"])
