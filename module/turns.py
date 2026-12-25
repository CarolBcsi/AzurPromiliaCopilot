"""
Turns between the open-ended tasks.

Some tasks have no end of their own for weeks: 大世界探索, 采集, 宝箱, 刷微粒, 全图逛街, 养成活动, 主线剧情, 支线,
奇波收集, farming a kibo.
In a fixed order the first of them that is due keeps all others from running (12-2026: Chest not once in the month).
Here they come after every ordinary task and share the time that is left:

- a run is a slice, it ends at the time limit of the task and then calls `turn_delay()`;
- the next slice goes to the task that had the least time today for its share, on a tie in the order of OPEN_ENDED;
- StoryQuest only runs when none of the others is due, whatever time they had;
- the tasks for the 探索度 get twice the time of another one by default (setting TaskTurns.ExploreShare): WorldExplore,
  and KiboCollect until every species was star-linked once. One that found nothing in its last 30 minutes has the time
  of any other task until it finds something or the day is over (12-22..12-25: 354 min of WorldExplore on challenges it
  could not win, while KiboCollect, three new species in the 14 min of its only run, waited for a first turn);
- one that can leave before its limit asks `turn_gives_way()`: an ordinary task that is due waits until the slice had
  its 30 minutes, except for the few that cannot wait.

The time each task had today is measured by the scheduler, config/<config name>.turns.json.

A stop of the scheduler waits for the running task. An open-ended one does not make the player wait for the rest of
its slice: its time limit is a `TurnLimit`, which is up as soon as a stop is requested. So the task ends where it
looks at its time anyway, between two stops of a route and never in a fight, a claim or a catch, and the scheduler
keeps it due for its next turn.

An ordinary task that can take long (BY_UNITS) ends the same way: between two units of its work it asks
`turn_stopped()`, goes the usual way out without the rest and is due again. The other tasks run to their end.
"""
import math
import time
from datetime import timedelta

from alasio.backend.worker.bridge import BackendBridge
from alasio.base.timer import Timer, getnow
from alasio.logger import logger

from module.config.config_file import ConfigFile

# First what is there for a short time only and what brings the most 探索度 a minute, then the short ones: what is left
# of them after a slice is little
OPEN_ENDED = ('KiboRare', 'KiboCollect', 'Chest', 'Gather', 'WorldExplore', 'ParticleFarm', 'Stroll', 'BossDaily',
              'KiboCatch', 'EventSim', 'SideQuest', 'StoryQuest')
# Ordinary tasks that took more than 10 minutes in the logs of 12-2026, or do one fight or one walk after the other. A
# unit is a duel, a fight, a lesson, a visit, a shop. Not here:
# - HomeProduce works through one plan, and what it notes at its end is only right for all of it
# - KiboGrow may roll KiboGrow.MutationBudget 因子突变 on a kibo each run: due again on the same day it would roll more
BY_UNITS = ('KiboDuel', 'Abyss', 'Training', 'Dungeon', 'Crisis', 'Weekly', 'MainQuestClear', 'WorldTrial', 'KiboSkill',
            'Grow', 'Affinity', 'Explore', 'Shop', 'Home')
# Of OPEN_ENDED, the one that waits for all others
LAST = 'StoryQuest'
RESET = '04:00'
# A running task is not interrupted by another open-ended one before this many minutes, see Config.task_switched()
SLICE_MINUTES = 30
# Ordinary tasks that do not wait for the rest of these minutes: stamina that is full gets lost, a restart and the
# report have the time the player chose. Near the reset none waits, what it claims may be gone after it
URGENT = ('RestartDevice', 'RestartGame', 'DailyReport', 'Dungeon')
RESET_NEAR_MINUTES = 60
# An exploration task without a find for so long has no bigger share any more, see exploring()
FRUITLESS_SECONDS = 30 * 60
# A slice shorter than this that wants another one at once found nothing to do
SHORT_SLICE_SECONDS = 60
SHORT_SLICE_DELAY = 5


