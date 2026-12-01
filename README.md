# AzurPromiliaCopilot (APC)

《蓝色星原：旅谣》国服的 Alasio Mod。运行在 Linux ARM64 主机，通过指定 ADB 实例执行日常、周常、领取和已适配的原生自动战斗。默认入口是 `DailyRoutine` 和 `WeeklyRoutine`，地图往返只是独立诊断任务。

项目仍在实机适配阶段。任务引擎、配置、页面路由、Web、桌面客户端和 CI 已接通，不代表所有游戏内容都已验证。关卡的可用性以 `stage_registry()` 和 Web 配置页为准：缺少原生自动战斗或结算证据的关卡不能启用，未完成任务不会计为成功。

## 运行

在当前开发板上进入 `/root/redroid-phone/AzurPromiliaCopilot`。首次运行 `./bootstrap.sh` 和 `./bootstrap-ocr.sh`，安装锁定的 Alasio、Python 依赖和 OCR 模型。Alasio 默认检出位置为 `/root/game-script-refs/Alasio`，可用 `ALASIO_SOURCE` 指定。

```bash
./run                                # 一次完整任务，包括需要时打开游戏
./run daily
./run weekly
./run activity                       # 读取并领取活跃度奖励
./run battle-pass                    # 共用任务经验和奖励一键领取
./run mail
./run home
./run --serial 127.0.0.1:15562 status
./run start                          # 只启动/回到世界
./run restart-game                   # 冷启动客户端并回世界
./run stop-game                      # 只关闭当前实例的游戏进程
./run map-round-trip --repeat 3
./run schedule --interval 60 --count 1
./run schedule --interval 60 --forever
```

`schedule` 使用 Alasio 的实际任务队列、SQLite 配置和下次执行时间。`--interval` 单位为分钟；常驻模式可以用 Ctrl+C 停止。每个 ADB 端口有各自的配置和执行锁。普通失败有重试上限和冷却，资源不足会安排下次检查，已核验结果与进行中状态分别持久化。

每日重置为 `Asia/Shanghai 04:00`，周重置为周一同一时间。新日首次执行重启游戏，月卡弹窗在启动阶段处理。重启不删除游戏、登录状态、资源或容器数据卷。

## Web 与 App

```bash
.venv/bin/python dashboard.py --serial 127.0.0.1:15562 --allow-control
```

访问 `http://127.0.0.1:22467`。端口沿用系列约定：ALAS `22267`、SRC `22367`、APC `22467`，OCR `22268` 独立保留。Web 提供任务开关、执行/停止、单次 Actions、资源观测趋势与运行日志。持续调度不设自动到期时间；显式 `unattended24h` 模式才使用 24 小时限时。

接口仅绑定回环地址，有来源校验和 CSRF 防护，不要直接暴露到公网。远程客户端通过 SSH 转发访问。PWA 可安装；Electron 客户端及各平台构建说明见 [app/README.md](app/README.md)。GitHub Actions 执行 ARM64 离线测试并构建桌面包，不包含游戏、用户数据、原始截图或 Python 环境。

开机启动配置见 [deploy/systemd/README.md](deploy/systemd/README.md)。Web 与可选的连续调度服务分开启用；后者通过现有 Supervisor 启动，复用同一设备锁。Web 的停止操作不会被服务立即反向重启，服务也不会接管其他进程启动的任务。

## 解包元数据

独立只读提取工具为 `X-Zero-L/AzurPromiliaData`，不依赖 APC。原始资源、字节码和导出结果留在独立仓库的忽略目录，不复制进自动化项目。

```bash
./run metadata /root/AzurPromiliaData/output/historical-422f7d9 --allow-historical --dataset stages --id dungeon_entrust:1
```

元数据命令无需 ADB，也不占用运行中脚本的设备锁。接口校验导出文件的大小/SHA256、客户端版本和资源版本，提供源 ID、名称、难度、图标引用等描述性查询。历史数据默认拒绝运行时使用；这不是自动启用副本或覆盖已校准消耗的开关。

