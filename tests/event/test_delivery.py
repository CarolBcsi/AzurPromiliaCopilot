import functools
import os
from datetime import datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

import module.config.config_file as config_file
from assets.event.delivery.asset import DELIVERY_GOTO, DELIVERY_SUBMIT
from module.base.button import get_button
from module.config.config import Config
from module.exception import GameStuckError
from tasks.base.page import page_event, page_event_delivery
from tasks.event import delivery, talk
from tasks.event.delivery import DONE, LOCKED, OPEN, EventDeliver
from tasks.event.keywords import EventDelivery, GameEvent
from tasks.event.record import SERVER_TZ, event_keep, event_record_set, event_records
from tasks.event.waiting import event_tabs
from tasks.home.needs import needs_load, needs_save
from tasks.home.seed_shop import HomeSeedShop
from tasks.item.keywords import Item
from tasks.story.keywords import Quest
from tasks.story.story import StoryScene
from tests.sim import GuardDevice
from tests.story.test_scene import Scene

COLLECTION = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'collection')
EVENT = GameEvent.find(30001)
END = datetime(2027, 1, 5, 3, 59, tzinfo=SERVER_TZ)
SUGAR = ('common_item', 360004)
WORDS = talk.talk_words(Quest.find(401002), talk.talk_goal(Quest.find(401002))[0])


def at(day, hour=8):
    return datetime(2026, 12, day, hour, 30, tzinfo=SERVER_TZ)


@functools.lru_cache(maxsize=None)
def frame(name):
    return image_load(os.path.join(COLLECTION, name))


@pytest.fixture
def config(tmp_path, monkeypatch):
    real = config_file.ConfigFile.__init__

    def init(self, config, name, folder=None):
        real(self, config, name, folder=str(tmp_path))

    monkeypatch.setattr(config_file.ConfigFile, '__init__', init)
    config = Config('template')
    monkeypatch.setattr(config, 'is_template_config', False, raising=False)
    config.config_name = 'ut_delivery'
    return config


@pytest.fixture
def now(monkeypatch):
    clock = SimpleNamespace(now=at(26))
    for module in ('tasks.event.delivery', 'tasks.event.record', 'tasks.event.waiting', 'tasks.event.page'):
        monkeypatch.setattr(f'{module}.getnow', lambda: clock.now)
    monkeypatch.setattr(delivery, 'server_day', lambda: clock.now.strftime('%Y-%m-%d'))
    return clock


def test_data():
    # Tab by tab as the game shows it, of the same table in both clients
    assert [d.id for d in delivery.event_deliveries(EVENT)] == list(range(101, 108))
    assert [d.day for d in delivery.event_deliveries(EVENT)] == list(range(1, 8))
    assert EVENT.quest == 401002 and Quest.find(EVENT.quest).cn == EVENT.cn
    for row in EventDelivery.instances.values():
        assert all(Item.find(ident).type in delivery.MATERIAL_TYPES for _, ident, _ in row.items)


class TestPage:
    @image('event/delivery_open.webp')
    def test_open(self, main: EventDeliver):
        assert main.ui_get_current_page() == page_event_delivery
        assert main.delivery_marks(7) == [OPEN] * 3 + [LOCKED] * 4
        assert [main.is_delivery_opened(i) for i in range(7)] == [True] + [False] * 6
        assert main.appear(DELIVERY_SUBMIT)
        assert main.delivery_counts_seen() == [(5, 5), (5, 5)]

    @image('event/delivery_done.webp')
    def test_done(self, main: EventDeliver):
        assert main.delivery_marks(7) == [DONE] * 3 + [LOCKED] * 4
        # A locked tab that is opened is golden as well
        assert [main.is_delivery_opened(i) for i in range(7)] == [False] * 6 + [True]
        assert not main.appear(DELIVERY_SUBMIT)
        assert main.delivery_counts_seen() == [(5, 5), (0, 5)]
        assert delivery.time_left(delivery.OCR_DELIVERY_LEFT.ocr_single_line(main.device.image)) \
            == timedelta(days=9, hours=19)

    @image('event/event_delivery_dot.webp')
    def test_tab(self, main: EventDeliver):
        assert main.ui_get_current_page() == page_event
        assert main.event_tab_find(EVENT)[1]
        assert main.appear(DELIVERY_GOTO)

    @image('event/event_delivery_no_dot.webp')
    def test_tab_done(self, main: EventDeliver):
        assert main.appear(DELIVERY_GOTO)


