from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.settings.asset import (
    SETTINGS_ADAPTIVE_OFF,
    SETTINGS_BOSS_INTRO_LABEL,
    SETTINGS_BOSS_INTRO_OFF,
    SETTINGS_DAMAGE_NUM_OFF,
    SETTINGS_GOTO_GRAPHICS,
    SETTINGS_GOTO_OTHER,
    SETTINGS_GRAPHICS_ON,
    SETTINGS_MINIMAP_LOCK_DIR,
    SETTINGS_MINIMAP_LOCK_LABEL,
    SETTINGS_OTHER_ON,
    SETTINGS_QUALITY_PERF,
)
from module.base.button import get_button
from module.base.lang import set_game_lang
from module.config.config import Config
from module.device.device import StuckAndClickMixin
from module.exception import EmulatorNotRunningError, GameNotRunningError, GameStuckError
from tasks.base.ui import UI
from tasks.tool import game_settings as gs_mod
from tasks.tool.game_settings import GameSettings, device_settings_fingerprint, ensure_game_settings_calibrated_once
from tests.sim import SimDevice


class TestSettingsTemplates:
    @image('settings/settings_graphics.webp')
    def test_graphics_tab_templates(self, main: UI):
        assert main.appear(SETTINGS_GRAPHICS_ON) is True
        assert main.appear(SETTINGS_QUALITY_PERF) is True
        assert main.appear(SETTINGS_ADAPTIVE_OFF) is True
        assert main.appear(SETTINGS_DAMAGE_NUM_OFF) is True
        assert main.appear(SETTINGS_GOTO_OTHER) is True

    @image('settings/settings_other_top.webp')
    def test_other_tab_top_templates(self, main: UI):
        assert main.appear(SETTINGS_OTHER_ON) is True
        assert main.appear(SETTINGS_GOTO_GRAPHICS) is True
        assert main.appear(SETTINGS_BOSS_INTRO_LABEL) is True
        assert main.appear(SETTINGS_BOSS_INTRO_OFF) is True

    @image('settings/settings_other_list.webp')
    def test_other_tab_scrolled_templates(self, main: UI):
        assert main.appear(SETTINGS_OTHER_ON) is True
        assert main.appear(SETTINGS_MINIMAP_LOCK_LABEL) is True
        assert main.appear(SETTINGS_MINIMAP_LOCK_DIR) is True

    @image('settings/settings_other_bottom.webp')
    def test_row_that_slides_in(self, main: UI):
        # The last row of the view is still on its way, smaller and to the right: the templates cut from it never
        # matched the row once it stood still (issue #75)
        assert main.appear(SETTINGS_OTHER_ON) is True
        assert main.appear(SETTINGS_MINIMAP_LOCK_LABEL) is False


class OtherTab(SimDevice):
    """The 其他 tab of the settings, a drag shows the next view of its list"""
    is_cloud_web = True

    def __init__(self, clock, *frames):
        self.views = [image_load(f'collection/settings/{frame}.webp') for frame in frames]
        self.index = 0
        super().__init__(clock)

    def render(self):
        return self.views[self.index]

    def on_drag(self, p1, p2):
        step = 1 if p2[1] < p1[1] else -1
        self.index = min(max(self.index + step, 0), len(self.views) - 1)


class TestMinimapRow:
    """小地图锁定模式 in the list of the 其他 tab, issue #75"""

    @staticmethod
    def calibrate(clock, *frames):
        device = OtherTab(clock, *frames)
        device.screenshot()
        main = GameSettings(Config('template'), device=device)
        return main._calibrate_other_tab(), device

    def test_found(self, clock):
        results, device = self.calibrate(clock, 'settings_other_top', 'settings_other_bottom', 'settings_other_list')
        assert results == {'boss_intro_off': True, 'minimap_lock_dir': True}
        assert device.index == 2

    def test_found_jp(self, clock):
        set_game_lang('jp')
        try:
            results, _ = self.calibrate(clock, 'jp_other_top_off', 'jp_other_bottom')
        finally:
            set_game_lang('cn')
        assert results == {'boss_intro_off': True, 'minimap_lock_dir': True}

    def test_client_without_it(self, clock):
        results, _ = self.calibrate(clock, 'settings_other_top')
        assert results == {'boss_intro_off': True, 'minimap_lock_dir': None}


