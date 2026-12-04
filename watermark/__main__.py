import os
import sys
import webbrowser
from pathlib import Path

from watermark.entry import PAGE_PORT, launch
from watermark.home import default_root
from watermark.path_dialog import PathDialog
from watermark.server import WatermarkServer

DIALOGS = PathDialog(lambda kind: "")


def main():
    server = launch(PAGE_PORT, webbrowser.open, make_server)
    if server is None:
        return
    DIALOGS.run_tk()


def make_server(port):
    server = WatermarkServer(default_root(), audiowmark_command(), DIALOGS.ask)
    server.start(port)
    return server


def audiowmark_command():
    override = os.environ.get("WATERMARK_AUDIOWMARK")
    if override:
        return [override]
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parents[1]
    return [str(base / "runtime" / "audiowmark.exe")]


if __name__ == "__main__":
    main()
