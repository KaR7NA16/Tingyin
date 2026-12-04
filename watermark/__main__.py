import os
import sys
from pathlib import Path

# Chromium 的渲染进程沙箱在程序目录含非 ASCII 字符时无法启动，页面会一直空白。
# 中文用户名下的默认安装路径就是这种情况。窗口只加载本机自带的页面，
# 所以固定关闭该沙箱；如需改回，预先设置 QTWEBENGINE_CHROMIUM_FLAGS 即可。
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox")

from PyQt6.QtCore import QCoreApplication, QTimer, QUrl, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QApplication

from watermark.home import default_root
from watermark.path_dialog import PathDialog, choose_file_qt
from watermark.server import WatermarkServer


def main():
    data_root = default_root()
    dialogs = PathDialog(lambda kind, initial="": "")
    server = WatermarkServer(data_root, audiowmark_command(), dialogs.ask)
    server.start(0)

    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv)
    # 页面不用持久化存储，所以用只存在内存里的临时 profile：浏览器不往磁盘写缓存。
    # 具名 profile 会在构造时先去 %APPDATA% 建默认目录，这里不要。
    profile = QWebEngineProfile()
    view = QWebEngineView()
    view.setWindowTitle("听印")
    view.resize(1000, 760)
    view.setMinimumSize(680, 520)
    page = QWebEnginePage(profile, view)
    page.setBackgroundColor(QColor("#f5f5f4"))
    view.setPage(page)

    dialogs.open_dialog = lambda kind, initial="": choose_file_qt(view, kind, initial)
    dialogs.bind_current_thread()
    pump = QTimer()
    pump.timeout.connect(dialogs.drain)
    pump.start(50)

    view.load(QUrl(server.url))
    view.show()
    try:
        app.exec()
    finally:
        server.stop()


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
