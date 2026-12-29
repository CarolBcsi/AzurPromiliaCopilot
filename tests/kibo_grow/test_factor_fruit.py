"""因子果实 in the list of 奇波喂食: at its end, below as many 潜能果实 as the bag has kinds of"""
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from module.base.button import get_button
from module.base.lang import set_game_lang
from module.config.config import Config
from module.exception import GameStuckError
from tasks.item.keywords import Item
from tasks.kibo_grow import grow
from tasks.kibo_grow.feed import FRUIT_LIST, FruitCard, cards_same, names_of
from tasks.kibo_grow.grow import FACTOR_FRUIT_TYPE, KiboGrow
from tasks.kibo_grow.plan import (
    FACTOR_GRADES, GrowLog, GrowTarget, dna_by_name, factor_fruit_pick, factor_fruit_wanted, fruit_dna, species_by_name)
from tests.sim import GuardDevice, SimDevice

ROOT = Path(__file__).parents[2]
KIBO = species_by_name('星云伊欧')
STEADY, PLAIN, WIN = dna_by_name('稳重·优良'), dna_by_name('朴实·优良'), dna_by_name('好胜·优良')
# The three grades of one factor
GRADES = WIN_1, WIN_2, WIN_3 = dna_by_name('好胜·普通'), WIN, dna_by_name('好胜·卓越')


def target_of(recommend=(), planned=()):
    return GrowTarget(goal=None, species=KIBO, final=KIBO, recommend_dna=tuple(dna.id for dna in recommend),
                      target_dna=tuple(dna.id for dna in planned))


def frame(name):
    return image_load(str(ROOT / f'collection/kibo_grow/{name}.webp')).copy()


@pytest.fixture
def still(clock):
    """KiboGrow on a page that stays as it is. factor_cards() looks twice, a test of @image has one screenshot"""
    def make(name):
        page = frame(name)
        device = SimDevice(clock)
        device.render = lambda: page
        device.screenshot()
        return KiboGrow(Config('template'), device=device)
    return make


class TestNames:
    @pytest.mark.parametrize('lang, text', [
        ('cn', '使奇波获得因子「好胜·优良」。'), ('cn', '使奇波获得因子「好胜优良」。'),
        # common_item of the JP client
        ('jp', 'キボが因子【勝気・優良】を獲得する。')])
    def test_effect(self, lang, text):
        set_game_lang(lang)
        assert fruit_dna(text) == WIN
        set_game_lang('cn')

    @pytest.mark.parametrize('lang, name', [('cn', '好胜之果'), ('jp', '勝気の実')])
    def test_three_of_a_name(self, lang, name):
        """普通, 优良 and 卓越 have one name, only the effect tells them apart"""
        set_game_lang(lang)
        names = names_of(item for item in Item.instances.values() if item.type == FACTOR_FRUIT_TYPE)
        set_game_lang('cn')
        assert len(names) == 34 and len(names[name]) == 3

    def test_same(self):
        card = FruitCard('好胜之果', 40, 398, WIN)
        assert cards_same([card], [card._replace(y=400)]) and cards_same([], [])
        for other in ([], [card._replace(y=402)], [card._replace(text=STEADY)], [card._replace(x=314)]):
            assert not cards_same([card], other)


class TestPick:
    def test_recommended(self):
        """A species is recommended all grades of a factor"""
        assert {dna.id for dna in GRADES} <= set(species_by_name('小夜蝠').dna_recommend)

    def test_best_grade(self):
        target = target_of(GRADES + (STEADY,))
        for bag in permutations(GRADES):
            assert factor_fruit_pick(bag, [], target) == WIN_3
            assert factor_fruit_pick(bag, [WIN_3], target) is None
        assert factor_fruit_pick([WIN_1, WIN_2], [WIN_1], target) == WIN_2

    def test_planned_first(self):
        target = target_of(GRADES + (STEADY,), planned=(STEADY,))
        assert factor_fruit_pick([WIN_3, STEADY], [], target) == STEADY
        # The better grade of a planned factor, one fruit for it
        target = target_of(GRADES + (STEADY,), planned=(WIN_1,))
        assert factor_fruit_pick([STEADY, WIN_1, WIN_3], [], target) == WIN_3
        assert factor_fruit_pick([STEADY, WIN_1], [WIN_3], target) == STEADY
        # One below the planned grade does not take the slot
        assert factor_fruit_pick([WIN_1, STEADY], [], target_of(GRADES + (STEADY,), planned=(WIN_2,))) == STEADY


