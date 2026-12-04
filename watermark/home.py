import os
import sys
from pathlib import Path


class WatermarkHome:
    def __init__(self, root, media_root=None):
        self.root = Path(root)
        self.media_root = Path(media_root) if media_root else program_dir()

    @property
    def catalog_path(self):
        return self.root / "catalog.json"

    @property
    def keys_dir(self):
        return self.root / "keys"

    @property
    def ai_path(self):
        return self.root / "ai.json"

    @property
    def input_dir(self):
        return self.media_root / "input"

    @property
    def output_dir(self):
        return self.media_root / "output"

    @property
    def static_dir(self):
        if getattr(sys, "frozen", False):
            return Path(sys._MEIPASS) / "watermark" / "static"
        return Path(__file__).resolve().parent / "static"


def program_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def default_root():
    return Path(os.environ["LOCALAPPDATA"]) / "数字水印"
