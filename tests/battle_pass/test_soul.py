import os
from collections import Counter

from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.battle_pass.asset import MENU_GOTO_TEAM, SOUL_CHOICE_CHECK
from module.config.config import Config
from tasks.base.page import page_battle_pass, page_team
from tasks.battle_pass.battle_pass import BattlePass
from tasks.battle_pass.soul import PROFESSIONS, SOUL_BOX, TEAM_TAGS, TeamTagOcr, soul_pick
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
        tags = TeamTagOcr(TEAM_TAGS).matched_ocr(main.device.image, list(PROFESSIONS.values()))
        assert sorted(r.matched_keyword for r in tags) == ['增幅', '猛攻', '猛攻']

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
        # the user chooses: the page is left alone even with the team read
        main = BattlePass(Config('template'), device=SoulPage(clock))
        main.config.BattlePass.SoulChoice = False
        main.team_professions = Counter({3: 2, 4: 1})
        try:
            assert not main.battle_pass_claim_all()
            assert [str(c) for c in main.device.clicks] == ['SOUL_CHOICE_CLOSE']
        finally:
            main.config.BattlePass.SoulChoice = True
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
