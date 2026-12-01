# 第三方来源

APC 的第三方组件保留各自的声明，以下列表不变更其许可条件。

| 组件 | 来源与固定版本 | 声明位置 |
| --- | --- | --- |
| Alasio | LmeSzinc/Alasio，591a8ac2173bcb83f101aba7e837ed39a79ca4d5 | 后端 notices/alasio.txt，保留作者和来源；该固定上游版本未声明许可证，本项目不代为授予或修改许可 |
| ALAS / SRC | LmeSzinc/AzurLaneAutoScript、LmeSzinc/StarRailCopilot | 设计参考，未随运行包复制整个项目 |
| CPython | Python 3.13.3 | 后端 runtime 内的 LICENSE 和第三方声明 |
| Python 依赖及 OCR | requirements-arm64.lock、requirements-ocr.lock | 保留 dist-info/licenses 和模型上游声明 |
| Android ADB 与原生库 | 官方 Ubuntu Jammy ARM64 软件包，逐个 SHA256 固定 | 后端 notices/native，包含许可证以及 LGPL 对应源码/构建说明 |
| scrcpy | Genymobile/scrcpy 3.3.4 | 后端 notices/scrcpy/LICENSE |
| Electron | electron 45.5.0 | 安装包保留 Electron/Chromium 的 LICENSE 和 notices |
| Noto Sans CJK | Google Noto 字体的界面字符子集 | web/OFL.txt、app/OFL.txt |
| Lucide | 界面图标库 | web/LICENSE-lucide |

游戏名称、截图中的图像和裁剪模板属于各自权利人。运行包仅携带识别所需模板，
不提供游戏 APK、完整游戏资源、账号或下载缓存。原始测试截图保存在本机私有目录，不随 Release 分发。