class Page(GuardDevice):
    """The hand-in page, drawn from the parts of two frames: `marks` of the tabs, the opened one, the popup 获得"""

    def __init__(self, clock, marks, lacks=()):
        self.marks, self.lacks = list(marks), set(lacks)
        self.opened, self.popup, self.asks = 0, False, None
        super().__init__(clock)

    @staticmethod
    def cell(name, index):
        y = round(delivery.DELIVERY_TAB_Y + index * delivery.DELIVERY_TAB_STEP)
        return frame(f'event/{name}.webp')[y - 30:y + 30, 1137:1222]

    def render(self):
        if self.popup:
            return frame('base/popup_get_reward.webp')
        screen = frame('event/delivery_open.webp').copy()
        for i, mark in enumerate(self.marks):
            part = {(DONE, False): ('delivery_done', 0), (LOCKED, False): ('delivery_done', 3),
                    (LOCKED, True): ('delivery_done', 6), (OPEN, False): ('delivery_open', 1),
                    (OPEN, True): ('delivery_open', 0), (DONE, True): ('delivery_done', 0)}[mark, i == self.opened]
            y = round(delivery.DELIVERY_TAB_Y + i * delivery.DELIVERY_TAB_STEP)
            screen[y - 30:y + 30, 1137:1222] = self.cell(*part)
        if self.marks[self.opened] != OPEN:
            screen[595:648, 720:1075] = frame('event/delivery_done.webp')[595:648, 720:1075]
        if self.opened in self.lacks:
            screen[555:590, 700:1100] = frame('event/delivery_done.webp')[555:590, 700:1100]
        return screen

    def on_click(self, button):
        name = str(button)
        if name.startswith('DELIVERY_TAB_'):
            self.opened = int(name[-1]) - 1
        elif name == 'DELIVERY_SUBMIT':
            assert self.marks[self.opened] == OPEN and self.opened not in self.lacks
            self.marks[self.opened] = DONE
            self.popup = True
        elif name == 'GET_REWARD':
            self.popup = False
            self.opened = self.marks.index(OPEN) if OPEN in self.marks else self.marks.index(LOCKED)


