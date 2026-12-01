**| [English](README_en.md) | 简体中文 |**

# AzurPromiliaCopilot

Azur Promilia auto script | APC，蓝色星原：旅谣脚本，基于下一代 Alas 框架 [Alasio](https://github.com/LmeSzinc/Alasio)。

本项目由 Fable、Opus、Astra 驱动，仓库作者只负责许愿和拷打 agent，过度防御的那部分代码出自 GPT，勿喷，快球球 lme 写 apas 吧，我只是想用脚本（

[![CI](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/ci.yml/badge.svg)](https://github.com/X-Zero-L/AzurPromiliaCopilot/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/X-Zero-L/AzurPromiliaCopilot?include_prereleases&color=4e4c97)](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases)

![gui](docs/images/gui_cn.png)

[![04:00 换日全自动](docs/media/showcase.webp)](docs/media/apc-0400.mp4)

04:00 换日后，调度器重启游戏，依次完成登录奖励、免费福利、家园、危机讨伐、活跃和游记，全程无人操作（实机录制，[完整视频](docs/media/apc-0400.mp4) 2 分 32 秒）。

## 功能

- **委托**：日常委托清体力（选关卡和难度，再次挑战连刷），往厄残影每周奖励，危机讨伐，用游戏自带的自动战斗。
- **体力药**：快过期的凝萃原初水滴自动用掉，原初水滴可以设为体力不够时再用，有保留数量和每天上限。
- **收获**：日常 / 周常活跃，普罗米利亚游记，邮件，每日签到，月卡，星之旅录，活动任务，星临图志，商城免费礼包。
- **家园**：一键收取，耕作补种，烹饪，奇波投喂，提交订单。种子和食物任选，按游戏自己的图标识别。
- **后台托管**：自动启动游戏，04:00 换日后重启领月卡和签到，卡死自动重启重跑，通过仪表盘了解体力、活跃、钥石和货币。
- **Web 与桌面**：Alasio 界面，Windows / macOS / Linux（包括 arm64 开发板）桌面包，也可以只开网页放在服务器上跑。

## 安装 [![](https://img.shields.io/github/downloads/X-Zero-L/AzurPromiliaCopilot/total?color=4e4c97)](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases)

在 [Releases](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases) 下载对应系统的压缩包，解压后打开 `AzurPromiliaCopilot`，不需要另外安装 Python 和 ADB。之后的版本在软件里自动更新（0.3.0 需要手动升级一次）。

[安装教程](docs/INSTALL.md)，包含桌面版、网页模式和从源码运行。

> **为什么使用模拟器？** 脚本靠 ADB 截图和点击来操作游戏。游戏放在模拟器或云手机里，脚本在后台跑，你的鼠标键盘该干嘛干嘛。

> **支持哪些服务器？** 目前只支持国服官服。模拟器分辨率必须是 1280×720 横屏。

## 正确地使用调度器

- **理解 *任务* 和 *调度器***

  每个任务独立运行，执行完会自己设置下一次运行时间。日常委托打到体力不够时，按体力恢复时间推迟自己；往厄残影次数用完，推迟到下周一 04:00；收获类任务推迟到 04:00 换日。

- **换日**

  04:00 换日时调度器先重启游戏，登录时弹出的月卡和签到会被领取，然后再运行其他任务。

- **正确地使用调度器**

  **错误用法是只开一两个任务**，手动管理任务或者开关 APC。**正确用法是打开全部**你觉得有用的任务，交给调度器，然后忘掉这个游戏。

## 修改游戏设置

对照这个表格修改游戏内的设置。

| 设置 | 值 |
| --- | --- |
| 画质 | 性能 |
| 小地图锁定模式 | 锁定方向 |
| 追踪引导线 | 永久开启 |
| 野外 BOSS 登场演出 | 关闭 |
| 操作布局 | 默认 |

队伍在日常委托、往厄残影和危机讨伐里要打得过所选难度，游戏内的自动战斗要能通关。委托开场操作的是大世界里当前的角色，开始托管前在大世界切到队伍里最强的角色。

## 如何上报 bug

- 确认使用的是最新版。
- 上传出错 log：在 `log/error` 目录下，以时间命名的 zip，包含 log.txt 和最近的截图。如果不是报错而是不符合预期的行为，提供 `log` 目录下当天的 log 和至少一张游戏截图。
- 截图左下角有 UID，发出来之前自己遮一下。

## 已知问题

- **只支持国服官服**，只支持 1280×720。
- **野外内容还没做**：大世界采集、宝箱、3D 寻路。
- **日常委托的敌人刷在自动战斗够不着的地方时**，角色会走动去找，但仍可能超时失败，失败后当天不再重试，改进中。
- **结算宝箱只按 1 倍领取**，过场动画不跳过，等它播完。
- **家园的种子目前只认普通金麦，食物只认 5 种**，改用游戏数据图标识别后可以选全部品种。
- **没处理的意外弹窗**会让任务卡住，调度器会重启游戏并重跑任务。遇到了请按上面的方法上报。

## 开发

- [开发指南](docs/DEVELOPMENT.md)：任务、页面、素材、OCR、测试的写法，和 ALAS / SRC 一样的状态循环。
- [游戏数据](docs/DATA.md)：关卡、任务、道具、配方和道具图标来自游戏自己的配置表，解出的数据在 [AzurPromiliaData](https://github.com/X-Zero-L/AzurPromiliaData)。
- [开发计划](docs/PLAN.md)，欢迎提交 PR。

> **怎么适配一个新页面？** 截一张 1280×720 的图，用 `dev_tools.asset` 裁出素材，把页面加进 `tasks/base/page.py`，写一个状态循环。具体见开发指南。

## 关于 APC

APC 是 Alasio 的一个 Mod。调度器、配置、后端、前端、日志和桌面外壳都是 Alasio 的，APC 只写游戏相关的部分：设备、识别、页面路由和任务。写法沿用 ALAS 和 SRC：任务每次运行都从屏幕读出现状再行动，不保存“做到一半”的状态；卡死或者连点过多时，调度器重启游戏并重跑任务。

## 致谢

- [Alasio](https://github.com/LmeSzinc/Alasio)：框架本体，调度器、配置、后端、前端与桌面外壳都来自它。
- [AzurLaneAutoScript](https://github.com/LmeSzinc/AzurLaneAutoScript)（ALAS）：一切的起点，任务调度与长期托管的设计。
- [StarRailCopilot](https://github.com/LmeSzinc/StarRailCopilot)（SRC）：任务结构、页面路由、战斗流程的参考，部分代码移植自 SRC。

感谢 [LmeSzinc](https://github.com/LmeSzinc) 和以上项目的所有贡献者。第三方组件见 [THIRD_PARTY.md](docs/THIRD_PARTY.md)。

## 许可

[GPL-3.0](LICENSE)
