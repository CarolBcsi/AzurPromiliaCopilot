import pytest
from alasio.testing.screenshot import image
from alasio.testing.screenshot_device import ScreenshotNotProvided

from assets.combat.prepare.asset import SETUP_CHECK, SETUP_START
from assets.dungeon.page.asset import MAIN_QUEST_CHECK
from module.base.lang import set_game_lang
from tasks.base.page import page_main_quest
from tasks.dungeon.dungeon import Dungeon
from tasks.dungeon.keywords import MainQuestChapter, MainQuestStage
from tasks.dungeon.main_quest import MainQuest


class TestMainQuestPage:
    @image('dungeon/main_quest.webp')
    def test_page(self, main: MainQuest):
        # Chp.II 祖赞卡神话, its last three stages cleared with three stars
        assert main.ui_page_appear(page_main_quest)
        assert not main.appear(SETUP_CHECK)
        assert set(main.main_quest_stages()) == {'2-5', '2-6', '2-7'}
        assert main.main_quest_chapter_set(2)

    @image('dungeon/jp_main_quest_ch3_end.webp')
    def test_page_jp(self, main: MainQuest):
        # The art of chapter III is brighter than the one behind the title of the template
        set_game_lang('jp')
        try:
            assert main.ui_get_current_page() == page_main_quest
        finally:
            set_game_lang('cn')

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
        # The generated keywords of dungeon_entrust: 32 stages, all 30 stamina at the claim
        assert len(MainQuestStage.all()) == 32
        stage = MainQuestStage.find_code('1-1')
        assert (stage.cn, stage.level, stage.stamina) == ('离故土', 10, 30)
        assert stage.chapter_keyword.cn == '萨满手札'
        assert MainQuestChapter.find(4).cn == '狂风将至'
        assert MainQuestStage.find_code('4-10').cn == '除狂厄'


class TestMainQuestOther:
    @image('dungeon/catalog.webp')
    def test_not_main_quest(self, main: Dungeon):
        assert not main.ui_page_appear(page_main_quest)
        assert main.main_quest_stages() == {}


class TestMainQuestResult:
    @image('dungeon/main_quest_result.webp')
    def test_result(self, main: Dungeon):
        # 1-1 won in a second: 返回 / 再次挑战 / 下一关, further left than on the daily result page
        from assets.combat.finish.asset import MAIN_RESULT_AGAIN, MAIN_RESULT_BACK, RESULT_AGAIN, RESULT_BACK
        assert main.appear(MAIN_RESULT_AGAIN)
        assert main.appear(MAIN_RESULT_BACK)
        assert not main.appear(RESULT_AGAIN)
        assert not main.appear(RESULT_BACK)

    @image('dungeon/main_quest_result.webp')
    def test_finish_back(self, main: Dungeon):
        # The one run asked for is done: 返回, the setup page comes next
        main.combat_limit = 1
        main.combat_done = 1
        main.combat_claim = False
        main.combat_cost = 30
        main.combat_reserve = 0
        main.combat_resource = None
        main.main_quest_running = True
        with pytest.raises(ScreenshotNotProvided):
            main.combat_finish()
        assert str(main.device.clicks[-1]) == 'MAIN_RESULT_BACK'

    @image('dungeon/main_quest_result.webp')
    def test_finish_again(self, main: Dungeon):
        # Runs left and stamina from the chest: 再次挑战
        main.combat_limit = 5
        main.combat_done = 1
        main.combat_claim = True
        main.combat_cost = 30
        main.combat_reserve = 0
        main.combat_resource = 192
        main.main_quest_running = True
        assert main.combat_finish() is False
        assert str(main.device.clicks[-1]) == 'MAIN_RESULT_AGAIN'