class TestHandIn:
    def test_a_day_late(self, config, clock, now):
        # As on 12-26: three open ones, the last one lacks its 白糖
        device = Page(clock, [OPEN] * 3 + [LOCKED] * 4, lacks=[6])
        main = EventDeliver(config, device=device)
        assert main.event_deliver_page(EVENT)
        assert device.marks == [DONE] * 3 + [LOCKED] * 4
        assert [str(b) for b in device.clicks].count('DELIVERY_SUBMIT') == 3
        record = event_records(config)['30001']
        assert record['delivered'] == [101, 102, 103]
        assert record['handed'] == {'day': '2026-12-26', 'ids': [101, 102, 103]}
        assert record['wait'] == {'107': {'open': False, 'why': 'short', 'items': {'common_item:360004': 5}}}
        assert record['end'] == main.delivery_end.timestamp()
        # What the coming ones take stays in the bag, what went in does not
        keep = event_keep(config, now.now)
        assert SUGAR in keep and ('common_item', 301000) not in keep and len(keep) == 8
        delivery.delivery_needs(config, now.now)
        assert needs_load(config) == {SUGAR: 5}

        # The next day
        now.now = at(27)
        device.marks[3], device.opened = OPEN, 3
        assert main.event_deliver_page(EVENT)
        assert event_records(config)['30001']['handed'] == {'day': '2026-12-27', 'ids': [104]}
        assert device.marks == [DONE] * 4 + [LOCKED] * 3

    def test_seven_in_a_row(self, config, clock, now):
        # First seen on the last day: 提交 and 获得 seven times are no two buttons in turn
        device = Page(clock, [OPEN] * 7)
        main = EventDeliver(config, device=device)
        device.on_click = lambda button: Page.on_click(device, button) if OPEN in device.marks[:-1] \
            or str(button) != 'GET_REWARD' else setattr(device, 'popup', False)
        assert main.event_deliver_page(EVENT)
        assert device.marks == [DONE] * 7
        record = event_records(config)['30001']
        assert record['handed']['ids'] == record['delivered'] == list(range(101, 108))
        assert record['wait'] == {} and event_keep(config, now.now) == {}

    def test_what_others_wait_for_stays(self, config, clock, now):
        needs_save(config, 'orders', {('common_item', 306004): 3})
        device = Page(clock, [OPEN] * 3 + [LOCKED] * 4)
        main = EventDeliver(config, device=device)
        assert main.event_deliver_page(EVENT)
        # The page goes on to II by itself after I: its button is not tapped
        assert device.marks[:3] == [DONE, OPEN, DONE]
        record = event_records(config)['30001']
        assert record['wait'] == {'102': {'open': True, 'why': 'kept', 'items': {'common_item:306004': 5}}}
        assert record['delivered'] == [101, 103]

    def test_another_card_than_the_data(self, config, clock, now):
        device = Page(clock, [OPEN] * 3 + [LOCKED] * 4, lacks=[0])
        main = EventDeliver(config, device=device)
        assert main.delivery_counts(EventDelivery.find(101)) == [5, 0]
        other = SimpleNamespace(cn='', items=(('common_item', 1, 5), ('common_item', 2, 9)))
        assert main.delivery_counts(other) is None

    def test_no_page(self, config, clock, now):
        device = GuardDevice(clock)
        assert not EventDeliver(config, device=device).event_deliver_page(EVENT)
        assert device.clicks == [] and event_records(config) == {}

    def test_the_game_asks(self, config, clock, now, monkeypatch):
        # 将会扣取珍惜品质道具，是否确认提交？
        device = Page(clock, [OPEN] * 3 + [LOCKED] * 4)
        main = EventDeliver(config, device=device)
        asked = []

        def cancel():
            if not device.asks:
                return False
            asked.append(device.opened)
            device.asks = None
            return True

        monkeypatch.setattr(main, 'handle_popup_cancel', cancel)
        device.on_click = lambda button: setattr(device, 'asks', True) if str(button) == 'DELIVERY_SUBMIT' \
            else Page.on_click(device, button)
        assert main.event_deliver_page(EVENT)
        assert asked == [0, 1, 2] and device.marks[:3] == [OPEN] * 3
        assert {row['why'] for row in event_records(config)['30001']['wait'].values()} == {'asked'}
        assert device.records_removed.count('DELIVERY_SUBMIT') == 3

    @pytest.mark.parametrize('count', [3, 7])
    def test_a_button_without_effect(self, config, clock, now, count):
        # One delivery is tried, not one after the other until the click guard restarts the game
        device = Page(clock, [OPEN] * count + [LOCKED] * (7 - count))
        main = EventDeliver(config, device=device)
        device.on_click = lambda button: None if str(button) == 'DELIVERY_SUBMIT' else Page.on_click(device, button)
        assert main.event_deliver_page(EVENT)
        assert 1 <= [str(b) for b in device.clicks].count('DELIVERY_SUBMIT') <= 5
        wait = event_records(config)['30001']['wait']
        assert [row['why'] for row in wait.values()] == ['unread'] * count
        # The next visit tries again
        device.on_click = lambda button: Page.on_click(device, button)
        device.click_record_clear()
        device.marks[count:] = [LOCKED] * (7 - count)
        if count < 7:
            assert main.event_deliver_page(EVENT) and device.marks[:count] == [DONE] * count


