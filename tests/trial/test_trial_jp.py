import pytest
from alasio.testing.screenshot import image

from assets.trial.asset import (
    LEVEL_CURRENT, LEVEL_ENABLE, LEVEL_PAGE_1, LEVEL_PAGE_2, LEVEL_PAGE_3, MAP_LEVEL_1, MAP_LEVEL_2, MAP_LEVEL_3,
    TRIAL_AUTO_EXIT)
from module.base.lang import set_game_lang
from tasks.trial.trial import WorldTrial
from tests.jp_util import jp_only


@pytest.fixture(autouse=True)
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


class TestMapLevelJP:
    @image('trial/jp_bigmap_level_2.webp')
    def test_bigmap_2(self, main: WorldTrial):
        # 都市国家フリス at II 智慧の星泉
        assert jp_only(main, MAP_LEVEL_2)
        assert main.map_level_button() == 2
        assert not main.is_level_page()

    @image('trial/jp_bigmap_level_1.webp')
    def test_bigmap_1(self, main: WorldTrial):
        # 芽吹の谷 at I 原点の星溯
        assert jp_only(main, MAP_LEVEL_1)
        assert main.map_level_button() == 1

    @image('trial/jp_bigmap_level_3.webp')
    def test_bigmap_3(self, main: WorldTrial):
        # 芽吹の谷 at III 躍動の星湧 (open after ·二, live 12-20)
        assert jp_only(main, MAP_LEVEL_3)
        assert main.map_level_button() == 3

    @image('trial/jp_page_current_2.webp')
    def test_page_current(self, main: WorldTrial):
        assert jp_only(main, LEVEL_PAGE_2, LEVEL_CURRENT)
        assert main.map_level_selected() == 2
        assert not main.appear(LEVEL_ENABLE)

    @image('trial/jp_page_select_1.webp')
    def test_page_select_1(self, main: WorldTrial):
        # II current, I selected: この難易度を有効化
        assert jp_only(main, LEVEL_PAGE_1, LEVEL_ENABLE)
        assert main.map_level_selected() == 1
        assert not main.appear(LEVEL_CURRENT)

    @image('trial/jp_page_select_2.webp')
    def test_page_select_2(self, main: WorldTrial):
        # I current, II selected: its page lists the factors of the level, the name stays in place
        assert main.is_level_page()
        assert main.map_level_selected() == 2

    @image('trial/jp_page_locked_3.webp')
    def test_page_locked_3(self, main: WorldTrial):
        # III not open on the account: no button at all
        assert jp_only(main, LEVEL_PAGE_3)
        assert main.map_level_selected() == 3
        assert not main.is_level_page()


class TestTrialFightJP:
    @image('trial/jp_won_auto_exit.webp')
    def test_won(self, main: WorldTrial):
        # ·二 won live 12-20: 291秒後に自動的に終了します。, the three goals green
        assert jp_only(main, TRIAL_AUTO_EXIT)
        assert main.is_combat_executing()
        assert main.combat_execute_end() is True
