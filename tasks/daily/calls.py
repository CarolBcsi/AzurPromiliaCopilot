"""
When 日常委托 activity (DailyQuest) and 游记 (BattlePass) are claimed. Both run before the other tasks once they are due
(scheduler_priority), so when they are due decides: after what earned points while the 100 points of the day are open,
and always once before the server update, whatever else waits.
"""
from alasio.logger import logger

from module.base.server_day import server_day

ACTIVITY_FULL = 100
# The last claim of the day, 90 minutes before the server update: the task running then ends first
DEADLINE = '02:30'
# Nothing is done yet at the server update, the first look comes later or with the first quests_call()
FIRST = '06:00'
# Minutes to the next look while points are missing: in the day, and after the deadline
RETRY = 120
RETRY_LATE = 30
# {server day: the daily quests DailyQuest saw not done}, only for this process: a new one looks once more
_open = {}


def quests_seen(rows):
    """
    Args:
        rows (list[QuestRow]): All daily quests after the claim. One that was not recognised could be any: nothing is
            known then
    """
    _open.clear()
    if rows and all(row.quest is not None for row in rows):
        _open[server_day()] = {row.quest for row in rows if row.state not in ('claimable', 'claimed')}


def activity_open(config):
    """
    Returns:
        bool: If the daily activity is below 100 points, as DailyQuest read it last this game day
    """
    config.DailyActivity.update()
    return config.DailyActivity.Value < ACTIVITY_FULL


def quests_call(config, *quests):
    """
    A task did something the daily quests and 游记 count: claim it now while points are missing, else the last claim of
    the day takes it. Does nothing for a disabled task.

    Args:
        config:
        *quests (ActivityQuest): Daily quests it may have finished, none for any. A claim takes 1.5 min: not for one
            that is done already, or not one of today
    """
    if not activity_open(config):
        return
    left = _open.get(server_day())
    if quests and left is not None and not left.intersection(quests):
        logger.info('No daily quest left for this, claimed with the next one')
        return
    config.task_call('DailyQuest', force_call=False)
    config.task_call('BattlePass', force_call=False)


def quests_delay(config, retry=False):
    """
    Delay DailyQuest or BattlePass to its next look.

    Args:
        config:
        retry (bool): If points are missing
    """
    if not retry:
        config.task_delay(server_update=[DEADLINE, FIRST])
        return
    late = config.servertime.get_next_update('04:00') < config.servertime.get_next_update(DEADLINE)
    config.task_delay(minute=RETRY_LATE if late else RETRY, server_update=[DEADLINE, FIRST])
