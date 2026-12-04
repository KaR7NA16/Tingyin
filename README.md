# 听印（Tingyin）

听印是一个本地音频水印工作流。它调用 `audiowmark` 完成 128 位消息的嵌入与检出，并在本地对照表中保存消息对应的艺术家、曲名、用户、密钥标识、嵌入时间和源文件。

## 功能

- 向音频嵌入 128 位水印消息
- 使用指定密钥检出音频中的水印
- 在本地对照表中查询、编辑和关联作品信息
- 生成和管理不同的水印密钥
- 可选接入 OpenAI 兼容接口，辅助解释、查询和修改记录
- 打包为 Windows 目录程序或 NSIS 安装包

程序只监听 `127.0.0.1:47321`，不会将音频或对照记录上传到远端服务。启用 AI 功能时，提交给所配置模型服务的内容受该服务条款约束。

## 使用

### 开发运行

环境要求：

- Windows 10/11 x64
- Python 3.10 及以上（当前开发环境为 Python 3.14）
- `runtime/` 中存在 `audiowmark.exe`、`videowmark.exe`、`ffmpeg.exe`、`ffprobe.exe`

在项目根目录运行：

```powershell
python -m watermark
```

程序会启动本地服务并打开：

```text
http://127.0.0.1:47321/
```

如果端口已被正在运行的本程序占用，新进程会直接打开已有页面并退出。

### 本地数据

用户数据默认保存在：

```text
%LOCALAPPDATA%\数字水印\
```

主要文件：

```text
catalog.json     对照表
ai.json          AI 接口配置
keys\            水印密钥
```

密钥决定已写入音频能否再次检出。修改记录中的消息或密钥标识不会重新写入音频，也不会修改已有音频文件。

## 项目结构

```text
watermark\             应用源码、HTTP 服务和浏览器界面
tests\                 单元测试、API 测试和浏览器界面测试
installer\             NSIS 安装器脚本
runtime\               随程序分发的 audiowmark、FFmpeg 及许可证
audiowmark\            audiowmark 上游源码检出
input\                 本地输入音频，不提交到版本库
output\                本地输出音频，不提交到版本库
build\                 PyInstaller 和安装器中间产物
dist\                  已生成的发布目录
dist_candidate\        当前候选目录、安装包和校验产物
watermark.spec         PyInstaller 打包配置
TODO.md                产品需求、行为和验收约束
AGENTS.md              本仓库的 Agent 协作规则
CHECK.md               规则事故档案
```

`build/`、`dist/` 和 `dist_candidate/` 都是生成物，不作为源码维护。`input/`、`output/` 和 `%LOCALAPPDATA%\数字水印\` 包含用户数据，不应提交或随安装包覆盖。

## 测试

运行核心测试：

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

浏览器界面测试需要额外安装 Playwright：

```powershell
python -m pip install playwright
python -m playwright install chromium
python tests\browser_page.py
```

可通过 `WATERMARK_SCREENSHOT_DIR` 指定界面测试截图目录。

## 打包

### 生成目录程序

安装 PyInstaller 后，在项目根目录运行：

```powershell
python -m PyInstaller --noconfirm --clean --distpath dist_candidate --workpath build watermark.spec
```

生成的 `dist_candidate\Tingyin\` 还需要放入：

```text
runtime\
COPYING
audiowmark-<版本>-src.tar.gz
```

`runtime\` 是必需程序依赖；`COPYING` 和 audiowmark 源码包用于满足 GPLv3 的分发要求。

### 生成安装包

项目使用便携版 NSIS。脚本位于 `installer\Tingyin.nsi`，默认从 `dist_candidate\Tingyin\` 读取文件：

```powershell
& "build\installer-tools\NSIS\makensis.exe" "installer\Tingyin.nsi"
```

输出：

```text
dist_candidate\Tingyin-Setup.exe
```

安装器默认安装到 `E:\Tingyin`，安装时可修改路径。卸载会保留 `input\`、`output\` 和 `%LOCALAPPDATA%\数字水印\` 中的用户数据。

当前候选安装包未做代码签名，Windows SmartScreen 或第三方安全软件可能要求确认。

## 许可证

本项目以 **GNU General Public License v3.0** 发布，见根目录 [`LICENSE`](LICENSE)。

项目分发的 `audiowmark` 同样使用 GPLv3。发布目录中包含其许可证和对应源码包；`runtime\LICENSE.txt` 保存随附运行环境的许可证。第三方组件版权归各自作者所有。
