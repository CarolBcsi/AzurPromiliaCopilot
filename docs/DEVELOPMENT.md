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
- **每次点击都带 `interval`**，避免游戏还没响应时重复点击。代码算出来的按钮（列表的行、OCR 结果）用 `self.click_interval(X, interval=2)`；手动 `self.device.click(X)` 之后调用 `self.interval_reset(X)`。
- **不保存“做到一半”的状态**。任务随时可能被打断重跑，每次都从屏幕读出现状再决定做什么；领过的奖励、打过的次数由游戏界面自己体现。
- **不自己处理卡死**。循环里没点击超过 60 秒，设备层会抛 `GameStuckError`，调度器重启游戏并重跑任务；同一按钮点太多次抛 `GameTooManyClickError`，处理方式相同。真正无法继续（设置错误、资源不足且用户不允许补充）才 `raise RequestHumanTakeover`。
- **任务结束必须 `task_delay`**，否则调度器会立刻再跑一遍。每日任务用 `self.config.task_delay(server_update=True)`，等体力之类用 `task_delay(minute=...)` 或 `task_delay(target=...)`。
- 函数命名：`handle_*` 做一件事并返回是否点击了；`is_*` 只判断；`ui_*` 负责导航。文档字符串写清 `Pages: in / out`。
- 日志：`logger.hr(title, level=1..3)` 分段，`logger.attr(name, value)` 记录读到的值，`logger.info` 说明为什么点。
- 配置读取是 `self.config.Group.Arg`；写入直接赋值即保存，多个写入用 `with self.config.batch_set():`。

## 通用部件

列表、计数器、输入框、世界交互行、配置旁的文件都有现成的部件，写法同 SRC，功能里不要再各写一份：

| 场景 | 用法 | SRC / ALAS |
| --- | --- | --- |
| 有滚动条的列表 | `Scroll(条的区域, color=(255, 255, 255), drag_area=列表)`：`set_top(main)`、`next_page(main)`、`at_bottom(main)`。条只是指示条、拖不动时给 `drag_area`，拖列表本身（反方向，按条与列表的比例） | `module/ui/scroll.py` |
| 没有滚动条的列表、格子、横条 | `DragList(name, area, direction='down', drag_vector=, drag_area=)`：`drag(main)` 拖一次、等停稳、返回是否动了（到头为 False）；`insight(main, find)` 一直拖到 `find()` 返回结果，到头返回 None；`drag_to_start(main)` | `module/ui/draggable_list.py` |
| 加减计数器 | `self.ui_ensure_index(目标, letter=Digit(...), next_button=加, prev_button=减)`，一次点够差值再读；到不了（数量上限）返回 False | `tasks/base/ui.py` `ui_ensure_index` |
| 要用键盘的大数量 | `self.ui_input_number(数量, button=输入框, letter=Digit(...))`，经 `self.device.input_text()`；功能里不写 `adb_shell('input ...')` | ALAS `module/device/input.py` |
| OCR 文字对应关键字 | `Ocr(...).matched_ocr(image, 关键字类, candidates=...)`，结果有 `.matched_keyword`、`.button`；误读写进子类的 `OCR_REPLACE` / `OCR_MATCH`，注释写原始误读 | `module/ocr/ocr.py` |
| 世界 HUD 的交互行 | 继承 `WorldInteract`：`interact_row(WorldInteraction_1011)` 返回行或 None，`interact_until_gone(WorldInteraction_31)` 点到行消失；关键字是游戏 world_interact 表的 `WorldInteraction`，`{0}`（填入的名字）和 HUD 上另写的文字（宝箱）在 `tasks/map/interact.py` 里对上 | `tasks/combat/interact.py` |
| 配置旁的 JSON 文件 | `ConfigFile(self.config, 'teleports')`：`load()`（没有文件时警告并返回 `{}`）、`save(dict)`（带版本、原子写） | ALAS stored args |

松手后会吸附到整行的列表（活动列表就是）：比半行短的拖动会弹回原处，`Scroll` 默认的 `drag_threshold = 0.05`
到不了两行之间的位置，反复小拖动直到 `GameTooManyClickError`（2026-12-03 实机）。给它一个子类，把 `drag_threshold`
设到一行在进度里占的比例以上（行高 ÷ (列表总长 − 可视高度)，各页签取最大），中间位置停在最近的一行，到顶 / 到底仍要真到头，
例子是 `tasks/daily/activity.py` 的 `ActivityScroll`（一行占 0.14 / 0.19，取 0.2）。`tests/sim.py` 的
`SimList(snap=True, click_limit=12)` 按实机的方式吸附，用它测这种列表。

