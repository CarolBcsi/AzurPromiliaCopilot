"""
星赐 of a character: 一键赐予, 临阶, its reward. The frames are of the first 临阶 on the account (12-22, 兰香子 I to II)
"""
import os

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.grow.gear.asset import STAR_ONE_KEY, STAR_RANK_UP, STAR_RANK_UP_CHECK, STAR_RESULT, STAR_REWARD_READY
from module.config.config import Config
from tasks.grow import star
from tasks.base.page import page_star_rank_up, page_star_result
from tasks.grow.grow import Grow
from tasks.grow.star import rank_blocked, rank_held, rank_materials, rank_uni
from tasks.planner.model import UNI, CharacterState, Plan, StarState
from tests.sim import SimDevice

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def frame(name):
    return image_load(os.path.join(ROOT, 'collection', name))


class TestFrames:
    @pytest.mark.parametrize('name, one_key, rank_up, reward', [
        ('grow/star_rank_ready.webp', False, True, False),
        ('grow/star_rank_reward.webp', True, False, True),
        ('grow/star_tab.webp', True, False, False),
        # 前往升级: the five are given, the level is too low
        ('planner/star_tab_full.webp', False, False, False),
    ])
    def test_tab(self, clock, name, one_key, rank_up, reward):
        main = Grow(Config('template'), device=StarSim(clock, [name]))
        main.device.screenshot()
        assert [bool(main.appear(a)) for a in (STAR_ONE_KEY, STAR_RANK_UP, STAR_REWARD_READY)] == [
            one_key, rank_up, reward]

    @image('grow/star_rank_preview.webp')
    def test_preview(self, main: Grow):
        assert main.ui_get_current_page() == page_star_rank_up
        # Read twice the same before it is pressed
        assert main.handle_star_rank_up(uni_reserve=100000) is None
        assert main.handle_star_rank_up(uni_reserve=100000) == 4000
        assert str(main.device.clicks[-1]) == 'STAR_RANK_UP_CONFIRM'

    @image('grow/star_rank_preview.webp')
    def test_preview_reserve(self, main: Grow):
        main.handle_star_rank_up(uni_reserve=999000)
        assert main.handle_star_rank_up(uni_reserve=999000) == 0
        assert str(main.device.clicks[-1]) == 'STAR_RANK_UP_CANCEL'
        assert 'uni' in main.grow_short

    @image('grow/star_rank_result.webp')
    def test_result(self, main: Grow):
        assert main.appear(STAR_RESULT) and not main.appear(STAR_RANK_UP_CHECK)
        assert main.ui_get_current_page() == page_star_result


class StarSim(SimDevice):
    """The frames one after the other, each left by the button that leaves it in the game"""
    LEAVE = {
        'grow/star_rank_ready.webp': 'STAR_RANK_UP',
        'grow/star_rank_preview.webp': 'STAR_RANK_UP_CONFIRM',
        'grow/star_rank_result.webp': 'POPUP_BLANK',
        'grow/star_rank_reward.webp': 'STAR_REWARD_READY',
        'grow/star_rank_claimed.webp': 'GET_REWARD',
    }

    def __init__(self, clock, names, stuck=False):
        self.names = list(names)
        self.frames = {name: frame(name) for name in {*names, 'grow/star_rank_ready.webp'}}
        self.stuck = stuck
        super().__init__(clock)

    def render(self):
        return self.frames[self.names[0]]

    def on_click(self, button):
        if button.name == 'STAR_RANK_UP_CANCEL':
            self.names = ['grow/star_rank_ready.webp']
        elif button.name == self.LEAVE.get(self.names[0]) and len(self.names) > 1:
            if not (self.stuck and button.name == 'STAR_RANK_UP_CONFIRM'):
                self.names.pop(0)


LAN, YUAN = '兰香子', '源千代'
# 狂潮的回声: the boss material of 兰香子 from VI on, 林间的迷梦 that of 源千代
ECHO, DREAM = (next(iter(rank_materials(n, 6))) for n in (LAN, YUAN))


def planned(stock, *characters):
    return Plan(player_level=55, stock=stock, characters=[
        CharacterState(name=name, level=80, exp=0, star=StarState(rank=rank, slotted=(True,) * 5))
        for name, rank in characters])


def raised(clock, monkeypatch, names, reserve=100000, rank=1, plan=None, on=True, ranks=12, **kwargs):
    main = Grow(Config('template'), device=StarSim(clock, names, **kwargs))
    saved = []
    ranks_read = iter(range(rank, 13))
    monkeypatch.setattr(main, 'character_detail', lambda row: (80, 0, LAN, 8000, 80))
    monkeypatch.setattr(main, 'star_tab_enter', lambda row: None)
    monkeypatch.setattr(main, 'star_peek', lambda: StarState(rank=next(ranks_read), slotted=(True,) * 5))
    monkeypatch.setattr(star, 'plan_load', lambda config: plan)
    monkeypatch.setattr(star, 'plan_save', lambda config, p: saved.append(p))
    main.saved = saved
    # The frames are those of I -> II, 4,000 尤尼
    monkeypatch.setattr(star, 'rank_uni', lambda name, r: 4000)
    gained = main.star_raise(1, reserve, rank_up=on, ranks=ranks)
    return gained, main, [c.name for c in main.device.clicks]


