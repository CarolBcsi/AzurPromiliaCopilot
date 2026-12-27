"""
What 日常委托 feeds Grow, and whether a run of it is worth a Grow run.

Grow spends 星脉结晶 (item type 400: characters and 灵子), 灵粹 (type 401) and pieces of gear (一键装备, then their
enhancement), 尤尼, and 星语果 / runes no commission gives. A claim of a commission gives what its rewardShow lists:
结晶萃取 the crystals, 千锤百炼 the 灵粹, 银光闪闪 尤尼, the boss stages 尤尼 and a crystal next to ascension materials
Grow never spends, 武备获取 gear. Grow notes what it ran short of (config/<name>.grow.json); a commission run calls it
only for drops of that, at most once in Grow.DungeonInterval hours (12-22: four Grow runs of 6 min each after the
runs of 结晶萃取 between 04:53 and 07:08 pushed DailyQuest past the slot after the server update).
"""
import time

from alasio.logger import logger

from module.config.config_file import ConfigFile
from module.config.texts import game_name
from module.notify import text

# Item types of the bag (item.type)
CRYSTAL_TYPE = 400
ESSENCE_TYPE = 401
UNI = ('currency', 2)
# What Grow can run short of: crystal (characters, 灵子), gear (灵粹, the pieces), uni, fruit (kibo, no commission gives
# it)
KINDS = ('crystal', 'gear', 'uni', 'fruit')
# A piece of gear that could not be put on in so many runs in a row waits for the next version, its materials go on
REFUSED_RUNS = 2
# What a new piece of gear is better in (tasks/planner/gear_value.py Gain.what): zh, en, ja
GAIN_TEXT = {
    'damage': ('全队伤害', 'more squad damage', 'チームの総ダメージ'), 'hp': ('生命', 'more HP', 'HP'),
    'defence': ('防御', 'more defence', '防御力')}
# Swaps the record holds: those of two days with room to spare, the report of a day comes hours after its end
SWAPS_KEPT = 20


def stage_drops(stage):
    """
    Args:
        stage (DailyStage | EventStage): A difficulty of a 日常委托 stage, a stage of an event

    Returns:
        set[str]: What Grow spends among what a claim gives, kinds of KINDS
    """
    kinds = item_kinds(stage.rewards)
    if getattr(stage, 'gear', None):
        kinds.add('gear')
    return kinds


def item_kinds(refs):
    """
    Args:
        refs (Iterable[tuple]): (table, id, ...) of the game data

    Returns:
        set[str]: What Grow spends among them, kinds of KINDS
    """
    from tasks.item.keywords import Item
    kinds = set()
    for ref in refs:
        table, item_id = ref[0], ref[1]
        if (table, item_id) == UNI:
            kinds.add('uni')
        elif table == 'common_item':
            item = Item.find_or_none(item_id)
            if item is None:
                continue
            if item.type == CRYSTAL_TYPE:
                kinds.add('crystal')
            elif item.type == ESSENCE_TYPE:
                kinds.add('gear')
    return kinds


def grow_file(config):
    return ConfigFile(config, 'grow')


def swap_text(swap, lang='zh-CN'):
    """
    Args:
        swap (dict): Of GrowWear.gear_swaps
        lang (str): Of module.config.texts.LANGS

    Returns:
        str: '源千代：燃铁之响 +8 换成暗华缭乱，从 +2 起全队伤害更高，现在 +2'
    """
    names = GAIN_TEXT.get(swap['what'])
    who, old, new = (game_name(swap[key], lang) for key in ('who', 'old', 'new'))
    out = text(lang, f'{swap["who"]}：{swap["old"]} 换成{swap["new"]}' if swap['old'] else
               f'{swap["who"]}：空位穿上{swap["new"]}',
               f'{swap["who"]}: {swap["new"]} for {swap["old"] or "an empty slot"}',
               f'{who}：{old} を{new}に変更' if swap['old'] else f'{who}：空き枠に{new}を装備')
    if names is not None:
        since = text(lang, f'从 +{swap["from"]} 起', f' from +{swap["from"]} on',
                     f'+{swap["from"]} から') if swap['from'] else ''
        out += text(lang, f'，{since}{names[0]}更高', f', {names[1]}{since}', f'、{since}{names[2]}が上がります')
    out += text(lang, f'，现在 +{swap["level"]}', f', now +{swap["level"]}', f'、現在 +{swap["level"]}')
    if swap['set']:
        out += text(lang, f'；规划的套装{swap["set"]}有 {swap["pieces"]} 件了，4 件一起效果才完整',
                    f'; {swap["pieces"]} pieces of the planned set {swap["set"]} now, all of its effect takes 4',
                    f'；計画のセット{game_name(swap["set"], lang)}は{swap["pieces"]}個目です。'
                    '4個そろうと完全な効果になります')
    return out


def grow_record(config, short, now=None, loose=None, kibo=None, refused=None, swaps=()):
    """
    Note the end of a Grow run and what it ran short of.

    Args:
        config:
        short (set[str]): Kinds of KINDS
        loose (dict | None): GrowWear.gear_left(), planned gear that lies in the bag, for the report of the day; None if
            this run did not look
        kibo (list[dict] | None): Grow.kibo_ready(), queued kibo that can replace one of the team now, for the report
        refused (list[dict] | None): GrowWear.gear_refused
        swaps (list[dict]): GrowWear.gear_swaps, kept beside those of the runs before: the report is of a whole day
        now (float): Epoch seconds
    """
    now = time.time() if now is None else now
    logger.attr('GrowShort', sorted(short))
    file = grow_file(config)
    swaps = [*(file.load().get('swaps') or []), *swaps][-SWAPS_KEPT:]
    file.save({'time': int(now), 'short': sorted(short), 'loose': loose or {},
               'kibo': kibo or [], 'refused': refused or [], 'swaps': swaps})


def grow_wanted(config, drops, now=None):
    """
    Args:
        config:
        drops (set[str] | None): What the commission runs gave, kinds of KINDS; None if not known (a main quest stage)
        now (float): Epoch seconds

    Returns:
        bool: If Grow is worth a run for them
    """
    record = grow_file(config).load()
    if not record or 'time' not in record:
        # Never noted: Grow has not run since this came in
        return True
    if drops is not None:
        short = set(record.get('short') or ())
        useful = drops & short
        if not useful:
            logger.info(f'Commission drops {sorted(drops)}, Grow was short of {sorted(short)}: no Grow run')
            return False
    # Dungeon asks, which does not have this group: as an attribute it is the default
    hours = config.cross_get('Grow', 'Grow', 'DungeonInterval', default=3)
    now = time.time() if now is None else now
    age = now - int(record['time'])
    if hours and age < hours * 3600:
        logger.info(f'Grow ran {age / 3600:.1f} h ago, under Grow.DungeonInterval {hours} h: no Grow run')
        return False
    return True
