"""潜能果实: which one a kibo gets, what the preview has to show, and the one tap on 确认喂食"""
from pathlib import Path
from types import SimpleNamespace

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from module.base.button import get_button
from module.base.lang import set_game_lang
from module.config.config import Config
from module.config.config_file import ConfigFile
from module.exception import GameStuckError
from tasks.kibo.keywords import KiboPotential
from tasks.kibo_grow import fruit, grow
from tasks.kibo_grow.feed import FRUIT_LIST, FruitCard
from tasks.kibo_grow.fruit import FruitPick, StatRead, fed_doubt, feeding_open, fruits_wanted, preview_doubt
from tasks.kibo_grow.grow import KiboGrow
from tasks.kibo_grow.plan import GrowLog, GrowTarget, species_by_name
from tests.sim import GuardDevice, SimDevice

ROOT = Path(__file__).parents[2]
KIBO = species_by_name('星云伊欧')
ATK, HP, DEF, BREAK, CRIT, EX = (1700001, 1700002, 1700003, 1700004, 1700005, 1700006)
# 星云伊欧 on 12-28
PANEL = {
    'hp': StatRead('D', '18,818', ''), 'atk': StatRead('C', '1,588', ''), 'def': StatRead('B', '664', ''),
    'mdef': StatRead('C', '186', ''), 'crit': StatRead('B', '48.2%', ''), 'spd': StatRead('A', '461', '')}
BAG = {ATK: 1, HP: 2, DEF: 2, BREAK: 2, CRIT: 1}
CONFIRM = 'FEED_CONFIRM'


def pick_of(item, start, goal):
    return FruitPick(next(p for p in KiboPotential.instances.values() if p.fruit_item == item), start, goal)


def panel(**kwargs):
    return {**PANEL, **{stat: StatRead(*read) for stat, read in kwargs.items()}}


def grades(**kwargs):
    return {**{stat: read.grade for stat, read in PANEL.items()}, **kwargs}


class TestWanted:
    def names(self, level=5, species=KIBO, **kwargs):
        return [str(pick) for pick in fruits_wanted(species, grades(**kwargs), level)]

    def test_plan(self):
        # Recommended: 攻击 and 暴击率, the crit rate is at the plan
        assert set(KIBO.attr_recommend) == {1, 7}
        assert self.names() == ['波力果（攻击 C -> B）']
        assert self.names(level=9) == ['波力果（攻击 C -> B）', '刺球果（暴击率 B -> A）']
        assert self.names(level=4) == self.names(level=0) == []

    def test_attack_first(self):
        assert species_by_name('小夜蝠').attr_recommend[0] == 7
        assert self.names(level=9, species=species_by_name('小夜蝠'))[0].startswith('波力果')

    def test_not_read(self):
        assert self.names(atk='') == []
        # The grade after SS is not read, so its preview could not be told
        assert self.names(level=9, atk='SS', crit='SS') == []
        assert self.names(level=9, atk='S', crit='SS') == ['波力果（攻击 S -> SS）']

    def test_nothing_recommended(self):
        assert self.names(level=9, species=SimpleNamespace(attr_recommend=())) == []

    def test_one_grade_a_fruit(self):
        """What preview_doubt() counts on"""
        for potential in KiboPotential.instances.values():
            assert [level.level for level in potential.levels] == list(range(1, 10))
            assert all(level.next_exp == potential.fruit_exp for level in potential.levels[:-1])