多帧的循环（点了再读、拖了再看）用 `tests/sim.py` 的 `SimDevice` 测：屏幕由 `render()` 按点击和拖动后的状态画出；
`clock` 夹具让时间变假，Timer 不用真等。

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

## 发布与更新

发布：改 `deploy/VERSION`，提交后推送标签 `v<版本号>`。`Release` 工作流依次构建 Alasio、更新包和四个平台的
安装包，安装包都通过冒烟测试后把更新包推到 `packs` 分支，并建草稿 Release。更新包推上去就生效（草稿未发布也一样），
预发布版本号也会推给所有安装。

应用内更新是 Alasio 的 pack 更新，不走 git：

- 更新源是 `module/config/_index/mod_entry.yaml` 的 `Update.mirrors`，即 `packs` 分支经
  raw.githubusercontent.com 的地址（以 `/packrepo` 结尾）。客户端用 Range 请求读 `packrepo/latest.pack`、
  `packrepo/<版本>/full.pack`、`packrepo/<新>/update_<旧>.pack`，依赖读同级的 `packdep/<名字>/`。
  `packs` 分支每次发布被换成一个孤立提交，只有当前这一套包。
- 版本号是“发布线”上的提交：`deploy/build_packs.py` 把每个发布标签做成一个提交，树是安装包里的 mod 文件
  （不含 `tests/`、`collection/`、`deploy/` 等，规则在 `deploy/assemble.py`），作者和时间取自标签，同一个标签每次
  得到同一个版本号。最近 10 个发布有到最新版的增量包，更老的从完整包重建。
- 通道只更新 mod 文件和 `pack_deps`（alasio、msgspecerror）。alasio 是 APC 自己构建的 wheel：构建时放进 pack
  server 的缓存，代替 PyPI 上的同版本号发行，产物逐文件与 wheel 比对；补丁变了而版本号没变，客户端按新的索引
  校验并替换文件。`requirements.txt` 里其他依赖变了，通过更新升级的安装里仍是旧包，这种发布要让用户下载新安装包
  （构建时会警告）。
- 安装包里的 mod 文件和 `.pack/` 账本来自同一次构建（`assemble.py --release-tree`），装好就是对应的发布版本；
  打包时不要改受管的文件（例如 `config/deploy.template.yaml`），否则首次启动会被还原。
- **开发用的检出**在 `config/deploy.yaml` 设 `Update: AutoUpdate: false`。否则后端每次启动和每天 03:50 都会把已跟踪的
  文件校验成最新的发布版本，未提交和未发布的改动会被覆盖。

手动发布更新包（工作流用不了时），在要发布的标签上：

```bash
# wheel -> deploy/.build/wheelhouse，构建用的 Alasio 检出 -> deploy/.build/alasio（pack server 从检出运行）
python deploy/build_alasio.py
uv venv /tmp/pack --python 3.13
uv pip install --python /tmp/pack "alasio[pack,backend] @ file://$PWD/deploy/.build/wheelhouse/alasio-2.0.7-py3-none-any.whl" -c requirements.txt
/tmp/pack/bin/python deploy/build_packs.py    # 输出 deploy/.build/packs：site/、release-tree.tar、channel.json
# 本地看一眼：把 site/ 的内容放进 <目录>/pack/，python -m alasio.deploy_dev.pack_server.serve --root <目录>
cd deploy/.build/packs/site && git init -q -b packs && git add -A && git commit -qm "Update packs v<版本号>"
git push -f https://github.com/X-Zero-L/AzurPromiliaCopilot.git packs
```

第二个更新源（国内）：把同一份 `site/` 传到能对 Range 请求回 206 的静态存储（jsDelivr 不行），`latest.pack` 和
`manifest.json` 最后传；腾讯云 COS 可以直接用 pack server 自带的发布（`build_packs.py` 写的配置里加 `Publish` 段，
见 `alasio/deploy_dev/pack_server/model.py`，密钥走环境变量），它会先传包、最后换 `latest.pack`，旧版本的包保留一段时间。
然后在 `Update.mirrors` 里加一组，各组并行探测，客户端记住先响应的那个。`mod_entry.yaml` 会被 `gen` 重写，不能留注释，
工作流里上传步骤的位置见 `release.yml` 的 `publish-packs` 末尾。

```yaml
  mirrors:
    global:
      github: https://raw.githubusercontent.com/X-Zero-L/AzurPromiliaCopilot/refs/heads/packs/packrepo
    cn:
      <名字>: https://<国内地址>/packrepo
```

## 提交前

```bash
python -m module.config.gen && git diff --exit-code module/config   # 生成物与定义一致（先检查 alasio 构建是否过期）
ruff check .
python -m pytest
```
