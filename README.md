# AzurPromiliaCopilot

Azur Promilia auto script | APC，蓝色星原：旅谣脚本，基于下一代 Alas 框架 [Alasio](https://github.com/LmeSzinc/Alasio)。

[![CI](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/ci.yml/badge.svg)](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/X-Zero-L/AzurPromiliaCopilot?include_prereleases)](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases)

本项目由astra全力推进，仓库作者只负责许愿和拷打agent，代码包含大量gpt的经典过度防御行为，勿喷，快球球lme写apas吧，我只是想用脚本（

## 功能

- **委托**：日常委托清体力，往厄残影每周奖励，危机讨伐，使用游戏自带的自动战斗。
- **体力药**：限时的凝萃原初水滴可设为快过期时自动使用，原初水滴可设为体力不足时使用，支持保留数量与每日上限。
- **收获**：日常 / 周常活跃奖励，普罗米利亚游记，邮件，签到，月卡。
- **家园**：一键收取，订单提交，耕作收获与补种，烹饪，奇波投喂。
- **后台托管**：自动启动游戏，04:00 换日后重新登录，卡死自动重启重跑，通过仪表盘了解体力、活跃度等资源情况。
- **Web 与桌面 App**：Alasio 界面，多实例、任务队列、实时日志与画面预览。

## 安装

[安装教程](docs/INSTALL.md)，包含桌面 App、Web 模式和从源码运行。

在 [Releases](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases) 下载对应系统的压缩包，解压后打开 `AzurPromiliaCopilot` 即可，不需要另外安装 Python。

> **为什么使用模拟器？** 脚本通过 ADB 截图和点击来操作游戏，游戏放在模拟器或云手机里后台运行，不占用你的鼠标键盘。

## 使用

1. 模拟器分辨率设置为 **1280×720**（横屏），安装官方国服客户端并登录账号。
2. 打开 APC，在「APC 设置 → 模拟器设置」填写模拟器的 ADB 地址，例如 MuMu 12 是 `127.0.0.1:16384`。
3. 在左侧打开需要的任务，按需调整关卡、难度等选项。
4. 点击「启动」。任务按各自的下次运行时间自动执行，游戏每日 04:00 换日后会自动重启并继续。

游戏内设置建议：

| 设置 | 值 |
| --- | --- |
| 画质 | 性能 |
| 小地图锁定模式 | 锁定方向 |
| 追踪引导线 | 永久开启 |
| 野外 BOSS 登场演出 | 关闭 |
| 操作布局 | 默认 |

## 开发

- [开发指南](docs/DEVELOPMENT.md)：任务、页面、素材、OCR、测试的写法。
- [开发计划](docs/PLAN.md)。
- 游戏数据提取在独立仓库 [AzurPromiliaData](https://github.com/X-Zero-L/AzurPromiliaData)。

欢迎提交 issue 和 PR。反馈问题时请附上日志和截图，并遮盖 UID。

## 致谢

- [Alasio](https://github.com/LmeSzinc/Alasio)：框架本体，调度器、配置、后端、前端与桌面外壳都来自它。
- [AzurLaneAutoScript](https://github.com/LmeSzinc/AzurLaneAutoScript)（ALAS）：一切的起点，任务调度与长期托管的设计。
- [StarRailCopilot](https://github.com/LmeSzinc/StarRailCopilot)（SRC）：任务结构、页面路由、战斗流程的参考，部分代码移植自 SRC。

感谢 [LmeSzinc](https://github.com/LmeSzinc) 和以上项目的所有贡献者。第三方组件见 [THIRD_PARTY.md](docs/THIRD_PARTY.md)。

## 许可

[GPL-3.0](LICENSE)