class TestPreview:
    pick = pick_of(ATK, 'C', 'B')
    right = ('B', '1,588', '56')

    def test_right(self):
        assert preview_doubt(PANEL, panel(atk=self.right), self.pick) == ''
        assert preview_doubt(PANEL, panel(hp=('C', '18,818', '666')), pick_of(HP, 'D', 'C')) == ''
        assert preview_doubt(PANEL, panel(crit=('A', '48.2%', '4.0%')), pick_of(CRIT, 'B', 'A')) == ''

    @pytest.mark.parametrize('after', [
        {}, {'atk': ('B', '1,588', '56')},
        panel(),
        # Another potential, or one more
        panel(hp=('C', '18,818', '666')), panel(atk=right, hp=('C', '18,818', '666')),
        panel(atk=right, hp=('D', '18,818', '12')), panel(atk=right, spd=('S', '461', '')),
        # The grade: not read, the same, two up. The number: another one
        panel(atk=('', '1,588', '56')), panel(atk=('C', '1,588', '56')), panel(atk=('A', '1,588', '56')),
        panel(atk=('B', '1,583', '56')), panel(atk=('B', '1,588', '')),
        # 110 to 120 is not more than 1/11 of the stat
        panel(atk=('B', '1,588', '146')), panel(atk=('B', '1,588', '0')), panel(atk=('B', '1,588', '5.6%'))])
    def test_wrong(self, after):
        assert preview_doubt(PANEL, after, self.pick)

    @pytest.mark.parametrize('gain', ['', '3.9%', '4.1%', '40%', '4.0'])
    def test_crit(self, gain):
        assert preview_doubt(PANEL, panel(crit=('A', '48.2%', gain)), pick_of(CRIT, 'B', 'A'))

    def test_before(self):
        # Something was chosen when the panel was read, or not all of it was read
        assert preview_doubt(panel(hp=('C', '18,818', '666')), panel(atk=self.right), self.pick)
        assert preview_doubt({}, {}, self.pick)

    def test_eaten(self):
        assert not fed_doubt(PANEL, '56', panel(atk=('B', '1,644', '')), self.pick)
        assert not fed_doubt(PANEL, '4.0%', panel(crit=('A', '52.2%', '')), pick_of(CRIT, 'B', 'A'))
        for after in ({}, PANEL, panel(atk=self.right), panel(atk=('B', '1,650', '')), panel(atk=('C', '1,644', ''))):
            assert fed_doubt(PANEL, '56', after, self.pick)


class TestFrames:
    """星云伊欧 with five of the six fruits in the bag, 12-28: one 命灯笼 was chosen and given back"""

    @image('kibo_grow/potential_feed.webp')
    def test_feed(self, main: KiboGrow):
        assert main.stats_parse() == PANEL

    def test_top(self, clock):
        # potential_cards() looks twice, a test of @image has one screenshot
        page = image_load(str(ROOT / 'collection/kibo_grow/potential_top.webp')).copy()
        main = KiboGrow(Config('template'), device=SimDevice(clock))
        main.device.render = lambda: page
        cards = main.potential_cards()
        # 刺球果 is below the picture
        assert {item: card.text for item, card in cards.items()} == {ATK: 1, HP: 2, DEF: 2, BREAK: 2}
        assert (cards[ATK].x, cards[HP].x) == (40, 314)

    @image('kibo_grow/potential_chosen.webp')
    def test_chosen(self, main: KiboGrow):
        """The label 经验果实 is out of sight, the bar covers most of the name"""
        assert main.fruits_shown() and main.stats_parse() == panel(hp=('C', '18,818', '666'))
        (x, y), = main.fruits_chosen()
        assert x == 314 and abs(y - 109) <= 2 and main.card_count(FruitCard('', x, y, '')) == 2

    @image('kibo_grow/jp_train_feed.webp')
    def test_jp(self, main: KiboGrow):
        assert {stat: read.grade for stat, read in main.stats_parse().items()} == {
            'hp': 'A', 'atk': 'B', 'def': 'D', 'mdef': 'D', 'crit': 'D', 'spd': 'SS'}


