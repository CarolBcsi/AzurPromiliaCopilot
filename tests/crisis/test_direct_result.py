"""The result pages of a stage may come before its HUD or its chest was seen: Combat.combat_prepare()"""
import pytest
from alasio.testing.screenshot import image

from module.base.button import get_button
from module.base.lang import set_game_lang
from module.config.config import Config
from tasks.combat.combat import Combat
from tasks.crisis import crisis
from tasks.crisis.crisis import Crisis
from tasks.crisis.key_record import KeyRecord
from tasks.crisis.keywords import CrisisStage
from tests.sim import SimDevice

# What is on each page
PAGES = {
    'ready': (), 'loading': (), 'blank': (), 'hud': (), 'mvp': ('CRISIS_MVP',), 'chest': ('CHEST_CHECK',),
    'result': ('RESULT_AGAIN', 'RESULT_BACK'), 'half': ('RESULT_AGAIN',), 'fading': ('CRISIS_STATISTICS',),
}


class Pages:
    """One page per screenshot, the last one stays"""

    def loop(self, skip_first=True, timeout=None):
        for page in self.pages:
            self.page = page
            self.device.clock.now += 0.3
            yield
        raise AssertionError('The loop did not end')

    def appear(self, button, interval=0, similarity=None):
        return str(get_button(button)) in PAGES[self.page]

    def appear_then_click(self, button, interval=5, similarity=None):
        if self.appear(button):
            self.taps.append((str(get_button(button)), self.page))
            return True
        return False

    def is_combat_executing(self):
        return self.page == 'hud'

    def is_loading(self):
        return self.page == 'loading'

    def is_combat_cutscene(self):
        return False

    def is_combat_ready(self):
        return self.page == 'ready'

    def handle_combat_ready(self, interval=5):
        self.taps.append(('READY', self.page))
        return True

    def handle_fight_guide(self):
        return False

    def combat_resource_get(self):
        return 5


class CrisisPages(Pages, Crisis):
    pass


class OtherPages(Pages, Combat):
    pass


def prepare(clock, cls, pages, done):
    main = cls(Config('template'), device=SimDevice(clock))
    main.device.click_record_clear = lambda: None
    main.pages, main.taps, main.page = pages, [], pages[0]
    main.combat_cost, main.combat_limit, main.combat_reserve, main.combat_claim = 1, 3, 0, True
    main.combat_done = main.combat_claimed = done
    assert main.combat_prepare()
    return main


@pytest.mark.parametrize('pages, done, taps', [
    (['ready', 'loading', 'mvp'], 0, ['READY']),
    (['ready', 'loading', 'hud'], 0, ['READY']),
    (['ready', 'loading', 'chest'], 0, ['READY']),
    # Its 再次挑战 is not tapped, that would be a run nobody counted
    (['ready', 'loading', 'result'], 0, ['READY']),
    (['ready', 'loading', 'half', 'result'], 0, ['READY']),
    # The page of the run before, until it is gone
    (['result', 'result', 'loading', 'hud'], 1, ['RESULT_AGAIN'] * 2),
    (['result', 'half', 'fading', 'loading', 'mvp'], 1, ['RESULT_AGAIN'] * 2),
    (['result', 'fading', 'result', 'loading', 'half', 'result'], 1, ['RESULT_AGAIN'] * 2),
    # One picture without it is no other page: a new result would be a run without a key, and none after it today
    (['result', 'blank', 'result', 'loading', 'hud'], 1, ['RESULT_AGAIN'] * 2),
    (['result', 'blank', 'blank', 'result', 'loading', 'mvp'], 1, ['RESULT_AGAIN'] * 2),
    # Gone for a while, whatever was there instead
    (['result'] + ['blank'] * 6 + ['mvp'], 1, ['RESULT_AGAIN']),
    (['loading', 'mvp'], 1, [])])
def test_crisis(clock, pages, done, taps):
    main = prepare(clock, CrisisPages, pages, done)
    assert [name for name, _ in main.taps] == taps
    assert main.page == pages[-1]


def test_other_stages_as_before(clock):
    main = prepare(clock, OtherPages, ['half', 'result', 'loading', 'hud'], 1)
    assert [name for name, _ in main.taps] == ['RESULT_AGAIN'] * 2


@image('crisis/catalog.webp')
@image('crisis/catalog_tier3.webp')
@image('combat/setup.webp')
def test_no_result_on_the_way_in(main: Crisis):
    assert main.combat_execute_end() is None


@image('crisis/mvp.webp')
@image('crisis/result.webp')
@image('combat/jp_crisis_result.webp')
def test_result(main: Crisis):
    assert main.combat_execute_end() is True


class TestPrice:
    @pytest.fixture(autouse=True)
    def folder(self, monkeypatch, tmp_path):
        monkeypatch.setattr(crisis, 'KeyRecord', lambda config: KeyRecord(config, folder=str(tmp_path)))

    @staticmethod
    def check(main):
        # The same number again on the next frame
        main.device.screenshot = lambda: main.device.image
        main.crisis_stage = CrisisStage.find('CrisisStage_10201')
        main.combat_cost = 1
        assert main.crisis_price_right()
        main.combat_cost = 3
        assert not main.crisis_price_right()

    @image('crisis/catalog.webp')
    def test_cn(self, main: Crisis):
        self.check(main)

    @image('crisis/jp_catalog.webp')
    def test_jp(self, main: Crisis):
        set_game_lang('jp')
        try:
            self.check(main)
        finally:
            set_game_lang('cn')
