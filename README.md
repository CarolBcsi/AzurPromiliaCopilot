# AzurPromiliaCopilot

Azur Promilia auto script | APC，蓝色星原：旅谣自动化脚本，基于 Alasio。

[![Tests and App](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/apc.yml/badge.svg)](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/apc.yml)
![Python](https://img.shields.io/badge/Python-3.13-3776AB)
![Server](https://img.shields.io/badge/游戏服务器-国服-3776AB)
![Resolution](https://img.shields.io/badge/分辨率-1280×720-3776AB)

本项目由astra全力推进，仓库作者只负责许愿和拷打agent，代码包含大量gpt的经典过度防御行为，勿喷，快球球lme写apas吧，我只是想用脚本（

## 功能

- **日常与周常**：从启动游戏开始，按任务开关执行页面导航、已适配副本、活跃度及奖励领取。
- **收获**：邮件、签到、月卡弹窗、战令共用任务经验及一键奖励领取，不要求购买战令。
- **家园**：已有材料订单、采集收取、普通波波饼投喂与制作、金麦收获及定量补种。
- **后台托管**：任务队列、04:00 换日、异常恢复、持久化进度、资源预算与冷却。
- **Web 与 App**：任务配置、单次 Actions、运行日志和资源统计仪表盘；支持 PWA 和 Electron 客户端。
- **开发工具**：不可变原图归档、按原始像素裁剪素材、截图回放及独立解包元数据接口。

**项目仍在实机适配阶段，不等于已经实现全玩法、全天候无人值守。** 当前日常已有 100/100 验证；周常、更多副本及生产配方持续适配。已验证内容和限制见 [适配记录](docs/validation.md)。

APC 是独立项目，不需要克隆、导入或启动 ReDroid 项目。ReDroid 只是当前测试使用的 Android 环境之一，不是脚本框架依赖。后端目前验证于 **Linux ARM64 + Python 3.13**，不能把桌面客户端的平台支持等同于后端已经支持所有平台。

## 安装

准备 Git、ADB、[uv](https://docs.astral.sh/uv/)（安装脚本验证版本为 0.7.2），以及运行官方国服游戏的 Android 实例。当前依赖锁定为 Linux ARM64。

```bash
git clone https://github.com/X-Zero-L/AzurPromiliaCopilot.git
cd AzurPromiliaCopilot

git clone https://github.com/LmeSzinc/Alasio.git .deps/Alasio
git -C .deps/Alasio checkout 591a8ac2173bcb83f101aba7e837ed39a79ca4d5
./bootstrap.sh
./bootstrap-ocr.sh
```

已有 Alasio 检出可用 `ALASIO_SOURCE=/path/to/Alasio ./bootstrap.sh`，仍须匹配锁定版本。依赖与 OCR 模型安装到项目自己的 `.venv/`，不使用宿主全局 Python 环境。

需要连续摇杆控制的任务和移动诊断，额外安装校验过的官方 scrcpy 服务端：

```bash
.venv/bin/python tools/fetch_scrcpy.py
```

下载仅在显式运行该安装命令时发生，不会在任务执行中临时下载；触摸桥位于 APC 内，不依赖外部 `live.py`。

## 设备与游戏设置

| 设置 | 当前要求 |
| --- | --- |
| 游戏 | 官方国服《蓝色星原：旅谣》Android 客户端 |
| 包名 | `com.manjuu.promilia` |
| 原生分辨率 | 横屏 `1280×720`，rotation 0，不缩放截图冒充原生分辨率 |
| 小地图 | 锁定方向 |
| ADB | 显式指定回环地址，例如 `127.0.0.1:15562` |
| HUD | 保持默认布局；改动尺寸或游戏更新后需重新验证素材 |

`15562` 是当前实例的示例端口，不是 ReDroid 依赖。使用其他端口时指定 `--serial` 或 `APC_SERIAL`。当前已验证组合见适配记录，不承诺所有模拟器和真机均已测试。

```bash
adb connect 127.0.0.1:15562
./run --serial 127.0.0.1:15562 status
./run start
```

## 使用调度器

与 ALAS/SRC 一样，任务由统一调度器管理下次运行时间。启用需要且已适配的任务，配置副本次数、材料保留量和资源上限，再启动持续调度；不需要手动在页面间来回切换。

```bash
./run                          # 执行一次日常和周常，必要时启动游戏
./run daily
./run weekly
./run schedule --forever       # 持续使用 Alasio 任务队列
./run schedule --interval 60 --count 1
```

每日重置为 `Asia/Shanghai 04:00`，周重置为周一同一时间。新日首次任务重启游戏并处理月卡弹窗，不删除游戏资源、账号或登录数据。预算与进行中动作跨重启保留，普通读屏失败有重试上限和冷却；无法核验的消耗不会被当成成功。

每个副本可以配置启用状态、日常/周常周期、优先级、难度、次数、资源上限、保留量及已支持的倍率。只使用已有普通资源，不购买体力或付费货币。未适配的关卡不能靠勾选配置强行启用。

家园持续维护不会因为日常达到 100 分而停止。投喂、制作、补种分别读取保存的 `DailyRoutine` 策略；目前波波饼为整栈投喂，非零食物保留量会阻止该整栈动作。更多参数见 [家园配置](module/config/routine/HOME_ACTORS.md)。

## Web 与 App

```bash
.venv/bin/python dashboard.py --serial 127.0.0.1:15562 --allow-control
```

打开 **http://127.0.0.1:22467**。端口沿用系列约定：ALAS `22267`、SRC `22367`、APC `22467`；OCR 的 `22268` 独立保留。

Web 提供任务开关、执行/停止、单次 Actions、资源趋势及日志。持续调度不设自动到期时间；显式 `unattended24h` 模式才使用 24 小时限时。接口仅监听回环地址，远程访问使用 SSH 转发，不直接暴露公网。

- [桌面客户端与构建](app/README.md)：Windows、macOS、Linux 客户端；PWA 可从 Web 安装。
- [GitHub Actions](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/apc.yml)：离线测试和五个平台组合的桌面包。构建产物不包含游戏、用户数据、原始截图或 Python 环境。
- [开机启动](deploy/systemd/README.md)：Web 与连续调度服务独立启用，共用实例锁，保留显式停止行为。

## 单次任务与诊断

```bash
./run activity                 # 活跃度与奖励
./run battle-pass              # 共用任务经验与当前可领奖励
./run mail
./run home                     # 收取与已有材料订单
./run home-food
./run home-production
./run home-farm
./run restart-game
./run stop-game
./run map-round-trip --repeat 3
./run track                    # 小地图相对位移，只读
./run walk-probe               # 短距离移动验证，不是通用 3D 寻路
```

## 开发

遵循 Alasio 的 Mod、配置生成及调度约定，并参考 ALAS/SRC 成熟实现；不因来源项目不同而重复造框架。

- `module/main.py`：调度和生命周期；`module/routine.py`：任务编排；`module/config/`：声明和生成索引。
- `module/device.py`：ADB 设备；`module/vision.py`：页面识别；`module/lifecycle.py`、`module/recovery.py`：启动与路由恢复。
- `assets/`：带来源记录的裁剪模板；`tests/`：离线测试与私有截图回放。
- `config/`、`runs/`、`log/`、`state/`：本地配置、状态、日志和原图，均不提交仓库。

```bash
.venv/bin/python -m module.config.gen
.venv/bin/python -m pytest -q tests
.venv/bin/python tools/script_assets.py --help
```

截图工具默认把原始 PNG 按 SHA256 保存到 `state/script-assets/originals/`，裁剪与导出另存，不覆盖原图。回放测试通过 `APC_CAPTURE_STORE=/path/to/script-assets` 使用已有私有原图；缺少原图时明确跳过，不伪造素材。

独立提取项目 [AzurPromiliaData](https://github.com/X-Zero-L/AzurPromiliaData) 提供版本化元数据，不依赖 APC。原始游戏资源和解包导出留在其本地忽略目录。查询接口见 `./run metadata --help`；元数据只用于描述性查询，不会绕过副本校准自动启用任务。

## 问题反馈

请提供代码版本、后端平台、游戏版本、分辨率、任务配置，以及对应的 `runs/` 记录和原始截图。提交前检查并遮盖账号、UID、登录信息等个人数据，不上传整个 `config/` 或游戏数据目录。

先检查 [适配记录](docs/validation.md) 与配置页中的关卡状态。未支持的副本、缺材料、领取已完成和真正的运行异常不是同一类问题。

## 致谢

- [Alasio](https://github.com/LmeSzinc/Alasio)：APC 直接使用的框架，提供 Mod、调度、配置和设备等基础能力。
- [AzurLaneAutoScript（ALAS）](https://github.com/LmeSzinc/AzurLaneAutoScript)：长期运行的游戏自动化实践、任务组织、素材管理和项目规范参考。
- [StarRailCopilot（SRC）](https://github.com/LmeSzinc/StarRailCopilot)：生命周期自动化、配置与资源统计、3D 场景和小地图研究的参考。参考不代表 APC 已实现同等完成度或直接拥有其寻路能力。

感谢 **[LmeSzinc](https://github.com/LmeSzinc)** 及上述项目的贡献者。APC 是独立项目，不代表上游官方出品或背书；依赖及参考代码遵循各自的许可证和署名要求。