class TestKept:
    def test_only_raw_materials(self, config):
        def why(ident, table='common_item'):
            return delivery.delivery_kept(config, SimpleNamespace(items=((table, ident, 5),)), END, at(26))[0]

        # 尘石, 白糖; 尘石砖, 兽灵之角 is a hide, 涌动灵粹, 尤尼
        assert [why(i) for i in (301000, 360004, 351000, 302019, 1600033)] == ['', '', 'goods', '', 'goods']
        assert why(2, 'currency') == 'goods'

    def test_growth_plan(self, config, monkeypatch):
        horn = ('common_item', 302019)
        row = SimpleNamespace(items=((*horn, 5),))
        plan = SimpleNamespace(needs=[SimpleNamespace(item=horn, amount=8), SimpleNamespace(item=horn, amount=4)],
                               stock={horn: 17})
        monkeypatch.setattr(delivery, 'plan_load', lambda config: plan)
        assert delivery.delivery_kept(config, row, END, at(26)) == ('', {})
        plan.stock[horn] = 16
        # In the last days too
        for now in (at(26), END - timedelta(hours=3)):
            assert delivery.delivery_kept(config, row, END, now) == ('kept', {horn: 5})

    def test_the_homestead_until_the_last_days(self, config):
        row = EventDelivery.find(107)
        needs_save(config, 'event', {SUGAR: 5})
        assert delivery.delivery_kept(config, row, END, at(30)) == ('', {})
        needs_save(config, 'cook', {SUGAR: 12})
        assert delivery.delivery_kept(config, row, END, at(30)) == ('kept', {SUGAR: 5})
        assert delivery.delivery_kept(config, row, END, END - timedelta(days=2)) == ('', {})


class TestDue:
    def test_by_the_record(self, config):
        assert not delivery.delivery_due(config, EVENT, at(23))
        assert delivery.delivery_due(config, EVENT, at(24))
        event_record_set(config, 30001, delivered=[101, 102, 103])
        assert not delivery.delivery_due(config, EVENT, at(26))
        assert delivery.delivery_due(config, EVENT, at(27))
        assert not delivery.delivery_due(config, EVENT, END + timedelta(hours=1))

    def test_needs_end_with_the_event(self, config):
        event_record_set(config, 30001, wait={'107': {
            'open': True, 'why': 'short', 'items': {'common_item:360004': 5}}})
        needs_save(config, 'orders', {SUGAR: 2})
        delivery.delivery_needs(config, at(30))
        assert needs_load(config) == {SUGAR: 7} and needs_load(config, only='event') == {SUGAR: 5}
        delivery.delivery_needs(config, END + timedelta(hours=1))
        assert needs_load(config) == {SUGAR: 2}

    def test_switched_off(self, config):
        needs_save(config, 'orders', {SUGAR: 2})
        needs_save(config, 'event', {SUGAR: 5})
        delivery.delivery_needs_clear(config)
        assert needs_load(config) == {SUGAR: 2}

    def test_run(self, config, now, monkeypatch):
        main = EventDeliver(config, device=GuardDevice())
        looked = []

        def look(event):
            looked.append(event.id)
            main.delivery_end = END
            return True

        monkeypatch.setattr(main, 'event_deliver', look)
        monkeypatch.setattr(main, 'ui_goto_main', lambda: None)
        event_record_set(config, 30001, delivered=[101, 102, 103], wait={})
        main.event_deliver_all()
        assert looked == [] and event_tabs(config) == {}
        # The dot says more than the record
        main.event_deliver_all({30001, 10001})
        assert looked == [30001] and event_tabs(config) == {}
        # One left for the player: kept for the notice before the end
        event_record_set(config, 30001, wait={'104': {'open': True, 'why': 'unread', 'items': {}}})
        main.event_deliver_all({30001})
        assert event_tabs(config)[EVENT.cn]['end'] == END.timestamp()


