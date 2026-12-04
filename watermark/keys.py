import shutil
import subprocess
import uuid
from pathlib import Path


class InvalidKeyId(ValueError):
    pass


class KeyStore:
    def __init__(self, directory, command, work_dir=None):
        self.directory = Path(directory)
        self.command = list(command)
        self.work_dir = Path(work_dir) if work_dir else None

    def path_for(self, key_id):
        if not key_id:
            raise InvalidKeyId("密钥标识不能为空")
        if Path(key_id).name != key_id:
            raise InvalidKeyId("密钥标识不能包含路径")
        return self.directory / f"{key_id}.key"

    def list_ids(self):
        if not self.directory.exists():
            return []
        return sorted(path.stem for path in self.directory.glob("*.key"))

    def generate(self, key_id):
        destination = self.path_for(key_id)
        if destination.exists():
            raise FileExistsError(key_id)
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging_dir = self.work_dir or destination.parent
        staging_dir.mkdir(parents=True, exist_ok=True)
        staged = staging_dir / f".audiowmark-key-{uuid.uuid4().hex}.key"
        try:
            run_audiowmark(self.command, ["gen-key", "--name", key_id, str(staged)])
            if not staged.is_file():
                raise AudiowmarkFailed("audiowmark 没有生成密钥文件")
            shutil.move(str(staged), str(destination))
        finally:
            staged.unlink(missing_ok=True)
        return {"key_id": key_id, "path": str(destination)}


def run_audiowmark(command, args):
    try:
        completed = subprocess.run(
            [*command, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        program = command[0] if command else "audiowmark"
        raise AudiowmarkFailed(f"找不到 audiowmark：{program}")
    if completed.returncode == 0:
        return completed
    detail = (completed.stderr or completed.stdout).strip()
    raise AudiowmarkFailed(detail or f"audiowmark 退出码 {completed.returncode}")


class AudiowmarkFailed(Exception):
    pass
