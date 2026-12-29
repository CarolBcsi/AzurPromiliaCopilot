from datetime import datetime
from types import SimpleNamespace

import pytest

from module.base.server_day import SERVER_TZ
from tasks.battle_pass.keywords import BattlePassTask_1001210
from tasks.daily.keywords import ActivityQuest_6, ActivityQuest_1005
from tasks.kibo import caught_count
from tasks.kibo.caught_count import kibo_count_shown, pass_kibo_count, quests_kibo_count

NOON = datetime(2026, 12, 29, 12, tzinfo=SERVER_TZ).timestamp()


class Count:
    def __init__(self, value):
        self.Value, self.sets = value, 0

    def update(self):
        pass

    def set(self, value):
        self.Value, self.sets = value, self.sets + 1


def counters(today=0, week=0):
    return SimpleNamespace(KiboCaughtToday=Count(today), KiboCaughtWeek=Count(week))


def row(quest, current, state):
    return SimpleNamespace(quest=quest, current=current, state=state)


class TestKiboCaughtCount:
    def test_the_quests(self):
        assert (ActivityQuest_6.target, ActivityQuest_1005.target, BattlePassTask_1001210.target) == (1, 10, 20)
        assert ActivityQuest_6.cn == '星结1只奇波' and ActivityQuest_1005.cn == '星结10只奇波'

    @pytest.mark.parametrize('own, shown, done, count', [
        # Caught by hand or in a minigame, 12-28
        (4, 8, False, 8), (4, 0, True, 10),
        # What APC counted and the game did not
        (9, 8, False, 8), (12, 0, False, 9),
        # The game counts no further than its target: 13 is as good as done
        (13, 10, True, 13),
        # 0 is also a number that was not read
        (4, 0, False, 4), (8, 8, False, 8)])
    def test_a_number_is_taken_over(self, own, shown, done, count):
        config = counters(week=own)
        kibo_count_shown(config, 'KiboCaughtWeek', 10, shown, done, now=NOON)
        assert config.KiboCaughtWeek.Value == count and config.KiboCaughtWeek.sets == (own != count)

    @pytest.mark.parametrize('hour, minute, count', [(3, 59, 10), (4, 0, 0), (4, 9, 0), (4, 11, 10)])
    def test_the_page_of_the_day_before(self, hour, minute, count):
        config = counters()
        now = datetime(2026, 12, 28, hour, minute, 2, tzinfo=SERVER_TZ).timestamp()
        kibo_count_shown(config, 'KiboCaughtWeek', 10, done=True, now=now)
        assert config.KiboCaughtWeek.Value == count

    @pytest.fixture
    def noon(self, monkeypatch):
        was = kibo_count_shown
        monkeypatch.setattr(caught_count, 'kibo_count_shown',
                            lambda *args, **kwargs: was(*args, **kwargs, now=NOON))

    def test_daily_quests(self, noon):
        config = counters(today=0, week=4)
        quests_kibo_count(config, [row(None, 3, 'claimed'), row(ActivityQuest_6, 1, 'claimable'),
                                   row(ActivityQuest_1005, 8, 'goto')])
        assert (config.KiboCaughtToday.Value, config.KiboCaughtWeek.Value) == (1, 8)
        quests_kibo_count(config, [row(ActivityQuest_1005, 10, 'claimed')])
        assert (config.KiboCaughtToday.Value, config.KiboCaughtWeek.Value) == (1, 10)
        quests_kibo_count(config, [row(ActivityQuest_6, 0, 'goto')])
        assert config.KiboCaughtToday.Value == 0

    def test_battle_pass(self, noon):
        config = counters(week=10)
        pass_kibo_count(config, 12)
        assert config.KiboCaughtWeek.Value == 12
        pass_kibo_count(config, done=True)
        assert config.KiboCaughtWeek.Value == 20