class TurnRecord:
    """Seconds each open-ended task ran since the last reset"""

    def __init__(self, config):
        self.config = config
        self.file = ConfigFile(config, 'turns')

    def load(self):
        """
        Returns:
            dict[str, float]:
        """
        return self._today('used')

    def fruitless(self):
        """
        Returns:
            dict[str, float]: Seconds each task ran since it found something, only those that ran without
        """
        return self._today('fruitless')

    def add(self, task, seconds, found=None):
        """
        Args:
            task (str):
            seconds (float):
            found (int): Turn.found, None if the task does not tell
        """
        used, fruitless = self.load(), self.fruitless()
        used[task] = round(used.get(task, 0) + seconds, 1)
        if found:
            fruitless.pop(task, None)
        elif found is not None:
            fruitless[task] = round(fruitless.get(task, 0) + seconds, 1)
        self.file.save({'day': self._day(), 'used': used, 'fruitless': fruitless})

    def _today(self, key):
        if not self.file.exists():
            return {}
        data = self.file.load()
        rows = data.get(key)
        if data.get('day') != self._day() or not isinstance(rows, dict):
            return {}
        return {k: float(v) for k, v in rows.items() if isinstance(v, (int, float))}

    def _day(self):
        return self.config.servertime.get_last_update(RESET).isoformat()


class Turn:
    """The task of OPEN_ENDED or BY_UNITS that runs now, None in any other and between two tasks"""

    def __init__(self, task):
        self.task = task
        self.start = time.perf_counter()
        # If the task was told to end because of a stop, see stop_requested()
        self.stopped = False
        # What the task got done in this turn, None if it does not tell, see turn_found()
        self.found = None

    def is_kept(self):
        return time.perf_counter() - self.start < SLICE_MINUTES * 60

    def stop_requested(self):
        """
        For the task, at a point where it may end. The first yes holds until the end of the turn, also if the player
        takes the stop back: the task may be on its way out already.

        Returns:
            bool: If the player asked the scheduler to stop
        """
        if not self.stopped and BackendBridge().scheduler_stopping.is_set():
            self.stopped = True
            logger.info(f'{self.task} ends here: a stop was requested. It goes on in its next turn')
        return self.stopped


def turn_stopped(config):
    """
    Args:
        config (Config):

    Returns:
        bool: If the task that runs has to end now because of a stop, False in one that is in neither OPEN_ENDED nor
            BY_UNITS
    """
    turn = getattr(config, 'turn', None)
    return turn is not None and turn.stop_requested()


def turn_found(config, count):
    """
    Something is done in the turn that runs now: a place collected, a challenge won, an egg, a species caught for the
    first time. A task that wants to be measured by it (exploring()) says 0 at its start: a turn that ends in an error
    counts too.

    Args:
        config (Config):
        count (int):
    """
    turn = getattr(config, 'turn', None)
    if turn is not None:
        turn.found = (turn.found or 0) + count


class TurnLimit(Timer):
    """
    Time limit of an open-ended task, up as well when a stop is requested. Pass the object on, a number worked out
    from it does not know of the stop.
    """

    def __init__(self, config, seconds=math.inf):
        """
        Args:
            config (Config):
            seconds (float): Default no limit, only a stop ends the task
        """
        super().__init__(seconds)
        self.config = config

    def reached(self):
        return turn_stopped(self.config) or super().reached()

    def part(self, seconds):
        """
        Returns:
            TurnLimit: Started, for a part of the task: `seconds` from now, at most what is left of this one
        """
        return TurnLimit(self.config, min(seconds, self.limit - self.current_time())).start()


def time_up(limit):
    """
    Args:
        limit (Timer | float | None): A float is a time.time()

    Returns:
        bool:
    """
    if limit is None:
        return False
    return limit.reached() if isinstance(limit, Timer) else time.time() >= limit


def open_ended_tasks(config, used):
    """
    Args:
        config (Config):
        used (dict[str, float]): TurnRecord.load()

    Returns:
        list[str]: OPEN_ENDED without a KiboCatch that is an ordinary task now: outside of its farm mode it ends with
            the target of the day, and in farm mode the first round after 04:00 has better odds for 异色
    """
    out = list(OPEN_ENDED)
    if config.cross_get('BossDaily', 'BossDaily', 'ClearsPerBoss', default=1) <= 1 or not used.get('BossDaily'):
        out.remove('BossDaily')
    if config.cross_get('KiboCatch', 'KiboCatch', 'Mode', default='codex') != 'farm' or not used.get('KiboCatch'):
        out.remove('KiboCatch')
    return out


