import os
import re
from collections import Counter

from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image
from alasio.testing.screenshot_device import ScreenshotDevice

from assets.base.popup.asset import POPUP_CONFIRM
from assets.battle_pass.asset import (
    BAG_OPEN, BAG_SOUL_BOX, MENU_GOTO_TEAM, SOUL_CHOICE_CHECK, SOUL_CHOICE_CLOSE, SOUL_CONFIRM)
from module.config.config import Config
from module.ocr.keyword import normalize
from tasks.base.page import page_bag, page_battle_pass, page_team
from tasks.battle_pass.battle_pass import BattlePass
from tasks.battle_pass.soul import (
    OCR_BAG_ITEM, OCR_SOUL_DIALOG, SOUL_BOX, SOUL_OWNED, soul_dialog_name, soul_pick, team_tags)
from tasks.grow.keywords import Soul
from tests.sim import SimDevice

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOULS = [Soul.instances[ident] for ident in SOUL_BOX]


def frame(name):
    return image_load(os.path.join(ROOT, 'collection', f'{name}.webp'))


class TestPick:
    def test_box(self):
        # the cards from the left, the art of the capture: blue hair on the waves, the elf, the sleeper in the
        # wrecked forest, the knight's lullaby, the painter at the duel
        assert [soul.cn for soul in SOULS] == ['碧水激浪', '林间舞会', '破坏大王', '夜栖鸮语', '猛攻对决']
        assert [soul.profession for soul in SOULS] == [1, 5, 2, 4, 3]
        assert all(soul.rarity == 4 for soul in SOULS)

    def test_team(self):
        # 涂山小玉 and 末音 are 猛攻, the avatar 增幅
        assert soul_pick(SOULS, Counter({3: 2, 4: 1})).cn == '猛攻对决'
        assert soul_pick(SOULS, Counter({5: 2, 1: 1})).cn == '林间舞会'

    def test_tie(self):
        # one of each: the leftmost card, 碧水激浪 (爆发) before 破坏大王 and 林间舞会
        assert soul_pick(SOULS, Counter({2: 1, 1: 1, 5: 1})).cn == '碧水激浪'

    def test_no_team(self):
        assert soul_pick(SOULS, Counter()) is None


class TestPages:
    @image('battle_pass/soul_choice.webp')
    def test_soul_page(self, main: BattlePass):
        # production 12-04 08:20, after 一键领取 on the rewards: 游记灵子领取 (the capture of the error zip, masked)
        assert main.appear(SOUL_CHOICE_CHECK)
        assert not main.ui_page_appear(page_battle_pass)

    @image('battle_pass/reward_claimable.webp')
    def test_not_soul_page(self, main: BattlePass):
        assert not main.appear(SOUL_CHOICE_CHECK)
        assert main.ui_page_appear(page_battle_pass)

    @image('base/team.webp')
    def test_team_tags(self, main: BattlePass):
        assert main.ui_page_appear(page_team)
        # the avatar 增幅, 末音 and 涂山小玉 猛攻
        assert [ident for ident, _ in team_tags(main.device.image)] == [4, 3, 3]

    @image('battle_pass/team_live.webp')
    def test_team_tags_live(self, main: BattlePass):
        # 12-04 10:57, the team reordered and levelled: 涂山小玉 Lv.60 and 末音 猛攻, the avatar 增幅 further back,
        # a small tag the detector misses in one wide area
        assert main.ui_page_appear(page_team)
        assert [ident for ident, _ in team_tags(main.device.image)] == [3, 3, 4]

    @image('base/menu.webp')
    def test_menu_entry(self, main: BattlePass):
        assert main.appear(MENU_GOTO_TEAM)


class SoulPage(SimDevice):
    """游记灵子领取 until its X, then the rewards of 游记 with nothing to claim"""
    closed = False

    def render(self):
        return frame('battle_pass/reward' if self.closed else 'battle_pass/soul_choice')

    def on_click(self, button):
        if button.name == 'SOUL_CHOICE_CLOSE':
            self.closed = True


