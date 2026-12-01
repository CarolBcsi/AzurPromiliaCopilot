# 游戏数据（关键字）

APC 的关卡名、任务名、道具名和图标模板来自游戏自身的配置表，做法同 SRC 的 `keyword_extract`：离线解包 → 生成 Python 关键字模块 → 提交进仓库。运行时只 import 生成的模块，**不依赖数据仓库**。

## 数据来源

- 解包工具：私有仓库 `AzurPromiliaData`（`promilia-data`），只读官方 APK 与游戏已下载的 `files/.res`。
- 当前客户端的表在两个加密 MMap 文件里：`table_data.bytes`（2264 张表，raw_streaming 包）和字符串池 `vstring.bytes`（raw_base 包）。国服 1.0.1 只有简体中文文本。
- `jp` 来自官方日服 PC 客户端（Yostar，1.0.2，资源 3075915，只有日语）：两区 2264 张表结构相同，APC 用到的表行 ID 全部对齐，日语按“表结构相同 + 行 ID 相同”的文本键合并，不按位置猜。`cn` 始终以国服为准；`jp` 只用于界面标签和将来的日服，日服版本落后于国服，个别字段（18 个道具图标、危机推荐属性）不同。两区都没有英文，`en` 为空字符串（`text('en-US')` 回落到中文）。
- 生成物头部写明数据版本，例如 `# Data: client 1.0.1, resources 2868078.3292500.3292500.3292500.3292500`（static.default.raw_base.raw_nostreaming.raw_streaming；`jp` 文本来源见数据仓库投影的 `manifest.json` → `extra_texts`）。
- 已与实机截图文字逐字核对：日常委托 3/3、危机讨伐 8/8、往厄残影 1/1、日/周活跃 20/20（目标值、积分一致）、游记任务 8/8（经验一致）、生产建筑 3/3、订单标题 11/11。

## 游戏更新后重新生成

```bash
# 在 AzurPromiliaData 仓库（APK、.res 路径按本机）
V=3292500   # 新的资源版本号，见游戏标题页 ResVer 或 .res/*/ManifestFiles
promilia-data inventory --apk $APK --res $RES --client-version 1.0.1 --out output/client-$V
promilia-data unpack --apk $APK --res $RES --index output/client-$V/index.sqlite3 --out output/raw-$V
promilia-data decode-tables --apk $APK --res $RES --index output/client-$V/index.sqlite3 \
  --client-version 1.0.1 --raw-index output/raw-$V/raw-index.json --out output/tables-$V
promilia-data project-current output/tables-$V --apk $APK --res $RES \
  --index output/client-$V/index.sqlite3 --icons --data-version $V --out output/apc-$V \
  --extra-texts output/tables-jp   # 可选：日服 decode-tables 输出，填 jp（见 AzurPromiliaData README）

# 在 APC
python -m dev_tools.keyword_extract --data /path/to/AzurPromiliaData/output/apc-$V   # 或 APC_DATA=...
python -m dev_tools.keyword_extract --data ... --check   # 生成物与数据一致时退出码 0
python -m module.config.gen                               # 若配置选项由关键字生成
```

`decode-tables` 的 `lua-schema-check.json` 会把 Lua 访问器的列号与表头逐列比对；更新后出现 `mismatched` 说明表结构变了，先看 diff 再提交。生成器只改有变化的文件，并删除不再引用的图标。

## 生成的模块

所有类都继承 `module/ocr/keyword.py` 的 `Keyword`：`id`（游戏表 ID）、`name`（变量名 `类名_ID`，可作配置选项值）、`cn` / `en` / `jp`。手写的类在各包的 `classes.py`，其他文件不要手改。

