"""
The rule of the claims (tasks/daily/calls.py) in the real scheduler: whatever a task may have earned for 日常委托 or
游记 is claimed in the same run of the scheduler, at the latest when nothing else is due, and always before the server
update at 04:00. The owner found both unclaimed for days in 12-2026. With the 100 points of the day the rest can wait.
"""
import random
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from alasio.base.scheduler import scheduler as upstream
from alasio.base.scheduler.scheduler import AlasioScheduler
from alasio.ext import env
from alasio.ext.path import PathStr

import module.main
from module.main import Scheduler
from tasks.daily import calls
from tasks.daily.activity import QuestRow
from tasks.daily.keywords import ActivityQuest_6, ActivityQuest_9, ActivityQuest_10

CST = timezone(timedelta(hours=8))
# {task: (minutes it takes, minutes to its next run, the quest it tells quests_call(), None if it does not call)}, in
# the order of scheduler_priority. Explore has always something to do
TASKS = {
    'Home': (6, 240, ActivityQuest_10), 'Dungeon': (12, 480, None), 'KiboCatch': (25, 300, ActivityQuest_6),
    'KiboDuel': (30, 1440, ActivityQuest_9)}
EXPLORE = {'Explore': (35, 0, None)}


class Day:
    """A config, its tasks and the clock of the run"""

    def __init__(self, tasks, seed, off=(), week=100):
        self.random = random.Random(seed)
        self.now = datetime(2026, 12, 22, 5, 0, tzinfo=CST) + timedelta(minutes=self.random.randrange(1440))
        self.tasks = dict(tasks)
        self.enabled = [name for name in ('DailyQuest', 'BattlePass', *tasks) if name not in off]
        self.next_run = {name: self.now + timedelta(minutes=self.random.randrange(90)) for name in self.enabled}
        self.log = []
        self.unclaimed = dict.fromkeys(calls.CLAIMS, 0)
        self.ran = {}
        self.points = 0
        self.waits = 0
        # The config
        self.single_task = False
        self.Error = SimpleNamespace(HandleError=True)
        self.servertime = SimpleNamespace(get_next_update=self.next_update)
        self.DailyActivity = SimpleNamespace(Value=0, update=self.activity_update)
        self.WeeklyActivity = SimpleNamespace(Value=week, update=lambda: None)
        self.release = self.override_clear = self.init_task = lambda: None

    @contextmanager
    def batch_set(self):
        yield

    def next_update(self, update):
        hour, minute = (int(part) for part in update.split(':'))
        at = self.now.replace(hour=hour, minute=minute, second=0)
        return at if at > self.now else at + timedelta(days=1)

    def activity_update(self):
        self.DailyActivity.Value = self.points

    def cross_get(self, task, group, arg, default=None):
        return default

    def get_next_task(self):
        due = [name for name in self.enabled if self.next_run[name] <= self.now]
        name = due[0] if due else min(self.enabled, key=self.next_run.get)
        return due, [], SimpleNamespace(TaskName=name, NextRun=self.next_run[name])

    def task_call(self, task, force_call=True):
        assert not force_call
        if task not in self.enabled:
            return False
        self.next_run[task] = self.now
        return True

    def task_delay(self, minute=None, server_update=None):
        runs = [self.next_update(update) for update in server_update or ()]
        if minute is not None:
            runs.append(self.now + timedelta(minutes=minute))
        self.next_run[self.task] = min(runs)

    def run(self, name):
        start, self.task = self.now, name
        minutes, pause, quest = self.tasks.get(name, (1.5, 0, None))
        self.now += timedelta(minutes=minutes)
        if self.next_update('04:00') - start > timedelta(days=1):
            # The server update came meanwhile, the points of the day start anew
            self.points = 0
        if name in calls.CLAIMS:
            self.unclaimed[name] = 0
            self.ran[name] = self.now
            if name == 'DailyQuest':
                # 游记 counts the activity
                self.unclaimed['BattlePass'] += 1
                self.points = min(100, self.points + 20)
                calls.quests_seen([QuestRow('', 0, 1, self.random.choice(('claimed', 'goto')), button=None, quest=q)
                                   for q in (ActivityQuest_6, ActivityQuest_9, ActivityQuest_10)])
                calls.quests_delay(self, retry=self.points < 100)
            else:
                calls.quests_delay(self)
        else:
            for claim in calls.CLAIMS:
                self.unclaimed[claim] += 1
            self.next_run[name] = self.now + timedelta(minutes=pause)
            if quest is not None:
                calls.quests_call(self, quest)
        self.log.append((start, self.now, name))

    def missed(self):
        """
        Returns:
            list[str]: Claims that have to come before a wait
        """
        def can_wait(claim):
            if self.points < 100:
                return False
            if claim == 'DailyQuest' and self.WeeklyActivity.Value >= 100:
                return True
            return claim in self.ran and self.now - self.ran[claim] < timedelta(hours=4)

        return [claim for claim, count in self.unclaimed.items()
                if claim in self.enabled and count and not can_wait(claim)]


