import json
import uuid
from pathlib import Path

from watermark.keys import AudiowmarkFailed, KeyStore, run_audiowmark

DEFAULT_STRENGTH = 10


class OutputExists(Exception):
    pass


class MissingKey(Exception):
    pass


class WatermarkEngine:
    def __init__(self, command, catalog, keys: KeyStore, library_dir=None):
        self.command = list(command)
        self.catalog = catalog
        self.keys = keys
        self.library_dir = Path(library_dir) if library_dir else None

    def embed(self, source, output, artist, title, user, key_id, strength=None, embedded_at=None):
        key_path = self._require_key(key_id)
        message = self.catalog.new_message()
        dest = self._destination(source, output, message)
        if dest.exists():
            raise OutputExists(str(dest))
        dest.parent.mkdir(parents=True, exist_ok=True)
        level = DEFAULT_STRENGTH if strength is None else strength
        run_audiowmark(self.command, [
            "add",
            "--strength",
            str(level),
            "--key",
            str(key_path),
            str(source),
            str(dest),
            message,
        ])
        return self.catalog.remember(
            message, artist, title, user, key_id, source, embedded_at, output=str(dest)
        )

    def _destination(self, source, output, message):
        text = str(output or "").strip()
        if text:
            return Path(text)
        if self.library_dir is None:
            raise OutputExists("")
        suffix = Path(source).suffix or ".wav"
        return self.library_dir / f"{message}{suffix}"

    def detect(self, source, key_id):
        key_path = self._require_key(key_id)
        payload = self._get_payload(source, key_path)
        return [self._row(match) for match in payload.get("matches", [])]

    def _require_key(self, key_id):
        key_path = self.keys.path_for(key_id)
        if not key_path.is_file():
            raise MissingKey(key_id)
        return key_path

    def _get_payload(self, source, key_path):
        staging_dir = self.library_dir or Path(source).resolve().parent
        staging_dir.mkdir(parents=True, exist_ok=True)
        json_path = staging_dir / f".audiowmark-{uuid.uuid4().hex}.json"
        try:
            run_audiowmark(self.command, [
                "get",
                "--key",
                str(key_path),
                "--json",
                str(json_path),
                str(source),
            ])
            return json.loads(json_path.read_text(encoding="utf-8"))
        finally:
            json_path.unlink(missing_ok=True)

    def _row(self, match):
        record = self.catalog.get(match["bits"])
        row = {
            "bits": match["bits"],
            "quality": match["quality"],
            "error": match["error"],
            "type": match["type"],
            "hit": record is not None,
        }
        if record is None:
            row["status"] = "解码错误"
            return row
        row.update({
            "artist": record["artist"],
            "title": record["title"],
            "user": record["user"],
            "embedded_at": record["embedded_at"],
            "source": record["source"],
            "output": record.get("output", ""),
            "key_id": record["key_id"],
        })
        return row


__all__ = ["AudiowmarkFailed", "MissingKey", "OutputExists", "WatermarkEngine"]