class TestChoice:
    def test_close_without_team(self, clock):
        # the stuck of 08:20: the claim met the page; the team is not read in this run, the box waits in the bag
        main = BattlePass(Config('template'), device=SoulPage(clock))
        main.config.BattlePass.SoulBox = False
        assert not main.battle_pass_claim_all()
        assert [str(c) for c in main.device.clicks] == ['SOUL_CHOICE_CLOSE']
        assert main.config.BattlePass.SoulBox
        main.config.BattlePass.SoulBox = False

    def test_close_when_off(self, clock):
        # the user chooses: the page is left alone even with the team read (and SoulChoice defaults to False)
        main = BattlePass(Config('template'), device=SoulPage(clock))
        assert main.config.BattlePass.SoulChoice is False
        main.config.BattlePass.SoulChoice = False
        main.team_professions = Counter({3: 2, 4: 1})
        try:
            assert not main.battle_pass_claim_all()
            assert [str(c) for c in main.device.clicks] == ['SOUL_CHOICE_CLOSE']
        finally:
            main.config.BattlePass.SoulChoice = False
            main.config.BattlePass.SoulBox = False


    def test_close_with_a_member_not_read(self, clock):
        # Two tags of three: the third could be the one who needs another 灵子, the pick cannot be undone
        main = BattlePass(Config('template'), device=SoulPage(clock))
        main.config.BattlePass.SoulChoice = True
        main.team_professions = Counter({3: 1, 4: 1})
        try:
            assert not main.battle_pass_claim_all()
            assert [str(c) for c in main.device.clicks] == ['SOUL_CHOICE_CLOSE']
            assert main.config.BattlePass.SoulBox
        finally:
            main.config.BattlePass.SoulChoice = False
            main.config.BattlePass.SoulBox = False


class TeamPage(SimDevice):
    def render(self):
        return frame('base/team')


class TestTeam:
    def test_read(self, clock):
        main = BattlePass(Config('template'), device=TeamPage(clock))
        assert main.team_professions_read() == Counter({3: 2, 4: 1})
        assert main.device.clicks == []

    @image('battle_pass/reward_claimable.webp')
    def test_box_not_coming(self, main: BattlePass):
        # level 21: the claim does not reach the box of level 30, no detour to 编队
        assert not main.soul_box_coming()


class TestLive:
    """The box opened from the bag, 12-04 11:00-11:05: the choice of the account (猛攻对决) taken"""

    @image('battle_pass/bag_soul_box.webp')
    def test_bag(self, main: BattlePass):
        # the box sorts first in 道具 and is selected when the bag opens
        assert main.ui_page_appear(page_bag)
        assert main.appear(BAG_SOUL_BOX)
        assert OCR_BAG_ITEM.ocr_single_line(main.device.image) == '特别记忆礼盒'
        assert main.appear(BAG_OPEN)

    @image('battle_pass/soul_choice_bag.webp')
    def test_page_from_bag(self, main: BattlePass):
        # 打开 opens the same page as the claim, no card selected yet, no button under the cards
        assert main.appear(SOUL_CHOICE_CHECK)
        assert main.soul_selected() is None
        assert not main.appear(SOUL_CONFIRM)

    @image('battle_pass/soul_selected_1.webp')
    def test_selected_1(self, main: BattlePass):
        assert main.soul_selected() == (0, 0)
        assert main.appear(SOUL_CONFIRM)

    @image('battle_pass/soul_selected_3.webp')
    def test_selected_3(self, main: BattlePass):
        assert main.soul_selected() == (2, 0)

    @image('battle_pass/soul_selected.webp')
    def test_selected_5(self, main: BattlePass):
        # 猛攻对决 selected: in colour, 已拥有:0 and 最高星级:0 at its bottom right, 确认领取 under the cards
        assert main.soul_selected() == (4, 0)
        assert main.appear(SOUL_CHOICE_CHECK)
        assert main.appear(SOUL_CONFIRM)

    @image('battle_pass/soul_confirm_dialog.webp')
    def test_dialog(self, main: BattlePass):
        assert main.appear(POPUP_CONFIRM)
        text = OCR_SOUL_DIALOG.ocr_single_line(main.device.image)
        assert re.search(r'选择灵子(.+?)[?？]', text).group(1) == '猛攻对决'

    @image('battle_pass/soul_get.webp')
    def test_showcase(self, main: BattlePass):
        # 获得灵子: skipped by the button at the top right, never the share button above the label
        assert main.ui_additional()
        assert str(main.device.clicks[-1]) == 'SOUL_GET'

    @image('battle_pass/bag_after_soul.webp')
    def test_bag_after(self, main: BattlePass):
        assert main.ui_page_appear(page_bag)
        assert not main.appear(BAG_SOUL_BOX)