class Way(GuardDevice):
    """The events page, then the quest log or the hand-in page"""

    def __init__(self, clock, behind):
        self.at, self.behind = 'event/event_delivery_dot.webp', behind
        super().__init__(clock)

    def render(self):
        return frame(self.at)

    def on_click(self, button):
        if str(button) == 'DELIVERY_GOTO':
            self.at = self.behind


class TestWay:
    @pytest.mark.parametrize('behind, page', [
        ('event/delivery_open.webp', 'page'), ('story/journal_event.webp', 'quest')])
    def test_enter(self, config, clock, behind, page):
        device = Way(clock, behind)
        assert EventDeliver(config, device=device).event_deliver_enter(EVENT) == page
        assert [str(b) for b in device.clicks] == ['DELIVERY_GOTO']

    def test_the_quest(self, config, clock, monkeypatch):
        main = EventDeliver(config, device=Way(clock, ''))
        main.device.at = 'story/journal_event.webp'
        main.device.screenshot()
        done = []
        monkeypatch.setattr(talk.EventTalk, 'event_talk', lambda self, quest: done.append(quest.id) or True)
        names = [EVENT.cn]
        monkeypatch.setattr(delivery.OCR_QUEST_LIST, 'detect_and_ocr',
                            lambda image: [SimpleNamespace(ocr_text=name) for name in names])
        assert main.event_deliver_quest(EVENT) and done == [401002]
        # 狼的指引 of the main story comes first
        names[:] = ['狼的指引']
        assert not main.event_deliver_quest(EVENT) and done == [401002]
        assert event_records(config) == {}
        # The talk did not take place: the player is told
        names[:] = ['リリカの大作戦']
        monkeypatch.setattr(talk.EventTalk, 'event_talk', lambda self, quest: False)
        assert not main.event_deliver_quest(EVENT)
        assert event_records(config)['30001']['wait']['0']['why'] == 'talk'

    def test_stuck_in_the_talk(self, config, clock, now, monkeypatch):
        main = EventDeliver(config, device=Way(clock, ''))
        main.device.at = 'story/journal_event.webp'
        main.device.screenshot()
        tries = []

        def stuck(self, quest):
            tries.append(now.now.day)
            raise GameStuckError('A story scene does not end within 1200 s')

        monkeypatch.setattr(talk.EventTalk, 'event_talk', stuck)
        monkeypatch.setattr(delivery.OCR_QUEST_LIST, 'detect_and_ocr',
                            lambda image: [SimpleNamespace(ocr_text=EVENT.cn)])
        with pytest.raises(GameStuckError):
            main.event_deliver_quest(EVENT)
        assert event_records(config)['30001']['wait']['0']['why'] == 'talk'
        # The task again after the restart, then on the next day
        assert not main.event_deliver_quest(EVENT) and tries == [26]
        now.now = at(27)
        with pytest.raises(GameStuckError):
            main.event_deliver_quest(EVENT)
        assert tries == [26, 27]


