"""
What the training sims leave alone: questions, guides, unknown pages (review of 2026-12-23)
"""
from types import SimpleNamespace

import pytest
from alasio.testing.screenshot import image
from alasio.testing.screenshot_device import ScreenshotDevice

from assets.base.popup.asset import POPUP_CANCEL
from module.config.config import Config
from module.exception import GameNotRunningError, GameStuckError, GuideWaitsError
from tasks.base.page import Page, page_event_sim
from tasks.event.sim import endless, run
from tasks.event.sim.data import SimData
from tasks.event.sim.fight import SimFight
from tasks.event.sim.page import SIM_FAILED_BACK
from tasks.event.sim.sim import SIM_EVENT_GO, EventSim
from tests.event.test_sim_page import load_image
from tests.jp_util import jp

pytestmark = pytest.mark.usefixtures(jp.__name__)

EARLY = ['前置任务未完成,是否要提前体验内容?', '推荐完成前置任务,获得完整体验', '完成任务「风暴阴霾之下」']


def watch(main, monkeypatch):
    """
    Returns:
        list[str]: Names of what is clicked from now on
    """
    out = []
    monkeypatch.setattr(main.device, 'click', lambda button, **_: out.append(button.name))
    monkeypatch.setattr(main.device, 'click_record_clear', lambda: None, raising=False)
    monkeypatch.setattr(main.device, 'click_record_remove', lambda button: None, raising=False)
    main.sim_load(60002)
    return out


class Clock:
    """Every look at a timer is a second later"""

    def __init__(self):
        self.now = 1000.

    def __call__(self):
        self.now += 0.05
        return self.now


@pytest.fixture
def fast(monkeypatch):
    monkeypatch.setattr('alasio.base.timer.time.perf_counter', Clock())


class TestEarly:
    def test_known(self):
        assert EventSim.sim_early_known(EARLY)

    @pytest.mark.parametrize('rows', [
        EARLY[:2], EARLY[1:], [*EARLY, '完成任务「另一个」'], [],
        [EARLY[0], EARLY[1], '完成任务需要消耗秘虹晶'],
        [EARLY[0], EARLY[1], '完成任务「风暴阴霾之下」花费体力'],
        ['前置任务未完成，花费体力提前体验', *EARLY[1:]],
        [EARLY[0], '推荐完成前置任务，获得完整体验 60', EARLY[2]],
        [EARLY[0], '推荐使用秘虹晶，获得完整体验', EARLY[2]],
    ])
    def test_new(self, rows):
        assert not EventSim.sim_early_known(rows)


@pytest.mark.parametrize('ident, x, y, radius', [(60001, 948, 574, 16), (60002, 946, 604, 18)])
def test_enter_tap_is_off_the_give_up_button(ident, x, y, radius):
    left, up, right, low = SIM_EVENT_GO.area
    dx, dy = max(left - x, 0, x - right), max(up - y, 0, y - low)
    assert (dx * dx + dy * dy) ** 0.5 > radius + 20


class TestQuestion:
    @image('event/sim/jp_sim_giveup.webp')
    def test_connection(self, main: EventSim, monkeypatch):
        clicks = watch(main, monkeypatch)
        monkeypatch.setattr(main, 'dialog_text', lambda: '与服务器断开连接，请重新登录')
        with pytest.raises(GameNotRunningError):
            main.handle_sim_popup()
        assert clicks == []


