# 听印

**Tingyin**

Windows 上的本地音频水印。把一段 128 位消息写进音频，并在这台电脑上记住它对应的作品。

[![最新版本](https://img.shields.io/github/v/release/KaR7NA16/Tingyin?label=%E6%9C%80%E6%96%B0%E7%89%88%E6%9C%AC)](https://github.com/KaR7NA16/Tingyin/releases/latest)
[![平台](https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-0078D4)](https://github.com/KaR7NA16/Tingyin/releases/latest)
[![许可证](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)

音频、密钥和作品对照不出本机。听印在独立桌面窗口中运行，不打开外部浏览器。桌面窗口和网页界面共用同一套界面与本地 API。水印算法使用 [audiowmark](https://github.com/swesterfeld/audiowmark)。

## 安装

系统：Windows 10 或 Windows 11，64 位。

[下载 Tingyin-Setup.exe](https://github.com/KaR7NA16/Tingyin/releases/latest)，运行后选择目录，再从开始菜单打开“听印”。

安装包未签名。首次运行时 SmartScreen 或安全软件可能拦截，需要手动确认。

## 怎么用

| | 做什么 | 结果 |
| --- | --- | --- |
| 写入 | 选择音频和密钥。艺术家、曲名、用户可留空，强度默认 10。 | 得到一份新的音频，并在作品库增加一条记录。输出文件已存在时拒绝覆盖。 |
| 检出 | 选择音频，以及写入时用的那把密钥。 | 列出 `ALL` 和 `CLIP` 命中，带同步分、解码误差、块类型和对应作品。 |
| 作品库 | 按消息、艺术家、曲名或用户搜索。 | 查看和修改本机对照。修改记录不会把水印重新写进已有音频。 |

没有密钥时，可以在写入页生成。每次写入的 128 位消息由程序生成，不能手填。

重新绑定可以更换一条记录上的消息或密钥，但必须先确认。已经写出的音频不会跟着改，之后可能对不上这条记录。同一条消息不能重复入库；记录被别人先保存时，会提示冲突。

## 边界

- 没有写入时那把密钥，就不能检出这段水印。
- 作品库是对照，不是音频本身。改艺术家、曲名、用户、消息或密钥，都只改本机记录。
- 密钥、源文件或输出文件缺失时，记录会标明。
- AI 助手可选。它使用你自己的 OpenAI 兼容接口，只能查询、解释和提出修改草案；确认之前不写入作品库。

对照表、密钥和 AI 配置在 `%LOCALAPPDATA%\数字水印\`。安装目录中的 `input` 和 `output` 放本地音频。卸载不删除这些数据。

## 从源码运行

```powershell
python -m watermark
```

打包和测试见 [BUILDING.md](BUILDING.md)。

## 许可证

[GNU General Public License v3.0](LICENSE)。

随安装包分发的 audiowmark 同样为 GPLv3，安装包内附其许可证和对应源码。