class TestLowestGrade:
    """KiboGrow.FactorFruitGrade: a fruit takes one of eight slots, and it is not taken back"""

    def test_options(self):
        config = Config('template')
        assert config.KiboGrow.FactorFruitGrade == 'fine' and config.KiboGrow.FactorFruit
        assert [dna.rarity for dna in GRADES] == list(FACTOR_GRADES.values())

    @pytest.mark.parametrize('lowest, fed', [('common', GRADES), ('fine', GRADES[1:]), ('superior', GRADES[2:])])
    def test_recommended(self, lowest, fed):
        assert tuple(dna for dna in GRADES if factor_fruit_wanted(dna, [], target_of(GRADES), lowest)) == fed
        assert factor_fruit_pick([WIN_1], [], target_of(GRADES), lowest) == (WIN_1 if lowest == 'common' else None)

    @pytest.mark.parametrize('lowest', FACTOR_GRADES)
    def test_planned(self, lowest):
        """The plan names it: any grade, recommended or not"""
        for dna in GRADES:
            assert factor_fruit_wanted(dna, [], target_of(planned=(dna,)), lowest)
        # Better than what it names. A grade below that is one that is recommended, no more
        assert factor_fruit_wanted(WIN_2, [], target_of(GRADES, planned=(WIN_1,)), lowest)
        assert factor_fruit_wanted(WIN_1, [], target_of(GRADES, planned=(WIN_2,)), lowest) == (lowest == 'common')
        assert not factor_fruit_wanted(PLAIN, [], target_of(GRADES, planned=(WIN_1,)), lowest)

    @pytest.mark.parametrize('planned', [(), GRADES])
    def test_same_factor(self, planned):
        """Never one the kibo has at the same or a better grade, planned or not, however many slots are free"""
        target, other = target_of(GRADES, planned), (STEADY,)
        for owned, fruit in ((WIN_1, WIN_1), (WIN_2, WIN_1), (WIN_3, WIN_2), (WIN_3, WIN_3)):
            assert not factor_fruit_wanted(fruit, [owned], target, 'common')
        # Two grades of it are there already
        assert not factor_fruit_wanted(WIN_2, [WIN_1, WIN_3], target, 'common')
        # Another factor takes the last slot, there is no ninth
        assert factor_fruit_wanted(WIN_3, list(other * 7), target, 'common')
        assert not factor_fruit_wanted(WIN_3, list(other * 8), target, 'common')
        assert not factor_fruit_wanted(WIN_3, [WIN_1, *other * 7], target, 'common')

    def test_beside_the_lower_one(self):
        def wanted(fruit, count, planned=()):
            return factor_fruit_wanted(fruit, [WIN_1, *(STEADY,) * (count - 1)], target_of(GRADES, planned), 'common')
        # Recommended: with 5 factors 2 slots stay free after it, with 6 only one
        assert wanted(WIN_3, 5) and not wanted(WIN_3, 6)
        # The grade the plan names: up to the last slot
        assert wanted(WIN_3, 7, planned=(WIN_3,)) and wanted(WIN_2, 7, planned=(WIN_2,))
        # Not the grade it names, or another factor that it names
        assert not wanted(WIN_3, 6, planned=(WIN_2,)) and not wanted(WIN_2, 6, planned=(WIN_3,))
        assert not wanted(WIN_3, 6, planned=(PLAIN,))


