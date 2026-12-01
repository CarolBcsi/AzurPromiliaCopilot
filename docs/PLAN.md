# APC 开发计划

## 目标

APC 是一个标准的 Alasio Mod：打开任务开关后，从启动游戏开始全自动完成蓝色星原：旅谣的日常、周常和长草内容，
功能完成度对标 ALAS / SRC；Web 与桌面 App 直接使用 Alasio 的前端与外壳，体验不低于 ALAS / SRC 现有 Web。

## 架构

| 层 | 位置 | 说明 |
| --- | --- | --- |
| 框架 | `alasio`（固定提交构建的 wheel） | 调度器、配置与 i18n 生成、后端、前端、日志、素材管理器、更新器 |
| 设备 | `module/device` | 直连 adbd（Alasio 纯 Python ADB 客户端）、截图、点击 / MaaTouch 连续触控、应用控制、卡死与连点保护 |
| 基础 | `module/base` `module/ocr` | `appear` / `appear_then_click` 状态循环、素材匹配、OCR（单行识别为主，检测为辅） |
| 路由 | `tasks/base` | 页面图 `Page` + `ui_goto` / `ui_ensure`，弹窗统一处理 |
| 任务 | `tasks/*` | 每个调度任务一个模块，`@alasio_task` 标记入口，读屏决定下一步，可随时重入 |
| 配置 | `module/config/<nav>` | `*.args.yaml` / `*.tasks.yaml` 手写，其余生成；zh-CN / en-US |
| 素材 | `assets/<folder>` | Alasio 素材目录格式：`asset.py` + 模板 webp；整图资源 `~*.webp` 不入库 |

写法约定（同 ALAS / SRC）：任务不保存“进行中”的中间状态，每次运行都从屏幕读出现状再行动；
出错由调度器统一处理——卡死或连点过多则重启游戏并重跑任务，连续失败则请求人工接管。

## 任务清单

| 任务 | 内容 | 状态 |
| --- | --- | --- |
| RestartGame | 启动游戏、登录、04:00 换日后的月卡与签到弹窗、回到主界面 | 已合并；冷启动与换日实机验证中 |
| DailyQuest | 日常 / 周常活跃：逐条识别任务（对应游戏表 ID）、领取任务与活跃宝箱 | ✓ 实机跑通 |
| BattlePass | 普罗米利亚游记：任务经验与奖励一键领取、读取等级 | ✓ 实机跑通 |
| Freebies | 邮件、每日签到；第二批：活动任务、星之旅录、商城免费礼包、成就 | 邮件 / 签到 ✓ 实机跑通；第二批开发中 |
| Dungeon | 日常委托刷体力：关卡 / 难度 / 次数 / 体力保留，原生自动战斗 | 代码完成，实机验证中 |
| Weekly | 往厄残影：Boss、难度、每周 3 次奖励 | 代码完成，实机验证中 |
| Crisis | 危机讨伐：关卡、晶钥石 | 代码完成，实机验证中 |
| Home | 家园：一键收取、订单、种植、烹饪、投喂 | 代码完成，实机验证中 |
| DataUpdate | 资源面板：体力、货币、门票 | 待做（依赖战斗页面的体力读取） |

任务优先级：`RestartDevice > RestartGame > Freebies > Home > Weekly > Crisis > Dungeon > DailyQuest > BattlePass > DataUpdate`。
产生任务进度的任务（战斗、家园）结束时会唤起 DailyQuest 与 BattlePass 领取。

## 里程碑

1. **M1 框架** ✓：设备层、基础层、OCR、素材工具、配置生成、Alasio 前后端启动并加载 APC。
2. **M2 路由与登录**：页面图、通用关闭（X / 返回箭头）、确认弹窗 ✓；冷启动到主界面、更新 / 公告 / 掉线弹窗随长跑补齐。
3. **M3 收获类任务**：DailyQuest、BattlePass、Freebies（邮件 / 签到）✓；第二批免费奖励、DataUpdate 进行中。
4. **M4 战斗类任务**：Dungeon、Crisis、Weekly 实机跑通（进本、自动战斗、结算、领取、退出）。
5. **M5 家园**：收取、订单、种植、烹饪、投喂实机跑通。
6. **M6 游戏数据** ✓：当前版本 2264 张配置表全部解出，生成关卡 / 任务 / 道具 / 配方关键字与图标模板，并入日服客户端的日文名（见 [DATA.md](DATA.md)）；配置选项由关键字生成。
7. **M7 Web / App / 发布**：桌面包与 CI ✓（win / linux x64 / linux arm64 / mac arm64）；Web 文案与体验打磨进行中；在线更新源（Alasio pack 通道）待仓库公开后启用。
8. **M8 稳定性**：跨 04:00 连续托管，修到不需要人管；补充更多截图方案（nemu_ipc / ldopengl / DroidCast）。

每个任务的验收标准：由调度器启动，从任意常见页面开始，实机连续跑通；截图回放测试覆盖识别逻辑。
