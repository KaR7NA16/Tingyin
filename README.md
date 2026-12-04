# 听印（Tingyin）

听印是一款 Windows 本地音频水印工具。它调用 `audiowmark` 向音频写入 128 位水印，并保存消息对应的艺术家、曲名、用户、密钥和源文件信息。

所有音频处理都在本机完成，不上传音频或对照记录。

## 下载安装

[下载最新版 Tingyin-Setup.exe](https://github.com/KaR7NA16/Tingyin/releases/latest)

1. 运行 `Tingyin-Setup.exe`。
2. 选择安装目录，点击安装。
3. 从开始菜单启动“听印”。

系统要求：Windows 10/11 x64。

安装包尚未代码签名，首次运行时 Windows SmartScreen 或安全软件可能要求确认。

## 使用

- **写入**：选择音频、输出路径和密钥，填写作品信息后写入水印。
- **检出**：选择音频和密钥，查看命中的消息及对应作品信息。
- **对照表**：查询、打开和修改本地记录。
- **AI（可选）**：配置 OpenAI 兼容接口后，可辅助查询、解释和修改记录。

程序监听本机地址 `127.0.0.1:47321`，并在浏览器中打开界面。

## 本地数据

对照表、AI 配置和密钥保存在：

```text
%LOCALAPPDATA%\数字水印\
```

安装目录中的 `input\` 和 `output\` 用于本地音频。卸载程序不会删除这些内容。

修改记录中的消息或密钥不会重新写入已有音频。

## 从源码运行

```powershell
python -m watermark
```

开发、测试和打包说明见 [`BUILDING.md`](BUILDING.md)。

## 许可证

本项目采用 GNU General Public License v3.0，见 [`LICENSE`](LICENSE)。

项目分发的 `audiowmark` 同样使用 GPLv3；发布包包含其许可证和对应源码包。
