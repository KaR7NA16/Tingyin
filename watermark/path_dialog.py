import queue
import threading
import time
from pathlib import Path


class PathDialog:
    def __init__(self, open_dialog):
        self.open_dialog = open_dialog
        self.requests = queue.Queue()
        self._thread_id = None

    def ask(self, kind, initial=""):
        if threading.get_ident() == self._thread_id:
            return self._open(kind, initial)
        box = queue.Queue(maxsize=1)
        self.requests.put((kind, initial, box))
        result = box.get()
        if isinstance(result, Exception):
            raise result
        return result

    def drain(self):
        try:
            kind, initial, box = self.requests.get_nowait()
        except queue.Empty:
            return
        try:
            box.put(self._open(kind, initial))
        except Exception as exc:
            box.put(exc)

    def _open(self, kind, initial):
        try:
            chosen = self.open_dialog(kind, initial)
        except TypeError:
            chosen = self.open_dialog(kind)
        return chosen or ""

    def bind_current_thread(self):
        self._thread_id = threading.get_ident()

    def serve_until(self, done):
        self._thread_id = threading.get_ident()
        while not done():
            self.drain()
            time.sleep(0.01)

    def run_tk(self):
        import tkinter as tk
        from tkinter import filedialog

        self._thread_id = threading.get_ident()
        window = tk.Tk()
        window.withdraw()
        self.open_dialog = lambda kind, initial="": choose_file(window, filedialog, kind, initial)

        def poll():
            self.drain()
            window.after(30, poll)

        window.after(30, poll)
        window.mainloop()


def choose_file(window, filedialog, kind, initial=""):
    directory = parent_directory(initial)
    audio_types = [("音频", "*.wav *.mp3"), ("WAV", "*.wav"), ("MP3", "*.mp3"), ("所有文件", "*.*")]
    if kind == "save":
        return filedialog.asksaveasfilename(
            parent=window,
            title="选择输出文件",
            initialdir=directory,
            defaultextension=".wav",
            filetypes=audio_types,
        )
    return filedialog.askopenfilename(
        parent=window,
        title="选择文件",
        initialdir=directory,
        filetypes=audio_types,
    )


def choose_file_qt(parent, kind, initial=""):
    from PyQt6.QtWidgets import QFileDialog

    audio_types = "音频 (*.wav *.mp3);;所有文件 (*.*)"
    if kind == "save":
        chosen, _ = QFileDialog.getSaveFileName(parent, "选择输出文件", initial, audio_types)
        if chosen and not Path(chosen).suffix:
            chosen = str(Path(chosen).with_suffix(".wav"))
        return chosen
    chosen, _ = QFileDialog.getOpenFileName(parent, "选择文件", parent_directory(initial), audio_types)
    return chosen


def parent_directory(initial):
    if not initial:
        return ""
    path = Path(initial)
    if path.is_dir():
        return str(path)
    parent = path.parent
    if str(parent) in ("", "."):
        return ""
    return str(parent)
