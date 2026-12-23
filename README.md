Markdown
# AI Game Translator

基于 Python 标准库编写的本地多 API 文本翻译图形界面工具，用于学习交流 Python GUI、HTTP 桥接与 API 调用设计。

## 特点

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