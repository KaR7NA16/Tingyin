# 开发与打包

本文只面向开发者和维护者。普通用户请返回 [`README.md`](README.md) 下载安装包。

## 从源码运行

环境要求：

- Windows 10/11 x64
- Python 3.10 及以上（当前开发环境为 Python 3.14）
- `runtime/` 中存在 `audiowmark.exe`、`videowmark.exe`、`ffmpeg.exe`、`ffprobe.exe`
- 打包依赖必须钉在同一条 Qt 版本线，否则桌面窗口一启动就静默退出：

```powershell
python -m pip install "PyQt6==6.11.0" "PyQt6-Qt6==6.11.2" "PyQt6-WebEngine==6.11.0" "PyQt6-WebEngine-Qt6==6.11.2" pyinstaller
python -m watermark
```

桌面程序使用应用内嵌的 Qt WebEngine 窗口，不打开外部浏览器。同一套
`watermark/static` 页面也可由 `WatermarkServer` 提供给浏览器使用。

## 项目结构

```text
watermark\             应用源码、本地 HTTP API 和共用界面
tests\                 单元测试、API 测试和界面测试
installer\             NSIS 安装器脚本和打包脚本
runtime\               随程序分发的 audiowmark、FFmpeg 及许可证
audiowmark\            固定在本仓库的 audiowmark 源码，含本地 Windows 补丁，不跟随上游
input\                 本地输入音频
output\                本地输出音频
build\                 PyInstaller 和安装器中间产物
dist\                  已生成的发布目录
dist_candidate\        当前候选目录和安装包
watermark.spec         PyInstaller 打包配置
```

`build/`、`dist/` 和 `dist_candidate/` 都是生成物。`input/`、`output/` 和 `%LOCALAPPDATA%\数字水印\` 包含用户数据，不应提交。

## 测试

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

浏览器界面测试需要 Playwright：

```powershell
python -m pip install playwright
python -m playwright install chromium
python tests\browser_page.py
```

可通过 `WATERMARK_SCREENSHOT_DIR` 指定截图目录。

## 重新生成程序目录

```powershell
python -m PyInstaller --noconfirm --clean --distpath dist_candidate --workpath build watermark.spec
```

生成的 `dist_candidate\Tingyin\` 还需要包括：

```text
runtime\
COPYING
audiowmark-<版本>-src.tar.gz
```

## 生成安装包

双击根目录的 `build-installer.cmd`，或在 PowerShell 中运行：

```powershell
.\build-installer.cmd
```

从 PyInstaller 开始完整重建：

```powershell
.\build-installer.cmd -RebuildPayload
```

脚本会检查程序目录、运行库和许可证文件，然后生成：

```text
dist_candidate\Tingyin-Setup.exe
```

安装器默认安装到 `%LOCALAPPDATA%\Programs\Tingyin`，安装时可修改路径。卸载会保留 `input\`、`output\` 和 `%LOCALAPPDATA%\数字水印\` 中的用户数据。

安装包通过 GitHub Releases 发布。不要直接把安装包提交到 Git 仓库：GitHub 普通 Git 对象限制为 100 MiB，而当前安装包约 102 MiB。