class Page(GuardDevice):
    """
    奇波喂食 as the readers of KiboFruit see it. `after`: what comes after 确认喂食, 'feed', 'list' or a page not known
    """
    def __init__(self, clock, counts=None, after='feed'):
        self.page, self.after = 'feed', after
        self.counts, self.panel = dict(counts or BAG), dict(PANEL)
        self.chosen, self.gain, self.confirmed = None, '56', 0
        # What the game does with a tap on a card
        self.on_card = lambda fruit: fruit
        # What the page shows on the chosen card: the number in its bar, its x2, and how far off the bar is
        self.given, self.owned, self.off = 1, None, (0, 0)
        super().__init__(clock)

    def cards(self):
        shown = [item for item in sorted(self.counts) if self.counts[item]]
        return {item: FruitCard(str(item), 40 + 274 * (i % 2), 110 + 123 * (i // 2), self.counts[item])
                for i, item in enumerate(shown)}

    def stats(self):
        if self.chosen != ATK:
            return dict(self.panel) if self.chosen is None else {**self.panel, 'hp': StatRead('C', '18,818', '666')}
        return {**self.panel, 'atk': StatRead('B', '1,588', self.gain)}

    def on_click(self, button):
        name = str(button)
        if name == 'FEED_BUTTON' and self.page == 'feed':
            self.page = 'list'
        elif name == 'MENU_BACK' and self.page == 'list':
            self.page, self.chosen = 'feed', None
        elif name == 'FRUIT_CARD':
            x, y = button.button[:2]
            on = next(item for item, card in self.cards().items() if 0 < x - card.x < 256 and 0 < y - card.y < 106)
            self.chosen = self.on_card(on)
        elif name == 'FEED_CONFIRM':
            self.confirmed += 1
            if self.chosen == ATK:
                self.counts[ATK] -= 1
                self.panel['atk'] = StatRead('B', '1,644', '')
            self.page, self.chosen = self.after, None
        else:
            raise AssertionError(f'{name} on {self.page}')


class LatePage(Page):
    """The panel as it has to be, and `comes` seconds after 确认喂食 a page that is not known, for `lasts` seconds"""
    def __init__(self, clock, comes, lasts=None):
        self.comes, self.lasts, self.fed = comes, lasts, None
        super().__init__(clock)

    @property
    def page(self):
        since = -1 if self.fed is None else self.clock.now - self.fed
        if since >= self.comes and (self.lasts is None or since < self.comes + self.lasts):
            return 'a result'
        return self._page

    @page.setter
    def page(self, value):
        self._page = value

    def on_click(self, button):
        super().on_click(button)
        if str(button) == CONFIRM:
            self.fed = self.clock.now


@pytest.fixture
def folder(tmp_path, monkeypatch):
    for module in (fruit, grow):
        monkeypatch.setattr(module, 'ConfigFile', lambda config, name: ConfigFile(config, name, folder=str(tmp_path)))
    return tmp_path


@pytest.fixture
def visit(clock, monkeypatch, folder):
    """One visit to 星云伊欧. `bag`: as Planner read it, {} for not known"""
    def run(device=None, bag=None, main=None, level=5, replaced='', owner='源千代', **kwargs):
        device = device or Page(clock, **kwargs)
        main = main or KiboGrow(Config('template'), device=device)
        main.device = device
        out = SimpleNamespace(main=main, device=device, log=GrowLog(kibo='源千代:星云伊欧'), spent=[], saved=[])

        def vein_bag(spent=()):
            out.spent += spent
            return dict(bag or {})

        def chosen_count(self, img):
            return device.given if device.chosen else 0

        def chosen():
            if not device.chosen:
                return []
            card = device.cards()[device.chosen]
            return [(card.x + device.off[0], card.y + device.off[1])]

        def save(image, folder, name):
            out.saved.append(name)
            return name
        for name, value in (
                ('fruits_shown', lambda: device.page == 'list'), ('fruits_gone', lambda: device.page == 'feed'),
                ('stats_parse', device.stats), ('potential_cards', device.cards), ('vein_bag', vein_bag),
                ('fruits_chosen', chosen),
                ('card_count', lambda card: device.owned or device.cards()[int(card.name)].text),
                ('wait_until_stable', lambda button: None), ('vein_replaced', lambda owner, species: replaced)):
            monkeypatch.setattr(main, name, value)
        monkeypatch.setattr(FRUIT_LIST, 'drag', lambda main, forward=True: False)
        monkeypatch.setattr(fruit.Digit, 'ocr_single_line', chosen_count)
        monkeypatch.setattr(fruit, 'save_frame', save)
        target = GrowTarget(goal=SimpleNamespace(owner=owner, target_potential=level), species=KIBO, final=KIBO)
        out.error = None
        try:
            main.potential_fruit(target, KIBO, out.log)
        except GameStuckError as e:
            out.error = e
        out.row = main.record.load().get('fruit')
        out.names = [str(get_button(click)) for click in device.clicks]
        return out
    return run


class TestFeed:
    @pytest.mark.parametrize('after', ['feed', 'list'])
    def test_one(self, visit, after):
        out = visit(after=after)
        assert out.device.confirmed == 1 and out.device.counts == {**BAG, ATK: 0} and out.device.page == 'feed'
        assert out.names.count('FRUIT_CARD') == out.names.count(CONFIRM) == 1
        assert out.log.actions == ['潜能果实 波力果（攻击 C -> B） +56（消耗 1 个）']
        assert out.spent == [('common_item', ATK, 1)] and out.row['done'] and out.row['grades'] == ['C', 'B']

        # No second one on this day, by the next run neither: the crit rate wants one
        again = visit(device=Page(out.device.clock), level=9)
        assert not again.names and not again.log.actions

    def test_next_day(self, visit, monkeypatch):
        assert visit().row['done']
        monkeypatch.setattr(fruit, 'server_day', lambda: '2030-01-01')
        assert visit().device.confirmed == 1

    def test_one_a_run(self, visit, clock):
        # Not fed, and the kibo of the next member gets none either
        device = Page(clock)
        device.gain = '900'
        out = visit(device=device)
        assert visit(device=Page(clock), main=out.main).names == []

    @pytest.mark.parametrize('change', [
        {'gain': '900'}, {'gain': ''},
        # Another card is chosen, or none
        {'on_card': lambda item: HP}, {'on_card': lambda item: None},
        # The preview is right, but two are chosen, the bag has another number, or the bar is on another card
        {'given': 2}, {'given': 0}, {'owned': 7}, {'off': (274, 0)}, {'off': (0, 123)}])
    def test_preview_wrong(self, visit, clock, change):
        device = Page(clock)
        for name, value in change.items():
            setattr(device, name, value)
        out = visit(device=device)
        assert CONFIRM not in out.names and not device.confirmed and device.counts == BAG
        assert device.page == 'feed' and device.chosen is None and out.row is None and out.error is None
        assert out.names.count('FRUIT_CARD') == 1 and out.saved == ['fruit_preview']
        assert out.log.actions == ['潜能果实 波力果（攻击 C -> B）：预览和数据对不上，没有喂']

    def test_chosen_before(self, visit, clock):
        """Something is chosen when the list opens"""
        device = Page(clock)
        device.chosen = DEF
        device.panel['hp'] = PANEL['hp']
        out = visit(device=device)
        assert 'FRUIT_CARD' not in out.names and CONFIRM not in out.names and device.page == 'feed'

    @pytest.mark.parametrize('after', ['a result', 'a question'])
    def test_page_not_known(self, visit, after):
        out = visit(after=after)
        # The last tap is the one on 确认喂食, a picture is kept, and there is no second one today
        assert out.error is not None and out.names[-1] == CONFIRM and out.names.count(CONFIRM) == 1
        assert '不知道有没有喂上' in str(out.error)
        assert out.saved == ['fruit_page'] and not out.row['done']
        assert visit(device=Page(out.device.clock)).names == []

    @pytest.mark.parametrize('comes', [1, 6, 12])
    def test_page_later(self, visit, clock, comes):
        """奇波喂食 with the new grade, and then a page nobody has seen over it, that stays"""
        out = visit(device=LatePage(clock, comes=comes))
        assert out.error is not None and out.names[-1] == CONFIRM and out.names.count(CONFIRM) == 1
        assert '应该喂上了' in str(out.error) and out.saved == ['fruit_page'] and not out.row['done']
        # The game was restarted. The panel and the bag tell it, and nothing more is fed on this day
        device = Page(clock, counts=out.device.counts)
        device.panel = dict(out.device.panel)
        again = visit(device=device, level=9)
        assert again.names == ['FEED_BUTTON', 'MENU_BACK'] and again.row['done'] and not device.confirmed

    def test_page_goes(self, visit, clock):
        """It closes by itself: no tap on it, the player is told of it"""
        out = visit(device=LatePage(clock, comes=6, lasts=5))
        assert out.names[out.names.index(CONFIRM) + 1:] == ['FEED_BUTTON', 'MENU_BACK']
        assert out.error is None and out.row['done'] and out.saved == ['fruit_page']
        assert '不认识的画面' in out.log.actions[0] and out.log.actions[1].endswith('+56（消耗 1 个）')

    @pytest.mark.parametrize('day', [None, '2030-01-01'])
    def test_not_settled(self, visit, clock, monkeypatch, day):
        """Nothing more is fed, on no day, until the panel and the bag show how the last one ended"""
        assert visit(after='a result').error
        if day:
            monkeypatch.setattr(fruit, 'server_day', lambda: day)
        # Not eaten as far as the panel shows, and another kibo of the team that wants one
        again = visit(device=Page(clock))
        assert not again.names and '没有看清' in again.log.actions[0] and not again.row['done']
        device = Page(clock, counts={**BAG, ATK: 0})
        device.panel['atk'] = StatRead('B', '1,644', '')
        other = visit(device=device, owner='末音')
        assert not other.names and not other.row['done']

        # The grade it was for, but the fruit is still there: 尖尖果 is one less
        eaten = {**BAG, ATK: 0}
        for counts, done in (({**eaten, BREAK: 1}, False), ({**eaten, HP: 3}, True)):
            device = Page(clock, counts=counts)
            device.panel['atk'] = StatRead('B', '1,644', '')
            out = visit(device=device, main=other.main if done else None)
            assert out.names == ['FEED_BUTTON', 'MENU_BACK'] and out.row['done'] == done
        # Settled, and on a later day the next one
        assert visit(device=Page(clock)).device.confirmed == (1 if day else 0)

    @pytest.mark.parametrize('left', [ATK, None])
    def test_confirm_lost(self, visit, clock, left):
        """The tap does nothing. The list stays, or closes: neither the panel nor the bag changed"""
        device = Page(clock)

        def on_click(button, click=device.on_click):
            if str(button) != CONFIRM:
                return click(button)
            device.confirmed += 1
            if not left:
                device.page, device.chosen = 'feed', None
        device.on_click = on_click
        out = visit(device=device)
        assert device.confirmed == 1 and device.page == 'feed' and out.error is None and not out.spent
        assert out.log.actions == ['潜能果实 波力果（攻击 C -> B） 未喂上：评级和背包都没变，今天不再喂']
        assert out.row['done'] and visit(device=Page(clock)).names == []

    @pytest.mark.parametrize('panel, counts', [
        # One less in the bag, but the panel shows the old grade, or is not read. All in the bag, the panel not read
        (PANEL, {**BAG, ATK: 0}), ({}, {**BAG, ATK: 0}), ({}, BAG)])
    def test_not_known(self, visit, clock, panel, counts):
        device = Page(clock)
        device.on_click = lambda button, click=device.on_click: (
            click(button), device.panel.clear(), device.panel.update(panel), device.counts.update(counts)
        ) if str(button) == CONFIRM else click(button)
        out = visit(device=device)
        assert device.confirmed == 1 and out.error is None and not out.spent and out.saved == ['fruit_fed']
        assert '不知道有没有喂上' in out.log.actions[0] and not out.row['done']
        assert visit(device=Page(clock)).names == []

    def test_panel_late(self, visit, clock):
        """Not read while it waited, but after the look at the bag"""
        device = Page(clock)
        device.stats = lambda stats=device.stats: (
            {} if device.confirmed and 'FEED_BUTTON' not in [
                str(get_button(c)) for c in device.clicks][-2:] else stats())
        out = visit(device=device)
        assert out.log.actions == ['潜能果实 波力果（攻击 C -> B） +56（消耗 1 个）'] and out.row['done']

    @pytest.mark.parametrize('change', [{DEF: 1}, {CRIT: 0}, {ATK: 1}, {EX: 1}])
    def test_bag_differs(self, visit, clock, change):
        # Another fruit is one less or used up, this one is not, or there is a new one
        device = Page(clock)
        device.on_click = lambda button, click=device.on_click: (
            click(button), device.counts.update(change) if str(button) == CONFIRM else None)
        out = visit(device=device)
        assert '数量不对' in out.log.actions[-1] and not out.row['done'] and device.confirmed == 1

    def test_nothing_to_feed(self, visit):
        # At the plan; none in the bag as Planner read it; none on the list; about to be replaced
        assert visit(level=4).names == []
        out = visit(bag={('common_item', HP): 2})
        assert out.names == [] and out.log.actions == ['潜能果实 缺 波力果']
        out = visit(counts={HP: 2}, bag={('common_item', ATK): 1})
        assert out.names == ['FEED_BUTTON', 'MENU_BACK'] and out.log.actions == ['潜能果实 列表里没有 波力果']
        # The next kibo of the run does not open it for the same
        again = visit(device=Page(out.device.clock), main=out.main)
        assert again.names == [] and again.log.actions == ['潜能果实 缺 波力果']
        out = visit(replaced='雷灵朵')
        assert out.names == [] and '雷灵朵' in out.log.actions[0]


class TestOrder:
    @pytest.mark.parametrize('feeding, trained, fed', [(True, True, 1), (False, True, 0), (True, False, 0)])
    def test_after_training(self, clock, monkeypatch, feeding, trained, fed):
        """潜能训练 goes by the score read before, and one that stopped ends the visit"""
        main, order = KiboGrow(Config('template'), device=SimDevice(clock)), []
        target = GrowTarget(goal=SimpleNamespace(owner='源千代'), species=KIBO, final=KIBO)
        for name, value in (
                ('character_detail', lambda row: (90, 0, '源千代', 0, 90)), ('kibo_enter', lambda: 0),
                ('feed_kibo_read', lambda: (KIBO, 90, 8954)), ('factors_read', lambda: None),
                ('train_kibo', lambda *args: order.append('train') or trained),
                ('potential_fruit', lambda *args: order.append('fruit'))):
            monkeypatch.setattr(main, name, value)
        monkeypatch.setattr(main.config.KiboGrow, 'Vein', False)
        main.training, main.feeding = True, feeding
        main.grow_one(0, [target])
        assert order == ['train'] + ['fruit'] * fed
        # 潜能训练 waits for KiboBox, and the fruit for 潜能训练
        order.clear()
        main.training, main.train_later = False, True
        log = main.grow_one(0, [target])
        assert not order and ('潜能果实' in log.actions[-1]) == feeding


class TestGate:
    def test_closed(self, folder, monkeypatch):
        config = Config('template')
        assert not fruit.FRUIT_LANGS and not config.KiboGrow.PotentialFruit
        main = KiboGrow(config, device=SimDevice())
        assert not main.feeding_on()
        monkeypatch.setattr(config.KiboGrow, 'PotentialFruit', True)
        for lang in ('cn', 'jp'):
            set_game_lang(lang)
            assert not main.feeding_on()
        set_game_lang('cn')
        # Of another config, then of this one
        file = ConfigFile(config, 'fruit_open', folder=str(folder))
        file.save({'config': 'other'})
        assert not feeding_open(config)
        file.save({'config': file.config_name})
        assert feeding_open(config) and main.feeding_on()


class TestList:
    """The list as the game shows it: its start and its end by frames, dragged between the columns"""

    class Device(SimDevice):
        def __init__(self, clock):
            self.frames = {name: image_load(str(ROOT / f'collection/kibo_grow/potential_{name}.webp')).copy()
                           for name in ('feed', 'top', 'end', 'chosen')}
            self.show = 'feed'
            super().__init__(clock)

        def render(self):
            return self.frames[self.show]

        def on_click(self, button):
            if str(button) == 'FEED_BUTTON':
                self.show = 'top'
            elif str(button) == 'FRUIT_CARD':
                x, y = button.button[:2]
                assert 314 < x < 570 and 100 < y < 215
                self.show = 'chosen'
            elif str(button) == 'MENU_BACK':
                self.show = 'feed'

        def on_drag(self, p1, p2):
            assert all(298 <= x <= 312 for x, _ in (p1, p2))
            self.show = 'end' if p1[1] > p2[1] else 'top'

    def test_look_and_choose(self, clock):
        main = KiboGrow(Config('template'), device=self.Device(clock))
        before = main.twice(main.stats_parse)
        counts, cards = main.fruits_look()
        assert counts == BAG and main.device.show == 'end'
        card = main.fruit_card(HP, cards)
        assert main.fruit_choose(pick_of(HP, 'D', 'C'), before, card) == '666'
        main.fruits_close()
        assert [str(get_button(click)) for click in main.device.clicks] == ['FEED_BUTTON', 'FRUIT_CARD', 'MENU_BACK']