class TestGuide:
    @image('event/sim/jp_sim_run_60002.webp')
    @pytest.mark.parametrize('text, ident', [
        ('修行ボタンを押してください', 5000108), ('点击修行按钮', 5000108),
        ('新たなスタートで千代さんの新しい剣技が解放されたよ', 5001401),
        ('心眼の修行を押してください', 5000208), ('戻るを押してください', 5000506),
        ('今回は居合を選択してみよう', 5001001),
        # They buy, or nobody knows them
        ('購入を押しておいしいお菓子を堪能しよう', None), ('点击购买', None),
        ('点击观测', None), ('点击全部购买', None), ('确认按钮', None), ('点击开始委托', None), ('点击兑换', None),
        ('集中値が低いと', None),
        # Only the sentence round it is that of a step
        *[(f'{word}を押してください', None)
          for word in ('購入', '交換', '召喚', '逃がす', '解放', '強化', '作成', '放棄')],
        *[(f'{word}ボタンを押してください', None) for word in ('購入', '抽選', '放棄')],
        *[(f'点击确认{word}', None) for word in ('购买', '兑换', '消耗')], ('点击返回商店', None),
    ])
    def test_step(self, main: EventSim, text, ident, monkeypatch):
        watch(main, monkeypatch)
        assert main.sim_guide_step(text) == ident
        if ident is None:
            main.sim_load(60001)
            assert main.sim_guide_step(text) is None

    @image('event/sim/jp_sim_run_60002.webp')
    def test_every_step_of_the_data(self, main: EventSim, monkeypatch):
        watch(main, monkeypatch)
        for ident in SimData.all_ids():
            main.sim_load(ident)
            assert len(main.sim.guides) > 50
            for row in main.sim.guides.values():
                for text in row['name'].values():
                    # The same words in two steps are the same to the player
                    found = main.sim_guide_step(text)
                    assert (found is None) == row['buys'] or main.sim.guides[found]['name'] == row['name'], text

    def look(self, main, monkeypatch, text, times):
        monkeypatch.setattr(run, 'read_guide', lambda image: (text, (420, 470, 432, 482)))
        monkeypatch.setattr(main, 'handle_guide_bubble', lambda: False)
        for _ in range(times):
            assert main.handle_sim_guide()

    @image('event/sim/jp_sim_run_60002.webp')
    def test_known(self, main: EventSim, monkeypatch, fast):
        clicks = watch(main, monkeypatch)
        self.look(main, monkeypatch, '心眼の修行を押してください', 3)
        assert set(clicks) == {'SIM_GUIDE'}

    @image('event/sim/jp_sim_run_60002.webp')
    @pytest.mark.parametrize('text', ['点击全部购买', '点击观测', '購入を押しておいしいお菓子を堪能しよう'])
    def test_left(self, main: EventSim, monkeypatch, fast, text):
        clicks = watch(main, monkeypatch)
        with pytest.raises(GuideWaitsError, match=text):
            self.look(main, monkeypatch, text, 3000)
        assert clicks == []

    @image('event/sim/jp_sim_run_60002.webp')
    def test_no_effect(self, main: EventSim, monkeypatch, fast):
        clicks = watch(main, monkeypatch)
        with pytest.raises(GuideWaitsError):
            self.look(main, monkeypatch, '心眼の修行を押してください', 3000)
        assert len(clicks) == run.GUIDE_SPOT_TRIES


class TestUnknown:
    def quiet(self, main, monkeypatch):
        monkeypatch.setattr(main, 'sim_page', lambda: '')
        monkeypatch.setattr(main, 'handle_story_skip', lambda: False)
        monkeypatch.setattr(main, 'handle_sim_popup', lambda: False)
        monkeypatch.setattr(main, 'handle_sim_guide', lambda: False)
        monkeypatch.setattr(main, 'appear_then_click', lambda *args, **kwargs: False)
        monkeypatch.setattr(main.device, 'app_is_running', lambda: True, raising=False)
        monkeypatch.setattr(main, 'loop', lambda **_: iter(range(100000)))
        return watch(main, monkeypatch)

    @image('event/sim/jp_sim_soul.webp')
    def test_stuck(self, main: EventSim, monkeypatch, fast):
        clicks = self.quiet(main, monkeypatch)
        monkeypatch.setattr(main, 'ui_page_appear', lambda page: False)
        with pytest.raises(GameStuckError, match='not known'):
            main.sim_run()
        # Thirty in the first seconds, then one in ten
        assert 0 < len(clicks) < 60

    @image('event/sim/jp_sim_soul.webp')
    def test_died(self, main: EventSim, monkeypatch, fast):
        clicks = self.quiet(main, monkeypatch)
        monkeypatch.setattr(main.device, 'app_is_running', lambda: False, raising=False)
        with pytest.raises(GameNotRunningError):
            main.sim_run()
        assert len(clicks) < 10

    @image('event/sim/jp_sim_soul.webp')
    def test_elsewhere(self, main: EventSim, monkeypatch, fast):
        clicks = self.quiet(main, monkeypatch)
        monkeypatch.setattr(main, 'ui_page_appear', lambda page: page.name == 'page_shop')
        with pytest.raises(GameStuckError, match='page_shop'):
            main.sim_run()
        assert len(clicks) < 10


class TestTrial:
    @image('event/sim/jp_sim_trial_60002.webp')
    def test_skipped_one_is_not_fought_again(self, main: EventSim, monkeypatch):
        clicks = watch(main, monkeypatch)
        main.sim_fights = 1
        main.sim_on_trial()
        assert main.sim_fights == 0 and clicks == ['SIM_TRIAL_SKIP']

    @image('event/sim/jp_sim_result_60002.webp')
    def test_lost(self, main: EventSim, monkeypatch):
        clicks = watch(main, monkeypatch)
        main.sim_fights = run.SIM_FIGHTS_LOST
        main.sim_on_defeat()
        assert main.sim_lost and clicks == [SIM_FAILED_BACK.name]
        monkeypatch.setattr(main, 'sim_page', lambda: 'trial')
        assert main.sim_run() == 'lost'

    @image('event/sim/jp_sim_result_60002.webp')
    def test_endless_lost(self, main: EventSim, monkeypatch):
        clicks = watch(main, monkeypatch)
        pages = iter(['defeat', 'defeat', '', 'hub'])
        monkeypatch.setattr(main, 'sim_page', lambda: next(pages))
        monkeypatch.setattr(main, 'loop', lambda **_: iter(range(4)))
        monkeypatch.setattr(main, 'appear', lambda *args, **kwargs: False)
        monkeypatch.setattr(main, 'handle_sim_guide', lambda: False)
        assert main.sim_endless_fight(5000) == 0
        assert clicks == [SIM_FAILED_BACK.name]

    @image('event/sim/jp_sim_giveup.webp')
    def test_endless_question(self, main: EventSim, monkeypatch):
        clicks = watch(main, monkeypatch)
        monkeypatch.setattr(main, 'loop', lambda **_: iter(range(3)))
        with pytest.raises(GameStuckError):
            main.sim_endless_fight(5000)
        assert endless.SIM_ENDLESS_TIME <= 900 and set(clicks) == {POPUP_CANCEL.name}


