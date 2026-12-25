"""When DailyQuest and BattlePass claim (tasks/daily/calls.py)"""
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from tasks.daily import calls
from tasks.daily.activity import QuestRow
from tasks.daily.calls import quests_call, quests_delay, quests_seen
from tasks.daily.keywords import (
    ActivityQuest_6, ActivityQuest_7, ActivityQuest_9, ActivityQuest_10, ActivityQuest_11)


class ServerTime:
    def __init__(self, now):
        self.now = now

    def get_next_update(self, update):
        hour, minute = (int(part) for part in update.split(':'))
        at = self.now.replace(hour=hour, minute=minute)
        return at if at > self.now else at + timedelta(days=1)


def config(points=0, now=datetime(2026, 12, 22, 12, 0), week=100):
    calls, delays = [], []
    return SimpleNamespace(
        DailyActivity=SimpleNamespace(Value=points, update=lambda: None),
        WeeklyActivity=SimpleNamespace(Value=week, update=lambda: None), servertime=ServerTime(now),
        task_call=lambda task, force_call=True: calls.append((task, force_call)),
        task_delay=lambda minute=None, server_update=None: delays.append((minute, server_update)),
        calls=calls, delays=delays)


@pytest.mark.parametrize('points,called', [(0, True), (95, True), (100, False)])
def test_call(points, called):
    c = config(points)
    quests_call(c)
    assert c.calls == ([('DailyQuest', False), ('BattlePass', False)] if called else [])


@pytest.fixture(autouse=True)
def owed(monkeypatch):
    monkeypatch.setattr(calls, '_owed', set())
    monkeypatch.setattr(calls, '_ran', {})
    return calls._owed


@pytest.mark.parametrize('task, both', [
    ('Dungeon', True), ('Home', True), ('RestartGame', True), ('Planner', False), ('GotoMain', False)])
def test_claims_owed(owed, task, both):
    c = config(80)
    calls.quests_ran(c, task)
    assert owed == (set(calls.CLAIMS) if both else set()) and not c.calls
    # Called once, before the wait
    c.task_call = lambda name, force_call: c.calls.append(name) or True
    assert calls.quests_claim(c) is both and not calls.quests_claim(c)
    assert c.calls == (['DailyQuest', 'BattlePass'] if both else [])


def test_the_activity_counts_for_the_pass(owed):
    c = config(100)
    calls.quests_ran(c, 'Dungeon')
    calls.quests_ran(c, 'DailyQuest')
    assert owed == {'BattlePass'}
    calls.quests_ran(c, 'BattlePass')
    assert not owed


@pytest.mark.parametrize('week, claims', [(100, ['BattlePass']), (80, ['DailyQuest', 'BattlePass'])])
def test_a_day_with_its_points(owed, monkeypatch, week, claims):
    c = config(100, week=week)
    now = [datetime(2026, 12, 22, 12, 0)]
    monkeypatch.setattr(calls, 'getnow', lambda: now[0])
    c.task_call = lambda name, force_call: c.calls.append(name) or True
    # The first one of this process, then every 4 hours at most
    for hour, called in ((12, True), (13, False), (15, False), (16, True)):
        now[0] = now[0].replace(hour=hour)
        c.calls.clear()
        calls.quests_ran(c, 'Dungeon')
        assert calls.quests_claim(c) is called and c.calls == claims * called
        for claim in list(c.calls):
            calls.quests_ran(c, claim)
    assert owed == set(calls.CLAIMS) - set(claims)
    # The new day has none
    c.DailyActivity.Value = 0
    calls.quests_ran(c, 'Dungeon')
    assert calls.quests_claim(c) and c.calls[-2:] == ['DailyQuest', 'BattlePass']


def test_disabled_claims_do_not_keep_apc_awake(owed):
    c = config(80)
    c.task_call = lambda name, force_call: False
    calls.quests_ran(c, 'Dungeon')
    assert not calls.quests_claim(c) and not owed


def test_after_the_last_claim_of_the_day(owed):
    # 03:10, the claim of 02:30 is over: at once, whatever else is due
    c = config(100, now=datetime(2026, 12, 22, 3, 10))
    calls.quests_ran(c, 'Dungeon')
    assert [name for name, _ in c.calls] == ['DailyQuest', 'BattlePass'] and not owed


def row(quest, state):
    return QuestRow('', 0, 1, state, button=None, quest=quest)


def rows(*left):
    """The whole list of a day, `left` not done"""
    return [row(quest, 'goto' if quest in left else 'claimed') for quest in calls.daily_quests()]


@pytest.fixture
def seen(monkeypatch):
    monkeypatch.setattr(calls, '_open', {})
    return calls._open


def test_call_for_open_quests(seen, monkeypatch):
    """12-25, the first day of a config: five claims after the tasks of the homestead, one can have finished a quest"""
    def called(*quests):
        c = config(20)
        quests_call(c, *quests)
        return bool(c.calls)

    # Nothing read yet
    assert called(ActivityQuest_10) and called()
    quests_seen(rows(ActivityQuest_6, ActivityQuest_7))
    # Those are done
    assert not called(ActivityQuest_10) and not called(ActivityQuest_9)
    assert called(ActivityQuest_6) and called(ActivityQuest_11, ActivityQuest_7) and called()
    # Of yesterday
    monkeypatch.setattr(calls, 'server_day', lambda: '2030-01-01')
    assert called(ActivityQuest_10)
    monkeypatch.undo()


def test_a_quest_not_recognised(seen):
    quests_seen(rows())
    assert seen
    quests_seen([*rows(), row(None, 'in_progress')])
    assert not seen
    # JP 12-25: the two rows with the blue 向かう were not seen, 農園製作／料理 of the homestead tasks among them
    quests_seen(rows())
    quests_seen([r for r in rows(ActivityQuest_10) if r.quest is not ActivityQuest_10])
    assert not seen
    quests_seen(rows())
    quests_seen([])
    assert not seen


def test_delay():
    # Always once before the reset
    c = config()
    quests_delay(c)
    quests_delay(c, retry=True)
    assert c.delays == [(None, ['02:30', '06:00']), (120, ['02:30', '06:00'])]


@pytest.mark.parametrize('hour,minute,wait', [(2, 0, 120), (2, 31, 30), (3, 59, 30), (4, 0, 120), (23, 0, 120)])
def test_retry_late(hour, minute, wait):
    c = config(now=datetime(2026, 12, 22, hour, minute))
    quests_delay(c, retry=True)
    assert c.delays[0][0] == wait