def exploring(config, fruitless):
    """
    Args:
        config (Config):
        fruitless (dict[str, float]): TurnRecord.fruitless()

    Returns:
        set[str]: Tasks with the bigger share: they are for the 探索度, and they get on with it
    """
    out = {'WorldExplore'}
    value, total = (config.cross_get('Dashboard', 'KiboCollected', arg, default=0) or 0 for arg in ('Value', 'Total'))
    # Afterwards it catches the same species again, for 星识经验. No total: it never ran
    if not total or value < total:
        out.add('KiboCollect')
    return {task for task in out if fruitless.get(task, 0) < FRUITLESS_SECONDS}


def sort_turns(config, tasks, turn=None):
    """
    Args:
        config (Config):
        tasks (list[TaskItem]): Tasks that are due, by priority
        turn (Turn): The task that runs now

    Returns:
        list[TaskItem]: The ordinary tasks as they were, then the open-ended ones by turn
    """
    if not any(t.TaskName in OPEN_ENDED for t in tasks):
        return tasks
    record = TurnRecord(config)
    used = record.load()
    names = open_ended_tasks(config, used)
    explore = max(config.cross_get('Alas', 'TaskTurns', 'ExploreShare', default=2), 1)
    bigger = exploring(config, record.fruitless())

    def key(item):
        name = item.TaskName
        kept = turn is not None and turn.task == name and turn.is_kept()
        share = explore if name in bigger else 1
        return name == LAST, not kept, used.get(name, 0) / share, names.index(name)

    ordinary = [t for t in tasks if t.TaskName not in names]
    return ordinary + sorted((t for t in tasks if t.TaskName in names), key=key)


def turn_gives_way(config):
    """
    For an open-ended task that can leave before its time limit, but pays minutes for leaving and coming back: EventSim
    between two days of a run. The tasks that only end at their limit do not ask.

    Args:
        config (Config):

    Returns:
        bool: If the task should leave for one that is due. In the first SLICE_MINUTES only for one that cannot wait
    """
    if turn_stopped(config):
        return True
    # First of all, it takes in what the player changed in the GUI
    if not config.task_switched():
        return False
    turn = getattr(config, 'turn', None)
    if turn is None or not turn.is_kept():
        return True
    pending = [t.TaskName for t in config.get_task_schedule()[0]]
    if turn.task not in pending:
        logger.info(f'{turn.task} was switched off or put off')
        return True
    open_ended = open_ended_tasks(config, TurnRecord(config).load())
    ordinary = [name for name in pending if name not in open_ended]
    near = config.servertime.get_next_update(RESET) - getnow() < timedelta(minutes=RESET_NEAR_MINUTES)
    urgent = ordinary if near else [name for name in ordinary if name in URGENT]
    if urgent:
        logger.info(f'{turn.task} leaves for {urgent[0]}, which cannot wait')
        return True
    logger.info(f'{turn.task} goes on for its {SLICE_MINUTES} minutes, waiting: {ordinary}')
    return False


def turn_delay(config, more):
    """
    End of a slice of an open-ended task, instead of task_delay().

    Args:
        config (Config):
        more (bool): True if there is more to do: the task stays due and gets its next turn. Not "in a minute": with
            nothing else to do the scheduler would close the cloud game for that minute.
            False if it is done for today.
    """
    if more:
        config.task_delay(target=getnow())
    else:
        config.task_delay(server_update=True)


def turn_keep_due(config, task):
    """
    After a turn that a stop ended: whatever delay the task has set, there is more to do. A delay of a few minutes
    stays, it has its reason (a challenge that is still on the screen).

    Args:
        config (Config):
        task (str):
    """
    next_run = config.cross_get(task, 'Scheduler', 'NextRun')
    if next_run is None or next_run > getnow() + timedelta(minutes=SHORT_SLICE_DELAY):
        config.task_delay(target=getnow(), task=task)


def other_task_due(config):
    """
    Args:
        config (Config):

    Returns:
        str: Name of the task that would run next if the running one ended now and had nothing more to do, '' if none
            is due. A tool that runs on its own has no queue behind it: ''
    """
    if config.single_task:
        return ''
    pending, _ = config.get_task_schedule()
    return next((t.TaskName for t in pending if t.TaskName != config.task), '')
