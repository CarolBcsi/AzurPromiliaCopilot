# 开发指南

APC 是一个 [Alasio](https://github.com/LmeSzinc/Alasio) Mod，写法沿用 ALAS / SRC：状态循环、页面图、素材按钮、调度器统一处理异常。

## 环境

```bash
uv venv --python 3.13 .venv
# Alasio 用的是 APC 固定提交的构建（带前端和 APC 的补丁），不是 PyPI 上的同版本号发行：
# 从 Release 下载 alasio-*.whl，或者自己构建：python deploy/build_alasio.py --out wheelhouse
uv pip install --python .venv/bin/python wheelhouse/alasio-*.whl
.venv/bin/python deploy/check_alasio.py  # 装的是不是 deploy/alasio.lock + deploy/patches 对应的构建
uv pip install --python .venv/bin/python -r requirements.txt -r requirements-dev.txt
.venv/bin/python gui.py                  # Web 界面，端口见 config/deploy.yaml
.venv/bin/python gui.py --run apc        # 同上，并在后端启动后自动开始调度配置 apc
.venv/bin/python apc.py -t DailyQuest    # 不经 Web 直接跑一个任务，开发调试用
.venv/bin/python -m module.config.gen    # 改了 *.yaml 或 @alasio_task 之后重新生成配置
.venv/bin/python -m pytest               # 截图回放测试
```

游戏要求：官方国服，1280×720 横屏。

## 目录

| 目录 | 内容 |
| --- | --- |
| `module/device` | 设备：连接、截图、点击、应用控制 |
| `module/base` | `ModuleBase`（`appear` / `appear_then_click` / 间隔计时）、素材匹配 |
| `module/ocr` | `Ocr` / `Digit` / `DigitCounter` / `Duration` |
| `module/config/<nav>` | 配置定义：`<nav>.args.yaml`、`<nav>.tasks.yaml` 手写，其余由 `gen` 生成 |
| `tasks/base` | 页面图 `page.py`、路由 `ui.py`、通用弹窗 `popup.py` |
| `tasks/<feature>` | 一个功能一个包，任务入口用 `@alasio_task('TaskName')` 标记 |
| `assets/<feature>` | 素材目录：`asset.py`（生成）+ 模板 `NAME.webp`；整图资源 `~*.webp` 不入库 |
| `collection/<feature>` | 回放测试用的整张截图（已遮 UID） |
| `tests/<feature>` | 回放测试 |
| `dev_tools` | 素材、截图、测试辅助工具 |

## 写任务

一个任务就是一个状态循环：每一帧先判断是否到达目标，再处理该点的按钮，最后处理弹窗。

```python
from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger

from assets.mail.asset import MAIL_CLAIM_ALL, MAIL_EMPTY
from tasks.base.page import page_mail
from tasks.base.ui import UI


class Mail(UI):
    def claim_all(self):
        """
        Pages:
            in: page_mail
            out: page_mail, all attachments claimed
        """
        for _ in self.loop():
            if self.appear(MAIL_EMPTY):
                break
            if self.appear_then_click(MAIL_CLAIM_ALL, interval=3):
                continue
            if self.handle_reward():
                continue

    @alasio_task('Freebies')
    def run(self):
        self.ui_ensure(page_mail)
        self.claim_all()
        self.config.task_delay(server_update=True)
```

约定：

- **不要 `sleep`，不要按固定顺序盲点**。动画、网络延迟、弹窗都靠循环里重新截图判断来消化。
- **每次点击都带 `interval`**，避免游戏还没响应时重复点击。手动 `self.device.click(X)` 之后调用 `self.interval_reset(X)`。
- **不保存“做到一半”的状态**。任务随时可能被打断重跑，每次都从屏幕读出现状再决定做什么；领过的奖励、打过的次数由游戏界面自己体现。
- **不自己处理卡死**。循环里没点击超过 60 秒，设备层会抛 `GameStuckError`，调度器重启游戏并重跑任务；同一按钮点太多次抛 `GameTooManyClickError`，处理方式相同。真正无法继续（设置错误、资源不足且用户不允许补充）才 `raise RequestHumanTakeover`。
- **任务结束必须 `task_delay`**，否则调度器会立刻再跑一遍。每日任务用 `self.config.task_delay(server_update=True)`，等体力之类用 `task_delay(minute=...)` 或 `task_delay(target=...)`。
- 函数命名：`handle_*` 做一件事并返回是否点击了；`is_*` 只判断；`ui_*` 负责导航。文档字符串写清 `Pages: in / out`。
- 日志：`logger.hr(title, level=1..3)` 分段，`logger.attr(name, value)` 记录读到的值，`logger.info` 说明为什么点。
- 配置读取是 `self.config.Group.Arg`；写入直接赋值即保存，多个写入用 `with self.config.batch_set():`。

## 页面与路由

`tasks/base/page.py` 定义页面图：

```python
page_mail = Page(MAIL_CHECK)                       # 只在该页面出现的素材
page_menu.link(MENU_GOTO_MAIL, destination=page_mail)
page_mail.link(MENU_CLOSE, destination=page_menu)
```

任务里只需要 `self.ui_ensure(page_mail)`：先识别当前页面，再沿页面图走到目标。
任何页面都可能出现的弹窗放进 `UI.ui_additional()`，路由过程会自动处理。
未知页面只要右上角有通用的 X（`MENU_CLOSE`），路由会逐层关闭直到回到已知页面。

## 素材

素材目录用 Alasio 的格式，由命令行工具维护（与 Web 素材管理器是同一份文件）：

```bash
# 从一张 1280x720 截图上裁一个素材
python -m dev_tools.asset add assets/mail MAIL_CLAIM_ALL --source shot.png --area 1040,640,1180,680
# 同一个素材的第二种外观（动画帧、不同状态）
python -m dev_tools.asset add assets/mail MAIL_CLAIM_ALL --source shot2.png --area 1040,640,1180,680 --append
# 批量：见 dev_tools/asset.py 开头的说明
python -m dev_tools.asset batch spec.yaml
# 素材在一批截图上的命中情况，检查误识别
python -m dev_tools.match_matrix assets/mail --images collection
# 看清楚要裁哪里
python -m dev_tools.crop sheet out.png shot.png:1000,620,1220,700 --scale 3
python -m dev_tools.crop bbox shot.png:1000,620,1220,700 --thr 200
```

选素材的原则：

- 选**只在目标状态出现**、不随数值和动画变化的小区域：标题文字、固定图标、按钮上的字。避开红点、数字、头像、UID。
- `area` 是模板在截图上的位置；`search` 是搜索范围（默认 `area` 外扩 20 像素，会移动的元素才需要加大）；`button` 是点击范围（默认同 `area`，按钮比文字大时单独指定）。
- 默认匹配方式是“亮度模板 + 平均颜色”，适合不透明的 2D 界面。
- 压在 3D 场景上的半透明图标和文字（世界 HUD、主菜单、标题页）用 `--match match_template_luma`，只比形状不比颜色。
- 同一按钮有可点 / 不可点两种颜色、需要区分时用默认方式；只关心“这个按钮在不在”时用 `match_template_luma`。
- 模板尽量小而有特征，相似度默认 0.85；确实需要再调 `--similarity`。
- 压在 3D 场景上的**纯白图标**（返回箭头等），背景会随地点和昼夜变化，带背景的模板会失配：
  代码里用 `self.match_white(ASSET)`，只比较白色字形的形状。模板要从深色背景的截图上裁。

道具图标不用裁素材。游戏数据里导出了全部用到的道具图标（见 [DATA.md](DATA.md)），直接拿来在屏幕上找：

```python
from tasks.item.icon import SCALE_HOME_STRIP, ItemIcon, item_find
from tasks.item.keywords import Item

icons = [ItemIcon(Item.find(i)) for i in (310001, 310006)]      # 金麦种子、玉米种子
found = item_find(self.device.image, icons, area=SEED_STRIP, scale=SCALE_HOME_STRIP)
if icons[0] in found:
    self.device.click(found[icons[0]])
```

- `scale` 是屏幕像素与贴图原始像素之比，同一种格子是固定值（背包 `SCALE_BAG`，家园的种子 / 食物栏 `SCALE_HOME_STRIP`），新的格子量一次即可。
- 同一类图标互相很像（种子都是“布袋 + 作物”），查找时把该页面可能出现的同类图标一起传给 `item_find`，由它取最像的；只差品质的道具共用一张图，图标分不出品质。

## OCR

位置固定的单行文字用 `Ocr((x1, y1, x2, y2)).ocr_single_line(image)`，数字用 `Digit`，`47/300` 用 `DigitCounter`，时长用 `Duration`，单次约 60~100 ms。
版面不固定时才用 `detect_and_ocr`（整屏检测在低功耗设备上要几秒，尽量把区域缩小）。
OCR 的误读在子类的 `after_process` 里修正，并在注释里写出原始误读文本。

## 测试

```bash
# 把一张截图放进 collection（自动遮 UID，其他隐私区域用 --mask）
python -m dev_tools.collect /path/to/shot.png mail/list_claimable --mask 120,45,390,82
```

```python
from alasio.testing.screenshot import image
from tasks.freebies.mail import Mail

class TestMail:
    @image('mail/list_claimable.webp')
    def test_claimable(self, main: Mail):
        assert main.appear(MAIL_CLAIM_ALL)
```

测试里的模块跑在离线设备上：`device.image` 就是那张截图，`device.click()` 只记录不执行，`device.screenshot()` 会报错。
每个页面识别、每个 OCR 读数、每个“该点哪个按钮”的判断都应有对应截图的测试；收录截图前确认不含 UID、昵称等信息。

## 配置

每个 nav 一个目录 `module/config/<nav>/`，手写两份 yaml 后运行 `python -m module.config.gen`：

- `<nav>.args.yaml`：配置组和参数（类型、默认值、选项、范围）。
- `<nav>.tasks.yaml`：任务绑定哪些组、界面上怎么分卡片。调度任务需要 `Scheduler` 组，并出现在 `_index/mod_entry.yaml` 的 `scheduler_priority` 里。
- 界面文字在生成的 `<nav>_i18n.json`（`name` / `help` / `option_i18n`）、`_index/nav.index.json`、`_index/queue.index.json` 里填写，重新生成不会丢。
- 资源面板的数值是 `dashboard` nav 里 `parent: Dashboard*` 的组，任务里 `self.config.Stamina.set(120)` 写入。

## 提交前

```bash
python -m module.config.gen && git diff --exit-code module/config   # 生成物与定义一致（先检查 alasio 构建是否过期）
ruff check .
python -m pytest
```
