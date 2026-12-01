# 安装与使用

APC（AzurPromiliaCopilot）的桌面包是一个**免安装的文件夹**：里面同时放着界面程序（Electron）、
Python 运行环境（`toolkit/`）和 APC 本体，解压即可运行，不需要另装 Python 或 ADB。

## 1. 下载

在 Release 页面按系统选择一个包：

| 系统 | 文件 |
| --- | --- |
| Windows 10/11 x64 | `AzurPromiliaCopilot-<版本>-win-x64.zip` |
| Linux x64 | `AzurPromiliaCopilot-<版本>-linux-x64.tar.gz` |
| Linux arm64（RK3588 等） | `AzurPromiliaCopilot-<版本>-linux-arm64.tar.gz` |
| macOS 13+ Apple 芯片 | `AzurPromiliaCopilot-<版本>-mac-arm64.zip` |

可用同一页的 `SHA256SUMS` 校验下载是否完整：`sha256sum -c SHA256SUMS --ignore-missing`。

## 2. 解压并运行

解压后得到 `AzurPromiliaCopilot/` 文件夹，放到一个**路径不含中文和空格、有写权限**的位置
（例如 `D:\APC\`、`~/APC/`），不要放进 `Program Files`。

- **Windows**：双击 `AzurPromiliaCopilot.exe`。
- **Linux**：`./AzurPromiliaCopilot`。
- **macOS**：双击文件夹里的 `AzurPromiliaCopilot.app`。

程序文件必须留在这个文件夹里：界面程序从自己所在的位置向上查找 `config/deploy.yaml`
来确定项目目录，单独把 `.exe` / `.app` 拷走或做成快捷方式以外的“移动”都会找不到配置。
需要快捷方式时请创建快捷方式（Windows）或别名（macOS）。

## 3. 首次启动

1. 窗口显示“正在启动后端”，第一次会多等十几秒（预编译 Python 文件），之后启动只要几秒。
2. 进入主界面后左侧已有一个名为 `apc` 的配置。
3. 在左侧打开 **APC 设置 → 模拟器设置**，填写 **模拟器 Serial**：
   - `auto`：自动探测本机常见模拟器端口（只开了一个模拟器时可用）；
   - 手动填写 `127.0.0.1:端口`，例如 MuMu 12 为 `127.0.0.1:16384`，雷电为 `127.0.0.1:5555`
     （`emulator-5554` 这种写法会自动换算）。
   APC 通过 TCP 直连模拟器的 adbd，不需要也不会启动 adb 服务，不影响模拟器自带的 adb。
   模拟器需开启 ADB 调试，分辨率 1280×720 横屏。
4. 在左侧 **收获** 里查看要运行的任务（卡片右上角“已启用”，点一下可关闭），回到 **总览** 点 **启动**。

包里已预置 `config/deploy.yaml`，所以不会出现语言 / 主题向导；语言和主题可在窗口右上角切换。
不要删除 `config/deploy.yaml`，改坏了就从压缩包里拷回原来的那份。

桌面窗口通过内部令牌连接后端，**不需要也不应设置网页密码**；后端只监听 `127.0.0.1:22467`。

## 4. 只用网页 / 服务器模式

同一个文件夹也能不开窗口、用浏览器访问（例如放在 Linux 服务器或开发板上）。

1. 编辑 `config/deploy.yaml` 的 `Backend` 段：
   ```yaml
   Backend:
     Host: 0.0.0.0        # 只本机访问保持 127.0.0.1
     Port: 22467
     Password: 至少8位的密码  # 不设密码时浏览器访问 /api 一律被拒绝
   ```
2. 启动：
   - Linux / macOS：`./toolkit/bin/python3 gui.py`
   - Windows：`toolkit\python.exe gui.py`
3. 浏览器打开 `http://<机器IP>:22467/`，输入密码登录（登录状态保留 7 天）。

没有配置 SSL 时只允许本机和局域网地址（10.x、172.16-31.x、192.168.x 等）访问；
要从公网访问必须同时配置 `WebuiSSLKey` / `WebuiSSLCert`，或者走 VPN / 反向代理。
密码连续输错 5 次，该 IP 会被锁定 10 分钟。修改 `deploy.yaml` 后需重启才生效。

systemd 示例（`/etc/systemd/system/apc.service`，路径和用户按实际修改）：

