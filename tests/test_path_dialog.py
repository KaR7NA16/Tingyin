import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from watermark.path_dialog import PathDialog, choose_file


class PathDialogTests(unittest.TestCase):
    def test_ask_from_another_thread_runs_on_the_pump_thread(self):
        seen = {}

        def open_dialog(kind):
            seen["thread"] = threading.get_ident()
            seen["kind"] = kind
            return "E:/music/in.wav"

        dialogs = PathDialog(open_dialog)
        pump = threading.Thread(target=lambda: dialogs.serve_until(lambda: "thread" in seen))
        pump.start()
        path = dialogs.ask("save")
        pump.join(timeout=2)

        self.assertEqual(path, "E:/music/in.wav")
        self.assertEqual(seen["kind"], "save")
        self.assertEqual(seen["thread"], pump.ident)
        self.assertNotEqual(seen["thread"], threading.get_ident())

    def test_save_dialog_asks_for_a_wav_beside_the_source(self):
        dialog = SaveDialog()

        chosen = choose_file(object(), dialog, "save", "C:/music/in.wav")

        self.assertEqual(chosen, "C:/music/out.wav")
        self.assertEqual(dialog.kwargs["defaultextension"], ".wav")
        self.assertEqual(Path(dialog.kwargs["initialdir"]), Path("C:/music"))
        self.assertEqual(dialog.kwargs["title"], "选择输出文件")


class SaveDialog:
    def asksaveasfilename(self, **kwargs):
        self.kwargs = kwargs
        return "C:/music/out.wav"


if __name__ == "__main__":
    unittest.main()