def test_game_settings_dropdown_calibration_and_cloud_skip(monkeypatch):
    gs = GameSettings.__new__(GameSettings)
    clicked = []
    state = {'perf': False, 'adaptive': True}
    gs.config = SimpleNamespace(config_name='apc')
    gs.device = SimpleNamespace(
        image=np.zeros((720, 1280, 3), dtype=np.uint8),
        is_cloud_web=False,
        serial='127.0.0.1:16384',
        package='com.manjuu.promilia',
        click=lambda btn: (
            clicked.append(btn.name),
            state.__setitem__('perf', True) if btn.name == 'OPT_PERF' else None,
        ),
    )

    def _appear(asset, interval=0, similarity=None):
        if asset in (SETTINGS_GOTO_GRAPHICS, SETTINGS_GRAPHICS_ON):
            return True
        if asset is SETTINGS_QUALITY_PERF:
            return state['perf']
        if asset is SETTINGS_ADAPTIVE_OFF:
            return state['adaptive']
        return False

    gs.appear = _appear
    gs.appear_then_click = lambda asset, interval=0: False
    gs.click_interval = lambda btn, interval=0: clicked.append(btn.name) or True
    gs.loop = lambda timeout=10.0: iter(range(6))

    opt_btn = SimpleNamespace(name='OPT_PERF')
    monkeypatch.setattr(
        gs_mod.OCR_SETTINGS_DROPDOWN,
        'detect_and_ocr',
        lambda _img: [SimpleNamespace(ocr_text='高', button=SimpleNamespace(name='OPT_HIGH')),
                      SimpleNamespace(ocr_text='性能', button=opt_btn)],
    )

    res = gs._calibrate_graphics_tab(hide_damage=False)
    assert res == {'graphics_performance': True, 'adaptive_graphics_off': True}
    assert 'SETTINGS_QUALITY_DROPDOWN' in clicked
    assert 'OPT_PERF' in clicked

    # A device has the 图像 tab, not to see it means that it was not done
    gs.appear = lambda *_a, **_kw: False
    assert gs._calibrate_graphics_tab(hide_damage=False) == {
        'graphics_performance': False, 'adaptive_graphics_off': False}
    # CloudWeb: 图像 tab absent -> skips cleanly without error
    gs.device.is_cloud_web = True
    assert gs._calibrate_graphics_tab(hide_damage=False) == {}


def card(settings):
    """A config of another task, with the settings of the card 游戏设置一键校准"""
    def cross_get(task, group, arg, default=None):
        assert (task, group) == ('GameSettings', 'GameSettings')
        return settings.get(arg, default)
    return SimpleNamespace(config_name='apc', cross_get=cross_get)


def test_auto_calibrate_runs_once_per_device_fingerprint(monkeypatch, tmp_path):
    orig_state_file = gs_mod.settings_state_file
    monkeypatch.setattr(gs_mod, 'settings_state_file', lambda name: orig_state_file(name, folder=str(tmp_path)))
    calls = []

    def _fake_calibrate(self, **_kw):
        calls.append(1)
        fp = device_settings_fingerprint(self.config, self.device)
        st_file = gs_mod.settings_state_file(self.config.config_name)
        data = st_file.load()
        calibrated = dict(data.get('calibrated', {}))
        calibrated[fp] = {'time': 1, 'results': {'minimap_lock_dir': True}}
        data['calibrated'] = calibrated
        st_file.save(data)
        return {'minimap_lock_dir': True}

    monkeypatch.setattr(GameSettings, 'calibrate_in_game_settings', _fake_calibrate)
    monkeypatch.setattr(GameSettings, 'ui_goto_main', lambda _self: None)

    settings = {'AutoCalibrate': True}
    ui = SimpleNamespace(
        config=card(settings),
        device=SimpleNamespace(
            is_cloud_web=False,
            serial='127.0.0.1:16384',
            package='com.manjuu.promilia',
            stuck_record_add=lambda _b: None,
            swipe=lambda *_a, **_kw: None,
        ),
        ui_goto_main=lambda: None,
    )

    assert ensure_game_settings_calibrated_once(ui) is True
    assert len(calls) == 1
    # Second login on the same device takes zero UI calibration calls. The first one after an update from a version
    # that did not write the options down stands for the present ones
    assert ensure_game_settings_calibrated_once(ui) is False
    assert ensure_game_settings_calibrated_once(ui) is False
    assert len(calls) == 1

    # An option changed on the card is applied at the next login, not only by a run of the tool by hand
    settings['HideDamageNumbers'] = True
    assert ensure_game_settings_calibrated_once(ui) is True
    assert len(calls) == 2