class TestTalk:
    def test_where(self):
        target, position = talk.talk_goal(Quest.find(401002))
        assert (target.cn, position) == ('与栗栗花交谈', (-69.33, -2.98))
        # 成为富翁的第一步！ is more than a talk, 开幕，狩猎盛典！ has no place in the homestead
        assert talk.talk_goal(Quest.find(402001)) is None and talk.talk_goal(Quest.find(900001)) is None

    @image('event/talk_event_row.webp')
    def test_row(self, main: HomeSeedShop):
        ui = talk.EventTalk(main.config, device=main.device)
        row = ui.talk_row(WORDS)
        # Above 栗栗花小铺 and 栗栗花
        assert 300 < row.button[1] < 320 and 780 < row.button[0] < 800

    def test_jp_row(self, monkeypatch):
        ui = talk.EventTalk.__new__(talk.EventTalk)
        ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
        rows = ['リリカの大作戦', 'リリカの売店', 'リリカ']
        monkeypatch.setattr(talk.OCR_TALK_MENU, 'detect_and_ocr', lambda image: [
            SimpleNamespace(ocr_text=text, box=(790, 300 + 48 * i, 900, 325 + 48 * i)) for i, text in enumerate(rows)])
        assert ui.talk_row(WORDS).button[1] == 300
        rows.pop(0)
        assert ui.talk_row(WORDS) is None

    def test_play(self, clock, monkeypatch):
        # The row, the talk with SKIP, then the events page
        state = {'at': 'menu'}
        ui = talk.EventTalk(Config('template'), device=GuardDevice(clock))
        ui.device.on_click = lambda button: state.update(at='talk') if str(button) == 'TALK_EVENT' else None
        monkeypatch.setattr(ui, 'is_in_scene', lambda: state['at'] in ('menu', 'scene'))
        monkeypatch.setattr(ui, 'appear', lambda button, **_: state['at'] == 'event' and button.name == 'EVENT_CHECK')
        monkeypatch.setattr(ui, 'talk_row', lambda words: talk.ClickButton(
            (790, 300, 900, 325), name='TALK_EVENT') if state['at'] == 'menu' else None)
        monkeypatch.setattr(ui, 'handle_story_skip', lambda: state.update(at=state['after']) or True)
        monkeypatch.setattr(ui, 'ui_additional', lambda: False)
        for after, start, done in (('event', 'menu', True), ('scene', 'menu', True), ('scene', 'scene', False)):
            state.update(at=start, after=after)
            assert ui.talk_play(None) is done
        # Her row stays: three taps a try, nine in all are no button without effect for the click guard
        ui.device.clicks.clear()
        ui.device.click_record_clear()
        ui.device.on_click = lambda button: None
        state.update(at='menu')
        assert [ui.talk_play(None) for _ in range(talk.TALK_TRIES)] == [False] * 3
        assert len(ui.device.clicks) == 9

    @pytest.mark.parametrize('scenes, taps', [('skip', ['STORY_SKIP']), ('auto', ['STORY_AUTO'])])
    def test_scenes(self, clock, monkeypatch, scenes, taps):
        # The setting of side and event quests, not the one of the main story
        config = Config('template')
        config.cross_set('SideQuest', 'SideQuest', 'Scenes', scenes)
        config.cross_set('StoryQuest', 'StoryQuest', 'Scenes', 'skip' if scenes == 'auto' else 'auto')
        device = Scene(clock, lines=30)
        ui = talk.EventTalk(config, device=device)
        play = device.on_click
        device.on_click = lambda button: setattr(device, 'lines', 0) if str(button) == 'STORY_SKIP' else play(button)
        monkeypatch.setattr(ui, 'is_in_scene', lambda: device.lines <= 0)
        monkeypatch.setattr(ui, 'talk_row', lambda words: None)
        start = clock.now
        assert ui.talk_play(None) is True
        assert [str(get_button(b)) for b in device.clicks] == taps
        # Longer than a talk that is skipped may take
        assert (clock.now - start > 120) is (scenes == 'auto')

    def test_players_answer(self, clock, monkeypatch):
        ui = talk.EventTalk(Config('template'), device=GuardDevice(clock))

        def scene():
            raise StoryScene('choice')

        monkeypatch.setattr(ui, 'is_in_scene', lambda: False)
        monkeypatch.setattr(ui, 'appear', lambda button, **_: False)
        monkeypatch.setattr(ui, 'handle_talk_scene', scene)
        assert ui.talk_play(None) is False and not ui.device.clicks

    def test_no_homestead(self, clock, monkeypatch):
        ui = talk.EventTalk(Config('template'), device=GuardDevice(clock))
        left = []
        monkeypatch.setattr(ui, 'scene_enter', lambda: None)
        monkeypatch.setattr(ui, 'is_in_scene', lambda: False)
        monkeypatch.setattr(ui, 'scene_leave', lambda: left.append(1))
        # No walk: world_goto would need a map
        assert ui.event_talk(Quest.find(401002)) is False and left == [1]
