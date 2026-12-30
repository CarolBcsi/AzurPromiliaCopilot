"""
The star-links of the day and of the week (KiboCaughtToday, KiboCaughtWeek): what KiboCatch still has to do.

APC adds its own catches. The game counts every one, those of the player and of the minigames too: on 12-28 it showed
8/10 while APC knew of 4, on 12-29 it was done and KiboCatch still went out for 3. So wherever a page of the game with
such a quest is read, its number is taken over: 日常委托 (1 a day, 10 a week) and 游记 (20 a week).
"""
from alasio.logger import logger

from module.base.server_day import next_reset, server_now
from tasks.battle_pass.keywords import BattlePassTask_1001210
from tasks.daily.keywords import ActivityQuest_6, ActivityQuest_1005

QUEST_COUNTS = {ActivityQuest_6: 'KiboCaughtToday', ActivityQuest_1005: 'KiboCaughtWeek'}
# Seconds after the server update a page may still show the day before (12-27 04:00:02)
STALE_SECONDS = 600


def kibo_count_shown(config, name, target, shown=0, done=False, now=None):
    """
    Args:
        config:
        name (str): KiboCaughtToday or KiboCaughtWeek
        target (int): Of the quest. The game counts no further, so a done one only tells that there were as many
        shown (int): The number beside it, 0 also if it was not read
        done (bool): If its reward can be claimed or was
        now (float): Unix time, None for the present
    """
    if next_reset(now) - server_now(now).timestamp() > 86400 - STALE_SECONDS:
        return
    group = getattr(config, name)
    group.update()
    own = group.Value
    if done:
        count = max(own, target)
    elif 0 < shown < target:
        count = shown
    else:
        count = min(own, target - 1)
    if count != own:
        logger.info(f'{name}: the game counts {count}{" or more" if done else ""}, APC {own}')
        group.set(count)


def quests_kibo_count(config, rows):
    """
    Args:
        config:
        rows (list[QuestRow]): Quests of 日常委托, a quest that is not among them tells nothing
    """
    for row in rows:
        if name := QUEST_COUNTS.get(row.quest):
            kibo_count_shown(config, name, row.quest.target, row.current, row.state in ('claimable', 'claimed'))


def pass_kibo_count(config, shown=0, done=False):
    """
    Args:
        config:
        shown (int): Of 星结20只奇波 in the week tab of 游记
        done (bool):
    """
    kibo_count_shown(config, 'KiboCaughtWeek', BattlePassTask_1001210.target, shown, done)
