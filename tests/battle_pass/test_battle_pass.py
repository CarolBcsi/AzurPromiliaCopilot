from datetime import timedelta
from types import SimpleNamespace

import pytest
from alasio.testing.screenshot import image

from assets.battle_pass.asset import LEVEL_UP
from tasks.base.page import page_battle_pass
from tasks.battle_pass.battle_pass import BATTLE_PASS_TAB, BATTLE_PASS_TASK_TAB, OCR_SEASON_LEFT, BattlePass
from tasks.daily import calls
from tasks.event.page import time_left


class TestBattlePass:
    @image('battle_pass/task_weekly_claimable.webp')
    def test_task_claimable(self, main: BattlePass):
        assert main.ui_get_current_page() == page_battle_pass
        assert BATTLE_PASS_TAB.get(main) == 'task'
        assert BATTLE_PASS_TASK_TAB.get(main) == 'weekly'
        assert main.is_claim_all_available()
        assert main.battle_pass_level() == 20

    @image('battle_pass/task_daily.webp')
    def test_task_nothing(self, main: BattlePass):
        assert main.ui_get_current_page() == page_battle_pass
        assert BATTLE_PASS_TAB.get(main) == 'task'
        assert BATTLE_PASS_TASK_TAB.get(main) == 'daily'
        # The gold 已解锁游记拾遗 sits in the place of 一键领取, never click it
        assert not main.is_claim_all_available()
        assert main.battle_pass_level() == 23

    @image('battle_pass/reward_claimable.webp')
    def test_reward_claimable(self, main: BattlePass):
        assert main.ui_get_current_page() == page_battle_pass
        assert BATTLE_PASS_TAB.get(main) == 'reward'
        assert main.is_claim_all_available()
        assert main.battle_pass_level() == 21

    @image('battle_pass/reward.webp')
    def test_reward_nothing(self, main: BattlePass):
        assert BATTLE_PASS_TAB.get(main) == 'reward'
        assert not main.is_claim_all_available()
        assert main.battle_pass_level() == 23

    @image('battle_pass/level_up.webp')
    def test_level_up(self, main: BattlePass):
        assert main.appear(LEVEL_UP)
        assert not main.ui_page_appear(page_battle_pass)
        assert main.ui_additional()
        assert str(main.device.clicks[-1]) == 'LEVEL_UP'

    @image('base/menu.webp')
    def test_menu_entry(self, main: BattlePass):
        from assets.battle_pass.asset import MENU_GOTO_BATTLE_PASS
        assert main.appear(MENU_GOTO_BATTLE_PASS)
        assert not main.ui_page_appear(page_battle_pass)

    @image('battle_pass/weekly_cap_dialog.webp')
    def test_weekly_cap_dialog(self, main: BattlePass):
        assert not main.ui_page_appear(page_battle_pass)
        assert main.handle_weekly_cap()
        assert str(main.device.clicks[-1]) == 'POPUP_CONFIRM'


class TestAllClaimed:
    """The cards are sorted claimable, in progress, claimed: a claimed one in front says that all of the tab are"""

    @image('battle_pass/task_daily.webp')
    def test_a_task_in_progress(self, main: BattlePass):
        # 星结1只奇波 is open, the two behind it are claimed
        assert not main.battle_pass_tab_over()

    @image('battle_pass/task_daily.webp')
    def test_all_claimed(self, main: BattlePass):
        screen = main.device.image.copy()
        screen[330:595, 212:392] = screen[330:595, 392:572]
        main.device.image = screen
        assert main.battle_pass_tab_over()

    @pytest.mark.parametrize('lang', ['cn', 'jp'])
    @image('battle_pass/jp_task_daily.webp')
    def test_claimable(self, main: BattlePass, lang):
        from module.base.lang import set_game_lang
        set_game_lang(lang)
        try:
            # It has the tick as well, on gold
            assert not main.battle_pass_tab_over()
        finally:
            set_game_lang('cn')

    @image('battle_pass/task_weekly_progress.webp')
    def test_weekly(self, main: BattlePass):
        assert not main.battle_pass_tab_over()

    @image('battle_pass/reward.webp')
    def test_season_left(self, main: BattlePass):
        # The same place on both tabs
        assert time_left(OCR_SEASON_LEFT.ocr_single_line(main.device.image)) == timedelta(days=34, hours=7)

    @image('battle_pass/jp_task_daily.webp')
    def test_season_left_jp(self, main: BattlePass):
        assert time_left(OCR_SEASON_LEFT.ocr_single_line(main.device.image)) == timedelta(days=13, hours=12)


