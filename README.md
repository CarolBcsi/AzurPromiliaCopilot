# AzurPromiliaCopilot

Azur Promilia auto script | APC，蓝色星原：旅谣自动化脚本，基于 Alasio。

[![Actions](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/apc.yml/badge.svg)](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/apc.yml)
[![Release](https://img.shields.io/github/v/release/X-Zero-L/AzurPromiliaCopilot?include_prereleases)](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases)

本项目由astra全力推进，仓库作者只负责许愿和拷打agent，代码包含大量gpt的经典过度防御行为，勿喷，快球球lme写apas吧，我只是想用脚本（

## 功能

- **日常与周常**：启动游戏、页面导航、日常委托、危机讨伐、往厄残影与活跃度奖励。
- **收获**：邮件、签到、月卡、战令共用任务经验及一键奖励领取。
- **家园**：采集收取、订单、波波饼制作与投喂、金麦收获与补种。
- **后台托管**：任务队列、04:00 换日、断点恢复、资源预算和定时维护。
- **Web 与 App**：任务配置、Actions、日志与资源统计仪表盘。

关卡与配方支持情况见 [适配记录](docs/validation.md)，开发安排见 [执行计划](docs/PLAN.md)。

## 下载安装

**[前往 Releases 下载](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases)**

| 系统 | 下载文件 | 运行方式 |
| --- | --- | --- |
| Linux ARM64 | `linux-arm64-desktop.AppImage` / `.zip` | 内置完整后端，本地运行 |
| Linux x64 | `linux-x64-remote-client.AppImage` / `.zip` | 连接已有 APC 服务 |
| Windows x64 | `win-x64-remote-client.exe` / `.zip` | 连接已有 APC 服务 |
| macOS Apple Silicon | `mac-arm64-remote-client.zip` | 连接已有 APC 服务 |
| macOS Intel | `mac-x64-remote-client.zip` | 连接已有 APC 服务 |

Linux ARM64 本地版包含 Python、Alasio、OCR 模型、ADB 与 scrcpy，首次打开自动准备运行环境，不需要手动安装 Python 或克隆源码。需要 glibc 2.35 及以上的图形桌面环境，例如 Ubuntu 22.04+。游戏和 Android 模拟器自行安装。

其他平台当前下载包是远程客户端。选择“连接服务”并填写服务地址即可；[远程连接与详细安装](app/README.md)中有 SSH 转发示例。

安装包暂未签名，macOS 未公证。版本页提供 `SHA256SUMS` 与 `manifest.json`。升级时安装新版本，配置和任务数据保留；App 的“帮助 → 检查更新”可打开对应下载页。

## 开始使用

1. 打开 App，选择“本地运行”或“连接服务”。
2. 本地模式填写 Android 的 ADB 地址；远程模式填写 APC 服务地址。
3. 在任务设置中启用日常、周常和需要的家园任务，设置资源预算。
4. 点击开始托管。任务按下次执行时间运行，不需要手动切换游戏页面。

仅使用 Web 时打开 [APC 控制台](http://127.0.0.1:22467)。启用持续调度后不会自动在 24 小时结束；需要停止时使用控制台的停止操作。

## 游戏设置

| 设置 | 值 |
| --- | --- |
| 客户端 | 官方国服 Android 版 |
| 分辨率 | 原生横屏 1280×720 |
| 小地图 | 锁定方向 |
| HUD | 默认布局 |
| ADB | 显式地址，例如 `127.0.0.1:15562` |

游戏更新或修改界面布局后，先运行状态检查。APC 是独立脚本，ReDroid 只是测试环境之一。

## 调度与资源

每日重置为北京时间 04:00，周常为周一 04:00。换日启动处理月卡和签到；战令按共用任务与一键领取运行，不要求购买高级奖励。

副本分别配置周期、优先级、难度、次数、预算、保留量和倍率。家园维护在日常满分后仍会继续。预算和进行中动作跨重启保存，不购买体力或付费资源。

[家园参数](module/config/routine/HOME_ACTORS.md) · [开机启动](deploy/systemd/README.md)

## 开发

[源码安装](docs/DEVELOPMENT.md) · [任务覆盖](docs/COVERAGE.md) · [持续执行计划](docs/PLAN.md) · [构建记录](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions)

元数据提取独立维护于 [AzurPromiliaData](https://github.com/X-Zero-L/AzurPromiliaData)。原始截图不可覆盖，裁剪模板保留来源记录；配置、运行日志和游戏数据不进入仓库。

反馈问题时请附版本、任务配置、日志及截图，并遮盖账号、UID 和登录信息。

## 致谢

- [Alasio](https://github.com/LmeSzinc/Alasio)：自动化框架、Mod、调度、配置与设备基础。
- [AzurLaneAutoScript（ALAS）](https://github.com/LmeSzinc/AzurLaneAutoScript)：长期托管、任务组织、素材管理和项目规范。
- [StarRailCopilot（SRC）](https://github.com/LmeSzinc/StarRailCopilot)：生命周期自动化、资源统计与 3D 场景研究参考。

感谢 [LmeSzinc](https://github.com/LmeSzinc) 及上述项目的贡献者。第三方来源与声明见 [THIRD_PARTY.md](docs/THIRD_PARTY.md)。