READY, PREVIEW, RESULT = 'grow/star_rank_ready.webp', 'grow/star_rank_preview.webp', 'grow/star_rank_result.webp'
REWARD, CLAIMED = 'grow/star_rank_reward.webp', 'grow/star_rank_claimed.webp'
# 前往升级: the end, the next rank asks a higher level
FULL = 'planner/star_tab_full.webp'


class TestRaise:
    def test_rank_and_reward(self, clock, monkeypatch):
        ranks, main, clicks = raised(clock, monkeypatch, [READY, PREVIEW, RESULT, REWARD, CLAIMED, FULL])
        assert ranks == 1
        assert main.device.names == [FULL]
        assert list(dict.fromkeys(clicks)) == [
            'STAR_RANK_UP', 'STAR_RANK_UP_CONFIRM', 'POPUP_BLANK', 'STAR_REWARD_READY', 'GET_REWARD']

    def test_off_by_default(self, clock, monkeypatch):
        assert Config('template').Grow.TeamRankUp is False
        ranks, main, clicks = raised(clock, monkeypatch, [READY, PREVIEW, RESULT], on=False)
        assert (ranks, clicks) == (0, [])

    def test_two_ranks(self, clock, monkeypatch):
        frames = [READY, PREVIEW, RESULT] * 2 + [FULL]
        assert raised(clock, monkeypatch, frames)[0] == 2
        ranks, main, _ = raised(clock, monkeypatch, frames, ranks=1)
        assert ranks == 1 and main.device.names[0] == READY

    def test_reserve(self, clock, monkeypatch):
        ranks, main, clicks = raised(clock, monkeypatch, [READY, PREVIEW, RESULT], reserve=999000)
        assert ranks == 0
        assert 'STAR_RANK_UP_CONFIRM' not in clicks and clicks.count('STAR_RANK_UP') == 1
        assert main.device.names == [READY]

    def test_not_accepted(self, clock, monkeypatch):
        # The dialog stays after the press: a few tries, then left, never pressed until the game counts as stuck
        ranks, main, clicks = raised(clock, monkeypatch, [READY, PREVIEW, RESULT], stuck=True)
        assert ranks == 0
        assert 1 <= clicks.count('STAR_RANK_UP_CONFIRM') <= 4
        assert main.device.names == [READY]

    def test_level_too_low(self, clock, monkeypatch):
        ranks, _, clicks = raised(clock, monkeypatch, [FULL])
        assert (ranks, clicks) == (0, [])

    def test_boss_material(self, clock, monkeypatch):
        # VI -> VII takes 1 狂潮的回声: pressed with one owned, and that one is gone from the plan afterwards
        frames = [READY, PREVIEW, RESULT, FULL]
        plan = planned({ECHO: 1}, (LAN, 6))
        ranks, main, _ = raised(clock, monkeypatch, frames, rank=6, plan=plan)
        assert ranks == 1 and main.saved == [plan]
        assert plan.stock[ECHO] == 0 and plan.characters[0].star == StarState(rank=7, slotted=(False,) * 5)
        # None owned, or not known: nothing is pressed
        for plan in (planned({}, (LAN, 6)), None):
            ranks, _, clicks = raised(clock, monkeypatch, frames, rank=6, plan=plan)
            assert (ranks, clicks) == (0, [])

    @image('grow/star_rank_preview.webp')
    def test_rank_misread(self, main: Grow):
        # 4,000 on the page is I -> II, the rank read says VI: cancelled, whatever material the page leaves out
        assert rank_uni(LAN, 6) == 20000
        main.handle_star_rank_up(100000, expected=20000)
        assert main.handle_star_rank_up(100000, expected=20000) == 0
        assert str(main.device.clicks[-1]) == 'STAR_RANK_UP_CANCEL'


class TestMaterial:
    def test_costs(self):
        assert rank_uni(LAN, 1) == 4000 and rank_materials(LAN, 1) == {}
        assert rank_materials(LAN, 6) == {ECHO: 1} and rank_materials(LAN, 7) == {ECHO: 2}
        assert ECHO != DREAM and rank_materials('nobody', 6) == {}

    def test_kept_for_who_is_planned_before(self, monkeypatch):
        # Two characters of one boss: what the first one's next 临阶 takes is not for the second
        monkeypatch.setattr(star, 'rank_materials', lambda name, rank: {ECHO: rank - 5} if rank > 5 else {})
        plan = planned({ECHO: 2}, (YUAN, 7), (LAN, 6))
        assert rank_held(plan, LAN) == {ECHO: 2} and rank_held(plan, YUAN) == {}
        assert rank_blocked(plan, YUAN, 7) == ''
        assert '2 kept' in rank_blocked(plan, LAN, 6)
        plan.stock[ECHO] = 3
        assert rank_blocked(plan, LAN, 6) == ''
        # Not planned at all: after everyone planned
        assert rank_held(plan, '末音') == {ECHO: 3}

    def test_cost_line(self, clock, monkeypatch):
        lines = {}
        monkeypatch.setattr(star.logger, 'attr', lambda name, text: lines.update({name: text}))
        monkeypatch.setattr(star, 'particle_amounts', lambda config: None)
        main = Grow(Config('template'), device=StarSim(clock, [READY]))
        plan = planned({ECHO: 3, UNI: 900000}, (LAN, 6))
        main.star_rank_cost(LAN, plan.characters[0].star, 80, plan)
        assert lines['StarRankCost'] == (
            '兰香子 at 6: 尤尼 20000 (owned 900000, left 880000), 狂潮的回声 1 (owned 3, left 2)')