class TestRests:
    @pytest.mark.parametrize('level, over, late, week_end, left, rests', [
        # Level 70, the last one: at any time of the day
        (70, (), False, False, '34天7小时', True), (70, (), True, True, '13日12時間', True),
        # Below it a task that can still move is worth a visit
        (69, ('daily', 'weekly', 'season'), False, False, '34天7小时', False),
        (69, (), True, False, '34天7小时', False), (69, ('weekly',), True, False, '34天7小时', False),
        (69, ('daily',), True, False, '34天7小时', True), (0, ('daily',), True, False, '13日12時間', True),
        # The week or the season ends with the day, the next season may open before the update
        (70, (), False, False, '1小时20分', False), (70, (), True, False, '', False),
        (69, ('daily',), True, True, '34天7小时', False), (69, ('daily', 'weekly'), True, True, '34天7小时', True),
        (69, ('daily', 'weekly'), True, False, '1小时20分', False), (69, ('daily', 'weekly'), True, False, '', False)])
    def test_rests(self, monkeypatch, level, over, late, week_end, left, rests):
        module = 'tasks.battle_pass.battle_pass'
        monkeypatch.setattr(f'{module}.is_late', lambda config: late)
        monkeypatch.setattr(f'{module}.is_week_end', lambda: week_end)
        monkeypatch.setattr(f'{module}.OCR_SEASON_LEFT', SimpleNamespace(ocr_single_line=lambda screen: left))
        task = BattlePass.__new__(BattlePass)
        task.__dict__.update(config=None, device=SimpleNamespace(image=None))
        assert task.battle_pass_rests(level, set(over)) is rests

    @pytest.mark.parametrize('claimed, over, before, level', [
        ((), {'daily'}, 70, 70), (('daily',), set(), 70, 70),
        # 17 read as 70, and a new season that starts at 1
        ((), {'daily'}, 16, 16), ((), {'daily'}, 0, 0)])
    def test_run(self, monkeypatch, claimed, over, before, level):
        """A tab where something was claimed may not be sorted again: nothing is known until the next visit"""
        module = 'tasks.battle_pass.battle_pass'
        tab, seen, rests = [None], [], []
        monkeypatch.setattr(f'{module}.BATTLE_PASS_TAB', SimpleNamespace(set=lambda name, main: tab.append(name)))
        monkeypatch.setattr(f'{module}.BATTLE_PASS_TASK_TAB', SimpleNamespace(set=lambda name, main: tab.append(name)))
        monkeypatch.setattr(f'{module}.claim_looks', lambda task: '2026-12-26')
        monkeypatch.setattr(f'{module}.claim_rests', lambda *args: rests.append(args))
        monkeypatch.setattr(f'{module}.quests_delay', lambda config: None)
        task = BattlePass.__new__(BattlePass)
        task.__dict__['config'] = SimpleNamespace(
            BattlePass=SimpleNamespace(SoulChoice=False, SoulBox=False),
            BattlePassLevel=SimpleNamespace(Value=before, set=lambda level: None))
        task.ui_ensure = lambda page: None
        task.battle_pass_claim_all = lambda: tab[-1] in claimed
        task.battle_pass_level = lambda: 70
        task.battle_pass_tab_over = lambda: tab[-1] == 'daily'
        task.battle_pass_rests = lambda level, over: seen.append((level, over)) or True
        task.run()
        assert seen == [(level, over)] and rests == [('BattlePass', '2026-12-26')]

    @pytest.mark.parametrize('week, told', [(True, [20]), (False, [])])
    def test_the_week_is_claimed(self, monkeypatch, week, told):
        """星结20只奇波 is one of its tasks"""
        counts = []
        module = 'tasks.battle_pass.battle_pass'
        for name in ('BATTLE_PASS_TAB', 'BATTLE_PASS_TASK_TAB'):
            monkeypatch.setattr(f'{module}.{name}', SimpleNamespace(set=lambda name, main: None))
        monkeypatch.setattr(f'{module}.pass_kibo_count', lambda config, done: counts.append(20) if done else None)
        task = BattlePass.__new__(BattlePass)
        task.__dict__['config'] = None
        task.ui_ensure = lambda page: None
        task.battle_pass_claim_all = lambda: False
        task.battle_pass_tab_over = lambda: week
        # Whatever comes after the tasks
        task.soul_box_coming = None
        with pytest.raises(TypeError):
            task.run()
        assert counts == told


    def test_the_next_look_decides_anew(self, monkeypatch):
        monkeypatch.setattr(calls, '_rest', {})
        calls.claim_rests('BattlePass', calls.server_day())
        assert calls.is_resting('BattlePass')
        task = BattlePass.__new__(BattlePass)
        # Whatever comes of it, here it fails on the way to the page
        task.ui_ensure = None
        with pytest.raises(TypeError):
            task.run()
        assert not calls.is_resting('BattlePass')


class TestBattlePassJP:
    @image('battle_pass/jp_page.webp')
    def test_claim_all(self, main: BattlePass):
        from assets.battle_pass.asset import CLAIM_ALL
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert main.appear(CLAIM_ALL) is True
        finally:
            set_game_lang('cn')


class TestBattlePassLevelUpJP:
    @image('battle_pass/jp_levelup.webp')
    def test_level_up_popup(self, main: BattlePass):
        from module.base.lang import set_game_lang
        set_game_lang('jp')
        try:
            assert main.appear(LEVEL_UP) is True
        finally:
            set_game_lang('cn')