def test_calibration_writes_down_its_options(monkeypatch, tmp_path):
    orig_state_file = gs_mod.settings_state_file
    monkeypatch.setattr(gs_mod, 'settings_state_file', lambda name: orig_state_file(name, folder=str(tmp_path)))
    gs = object.__new__(GameSettings)
    gs.config = SimpleNamespace(config_name='apc')
    gs.device = SimpleNamespace(is_cloud_web=False, serial='s', package='p')
    gs.ui_ensure = lambda *_a, **_kw: None
    gs.appear = lambda *_a, **_kw: True
    gs._calibrate_graphics_tab = lambda **_kw: {'a': True}
    gs._calibrate_other_tab = lambda **_kw: {'b': True}
    gs.calibrate_in_game_settings(hide_damage=True, return_to_main=False)
    done, = gs_mod.settings_state_file('apc').load()['calibrated'].values()
    assert done['options'] == {'HideDamageNumbers': True, 'DisableBossIntro': True, 'LockMinimapDirection': True}


class TestLogins:
    """How often the automatic calibration opens the settings"""

    @pytest.fixture
    def login(self, monkeypatch, tmp_path):
        """
        Returns:
            SimpleNamespace: `run(n)` logs in n times and returns how often the settings were opened; `minimap` is what
                becomes of the row 小地图锁定模式, `version` the game client, None for a cloud client, `card` what the
                player chose, `gear` if the settings are unlocked, `tabs` those that can be reached, `error` what is
                raised at `error_at`
        """
        orig_state_file = gs_mod.settings_state_file
        monkeypatch.setattr(gs_mod, 'settings_state_file', lambda name: orig_state_file(name, folder=str(tmp_path)))
        sim = SimpleNamespace(minimap=True, version='1.0.1', opened=0, card={'AutoCalibrate': True}, gear=True,
                              tabs=('图像', '其他'), error=GameStuckError('Unknown ui page'), error_at='')

        def at(where):
            if sim.error_at == where:
                raise sim.error

        def ui_ensure(self, page):
            sim.opened += page is gs_mod.page_menu
            if page is gs_mod.page_settings:
                at('way in')

        def appear(self, asset, **_kw):
            if asset is gs_mod.MENU_GOTO_SETTINGS:
                return sim.gear
            if asset in (gs_mod.SETTINGS_GRAPHICS_ON, gs_mod.SETTINGS_GOTO_GRAPHICS):
                return sim.version is not None
            return asset is not gs_mod.SETTINGS_CHECK

        def row(self, _asset, _button, _words, label, row_bounds=None):
            return sim.minimap if label == 'MinimapLockMode' else True

        monkeypatch.setattr(GameSettings, 'ui_ensure', ui_ensure)
        monkeypatch.setattr(GameSettings, 'appear', appear)
        monkeypatch.setattr(GameSettings, 'ui_goto_main', lambda _self: at('way back'))
        monkeypatch.setattr(GameSettings, '_select_tab', lambda _self, _on, _goto, label: label in sim.tabs)
        monkeypatch.setattr(GameSettings, '_ensure_dropdown_option', row)
        monkeypatch.setattr(GameSettings, '_ensure_boss_intro_off', lambda _self: True)
        monkeypatch.setattr(gs_mod.OTHER_SETTINGS_LIST, 'insight', lambda _main, find: sim.minimap is not None)

        def run(times):
            before = sim.opened
            for _ in range(times):
                ensure_game_settings_calibrated_once(SimpleNamespace(
                    config=card(sim.card),
                    device=SimpleNamespace(
                        is_cloud_web=sim.version is None,
                        serial='127.0.0.1:16384',
                        package='com.manjuu.promilia',
                        adb_shell=lambda _cmd: f'    versionName={sim.version}\n',
                        stuck_record_add=lambda _b: None,
                        swipe=lambda *_a, **_kw: None,
                    ),
                    ui_goto_main=lambda: None,
                ))
            return sim.opened - before

        sim.run = run
        sim.file = lambda: gs_mod.settings_state_file('apc')
        return sim

    def test_done(self, login):
        assert login.run(3) == 1
        # Nothing to look for again after an update of the game
        login.version = '1.0.2'
        assert login.run(2) == 0

    @pytest.mark.parametrize('version', ['1.0.1', None])
    def test_client_without_the_row(self, login, version):
        login.version, login.minimap = version, None
        assert login.run(5) == 1

    @pytest.mark.parametrize('version', ['1.0.1', None])
    def test_looked_for_again_after_some_days(self, login, version, monkeypatch):
        # A cloud client gets a new row without a word about its version
        login.version, login.minimap = version, None
        assert login.run(2) == 1
        now = gs_mod.time.time()
        for days, opened in ((6, 0), (8, 1), (9, 0), (16, 1)):
            monkeypatch.setattr(gs_mod, 'time', SimpleNamespace(time=lambda days=days: now + days * 86400))
            assert login.run(2) == opened, days

    def test_update_of_the_game(self, login):
        login.minimap = None
        assert login.run(2) == 1
        login.version, login.minimap = '1.0.2', True
        assert login.run(3) == 1

    def test_update_of_apc(self, login, monkeypatch):
        login.minimap = None
        assert login.run(2) == 1
        monkeypatch.setattr(gs_mod, 'SETTINGS_SEARCH', gs_mod.SETTINGS_SEARCH + 1)
        assert login.run(2) == 1

    def test_setting_that_can_not_be_changed(self, login):
        login.minimap = False
        assert login.run(5) == gs_mod.AUTO_CALIBRATE_MAX_ATTEMPTS

    def test_given_up_by_an_older_version(self, login):
        # Up to 0.4.19 every CN device ended like this
        login.file().save({'attempts': {'android:127.0.0.1:16384:com.manjuu.promilia': 2}})
        assert login.run(3) == 1
        assert login.file().load()['calibrated']

    @pytest.mark.parametrize('tabs', [(), ('图像',), ('其他',)])
    def test_tab_that_is_not_reached(self, login, tabs):
        # What was not looked at is not done, and not walked to at every login
        login.tabs = tabs
        assert login.run(5) == gs_mod.AUTO_CALIBRATE_MAX_ATTEMPTS
        assert not login.file().load().get('calibrated')

    def test_stuck_on_the_way_in(self, login):
        login.error_at = 'way in'
        assert login.run(5) == gs_mod.AUTO_CALIBRATE_MAX_ATTEMPTS

    @pytest.mark.parametrize('minimap, opened', [(True, 1), (None, 1), (False, gs_mod.AUTO_CALIBRATE_MAX_ATTEMPTS)])
    def test_stuck_on_the_way_back(self, login, minimap, opened):
        login.error_at, login.minimap = 'way back', minimap
        assert login.run(5) == opened

    @pytest.mark.parametrize('error', [EmulatorNotRunningError, GameNotRunningError])
    def test_game_that_is_gone_is_no_attempt(self, login, error):
        login.error_at, login.error = 'way in', error('gone')
        for _ in range(3):
            with pytest.raises(error):
                login.run(1)
        assert not login.file().load().get('attempts')
        login.error_at = ''
        assert login.run(3) == 1

    def test_settings_not_unlocked_yet(self, login):
        login.gear = False
        assert login.run(3) == 3
        login.gear = True
        assert login.run(3) == 1

    def test_nothing_wanted_on_a_cloud_client(self, login):
        login.version = None
        login.card.update({'DisableBossIntro': False, 'LockMinimapDirection': False})
        assert login.run(4) == 1

    def test_given_up_until_something_else_is_chosen_or_some_days_later(self, login, monkeypatch):
        login.minimap = False
        assert login.run(4) == gs_mod.AUTO_CALIBRATE_MAX_ATTEMPTS
        login.card['HideDamageNumbers'] = True
        assert login.run(4) == gs_mod.AUTO_CALIBRATE_MAX_ATTEMPTS
        now = gs_mod.time.time()
        for days, opened in ((6, 0), (8, 2), (9, 0)):
            monkeypatch.setattr(gs_mod, 'time', SimpleNamespace(time=lambda days=days: now + days * 86400))
            assert login.run(3) == opened, days


