# APC Desktop

## 下载与启动

从 [Releases](https://github.com/X-Zero-L/AzurPromiliaCopilot/releases) 下载对应平台文件，解压或运行安装包。Linux AppImage 需先授予可执行权限：

```bash
chmod +x AzurPromiliaCopilot-*-linux-arm64-desktop.AppImage
./AzurPromiliaCopilot-*-linux-arm64-desktop.AppImage
```

使用普通桌面用户启动，不以 root 运行，不关闭 Chromium 沙箱。安装包未签名；macOS 未公证。

## 本地版

Linux ARM64 的 `desktop` 包内置 CPython 3.13、固定版本 Alasio、OCR 和模型、ADB、scrcpy 以及 APC 后端。要求 glibc 2.35+。首次打开选择“本地运行”，填写 ADB 地址，程序自动解包到用户数据目录并启动控制台；不调用系统 Python，不在线安装依赖。

“允许执行任务”决定是否开放控制按钮。打开 App 本身不会点击游戏；必须在控制台开始任务。端口占用会报告错误，不接管或停止已有服务。

运行环境位于用户数据目录的 `backends/<version>/`，持久数据位于 `backend-state/{config,log,runs,state}`。换版本共享持久数据，不覆盖配置。关闭 App 只结束它自己启动的控制台；停止已启动的自动化任务应先点控制台“停止”。

## 远程客户端

Windows、macOS 和 Linux x64 的 `remote-client` 包不包含本地 Python 后端。首次选择“连接服务”，填写已有 APC 服务地址。

后端默认仅监听回环地址。远程访问可先建立 SSH 转发：

```bash
ssh -N -L 22467:127.0.0.1:22467 user@backend-host
```

App 连接 `http://127.0.0.1:22467/`。不要直接把未认证的控制接口开放到公网。

## 设置与更新

“帮助 → 连接设置”更换连接方式；“帮助 → 检查更新”检查当前稳定版或测试版通道，并打开 Release 下载页。更新是下载新安装包后替换应用，任务数据不随包删除。

用户数据目录：

- Linux：`${XDG_CONFIG_HOME:-~/.config}/azur-promilia-copilot/`
- Windows：`%APPDATA%/azur-promilia-copilot/`
- macOS：`~/Library/Application Support/azur-promilia-copilot/`

高级用法支持 `--url`、`--backend-dir`、`--serial`、`--port`、`--allow-control`、`--config`。优先级为命令行、环境变量、用户配置。`APC_DASHBOARD_URL` 和 `APC_BACKEND_DIR` 可选择外部服务或已有源码安装。

## 构建

```bash
npm ci
npm test
```

Linux ARM64 完整包先从仓库根目录构建后端：

```bash
.venv/bin/python tools/build_desktop_backend.py --version 0.2.0-beta.1 --output app/build/backend --smoke-test
```

正式平台矩阵由 `.github/workflows/apc.yml` 生成。它在安装包中验证后端解包、Python/OCR 导入、控制台启动与只读状态。其他平台不会带入 ARM64 后端。

推送与 `package.json` 一致的 `v<version>` 标签触发 `release.yml`：构建全部平台、生成清单和 SHA256、上传草稿、核对服务器端文件摘要，最后发布。手工 dry-run 只生成产物，不创建 Release；测试版本标记为 prerelease。

完整后端、远程客户端的差异写入每个 Release 的 `manifest.json`，不根据文件名猜测兼容性。