class TestFrames:
    def test_below_potential(self, still):
        """Five 潜能果实 above them, the start of the list is out of sight"""
        main = still('potential_end')
        assert main.fruits_shown() and not main.fruits_gone() and not main.fruits_chosen()
        cards, start = main.factor_cards()
        assert [(card.x, card.text) for card in cards] == [(40, STEADY), (314, PLAIN)] and start
        assert all(abs(card.y - 518) <= 2 for card in cards)

    def test_top(self, still):
        """What KiboGrow saw until now: none"""
        main = still('potential_top')
        assert main.factor_cards() == ([], True)

    def test_no_potential(self, still):
        """The bag has none of those: all of the list is in view"""
        main = still('fruit_card')
        (card,), start = main.factor_cards()
        assert card.text == WIN and card.x == 40 and abs(card.y - 398) <= 2 and start

    @image('grow/fruit_given_second.webp')
    def test_chosen(self, main: KiboGrow):
        """An experience fruit in the second column"""
        (x, y), = main.fruits_chosen()
        assert x == 314 and main.fruit_is_chosen(FruitCard('', x, y, ''))
        for other in ((40, y), (x, 240)):
            assert not main.fruit_is_chosen(FruitCard('', *other, ''))

    def test_factor_chosen(self, still):
        main = still('factor_chosen')
        (card,), _ = main.factor_cards()
        assert card.text == WIN and main.fruit_is_chosen(card)

    @image('kibo_grow/factor_new.webp')
    def test_result(self, main: KiboGrow):
        """By the name of the factor, as on JP, where the title has no template"""
        assert dna_by_name(grow.cjk(grow.OCR_FACTOR_NEW.ocr_single_line(main.device.image))) == WIN
        assert not main.fruits_shown() and not main.fruits_gone()


class TestList:
    """The start and the end of a list of the game, dragged between the columns"""

    class Device(SimDevice):
        def __init__(self, clock):
            self.frames = {name: frame(f'potential_{name}') for name in ('feed', 'top', 'end')}
            self.show = 'feed'
            super().__init__(clock)

        def render(self):
            return self.frames[self.show]

        def on_click(self, button):
            self.show = {'FEED_BUTTON': 'top', 'MENU_BACK': 'feed'}[str(button)]

        def on_drag(self, p1, p2):
            assert all(298 <= x <= 312 for x, _ in (p1, p2))
            self.show = 'end' if p1[1] > p2[1] else 'top'

    def test_find(self, clock):
        main = KiboGrow(Config('template'), device=self.Device(clock))
        assert main.factor_fruits_look() == [STEADY, PLAIN] and main.device.show == 'end'
        card = main.factor_fruit_card(PLAIN)
        assert card.text == PLAIN and card.x == 314 and main.device.show == 'end'