def test_stuck_mixin_logs_near_miss_watched_template_hint(monkeypatch):
    from alasio.logger import logger

    class _DummyStuckDevice(StuckAndClickMixin):
        def __init__(self):
            self.detect_record = set()
            self._detect_assets = {}
            self.image = np.full((720, 1280, 3), 120, dtype=np.uint8)

    dev = _DummyStuckDevice()
    # Create a synthetic 24x24 gradient template and embed a slightly perturbed (~0.78 sim) copy in dev.image
    grad = np.tile(np.linspace(40, 220, 24, dtype=np.uint8), (24, 1))
    tmpl_rgb = np.stack([grad, grad, grad], axis=-1)
    noisy = grad.copy()
    noisy[:8, :] = 180
    dev.image[100:124, 200:224] = np.stack([noisy, noisy, noisy], axis=-1)

    fake_tmpl = SimpleNamespace(
        image=tmpl_rgb,
        image_luma=grad,
        get_search=lambda _s: (180, 80, 250, 150),
    )
    fake_asset_obj = type('FakeAsset', (), {
        'templates': (fake_tmpl,),
        'search': (180, 80, 250, 150),
        '__str__': lambda self: 'FAKE_NEAR_MISS',
    })()

    warnings = []
    monkeypatch.setattr(logger, 'warning', lambda msg: warnings.append(str(msg)))
    dev.stuck_record_add(fake_asset_obj)
    # Also register a real Button(Asset) to exercise real TemplateState.search resolution
    from alasio.base.image.imfile import image_load
    from module.base.button import get_button

    real_btn = get_button(SETTINGS_QUALITY_PERF)
    gfx_shot = image_load('collection/settings/settings_graphics.webp').copy()
    # Slightly perturb the 性能 area so it scores ~0.78 near-miss
    x1, y1, x2, y2 = real_btn.area
    gfx_shot[y1:y1 + 8, x1:x2] = 245
    dev2 = _DummyStuckDevice()
    dev2.image = gfx_shot
    dev2.stuck_record_add(real_btn)

    dev._log_near_miss_templates()
    dev2._log_near_miss_templates()
    assert any('FAKE_NEAR_MISS=' in w for w in warnings)
    assert any('SETTINGS_QUALITY_PERF=' in w for w in warnings)
    assert any('Graphics Quality = Performance' in w for w in warnings)