class TestInterrupted:
    def play(self, main, monkeypatch, record, running, result):
        saved = []
        monkeypatch.setattr(main, 'sim_record', lambda: record)
        monkeypatch.setattr(main, 'sim_record_set', lambda **values: saved.append(values))
        monkeypatch.setattr(main, 'appear', lambda *args, **kwargs: running())
        monkeypatch.setattr(main, 'sim_run', lambda until: result())
        return saved

    @image('event/sim/jp_sim_hub_60002.webp')
    def test_does_not_open(self, main: EventSim, monkeypatch, fast):
        watch(main, monkeypatch)
        saved = self.play(main, monkeypatch, {'end': 203}, lambda: True, lambda: 'hub')
        monkeypatch.setattr(main, 'sim_page', lambda: 'hub')
        monkeypatch.setattr(main, 'loop', lambda **_: iter(range(200)))
        with pytest.raises(GameStuckError, match='does not open'):
            main.sim_play(SimpleNamespace(reached=lambda: False))
        # The ending stays noted
        assert saved == []

    @image('event/sim/jp_sim_hub_60002.webp')
    def test_page_in_between(self, main: EventSim, monkeypatch):
        watch(main, monkeypatch)
        results = iter(['hub', 'time'])
        saved = self.play(main, monkeypatch, {'end': 203}, lambda: True, lambda: next(results))
        monkeypatch.setattr(main, 'sim_resume', lambda: None)
        monkeypatch.setattr(main, 'sim_leave', lambda: None)
        assert main.sim_play(SimpleNamespace(reached=lambda: False)) is False
        assert saved == [] and next(results, None) is None

    @image('event/sim/jp_sim_hub_60002.webp')
    def test_does_not_stay(self, main: EventSim, monkeypatch):
        watch(main, monkeypatch)
        saved = self.play(main, monkeypatch, {'end': 203}, lambda: True, lambda: 'hub')
        monkeypatch.setattr(main, 'sim_resume', lambda: None)
        with pytest.raises(GameStuckError, match='does not stay'):
            main.sim_play(SimpleNamespace(reached=lambda: False))
        assert saved == []


@pytest.mark.parametrize('name', ['soul', 'end_60002', 'endless_60001', 'endless_60002', 'trial_team_60002',
                                  'result_60002', 'run_60001', 'train_60002', 'outing_60002', 'memory_60002', 'leave'])
def test_no_page_of_the_game_in_a_sim(name):
    main = EventSim(Config('template', task='EventSim'), device=ScreenshotDevice(load_image(name)))
    assert [page.name for page in Page.iter_pages() if page.check_button is not None and page != page_event_sim
            and main.ui_page_appear(page)] == []


@pytest.mark.parametrize('ident, end, done, day, again', [
    # The first and the last direction of 刃鸣 have trials of their own
    (60002, 201, [], 2, False), (60002, 202, [201], 2, True), (60002, 203, [201, 202], 6, True),
    (60002, 204, [201, 202, 203], 6, False), (60002, 205, [201, 202, 203, 204], 6, False),
    # The last trial of a run cannot be skipped
    (60002, 202, [201], 11, False),
    (60001, 101, [], 2, True), (60001, 105, [101, 102, 103, 104], 2, False), (60001, 102, [101], 11, False),
])
@image('event/sim/jp_sim_result_60002.webp')
def test_trial_again(main: EventSim, ident, end, done, day, again):
    main.sim_load(ident)
    main.state.end, main.state.day, main.sim_ends_done = end, day, set(done)
    assert main.sim_trial_again() is again


@pytest.mark.parametrize('world', [True, False])
@image('event/sim/jp_sim_soul.webp')
def test_trial_gone(main: EventSim, monkeypatch, fast, world):
    fight = SimFight(config=main.config, device=main.device)
    monkeypatch.setattr(fight, 'is_in_main', lambda: world)
    monkeypatch.setattr('tasks.combat.combat.Combat.combat_execute_end', lambda self: False)
    assert any(fight.combat_execute_end() for _ in range(500)) is world
