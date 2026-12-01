# 源码安装与开发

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

## 调试命令

```bash
./run --serial 127.0.0.1:15562 status
./run daily
./run weekly
./run schedule --forever
.venv/bin/python -m module.config.gen
.venv/bin/python -m pytest -q tests
cd app
npm ci
npm test
```

`module/main.py` 管理生命周期和调度，`module/routine.py` 编排任务，`module/config/` 保存声明和生成索引。
`assets/` 的模板保留来源哈希；`tools/script_assets.py` 保存不可变原图和精确裁剪。
回放使用 `APC_CAPTURE_STORE=/path/to/script-assets`，私有原图不存在时明确跳过。

发布构建及首次启动约定见 [桌面端](../app/README.md)。执行计划见 [PLAN.md](PLAN.md)。