@pytest.fixture
def play(tmp_path, monkeypatch):
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr.new(str(tmp_path)))
    monkeypatch.setattr(calls, '_open', {})
    monkeypatch.setattr(calls, '_owed', set(calls.CLAIMS))
    monkeypatch.setattr(calls, '_ran', {})
    monkeypatch.setattr(upstream, 'TaskRecord', lambda: SimpleNamespace(mark_task_result=lambda task, success: None))
    monkeypatch.setattr(upstream, 'BackendBridge', lambda: SimpleNamespace(
        scheduler_stopping=SimpleNamespace(is_set=lambda: False), send_worker_state=lambda state: None))

    def play(day, until):
        monkeypatch.setattr(module.main, 'getnow', lambda: day.now)
        monkeypatch.setattr(calls, 'getnow', lambda: day.now)
        monkeypatch.setattr(calls, 'server_day', lambda: (day.now - timedelta(hours=4)).date())

        def wait(self, task, future):
            if future > day.now:
                # Nothing is due: nothing may be left
                assert not day.missed(), day.log[-6:]
                day.waits += 1
                day.now = future
            return True

        monkeypatch.setattr(AlasioScheduler, '_wait_future', wait)
        scheduler = Scheduler('template')
        scheduler.__dict__['config'] = day
        scheduler.skip_first_tasks.clear()
        scheduler._on_task_switch = scheduler._history_done = lambda *args, **kwargs: None
        scheduler._camera_turns_save = lambda: None
        scheduler._task_result = scheduler._turn_result = lambda *args, **kwargs: None
        scheduler._pause_ended_by_player = lambda task: None
        scheduler._run_task_once = lambda task: day.run(task) or True
        end = day.now + until
        for _ in range(5000):
            AlasioScheduler._task_loop(scheduler)
            if day.now >= end:
                return
        raise AssertionError('the scheduler spins')

    return play


@pytest.mark.parametrize('week', [100, 60])
@pytest.mark.parametrize('busy', [False, True])
@pytest.mark.parametrize('seed', range(8))
def test_nothing_is_missed(play, seed, busy, week):
    day = Day(TASKS | (EXPLORE if busy else {}), seed, week=week)
    if busy:
        day.next_run['Explore'] = day.now
    play(day, timedelta(days=4))
    assert bool(day.waits) is not busy
    names = [name for _, _, name in day.log]
    resets = [day.log[0][0].replace(hour=4, minute=0) + timedelta(days=n) for n in range(5)]
    for reset in resets:
        if not day.log[0][0] < reset - timedelta(hours=2) or reset > day.log[-1][1]:
            continue
        for claim in calls.CLAIMS:
            # One between 02:30 and 04:00, whatever else is due
            assert any(reset - timedelta(minutes=90) <= start < reset for start, _, name in day.log if name == claim)
            # None that could wait: the 100 points are there after five visits here
            rest = [start for start, _, name in day.log
                    if name == claim and reset - timedelta(hours=22) <= start < reset - timedelta(minutes=90)]
            if claim == 'DailyQuest' and week == 100:
                assert len(rest) <= 5
            else:
                assert all(b - a >= timedelta(hours=4) for a, b in zip(rest[5:], rest[6:]))
        # What ended in that time is claimed next
        for i, (_, end, name) in enumerate(day.log):
            if name not in calls.CLAIMS and reset - timedelta(minutes=88) < end < reset:
                assert names[i + 1:i + 3] == list(calls.CLAIMS), day.log[i:i + 3]


@pytest.mark.parametrize('off', [('DailyQuest',), ('BattlePass',), calls.CLAIMS])
def test_disabled(play, off):
    day = Day(TASKS, 1, off=off)
    play(day, timedelta(days=2))
    assert day.waits and not {name for _, _, name in day.log} & set(off)


def test_fewer_visits(play):
    """The homestead alone, every 4 hours with its quest done: before, all of its tasks were followed by both claims"""
    day = Day({'Home': (6, 240, ActivityQuest_10), 'HomeMill': (2, 240, ActivityQuest_10),
               'HomeCook': (2, 240, ActivityQuest_10)}, 1)
    day.next_run = dict.fromkeys(day.next_run, day.now)
    play(day, timedelta(days=2))
    names = [name for _, _, name in day.log]
    assert names.count('DailyQuest') < 0.75 * sum(names.count(name) for name in day.tasks)