class SoulFlow(SimDevice):
    """The box from the bag to the showcase, on the live frames"""
    state = 'bag'
    selected = 0

    def render(self):
        if self.state == 'bag':
            return frame('battle_pass/bag_soul_box')
        if self.state == 'page':
            if self.selected == 5:
                return frame('battle_pass/soul_selected')
            if self.selected:
                return frame(f'battle_pass/soul_selected_{self.selected}')
            return frame('battle_pass/soul_choice_bag')
        if self.state == 'dialog':
            return frame('battle_pass/soul_confirm_dialog')
        if self.state == 'get':
            return frame('battle_pass/soul_get')
        return frame('battle_pass/bag_after_soul')

    def on_click(self, button):
        name = button.name
        if self.state == 'bag' and name == 'BAG_OPEN':
            self.state = 'page'
        elif self.state == 'page' and name.startswith('SOUL_CARD_'):
            self.selected = int(name[-1])
        elif self.state == 'page' and name == 'SOUL_CONFIRM' and self.selected:
            self.state = 'dialog'
        elif self.state == 'dialog' and name == 'POPUP_CONFIRM':
            self.state = 'get'
        elif self.state == 'get' and name == 'SOUL_GET':
            self.state = 'done'


class TestFlow:
    def test_box_from_bag(self, clock):
        main = BattlePass(Config('template'), device=SoulFlow(clock))
        main.team_professions = Counter({3: 2, 4: 1})
        main.config.BattlePass.SoulChoice = True
        main.config.BattlePass.SoulBox = True
        try:
            assert main.soul_box_open()
            clicks = [str(c) for c in main.device.clicks]
            # each card read for 已拥有, then 猛攻对决 (still selected) taken
            assert clicks == ['BAG_OPEN', 'SOUL_CARD_1', 'SOUL_CARD_2', 'SOUL_CARD_3', 'SOUL_CARD_4', 'SOUL_CARD_5',
                              'SOUL_CONFIRM', 'POPUP_CONFIRM', 'SOUL_GET']
            assert not main.config.BattlePass.SoulBox
        finally:
            main.config.BattlePass.SoulChoice = False
            main.config.BattlePass.SoulBox = False


class TestJapanese:
    def test_dialog_name(self):
        assert soul_dialog_name('是否确认选择灵子猛攻对决？') == '猛攻对决'
        assert soul_dialog_name('アニマ猛攻対決を選択してよろしいですか？') == '猛攻対決'
        assert soul_dialog_name('アニマ猛攻対決') is None
        for soul in SOULS:
            assert normalize(soul_dialog_name(f'アニマ{soul.jp}を選択してよろしいですか？')) in soul.keywords()

    def test_owned(self):
        assert SOUL_OWNED.search('已拥有:0').group(1) == '0'
        assert SOUL_OWNED.search('所持済み：12').group(1) == '12'

    def test_the_page_is_not_the_pass(self):
        # Its picture was the title of 游记 itself: the pass was closed by its X whenever the title was bright enough,
        # and the run waited for it until the game was restarted (12-25)
        from module.base import lang
        lang.set_game_lang('jp')
        try:
            for name, choice in (('jp_page', False), ('jp_task_daily', False), ('soul_choice', True)):
                main = BattlePass(Config('template'), device=ScreenshotDevice(frame(f'battle_pass/{name}')))
                assert main.appear(SOUL_CHOICE_CHECK) == main.appear(SOUL_CHOICE_CLOSE) == choice, name
                # Neither shape nor colour is near on the pass
                if not choice:
                    assert not main.appear(SOUL_CHOICE_CHECK, similarity=0.7)
        finally:
            lang.set_game_lang('cn')