class Page(GuardDevice):
    """奇波喂食 as KiboFeed reads it. `views`: the 因子果实 of each view of the list from its end up"""

    def __init__(self, clock, views=((STEADY, PLAIN),), result='new'):
        self.page, self.views, self.at, self.result = 'feed', [list(view) for view in views], None, result
        self.chosen, self.eaten = None, []
        # Those whose effect is not read
        self.unread = ()
        # What the game does with a tap on a card
        self.on_card = lambda card: card
        super().__init__(clock)

    def cards(self):
        return [FruitCard(dna.cn[:2], 40 + 274 * (i % 2), 518 + 123 * (i // 2), None if dna in self.unread else dna)
                for i, dna in enumerate(self.views[self.at])]

    def on_click(self, button):
        name = str(button)
        if name == 'FEED_BUTTON' and self.page == 'feed':
            self.page, self.at = 'list', None
        elif name == 'MENU_BACK' and self.page == 'list':
            self.page, self.chosen = 'feed', None
        elif name == 'FRUIT_CARD' and self.page == 'list':
            x, y = button.button[:2]
            self.chosen = self.on_card(next(
                card for card in self.cards() if 0 < x - card.x < 256 and 0 < y - card.y < 106))
        elif name == 'FEED_CONFIRM' and self.chosen:
            self.eaten.append(self.chosen.text)
            for view in self.views:
                if self.chosen.text in view:
                    view.remove(self.chosen.text)
            self.page, self.chosen = self.result, None
        elif name == 'POPUP_BLANK' and self.page == 'new':
            self.page = 'feed'
        else:
            raise AssertionError(f'{name} on {self.page}')


@pytest.fixture
def visit(clock, monkeypatch):
    """One kibo that holds `owned` and is recommended `wanted`. `endless`: the list never comes to its end"""
    def run(device=None, main=None, owned=(), wanted=(STEADY, PLAIN), planned=(), titled=True, endless=False,
            readable=True, **kwargs):
        device = device or Page(clock, **kwargs)
        main = main or KiboGrow(Config('template'), device=device)

        def drag(main, forward=True, far=False):
            if device.at is None or endless:
                assert forward
                device.at = 0
                return True
            at = device.at + (-1 if forward else 1)
            if not 0 <= at < len(device.views):
                return False
            device.at = at
            return True
        monkeypatch.setattr(FRUIT_LIST, 'drag', drag)
        monkeypatch.setattr(grow.OCR_FACTOR_NEW, 'ocr_single_line',
                            lambda image: device.eaten[-1].cn if device.page == 'new' else '')
        for name, value in (
                ('fruits_shown', lambda: device.page == 'list'), ('fruits_gone', lambda: device.page == 'feed'),
                ('wait_until_stable', lambda button: None),
                ('fruit_is_chosen', lambda card: device.chosen == card),
                ('factor_cards', lambda: (device.cards(), device.at + 1 == len(device.views))),
                ('factors_read', lambda: [*owned, *device.eaten] if readable else None),
                ('appear', lambda button, **_: str(get_button(button)) == 'FACTOR_NEW' and titled
                                               and device.page == 'new')):
            monkeypatch.setattr(main, name, value)
        out = SimpleNamespace(main=main, device=device, log=GrowLog(kibo=''), error=None, owned=None)
        before = len(device.clicks)
        try:
            out.owned = main.factor_fruit_feed(target_of(wanted, planned), list(owned), out.log)
        except GameStuckError as e:
            out.error = e
        out.names = [str(get_button(click)) for click in device.clicks[before:]]
        return out
    return run


class TestFeed:
    # 新增因子 has no template for JP
    @pytest.mark.parametrize('titled', [True, False])
    def test_both(self, visit, titled):
        out = visit(titled=titled)
        assert out.device.eaten == out.owned == sorted([STEADY, PLAIN], key=lambda dna: dna.id)
        assert out.device.page == 'feed'
        assert out.names.count('FRUIT_CARD') == out.names.count('FEED_CONFIRM') == 2
        assert sorted(out.log.actions) == ['因子果实 +朴实·优良 (消耗 1 个)', '因子果实 +稳重·优良 (消耗 1 个)']

    def test_further_up(self, visit):
        """More kinds of them than one view has"""
        out = visit(views=((STEADY,), (PLAIN, WIN)), wanted=(WIN,))
        assert out.device.eaten == [WIN]

    @pytest.mark.parametrize('order', list(permutations(GRADES)))
    @pytest.mark.parametrize('split', [0, 1, 2])
    def test_one_of_three_grades(self, visit, order, split):
        """Only the best one, wherever it stands: the others would take a fruit and a slot for nothing"""
        out = visit(views=(order[:split], order[split:]), wanted=GRADES)
        assert out.device.eaten == [WIN_3] and out.owned == [WIN_3]

    def test_low_grade(self, visit, monkeypatch):
        """The default: 普通 stays in the bag, the log says so. The plan names it: fed"""
        lines = []
        monkeypatch.setattr(grow.logger, 'info', lambda text: lines.append(str(text)))
        out = visit(views=((WIN_1, STEADY),), wanted=GRADES + (STEADY,))
        assert out.device.eaten == [STEADY] and out.device.page == 'feed'
        out = visit(views=((WIN_1,),), wanted=GRADES)
        assert not out.device.eaten and 'FRUIT_CARD' not in out.names and out.device.page == 'feed'
        assert not out.log.actions
        # The next kibo: the bag is known, its list is not opened
        assert visit(main=out.main, device=out.device, wanted=GRADES).names == []
        assert sum('FactorFruitGrade' in line and WIN_1.cn in line for line in lines) == 3
        assert visit(views=((WIN_1,),), planned=(WIN_1,)).device.eaten == [WIN_1]

    def test_planned_beside_the_lower_one(self, visit):
        owned = (WIN_1, *(PLAIN,) * 6)
        assert visit(views=((WIN_3,),), wanted=GRADES, planned=(WIN_3,), owned=owned).device.eaten == [WIN_3]
        assert not visit(views=((WIN_3,),), wanted=GRADES, owned=owned).device.eaten

    def test_setting(self, visit, clock):
        device = Page(clock, views=((WIN_1, STEADY),))
        main = KiboGrow(Config('template'), device=device)
        main.config.KiboGrow.FactorFruitGrade = 'common'
        assert visit(device=device, main=main, wanted=GRADES + (STEADY,)).device.eaten == [STEADY, WIN_1]

    def test_one_slot(self, visit):
        out = visit(views=((WIN_3, STEADY),), wanted=GRADES + (STEADY,), planned=(STEADY,), owned=(PLAIN,) * 7)
        assert out.device.eaten == [STEADY]

    def test_not_read(self, visit, clock):
        """What is not read may be the better grade: none of that name, the others are fed"""
        device = Page(clock, views=((WIN_3, STEADY), (WIN_1, PLAIN)))
        device.unread = (WIN_3,)
        assert visit(device=device, wanted=GRADES + (STEADY,)).device.eaten == [STEADY]

    def test_no_end(self, visit):
        out = visit(endless=True)
        assert not out.device.eaten and 'FRUIT_CARD' not in out.names and out.device.page == 'feed'
        assert out.log.actions == ['因子果实 列表没读清，这次不喂']

    def test_back_to_the_list(self, visit, clock):
        """If the list does not close by itself after the fruit is eaten"""
        device = Page(clock, views=((STEADY,),))
        device.on_click = lambda button, tap=device.on_click: (
            tap(button), setattr(device, 'page', 'list') if str(button) == 'POPUP_BLANK' else None)
        start = clock.now
        out = visit(device=device, wanted=(STEADY,))
        assert out.owned == device.eaten == [STEADY] and device.page == 'feed' and clock.now - start < 15

    def test_next_kibo(self, visit):
        """The bag is looked through once a run, and again after one was fed"""
        out = visit(wanted=(WIN,))
        assert out.names == ['FEED_BUTTON', 'MENU_BACK'] and out.main.factor_fruits == [STEADY, PLAIN]
        assert visit(main=out.main, device=out.device, wanted=(WIN,)).names == []
        assert visit(main=out.main, device=out.device, wanted=(PLAIN,)).device.eaten == [PLAIN]

    def test_none_wanted(self, visit):
        # It holds them as good, or all of its slots are taken: the list is not opened
        assert visit(owned=(STEADY, PLAIN)).names == [] and visit(owned=(WIN,) * 8).names == []

    @pytest.mark.parametrize('other', [None, FruitCard(PLAIN.cn, 314, 518, PLAIN)])
    def test_other_card(self, visit, clock, other):
        """The tap chose another card or none"""
        device = Page(clock)
        device.on_card = lambda card: other
        out = visit(device=device, wanted=(STEADY,))
        assert not device.eaten and 'FEED_CONFIRM' not in out.names and device.page == 'feed'
        assert out.owned == [] and out.log.actions == ['因子果实 稳重·优良 未喂上']

    def test_page_not_known(self, visit):
        out = visit(result='a page')
        assert out.error is not None and out.names.count('FEED_CONFIRM') == 1 and out.names[-1] == 'FEED_CONFIRM'


class LatePage(Page):
    """
    JP 12-29: after 确认喂食 the list closes, 奇波喂食 shows, and seconds later 新增因子 comes over it; the first tap on
    that page did nothing.

    Args:
        after: Seconds until it comes, None if it never does
        lost: Taps on it that do nothing
        deaf: Only a tap on a place without words is taken
        used: If the fruit is eaten at all
    """

    def __init__(self, clock, after=7, lost=0, deaf=False, used=True, **kwargs):
        self.after, self.lost, self.deaf, self.used, self.due = after, lost, deaf, used, None
        super().__init__(clock, result='feed', **kwargs)

    @property
    def page(self):
        if self.due is not None and self.clock.now >= self.due:
            self.due, self._page = None, 'new'
        return self._page

    @page.setter
    def page(self, value):
        self._page = value

    def on_click(self, button):
        name = str(button)
        if self.page == 'new' and name in ('POPUP_BLANK', 'FACTOR_NEW_BLANK'):
            if self.lost:
                self.lost -= 1
            elif not self.deaf or name == 'FACTOR_NEW_BLANK':
                self.page = 'feed'
            return
        super().on_click(button)
        if name == 'FEED_CONFIRM':
            if not self.used:
                self.eaten.pop()
            if self.after is not None:
                self.due = self.clock.now + self.after


class TestLate:
    """After 确认喂食 the evidence tells if the fruit was fed, and nothing is tapped a second time that feeds"""

    @pytest.mark.parametrize('titled', [True, False])
    @pytest.mark.parametrize('after', [0, 3, 7, 11])
    def test_over_the_feeding_page(self, visit, clock, after, titled):
        out = visit(device=LatePage(clock, after=after), titled=titled)
        assert sorted(out.log.actions) == ['因子果实 +朴实·优良 (消耗 1 个)', '因子果实 +稳重·优良 (消耗 1 个)']
        assert out.device.eaten == out.owned and out.device.page == 'feed' and out.device.due is None
        assert out.names.count('FEED_CONFIRM') == out.names.count('FRUIT_CARD') == 2

    @pytest.mark.parametrize('lost, taps', [
        (0, ['POPUP_BLANK']), (1, ['POPUP_BLANK'] * 2), (3, ['POPUP_BLANK'] * 2 + ['FACTOR_NEW_BLANK'] * 2)])
    def test_tap_lost(self, visit, clock, lost, taps):
        out = visit(device=LatePage(clock, lost=lost), wanted=(STEADY,))
        assert out.names[-1 - len(taps):] == ['FEED_CONFIRM', *taps]
        assert out.owned == [STEADY] and out.device.page == 'feed'

    def test_words_not_taken(self, visit, clock):
        out = visit(device=LatePage(clock, deaf=True), wanted=(STEADY,))
        assert out.names[-1] == 'FACTOR_NEW_BLANK' and out.owned == [STEADY] and out.device.page == 'feed'

    def test_page_missed(self, visit, clock):
        """It never comes: 因子详情 has the factor"""
        out = visit(device=LatePage(clock, after=None), wanted=(STEADY,))
        assert out.owned == out.device.eaten == [STEADY] and out.names[-1] == 'FEED_CONFIRM'
        assert out.log.actions == ['因子果实 +稳重·优良 (消耗 1 个)']

    def test_not_fed(self, visit, clock):
        out = visit(device=LatePage(clock, after=None, used=False), wanted=(STEADY,))
        assert out.owned == [] and out.log.actions == ['因子果实 稳重·优良 未喂上']
        assert out.names.count('FEED_CONFIRM') == 1

    def test_not_known(self, visit, clock):
        """Nor are the factors read: said so, and no other fruit for this kibo"""
        out = visit(device=LatePage(clock, after=None), readable=False)
        assert out.owned is None and out.names.count('FEED_CONFIRM') == 1
        assert len(out.log.actions) == 1 and '不知道有没有喂上' in out.log.actions[0]

    def test_confirm_lost(self, visit, clock):
        """The list stays with the card chosen: a second 确认喂食 may be a second fruit"""
        device = LatePage(clock)
        device.on_click = lambda button, tap=device.on_click: None if str(button) == 'FEED_CONFIRM' else tap(button)
        out = visit(device=device, wanted=(STEADY,))
        assert out.names == ['FEED_BUTTON', 'FRUIT_CARD', 'FEED_CONFIRM', 'MENU_BACK'] and out.owned == []
        assert out.log.actions == ['因子果实 稳重·优良 未喂上']

    @pytest.mark.parametrize('lang, chosen, fed, new, place, dna', [
        ('cn', 'factor_chosen', 'potential_feed', 'factor_new', None, '好胜·优良'),
        # The fruit that is chosen here gives another factor than the one that was fed
        ('jp', 'jp_factor_chosen', 'jp_factor_fed', 'jp_factor_new', (40, 160), '敏锐·优良')])
    def test_frames(self, clock, lang, chosen, fed, new, place, dna):
        """The pages as the game shows them, one tap lost"""
        frames, dna = {name: frame(name) for name in (chosen, fed, new)}, dna_by_name(dna)

        class Device(LatePage):
            def render(self):
                return frames[{'list': chosen, 'feed': fed, 'new': new}[self.page]]

            def on_click(self, button):
                if str(button) == 'FEED_CONFIRM':
                    assert self.page == 'list' and not self.eaten
                    self.eaten.append(dna)
                    self.page, self.due = 'feed', clock.now + self.after
                elif str(button) != 'FRUIT_CARD':
                    super().on_click(button)

        set_game_lang(lang)
        try:
            device = Device(clock, lost=1)
            device.page = 'list'
            device.screenshot()
            main = KiboGrow(Config('template'), device=device)
            x, y = place or main.fruits_chosen()[0]
            assert main.factor_fruit_eat(FruitCard('', x, y, dna)) is True
            assert device.page == 'feed' and main.fruits_gone()
            assert [str(get_button(click)) for click in device.clicks] == [
                'FRUIT_CARD', 'FEED_CONFIRM', 'POPUP_BLANK', 'POPUP_BLANK']
            device.page = 'new'
            device.screenshot()
            assert main.appear(grow.FACTOR_NEW) and not main.fruits_gone() and not main.fruits_shown()
        finally:
            set_game_lang('cn')


class TestAfter:
    """What the rest of the visit does with it"""

    @pytest.mark.parametrize('fed, scores, rolled', [
        # The number counts up after the feeding, or is not read
        ([STEADY], [9999, [STEADY]], True), ([], [9427, []], True), (None, [9999], False),
        ([STEADY], [0, [STEADY]], True)])
    def test_visit(self, clock, monkeypatch, fed, scores, rolled):
        main, seen = KiboGrow(Config('template'), device=SimDevice(clock)), []
        target = GrowTarget(goal=SimpleNamespace(owner='源千代'), species=KIBO, final=KIBO)
        start = [None]

        def feed(*args):
            start[0] = clock.now
            return fed

        def parse():
            if start[0] is None or fed == []:
                return KIBO, 65, 9427
            return KIBO, 65, min(9427 + 100 * int((clock.now - start[0]) / 0.9), scores[0])
        for name, value in (
                ('character_detail', lambda row: (90, 0, '源千代', 0, 90)), ('kibo_enter', lambda: 5),
                ('feed_kibo_parse', parse), ('factors_read', lambda: []), ('factor_fruit_feed', feed),
                ('train_kibo', lambda species, score, *_: seen.append(score) or True),
                ('ui_ensure', lambda page: None), ('kibo_house_goto', lambda box: True),
                ('box_select', lambda *args: True),
                ('mutate', lambda target, species, factors, log, score: seen.append(factors))):
            monkeypatch.setattr(main, name, value)
        main.feed_look = ''
        main.config.KiboGrow.Vein = False
        main.training, main.feeding = True, False
        log = main.grow_one(0, [target])
        assert seen == scores and main.mutation_on
        assert any('评分没读到' in line for line in log.actions) == (scores[0] == 0)
        assert (len(seen) == 2) == rolled
