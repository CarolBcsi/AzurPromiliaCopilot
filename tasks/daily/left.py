"""
What keeps the daily activity below its 100 points: the daily quests still open, and the tasks that would do them but
are off. Many a task is off in a new config, 养成 for one, and nothing said that three daily quests wait for it. Only
told, nothing is switched on.
"""
from alasio.base.timer import getnow
from alasio.logger import logger

from module.base.lang import game_lang
from module.config.texts import player_lang, setting_name, task_name, words
from tasks.daily.calls import ACTIVITY_FULL, daily_quests
from tasks.daily.keywords import (
    ActivityQuest_2, ActivityQuest_3, ActivityQuest_4, ActivityQuest_5, ActivityQuest_6,
    ActivityQuest_7, ActivityQuest_8, ActivityQuest_9, ActivityQuest_10, ActivityQuest_11)

# Tasks that do a daily quest, the one made for it first. A quest without one is not named with a task
QUEST_TASKS = {
    ActivityQuest_2: ('Dungeon', 'EventSim'),
    ActivityQuest_3: ('Grow',),
    ActivityQuest_4: ('Grow',),
    ActivityQuest_5: ('Grow',),
    ActivityQuest_6: ('KiboCatch', 'KiboCollect'),
    # The enemies of a stage count too: 0 to 15 of 30 after two stages of Crisis, production 12-23
    ActivityQuest_7: ('Dungeon', 'Crisis', 'WorldFight', 'ParticleFarm'),
    ActivityQuest_8: ('Crisis',),
    ActivityQuest_9: ('KiboDuel',),
    # A production of any kind, the forge and the orders of Home among them
    ActivityQuest_10: ('HomeProduce', 'HomeCook', 'HomeMill', 'Home'),
    ActivityQuest_11: ('WorldFight', 'BossDaily'),
}
# {task: (group, arg)}, the switch a task needs besides its own
QUEST_SWITCHES = {'Grow': ('Grow', 'DailyQuest')}


def quests_open(rows):
    """
    Args:
        rows (list[QuestRow]): The daily quests after the claim

    Returns:
        list[ActivityQuest]: Those that are not done. One that is not in the list is open as far as is known
    """
    done = {row.quest for row in rows if row.state in ('claimable', 'claimed')}
    seen = {row.quest for row in rows}
    missing = [quest for quest in daily_quests() if quest not in seen]
    if missing:
        logger.warning(f'Daily quests not found in the list: {[quest_name(quest) for quest in missing]}')
    return [quest for quest in daily_quests() if quest not in done]


def quest_name(quest):
    """The words of the game, what the player sees there"""
    return (quest.jp if game_lang() == 'jp' else quest.cn) or quest.cn


def switch_off(config, task, lang):
    """
    Returns:
        str: What to switch on for `task` to do its daily quest: its name, or its name and a setting. '' if it is on
    """
    if config.cross_get(task, 'Scheduler', 'Enable', default=False) is not True:
        return task_name(task, lang)
    if task in QUEST_SWITCHES:
        group, arg = QUEST_SWITCHES[task]
        if config.cross_get(task, group, arg, default=True) is not True:
            return f'{task_name(task, lang)} - {setting_name(group, arg, lang)}'
    return ''


def quests_left(config, points, rows, lang):
    """
    Args:
        config:
        points (int): Daily activity
        rows (list[QuestRow]): The daily quests after the claim
        lang (str): Of the words

    Returns:
        tuple[str, str]: The line of the log, '' with nothing to tell, and the text of the card
    """
    if points >= ACTIVITY_FULL:
        return '', words(lang, '已满', 'full', '達成済み')
    groups, reach = {}, points
    for quest in quests_open(rows):
        off = [switch_off(config, task, lang) for task in QUEST_TASKS.get(quest, ())]
        if off and all(off):
            groups.setdefault(off[0], []).append(quest)
            continue
        groups.setdefault('', []).append(quest)
        reach += quest.points
    reach = min(reach, ACTIVITY_FULL)
    comma, semicolon = words(lang, '、', ', ', '、'), words(lang, '；', '; ', '；')
    names = [name for name in groups if name]
    parts = []
    for name in [*names, *([''] if '' in groups else [])]:
        text = comma.join(quest_name(quest) for quest in groups[name])
        if name:
            text += words(lang, f'（「{name}」没有开启）', f' ("{name}" is off)', f'（「{name}」がオフ）')
        parts.append(text)
    can = words(lang, *(
        ('开着的任务够做满 100 点', 'The tasks that are on can reach 100', 'オンのタスクだけで100に届きます')
        if reach >= ACTIVITY_FULL else
        (f'开着的任务最多做到 {reach} 点', f'The tasks that are on reach {reach} at most',
         f'オンのタスクだけでは最大{reach}までです')))
    line = (words(lang, '日活跃', 'Daily activity', 'デイリー活躍度') + f' {points}/{ACTIVITY_FULL}'
            + words(lang, '，还没完成：', ', still open: ', '、未達成：') + semicolon.join(parts)
            + words(lang, '。', '. ', '。') + can)
    if not names or reach >= ACTIVITY_FULL:
        return line, can
    card = words(lang, f'{comma.join(names)} 没有开启，最多 {reach} 点', f'{comma.join(names)} off, {reach} at most',
                 f'{comma.join(names)}がオフ、最大{reach}')
    return line, card


def quests_left_tell(config, points, rows):
    """
    One line in the log and the card 日常还差 (DailyLeft).
    """
    line, card = quests_left(config, points, rows, player_lang(config))
    if line:
        logger.info(line)
    with config.batch_set():
        config.DailyLeft.Progress = points
        config.DailyLeft.Eta = card
        config.DailyLeft.Time = getnow()