class TestSettingsTemplatesJP:
    """The JP client: same layout, its own words (パフォーマンス / OFF / 非表示 / 閉じる / 方向固定)."""

    @pytest.fixture(autouse=True)
    def jp(self):
        set_game_lang('jp')
        yield
        set_game_lang('cn')

    @image('settings/jp_graphics_set.webp')
    def test_graphics_tab_calibrated(self, main: UI):
        assert main.appear(SETTINGS_GRAPHICS_ON) is True
        assert main.appear(SETTINGS_QUALITY_PERF) is True
        assert main.appear(SETTINGS_ADAPTIVE_OFF) is True
        assert main.appear(SETTINGS_DAMAGE_NUM_OFF) is True
        assert main.appear(SETTINGS_GOTO_OTHER) is True

    @image('settings/jp_graphics_default.webp')
    def test_graphics_tab_default_is_not_calibrated(self, main: UI):
        assert main.appear(SETTINGS_GRAPHICS_ON) is True
        assert main.appear(SETTINGS_QUALITY_PERF) is False
        assert main.appear(SETTINGS_ADAPTIVE_OFF) is False
        assert main.appear(SETTINGS_DAMAGE_NUM_OFF) is False

    @image('settings/jp_other_top_off.webp')
    def test_other_tab_boss_intro_off(self, main: UI):
        assert main.appear(SETTINGS_OTHER_ON) is True
        assert main.appear(SETTINGS_GOTO_GRAPHICS) is True
        assert main.appear(SETTINGS_BOSS_INTRO_LABEL) is True
        assert main.appear(SETTINGS_BOSS_INTRO_OFF) is True

    @image('settings/jp_other_top_on.webp')
    def test_other_tab_boss_intro_on_is_not_off(self, main: UI):
        assert main.appear(SETTINGS_BOSS_INTRO_LABEL) is True
        # other rows of the page show a selected 閉じる too, only the boss intro row counts
        row = get_button(SETTINGS_BOSS_INTRO_LABEL).area
        search = (970, row[1] - 12, 1090, row[3] + 12)
        assert not get_button(SETTINGS_BOSS_INTRO_OFF).match(main.device.image, search=search)

    @image('settings/jp_other_bottom.webp')
    def test_other_tab_minimap_lock(self, main: UI):
        assert main.appear(SETTINGS_OTHER_ON) is True
        assert main.appear(SETTINGS_MINIMAP_LOCK_LABEL) is True
        assert main.appear(SETTINGS_MINIMAP_LOCK_DIR) is True

    def test_option_words_follow_the_language(self):
        assert gs_mod.option_words('性能', 'パフォーマンス') == ('パフォーマンス',)
        set_game_lang('cn')
        assert gs_mod.option_words('性能', 'パフォーマンス') == ('性能',)