当前国服资源清单、脚本原始包以及选定 UnityCN 图标已经实际离线提取。完整当前关卡/道具原生表和 VString 映射仍待解析。`PotRooms/AzurPromiliaData@422f7d9` 是历史结构参考，不能当作当前版本的掉落、消耗和页面顺序。

## 副本参数

每个关卡有独立的启用、日常/周常周期、优先级、难度、次数、资源上限、保留量和奖励倍率。预算跨重试持久化，不因重启重新发放。只领取已有资源支付的奖励，不购买体力、不花费付费货币。

战令任务不依赖购买状态；通过游戏的一键领取处理当前可领取奖励。是否完成战令任务、是否还有可领奖励分别记录。周常登录天数、资源不足和关卡不可用均保留为待完成，不能仅凭点击按钮或未看到红点宣称完成。

## 任务约定

- `module/main.py` 负责调度与生命周期钩子，`module/config/` 保存参数、任务定义和生成的索引；`module/map_task.py` 使用 `@alasio_task('MapRoundTrip')` 注册。修改声明后，从 Mod 根目录运行 `.venv/bin/python -m module.config.gen`。
- `module/device.py` 实现 Alasio 的 `DeviceBase`。当前坐标系为原生横屏 1280×720、rotation 0、国服包 `com.manjuu.promilia`。实际输入前校验前台窗口和显示。另一实例使用 `--serial` 或 `APC_SERIAL`。
- `module/vision.py` 只根据画面分类；`module/lifecycle.py` 根据识别结果决定启动、等待、返回或停止。世界、主菜单、设置、地图及标题各有独立视觉依据。任务必须确认到达目标页；未知遮罩、过期登录与未识别更新会留下失败记录，避免盲点。
- 日志位于 `log/`，配置位于 `config/`，每轮结构化观察、动作、置信度和结果位于 `runs/`。原始截图保存在宿主的 `state/script-assets/`，运行代码只携带小块 HUD 特征。截图回放覆盖相似界面、未知状态、触摸失败和重试上限。

## 移动与验证

`./run track` 从同一实例连续取两帧，报告固定朝向小地图上的地形相对位移。`./run walk-probe` 是短距移动实验，尚不是通用 3D 寻路。正式副本优先使用游戏原生自动战斗，必须确认开关、战斗状态、胜利、奖励和退出。

```bash
.venv/bin/python -m pytest -q tests
```

已验证的组合为 RK3588 自建 ReDroid、游戏 APK 1.0.1 (2645521)、1280×720、锁定方向小地图。更新游戏或改变 HUD 尺寸后，先跑 `status`、截图回放和单次往返，再开定时任务。

原始 1280×720 PNG 按 SHA256 不可变保存于 `../state/script-assets/originals/`；模板裁剪与导出文件另存，保留原图哈希、坐标和来源记录。回放夹具是本机私有数据，CI 缺少夹具时明确跳过，不伪造截图。

## 当前验收

- 银光闪闪 II：完整自主进本、原生自动战斗、领取、资源核验、返回已实测；每日队列已核验五次胜利和 150 点体力消耗。领取前中断可续结算，已有领取记录只允许只读复核，不能重发领取。
- 活跃度：日常 100/100 与全部五档宝箱已实测。两次确认目标及奖励完成后不再扫描可选任务；完整列表诊断仍可单独运行。换日后读取新的进度，周常未完成内容不会直接标成完成。
- 家园：生产/采集收取、升级提示处理、使用已有材料提交订单和金币增加已实测。喂食、自动排产和不足材料获取仍未完成。
- 战令：日/周/本期任务页和奖励页已接入；共用任务经验及一键奖励领取已实测，未完成任务与可领取奖励分开统计。
- 登录奖励：04:00 后的 90/1/20 奖励与七日签到原图已采集，处理器和启动串联通过回放；完整换日链路仍需后续实机回归。
- 往厄残影 暗焰兽 II：入口和资源限制已识别，本账号场内未观察到原生自动战斗，保持不可启用；不能把它算作已完成适配。

以上不等于已达到所有副本和全天候无人值守的验收标准。实际失败、未核验的结算、未支持的任务会显示在日志和仪表盘中。