```ini
[Unit]
Description=AzurPromiliaCopilot
After=network-online.target

[Service]
User=apc
WorkingDirectory=/opt/AzurPromiliaCopilot
ExecStart=/opt/AzurPromiliaCopilot/toolkit/bin/python3 -s gui.py
Restart=on-failure
RestartSec=5
# Ctrl+C 语义：先优雅停止正在运行的任务
KillSignal=SIGINT
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload && sudo systemctl enable --now apc
journalctl -u apc -f        # 启动日志；运行日志在 log/ 目录
```

想让机器重启后自动开始托管，在启动命令后加 `--run 配置名`（多个用逗号分隔），例如
`gui.py --run apc`：后端起来后会自动点下该配置的「启动」。这个选项需要已设置 `Backend.Password`。

## 5. 升级

APC 会自己更新：启动时和每天 03:50 例行重启时自动更新到最新版本（先停下正在运行的任务，
更新后重启后端再接着运行）。运行中每 5 分钟检查一次，有新版本时左侧 **更新** 页面会提示，
也可以在那里手动检查和更新。

- 更新源是 GitHub 上本项目的 `packs` 分支。国内网络连 GitHub 不稳定，连不上时更新页显示错误，
  不影响使用，之后会自动重试；一直连不上就用下面的手动方式升级。
- 更新的是 APC 本身（任务、素材、配置项）和 Alasio（后端、网页界面）。Python 运行环境和窗口程序
  只随安装包更新，需要时发布说明里会提示重新下载。
- 改动过的 APC 文件会在下次启动时被还原；配置（`config/`）和日志（`log/`）不受影响。
- 不想更新：把 `config/deploy.yaml` 里 `Update` 段的 `AutoUpdate` 改成 `false`（自动和手动更新都关闭），
  重启 APC 生效。例行重启的时间是同一段的 `AutoRestartTime`，`null` 为不重启。
- 从源码运行（`git clone`）也会更新：已跟踪的文件会被换成发布版本。用来开发的检出请关闭更新，
  见[开发指南](DEVELOPMENT.md#发布与更新)。

手动升级（换文件夹）：

1. 关闭 APC（窗口右上角关闭，或停止服务）。
2. 解压新版本到新文件夹。
3. 把旧文件夹里的 **`config/` 整个复制过去覆盖**（里面是你的配置 `*.db` 和 `deploy.yaml`），
   需要的话把 `log/` 也带上。
4. 运行新版本，确认无误后删除旧文件夹。

不要把新版本解压覆盖到旧文件夹上：旧版本多出来的文件会残留。

## 6. 系统提示与常见问题

安装包**没有代码签名**，首次运行会被系统拦一下：

- **Windows**：SmartScreen 提示“Windows 已保护你的电脑”时点 **更多信息 → 仍要运行**。
  杀毒软件误报时把整个文件夹加入信任。
- **macOS**：从浏览器下载的文件带隔离标记，直接打开会提示“已损坏”或“无法验证开发者”。
  在终端执行一次（路径按实际修改）：
  ```bash
  xattr -dr com.apple.quarantine ~/APC/AzurPromiliaCopilot
  ```
  然后再打开 `AzurPromiliaCopilot.app`。`.app` 必须留在 `AzurPromiliaCopilot` 文件夹里，
  不要拖进“应用程序”。
- **Linux**：若启动时报 `SUID sandbox helper` / `Running as root without --no-sandbox`，
  用 `./AzurPromiliaCopilot --no-sandbox` 启动；不想加参数可执行
  `sudo chown root:root chrome-sandbox && sudo chmod 4755 chrome-sandbox`。
  无图形界面的机器请用第 4 节的网页模式。

其他：

- **窗口一直停在“正在启动后端”或提示后端退出**：多半是端口 22467 被占用（例如另一个 APC
  或网页模式的实例还在运行）。关掉它，或改 `config/deploy.yaml` 的 `Backend.Port`。
  详细原因看 `log/<日期>_gui.txt`。
- **运行出错**：任务日志在 `log/<日期>_apc.txt`，出错截图打包在 `log/error/`，反馈问题时一并附上。
- **数据位置**：所有配置和日志都在这个文件夹内，删除文件夹即完全卸载
  （窗口位置等界面缓存另在用户目录 `AzurPromiliaCopilot` 文件夹下，可一并删除）。
