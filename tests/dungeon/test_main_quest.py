import pytest
from alasio.testing.screenshot import image
from alasio.testing.screenshot_device import ScreenshotNotProvided

from assets.combat.prepare.asset import SETUP_CHECK, SETUP_START
from assets.dungeon.page.asset import MAIN_QUEST_CHECK
from tasks.base.page import page_main_quest
from tasks.dungeon.dungeon import Dungeon
from tasks.dungeon.main_quest import MAIN_QUEST_STAGES, MainQuest


class TestMainQuestPage:
    @image('dungeon/main_quest.webp')
    def test_page(self, main: MainQuest):
        # Chp.II 祖赞卡神话, its last three stages cleared with three stars
        assert main.ui_page_appear(page_main_quest)
        assert not main.appear(SETUP_CHECK)
        assert set(main.main_quest_stages()) == {'2-5', '2-6', '2-7'}
        assert main.main_quest_chapter_set(2)

    @image('dungeon/main_quest.webp')
    def test_stage_click(self, main: MainQuest):
        with pytest.raises(ScreenshotNotProvided):
            main.main_quest_stage_set('2-6')
        click = main.device.clicks[-1]
        # The card of 2-6, the middle one
        assert 840 < click.area[0] < 910

    @image('dungeon/main_quest_setup.webp')
    def test_setup(self, main: MainQuest):
        # 2-5 灾厄环伺: the same 单人挑战 setup page as the daily commissions
        assert main.appear(SETUP_CHECK)
        assert main.appear(SETUP_START)
        assert not main.appear(MAIN_QUEST_CHECK)
        assert main.stamina_read_top() == 219
        # Only a main quest comes back to its setup page after the fight
        assert not main.is_combat_ready()
        main.main_quest_running = True
        assert main.is_combat_ready()

    def test_stages(self):
        assert len(MAIN_QUEST_STAGES) == 32
        assert MAIN_QUEST_STAGES['1-1'] == ('离故土', 10)
        assert list(MAIN_QUEST_STAGES)[-1] == '4-10'


class TestMainQuestOther:
    @image('dungeon/catalog.webp')
    def test_not_main_quest(self, main: Dungeon):
        assert not main.ui_page_appear(page_main_quest)
        assert main.main_quest_stages() == {}
