from alasio.testing.screenshot import image

from assets.combat.prepare.asset import SETUP_CHECK
from tasks.base.page import page_main_quest
from tasks.dungeon.keywords import MainQuestStage
from tasks.dungeon.main_quest_clear import (
    MainQuestClear,
    dump_stars,
    parse_stars,
    plan_stages,
    star_crystals,
)

CHAPTERS_1_2 = {s.code: 3 for s in MainQuestStage.instances.values() if s.chapter <= 2}


class TestCards:
    @image('dungeon/main_quest_ch3.webp')
    def test_three_states(self, main: MainQuestClear):
        # Live 12-16 after 3-1 was cleared by hand: three stars, 3-2 unlocked and never cleared, 3-3 locked
        assert main.ui_page_appear(page_main_quest)
        cards = main.main_quest_cards()
        assert {c: (cards[c].stars, cards[c].locked) for c in cards} == {
            '3-1': (3, False), '3-2': (0, False), '3-3': (0, True)}

    @image('dungeon/main_quest_ch4_locked.webp')
    def test_chapter_locked_stages(self, main: MainQuestClear):
        assert main.ui_page_appear(page_main_quest)
        assert all(card.locked and not card.stars for card in main.main_quest_cards().values())

    @image('dungeon/main_quest_chapter4_locked.webp')
    def test_chapter_tab_locked(self, main: MainQuestClear):
        # A player on Chp.III (12-21 error report): the tab of Chp.IV wears a padlock, clicking it does nothing.
        # The chapter is given up at once, without a click (27 clicks ended in GameTooManyClickError before).
        # The error report masks part of the page title, so the page check is not asserted on this frame
        assert main.main_quest_chapter_set(4) is False

    @image('dungeon/main_quest_chapter4_locked.webp')
    def test_chapter_tab_unlocked_has_no_padlock(self, main: MainQuestClear):
        assert main.main_quest_chapter_set(3) is True
        assert not main.main_quest_chapter_locked((687, 652, 869, 678))

    @image('dungeon/main_quest_ch4_locked.webp')
    def test_open_chapter_tab_has_no_padlock(self, main: MainQuestClear):
        # Chp.IV open with its stages locked: the gold marks around the selected tab are no padlock
        assert not main.main_quest_chapter_locked((977, 652, 1161, 678))
        assert main.main_quest_chapter_set(4) is True

    @image('dungeon/main_quest_ch1.webp')
    def test_chapter_art_behind_title(self, main: MainQuestClear):
        # The moving rays of the art of Chp.I behind the title (a near miss of the page check once)
        assert main.ui_page_appear(page_main_quest)
        cards = main.main_quest_cards()
        assert cards and all(card.stars == 3 and not card.locked for card in cards.values())

    @image('dungeon/main_quest.webp')
    def test_chapter_2(self, main: MainQuestClear):
        assert {c: card.stars for c, card in main.main_quest_cards().items()} == {'2-5': 3, '2-6': 3, '2-7': 3}

    @image('dungeon/main_quest_ch3.webp')
    def test_record(self, main: MainQuestClear):
        main.config.MainQuestClear.Stars = '1-1:3'
        main.main_quest_record(main.main_quest_cards())
        # A locked card says nothing about its stars
        assert parse_stars(main.config.MainQuestClear.Stars) == {'1-1': 3, '3-1': 3, '3-2': 0}


class TestSetupStars:
    @image('dungeon/main_quest_setup_new.webp')
    def test_never_cleared(self, main: MainQuestClear):
        assert main.appear(SETUP_CHECK)
        assert main.main_quest_setup_stars() == [False, False, False]

    @image('dungeon/main_quest_setup.webp')
    def test_three_stars(self, main: MainQuestClear):
        assert main.main_quest_setup_stars() == [True, True, True]


class TestPlan:
    def test_stars_from_data(self):
        stage = MainQuestStage.find_code('4-10')
        assert [s.text for s in stage.stars] == ['完成委托', '未有角色处于倒地状态', '90秒内完成挑战']
        assert [s.condition for s in stage.stars] == ['3006#99999', '60010#0#1', '3006#90']
        assert star_crystals(stage, 0) == 60 and star_crystals(stage, 3) == 0
        assert star_crystals(MainQuestStage.find_code('1-1'), 2) == 50

    def test_first_clear_order(self):
        stars = dict(CHAPTERS_1_2, **{'3-1': 3})
        plan = [s.code for s in plan_stages(stars, {}, 70)]
        assert plan[0] == '3-2' and plan[-1] == '4-10' and len(plan) == 16

    def test_never_seen(self):
        assert [s.code for s in plan_stages({}, {}, None)][:3] == ['1-1', '1-2', '1-3']

    def test_team_level(self):
        # 3-2 Lv.45 against a team of Lv.38: more than 5 levels above, it waits
        stars = dict(CHAPTERS_1_2, **{'3-1': 3})
        assert plan_stages(stars, {}, 38) == []
        assert [s.code for s in plan_stages(stars, {}, 40)] == ['3-2']

    def test_missing_stars_after_first_clears(self):
        stars = dict(CHAPTERS_1_2, **{'1-4': 2, '3-1': 1})
        plan = [s.code for s in plan_stages(stars, {}, 70)]
        assert plan[0] == '3-2'
        # Cleared stages missing stars come after, the one missing more 秘虹晶 first, then the easiest
        assert plan[-2:] == ['1-4', '3-1']
        assert plan_stages(stars, {}, 70, three_stars=False)[-1].code == '4-10'

    def test_waits(self):
        stars = dict(CHAPTERS_1_2, **{'1-4': 2, '3-1': 3})
        plan = [s.code for s in plan_stages(stars, {'3-2', '1-4'}, 70)]
        assert '3-2' not in plan and '1-4' not in plan
        assert plan_stages(stars, set(), 70)[0].code == '3-2'

    def test_waits_end(self, monkeypatch, tmp_path):
        # At the level cap the level never grows again: gear and the like, or two weeks, open a stage again
        import numpy as np
        from alasio.testing.screenshot_device import ScreenshotDevice

        from module.config.config import Config
        from tasks.combat import tiers
        config = Config('template', task='MainQuestClear')
        main = MainQuestClear(config=config, device=ScreenshotDevice(np.zeros((720, 1280, 3), dtype=np.uint8)))
        main.__dict__['main_quest_tiers'] = tiers.TierMemory(config, folder=str(tmp_path))
        state = {'strength': 200, 'day': '2026-12-01'}
        monkeypatch.setattr(tiers, 'team_strength', lambda config: (state['strength'], 'plan'))
        monkeypatch.setattr(tiers, 'server_day', lambda: state['day'])
        main.main_quest_wait(MainQuestStage.find_code('3-2'))
        main.main_quest_wait(MainQuestStage.find_code('1-4'), 'stalled')
        assert main.main_quest_waits() == {'3-2', '1-4'}
        # A stall is no loss: only the day
        state['day'] = '2026-12-02'
        assert main.main_quest_waits() == {'3-2'}
        state['strength'] = 200 + tiers.STRENGTH_STEP
        assert main.main_quest_waits() == set()
        state.update(strength=200, day='2026-12-15')
        assert main.main_quest_waits() == set()

    def test_dump(self):
        assert dump_stars({'4-10': 1, '1-2': 3, '4-2': 0}) == '1-2:3;4-2:0;4-10:1'
        assert parse_stars('1-2:3;bad;4-2:0') == {'1-2': 3, '4-2': 0}
