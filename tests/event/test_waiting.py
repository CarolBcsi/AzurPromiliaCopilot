from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from tasks.event import waiting
from tasks.event.page import countdown_left, event_end
from tasks.event.record import SERVER_TZ

END = datetime(2027, 1, 5, 3, 59, tzinfo=SERVER_TZ)
TAB = '栗栗花的大计划'


def at(day, hour=4, minute=30):
    return datetime(2026, 12, day, hour, minute, tzinfo=SERVER_TZ)


@pytest.fixture
def config(monkeypatch):
    kept = {}
    file = SimpleNamespace(exists=lambda: bool(kept), load=lambda: kept, save=kept.update)
    monkeypatch.setattr(waiting, 'waits_file', lambda config: file)
    on = {}
    return SimpleNamespace(
        is_template_config=False, on=on,
        cross_get=lambda task, group, arg, default=None: on.get((task, arg), default))


def waits(config, now, day=None):
    return waiting.event_waits(config, waiting.event_tabs(config), day or waiting.server_day(now), now)


@pytest.mark.parametrize('text, left', [
    ('34日04时', timedelta(days=34, hours=4)), ('剩余：10日23时', timedelta(days=10, hours=23)),
    ('13日15時間', timedelta(days=13, hours=15)), ('残り：5時間20分', timedelta(hours=5, minutes=20)),
    ('3小时12分', timedelta(hours=3, minutes=12)),
    # Texts of the tabs
    ('活动期间，累计登录7天即可获得「璀璨忆痕」*10。', None), ('第5天', None), ('7天', None),
    ('30/30', None), ('', None),
])
def test_countdown(text, left):
    assert countdown_left(text) == left


class TestSeen:
    def test_the_first_dot_may_be_news(self, config):
        waiting.event_tabs_seen(config, [(TAB, END)], at(24))
        assert waits(config, at(24)) == []
        # As the game day goes, not the clock
        waiting.event_tabs_seen(config, [(TAB, END)], at(25, 3))
        assert waits(config, at(25, 3)) == []
        waiting.event_tabs_seen(config, [('果栗花的大计划', END)], at(25))
        wait, = waits(config, at(25))
        assert (wait.key, wait.end, wait.task, wait.days_left(at(25))) == (TAB, END, 'Freebies', 11)

    def test_a_day_without_the_dot(self, config):
        for day in (24, 25):
            waiting.event_tabs_seen(config, [(TAB, END)], at(day))
        # Everything was claimed that day
        waiting.event_tabs_seen(config, [], at(26))
        assert waits(config, at(26)) == []
        assert waits(config, at(26), day='2026-12-25')
        # Back on the next: at once, this is not the first day
        waiting.event_tabs_seen(config, [(TAB, END)], at(27))
        assert len(waits(config, at(27))) == 1

    def test_no_countdown_no_end(self, config):
        for day in (24, 25):
            waiting.event_tabs_seen(config, [('小小侠客养成记', None)], at(day))
        assert waiting.event_tabs(config) == {}

    def test_countdown_missed(self, config):
        for day in (24, 25):
            waiting.event_tabs_seen(config, [(TAB, END)], at(day))
        waiting.event_tab_told(config, waits(config, at(25))[0], 3)
        waiting.event_tabs_seen(config, [(TAB, None)], at(26))
        wait, = waits(config, at(26))
        assert (wait.end, wait.told) == (END, 3)

    def test_not_in_the_data_yet(self, config):
        for day, title in ((24, '遗落之地的晚钟'), (25, '遗落之地的脱钟'), (25, '海风与白帆之约')):
            waiting.event_tabs_seen(config, [(title, END)], at(day))
        assert set(waiting.event_tabs(config)) == {'遗落之地的晚钟', '海风与白帆之约'}
        wait, = waits(config, at(25))
        assert wait.event is None and wait.name('zh-CN') == wait.name('en-US') == '遗落之地的晚钟'

    def test_the_next_event_of_the_same_name(self, config):
        for day in (24, 25):
            waiting.event_tabs_seen(config, [('星芒预演', END)], at(day))
        waiting.event_tab_told(config, waits(config, at(25))[0], 3)
        # The countdown is right to the hour
        waiting.event_tabs_seen(config, [('星芒预演', END - timedelta(hours=1))], at(26))
        assert waits(config, at(26))[0].told == 3
        waiting.event_tabs_seen(config, [('星芒预演', END + timedelta(days=21))], at(27))
        assert waits(config, at(27)) == []
        waiting.event_tabs_seen(config, [('星芒预演', END + timedelta(days=21))], at(28))
        assert waits(config, at(28))[0].told == 0

    def test_over(self, config):
        waiting.event_tabs_seen(config, [(TAB, at(26))], at(25))
        waiting.event_tabs_seen(config, [], at(27))
        assert waiting.event_tabs(config) == {}


@pytest.mark.parametrize('title, task, arg, value', [
    ('花会缘结之约', 'EventSim', None, None), ('星芒预演', 'Training', None, None),
    ('祖灵战歌', 'Dungeon', 'EventStage', 'skip')])
def test_what_apc_does_itself_is_not_told(config, title, task, arg, value):
    for day in (24, 25):
        waiting.event_tabs_seen(config, [(title, END)], at(day))
    assert [wait.task for wait in waits(config, at(25))] == [task]
    config.on[task, 'Enable'] = True
    assert waits(config, at(25)) == []
    if arg:
        config.on[task, arg] = value
        assert [wait.task for wait in waits(config, at(25))] == [task]


def test_a_delivery_left_to_the_player(config, monkeypatch):
    records = {}
    monkeypatch.setattr(waiting, 'event_records', lambda config: records)
    for day in (24, 25):
        waiting.event_tabs_seen(config, [(TAB, END)], at(day))
    config.on['Freebies', 'Enable'] = True
    assert waits(config, at(25)) == []
    # One that is not open yet may still get its items
    short = {'why': 'short', 'items': {'common_item:360004': 5}}
    records['30001'] = {'wait': {'107': {'open': False, **short}}}
    assert waits(config, at(25)) == []
    records['30001']['wait']['107']['open'] = True
    wait, = waits(config, at(25))
    assert (wait.task, list(wait.deliveries)) == ('', ['107'])
    config.on['Freebies', 'EventDelivery'] = False
    wait, = waits(config, at(25))
    assert (wait.task, wait.deliveries) == ('Freebies', {})


@pytest.mark.parametrize('left, told, days', [
    (timedelta(days=3, minutes=1), 0, None), (timedelta(days=2, hours=23), 0, 3), (timedelta(days=2), 3, None),
    (timedelta(hours=23), 3, 1), (timedelta(hours=2), 1, None),
    # Seen late: one message, not two
    (timedelta(hours=23), 0, 1)])
def test_due(left, told, days):
    wait = waiting.EventWait(TAB, None, END, '', told)
    assert [n for _, n in waiting.event_waits_due([wait], END - left)] == ([days] if days else [])


def test_the_sweep_after_the_reset_reads_the_right_end():
    assert event_end(countdown_left('10日23时'), at(25, 4, 26)) == END
