# AI Game Translator — 多引擎 / 多语言 / 多 API 本地翻译器

基于 Python 标准库编写的本地游戏文本翻译图形界面工具，支持 **Ren'Py / RPG Maker MV·MZ** 一键实时桥接、**Unity（XUnity.AutoTranslator）** HTTP 对接及其他引擎的**剪贴板 + 悬浮字幕窗**模式，并可接入 **DeepSeek、硅基流动、OpenRouter、Ollama 及任意 OpenAI 兼容 API**（应用内热切换，需自备 API Key）。

## 支持的游戏 / 引擎类型

| 引擎 / 类型 | 接入方式 | 功能说明 |
| :--- | :--- | :--- |
| **Ren'Py**（Py2 / Py3） | 内置一键挂载（可逆） | 写入 `game/zz_ai_bridge.rpy`，支持 `Alt + T` 切换原文/译文、可选中文字体注入，以及 `tl/<lang>/` 离线批量翻译 |
| **RPG Maker MV / MZ** | 内置一键挂载（可逆） | 自动备份 `plugins.js` 并挂载桥接插件，支持 `Alt + T` 切换与一键还原 |
| **Unity**（需配合 XUnity.AutoTranslator） | 本地 HTTP 桥接 | 提供兼容 `CustomTranslate` 的 `GET /api/translate` 接口（默认端口 `18765`） |
| **其他引擎**（如 Godot / KiriKiri / TyranoScript / UE 等） | 剪贴板监听 + 置顶悬浮字幕窗 | 不内置 C++ 注入 DLL，可配合 Textractor、LunaTranslator、OCR 工具或手动复制使用 |

> 说明：仅适用于本地离线场景学习测试，请勿注入带反作弊的联网游戏。

## 支持的 API 与模型接口

- **预置模板**：DeepSeek（官方）、硅基流动（SiliconFlow）、OpenRouter、本地 Ollama
- **通用兼容**：任意 OpenAI 兼容 Chat Completions 接口（自定义 `Base URL`、`API Key`、`Model`、`Headers` 与系统提示词）
- **切换与容灾**：支持无限添加多账号/多 Key、右上角下拉框**免重启实时切换**、单游戏独立绑定 API，以及失败自动故障转移（Failover）
- **支持语言**：内置自动检测（`auto`）、简/繁中文、英、日、韩、俄、法、德、西、葡、意、越、泰、印尼语（支持自定义语言名称）

##特点

- 仅使用 Python 标准库（`tkinter`、`http.server`、`urllib`、`sqlite3`），无需安装第三方依赖。
- 支持多配置管理与应用内实时切换 API（需自行填写合法 API 密钥或连接本地模型）。
- 内置本地 SQLite 缓存、术语表、剪贴板监听与可选悬浮字幕窗。

## 使用方式

### 方式一：直接下载 EXE（Windows）

前往右侧 **Releases** 页面下载 `AIGameTranslator.exe`，将其放入一个**独立空文件夹**中双击运行。程序会在同级自动创建 `data/` 目录保存你的配置与本地缓存。

> 提示：由 PyInstaller 单文件模式打包的程序未附带商业数字签名，可能被部分杀毒软件误报；介意误报或想自行核查时，可下载下方源码直接运行或自行打包。下载后可用 `certutil -hashfile AIGameTranslator.exe SHA256` 对照 Release 说明中的校验值。

### 方式二：从源码运行

```bash
python ai_game_translator.py
首次运行后会在同级目录生成 data/（含配置与本地缓存），该目录默认已被 .gitignore 排除，请勿上传或分享。

免责声明 / Disclaimer
本项目仅作为通用本地文本翻译与 Python 开发学习交流之用，不内置任何游戏本体、译文数据、系统字体、第三方闭源组件或 API 密钥。

使用者需自行配置合法的第三方 API 密钥或本地模型，并自行确保使用场景符合所在地区法律法规、相关软件/游戏用户协议及所选 API 服务商的服务条款。

请勿将本项目用于未授权传播受版权保护的译文或资产、破坏软件安全保护措施或任何违法违规用途。

本软件依据仓库许可证按“现状”（AS IS）提供，不附带任何明示或默示担保；因不当使用、第三方接口变更、费用产生或软件缺陷引发的风险与责任由使用者自行承担。

许可证
本项目采用 MIT License 开源。