| 包 | 类 | 内容（游戏表） |
| --- | --- | --- |
| `tasks/dungeon/keywords` | `DailyDungeonTab`、`DailyDungeon`、`DailyStage` | 日常委托页签（基础材料 / 首领挑战 / 武备获取）；关卡家族（银光闪闪 …，20 个），`difficulties`、每个难度的 `stage_id` / `dungeon_id` / `stamina` / `recommended_level` / `unlock`，`reward_preview`（`dungeon_material*`） |
| `tasks/crisis/keywords` | `CrisisStage`、`CrisisDifficulty` | 危机讨伐 46 关：`kind`（regular / surprise）、`difficulty`、`recommended_level`、`cost`（难度 II 为 1 晶钥石 `currency 411`，III 为 1 异辉晶钥石 `412`）（`dungeon_crisiscrusade*`） |
| `tasks/weekly/keywords` | `WeeklyBoss`、`WeeklyStage` | 往厄残影首领（暗焰兽 …）及各难度消耗（40 原初之流）、推荐等级（`dungeon_weekly`） |
| `tasks/daily/keywords` | `ActivityQuest` | 日常 / 周常活跃 20 条：`tab`、`target`（进度分母）、`points`（x20 / x40）、`jump`（`activity`） |
| `tasks/battle_pass/keywords` | `BattlePassTask` | 游记任务：`tab`（daily / weekly / season）、`target`、`exp`（`battle_pass_task`） |
| `tasks/home/keywords` | `HomeBuilding`、`HomeProduct`、`HomeCooking`、`HomeSeed`、`HomeFood`、`HomeOrder` | 建筑组；制造配方（产出、材料、时间）；烹饪配方（如小份波波饼：4 金麦，10 秒，5 个品质的产出）；种子（普通金麦种子：900 秒，每颗收 4）；食物；订单（需求、奖励；同名订单有多条，用 `find_all`） |
| `tasks/item/keywords` | `Item`、`Currency`、`resolve_item()` | 以上模块引用到的道具 / 货币：`quality`、`type`、游戏图标路径 `icon`、模板 `icon_file` |
| `assets/item/icons/` | — | 道具图标，`<源 PNG sha256 前 16 位>.webp`，最长边 128 px，带透明通道；`index.json` 记录 图标路径 → 文件、源尺寸、使用它的道具 |

道具引用统一为 `(table, id, amount)`，如 `('currency', 3, 30)` = 30 原初之流，用 `resolve_item(ref)` 取对象。

## 在任务里使用

```python
from tasks.dungeon.keywords import DailyDungeon
from tasks.item.keywords import Item

stage = DailyDungeon.find(self.config.DailyDungeon.Stage)   # 配置值是 'DailyDungeon_101'
cost = stage.stage(2).stamina                                # 30

for row in self.ocr_rows():                                  # OCR 结果
    keyword = DailyDungeon.find_ocr(row.ocr_text)            # 容错：NFKC、去空白标点、包含、相似度
```

- `find(x)`：关键字对象 / ID / 变量名 / 任意语言的原文（规范化后完全相等），找不到抛 `KeywordNotFound`。
- `find_ocr(text, candidates=..., threshold=0.75)`：OCR 用，先精确，再“OCR 文本包含唯一关键字”（`银光闪闪 II`），再相似度；可用 `candidates` 限定为当前页签。
- 图标识别：`Item.icon_file` 是透明背景的完整图标，屏幕上的图标会缩放并叠在品质底板上，匹配前先按格子大小缩放模板、用 alpha 作掩码。

## 在配置生成里使用（`module/config/gen.py`）

选项列表和翻译在生成时从关键字注入，yaml 里只写默认值：

```yaml
# module/config/combat/combat.args.yaml
DailyDungeon:
  args:
    Stage:
      value: DailyDungeon_101
      option: [DailyDungeon_101]   # 由 gen.py 覆盖
```

```python
# module/config/gen.py
from alasio.config_dev.parse.base import args_yaml_postprocess, i18n_json_postprocess
from alasio.ext.deep import deep_set


class Generator(IndexGenerator):
    @args_yaml_postprocess('combat')
    def daily_dungeon_options(cls, data):
        from tasks.dungeon.keywords import DailyDungeon
        options = [d.name for d in sorted(DailyDungeon.all(), key=lambda d: (d.tab_keyword.sort, d.sort))]
        return deep_set(data, keys='DailyDungeon.args.Stage.option', value=options)

    @i18n_json_postprocess('combat')
    def daily_dungeon_i18n(cls, data):
        from tasks.dungeon.keywords import DailyDungeon
        for d in DailyDungeon.all():
            for lang in ('zh-CN', 'en-US'):
                # en 暂无数据时 text() 回落到中文
                label = f'{d.tab_keyword.text(lang)} - {d.text(lang)}'
                data = deep_set(data, keys=['DailyDungeon', 'Stage', lang, 'option_i18n', d.name], value=label)
        return data
```

## 注意

- ID 是游戏策划表 ID，同一版本内稳定；与 2025 年测试版历史导出（`PotRooms/AzurPromiliaData`）大量不同（历史 812 个道具 ID 中 633 个在当前客户端已不存在），不要沿用历史 ID。
- 名称以游戏表为准，旧代码里的简称不同：订单“狼神石俑批量委托”需求道具是 `迷你狼神石俑`，“兽肉收购”是 `新鲜的兽肉`；金麦有 普通 / 优质 / 卓越 / 完美 / 臻品 五个品质道具；旧代码的“危机金券 / 蓝券”在游戏里叫 晶钥石 / 异辉晶钥石。
- 消耗写的是表里的配置值；实测体力在领取奖励时扣除，`reward_preview` 只是展示，不是掉落概率。
