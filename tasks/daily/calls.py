"""
When 日常委托 activity (DailyQuest) and 游记 (BattlePass) are claimed. Both run before the other tasks once they are due
(scheduler_priority), so when they are due decides. Few visits, none missed:

- after a task that may have finished a daily quest that is still open, at once: quests_call()
- after any other task that can have raised activity or 游记 points at the latest before APC waits, when nothing else is
  due: quests_ran() keeps the claims owed, the scheduler asks quests_claim()
- once the day has its 100 points every 4 hours at most: 游记, and DailyQuest for the points of the week. With 100 of
  them as well DailyQuest rests until 02:30
- once after 02:30 whatever else waits: quests_delay(). What ends between then and the server update is claimed at once
- a claim whose own look found that nothing the tasks can still do before the server update gives it anything rests
  until then: claim_rests(). Only the looks of quests_delay() come, each of them decides anew. A new process does not
  know it and looks once
"""
from datetime import timedelta

from alasio.base.timer import getnow
from alasio.logger import logger

from module.base.server_day import server_day
from tasks.daily.keywords import ActivityQuest

ACTIVITY_FULL = 100
# The last claim of the day, 90 minutes before the server update: the task running then ends first
DEADLINE = '02:30'
# Nothing is done yet at the server update, the first look comes later or with the first quests_call()
FIRST = '06:00'
# Minutes to the next look while points are missing: in the day, and after the deadline
RETRY = 120
RETRY_LATE = 30
# Between two claims on a day that has its 100 points. Not one a day: at 02:30 many a PC is off
PAUSE = timedelta(hours=4)
CLAIMS = ('DailyQuest', 'BattlePass')
# Tasks after which there is nothing new to claim: they do nothing in the game but look. A task missing here costs a
# visit, one too many a claim that comes hours later. RestartGame is none of them, the login of the day counts
NO_POINTS = ('CloudLogin', 'PresetApply', 'Notify', 'DailyReport', 'FeedbackPack', 'RestartDevice', 'StopGame',
             'StopDevice', 'GotoMain', 'DataUpdate', 'Planner', 'KiboPlanner')
# {server day: the daily quests DailyQuest saw not done}, only for this process: a new one looks once more
_open = {}
# The claims that did not follow yet on what tasks did. A new process does not know what the last one left
_owed = set(CLAIMS)
# {claim: when it ran last}, only for this process
_ran = {}
# {claim: the server day it rests}, only for this process
_rest = {}


def daily_quests():
    """
    Returns:
        list[ActivityQuest]:
    """
    return [quest for quest in ActivityQuest.all() if quest.tab == 'daily']


def quests_seen(rows):
    """
    Args:
        rows (list[QuestRow]): All daily quests after the claim. One that was not recognised, or is not in the list,
            could be open: nothing is known then
    """
    _open.clear()
    if {row.quest for row in rows} == set(daily_quests()):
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
    A task did something the daily quests and 游记 count: claim it now while points are missing, else before APC waits,
    see quests_ran(). Does nothing for a disabled task.

    Args:
        config:
        *quests (ActivityQuest): Daily quests it may have finished, none for any. Both claims take 0.5 to 1.5 min: not
            now for one that is done already, or not one of today
    """
    if not activity_open(config):
        return
    left = _open.get(server_day())
    if quests and left is not None and not left.intersection(quests):
        logger.info('No daily quest left for this, claimed before APC waits')
        return
    for task in CLAIMS:
        if not is_resting(task):
            config.task_call(task, force_call=False)


def claim_looks(task):
    """
    A look begins. Its rest is over until it finds the same again: right after the server update the page can still show
    the day before (12-27 04:00:02), and a look that fails knows nothing.

    Args:
        task (str): One of CLAIMS

    Returns:
        str: The server day it looks at, for claim_rests()
    """
    _rest.pop(task, None)
    return server_day()


def claim_rests(task, day):
    """
    Args:
        task (str): One of CLAIMS, it has all there is to get before the next server update
        day (str): From claim_looks(): a look that goes on over the update knows nothing of the new day
    """
    logger.info(f'{task} has all of today, it rests until the server update')
    _rest[task] = day


def is_resting(task):
    """
    Args:
        task (str): One of CLAIMS

    Returns:
        bool:
    """
    return _rest.get(task) == server_day()


def quests_ran(config, task):
    """
    The scheduler tells every task that ran, failed ones too: they may have come far.

    Args:
        config:
        task (str):
    """
    if task in CLAIMS:
        _owed.discard(task)
        _ran[task] = getnow()
        if task == 'DailyQuest':
            # 游记 counts the activity
            _owed.add('BattlePass')
    elif task not in NO_POINTS:
        _owed.update(CLAIMS)
    if is_late(config):
        quests_claim(config)


def quests_claim(config):
    """
    Call the claims that are owed. The scheduler does before it waits for a task that is not due yet.

    Returns:
        bool: If one is due now. False if none is owed or can wait, or they are disabled or paused
    """
    owed = [task for task in CLAIMS if task in _owed and not can_wait(config, task)]
    # Called once: one that fails has the retries of the scheduler
    _owed.difference_update(owed)
    called = [task for task in owed if config.task_call(task, force_call=False)]
    return bool(called)


def can_wait(config, task):
    """
    Args:
        config:
        task (str): One of CLAIMS

    Returns:
        bool: If a later claim gets the same: this one rests, or the day has its 100 points and is not over
    """
    if is_resting(task):
        return True
    if is_late(config) or activity_open(config):
        return False
    config.WeeklyActivity.update()
    if task == 'DailyQuest' and config.WeeklyActivity.Value >= ACTIVITY_FULL:
        return True
    return task in _ran and getnow() - _ran[task] < PAUSE


def is_late(config):
    """
    Returns:
        bool: If the last claim of the day is over and the server update is next
    """
    return config.servertime.get_next_update('04:00') < config.servertime.get_next_update(DEADLINE)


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
    config.task_delay(minute=RETRY_LATE if is_late(config) else RETRY, server_update=[DEADLINE, FIRST])
