import math
import os
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.home.totem.asset import TOTEM_ROW
from module.config.config import Config
from tasks.affinity.affinity import Affinity
from tasks.home.home import Home
from tasks.home.purse import coins_counted
from tasks.home.scene import HomeBuild
from tasks.home.totem import (
    OCR_TOTEM_COINS, OCR_TOTEM_COST, OCR_TOTEM_TITLE, HomeTotem, TotemRecord, parse_cost, parse_title, totem_goods,
    totem_steps)
from tasks.shop.keywords import Shop_200025
from tasks.shop.shiny import SHINY_BALANCE, ShinyShop
from tests.sim import SimDevice

GIFTS = Shop_200025.goods[:1]
GIFT_CAPS = {('common_item', GIFTS[0].item[1]): 1}
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestTotem:
    def test_goods(self):
        goods = totem_goods()
        assert len(goods) == 10 and all(g.price == 5000 for g in goods)

    def test_parse(self):
        assert parse_title('风语图腾·Lv1') == (140002, 1)
        assert parse_title('活力图腾 Lv.12') == (140010, 12)
        assert parse_title('图腾') is None
        assert parse_title('流光图腾·Ly1') == (140008, 1)
        # JP, live 12-30
        assert parse_title('生命のトーテム·Lv1') == (140010, 1) and parse_cost('10KL') == 10000
        assert parse_cost('1万') == 10000 and parse_cost('16万') == 160000 and parse_cost('') == 0

    def test_steps(self):
        # 风语 Lv1 placed, the team is 风 / 冰 / 雷: its Lv2 for the 1万 of the dialog; 炽烈 (火) is left
        steps = totem_steps({140002: 1, 140001: 1}, {53, 56, 58, 5}, 200000)
        assert [(s.node.build_id, s.node.lv, s.coin_cost) for s in steps] == [(140002, 2, 10000)]
        assert [s.coin_cost for s in totem_steps({140002: 2}, {53}, 200000)] == [20000]
        # past MaxCost nothing
        assert totem_steps({140002: 9}, {53}, 200000) == []

    @image('home/totem_upgrade.webp')
    def test_dialog(self, main: Home):
        assert parse_title(OCR_TOTEM_TITLE.ocr_single_line(main.device.image)) == (140002, 1)
        assert parse_cost(OCR_TOTEM_COST.ocr_single_line(main.device.image)) == 10000

    def test_cost_before_the_text(self):
        # JP: the white text starts 12 px behind the cost, CN: outside the area
        crop = np.full((26, 60, 3), 60, dtype=np.uint8)
        crop[5:20, 8:38] = (200, 200, 160)
        assert OCR_TOTEM_COST.pre_process(crop).shape == (26, 60, 3)
        crop[5:20, 50:] = 255
        assert OCR_TOTEM_COST.pre_process(crop).shape == (26, 48, 3)


class Dialog(SimDevice):
    """The upgrade dialog. `lag`: seconds until a press shows, None: it is lost; `shown`: what the title says"""
    level, coins, lags, title = 1, 557222, (), None
    # The dialog goes away with the press and is gone until it is opened again
    closes, closed = False, False
    costs = {1: 10000, 2: 20000, 3: 160000}

    def __init__(self, clock):
        self.frame = image_load(os.path.join(ROOT, 'collection/home/totem_upgrade.webp'))
        self.bought = []
        super().__init__(clock)

    def render(self):
        while self.bought and self.bought[0] <= self.clock.now:
            self.bought.pop(0)
            self.coins -= self.costs[self.level]
            self.level += 1
        return self.frame

    def on_click(self, button):
        assert button.name == 'TOTEM_UPGRADE' and not self.closed
        self.closed = self.closes
        lag = self.lags[len(self.clicks) - 1] if len(self.clicks) <= len(self.lags) else 0.
        if lag is not None:
            self.bought = sorted(self.bought + [self.clock.now + lag])


class TestPress:
    """Every press of 升级 buys a level: one press for one level, whatever is read behind it"""

    @pytest.fixture
    def main(self, clock, monkeypatch):
        main = Home(Config('template'), device=Dialog(clock))
        dev = main.device
        dev.titles = lambda: f'风语图腾·Lv{dev.level}'
        monkeypatch.setattr(OCR_TOTEM_TITLE, 'ocr_single_line', lambda im: dev.titles())
        monkeypatch.setattr(OCR_TOTEM_COST, 'ocr_single_line', lambda im: str(dev.costs[dev.level]))
        monkeypatch.setattr(OCR_TOTEM_COINS, 'ocr_single_line', lambda im: dev.coins)
        appear = main.appear
        main.appear = lambda button, **kwargs: not dev.closed and appear(button, **kwargs)
        main.is_in_scene = lambda: dev.closed
        return main

    @pytest.fixture
    def closing(self, main):
        """The game closes the dialog with the press, JP 12-31"""
        dev = main.device
        dev.closes = True
        main.opened = []

        def totem_open():
            dev.closed = False
            main.device.screenshot()
            main.opened.append(dev.level)
            return 140002, dev.level

        def totem_close():
            dev.closed = True

        main.totem_open, main.totem_close = totem_open, totem_close
        return main

    def press(self, main):
        return main.totem_press(140002, 1, 10000, 557222), len(main.device.clicks), main.device.level

    @pytest.mark.parametrize('lag', [0., 1.5, 4.5])
    def test_one(self, main, lag):
        main.device.lags = (lag,)
        assert self.press(main) == (2, 1, 2)

    @pytest.mark.parametrize('lag, looks', [(0., 1), (.5, 1), (2.4, 2)])
    def test_dialog_closed(self, closing, lag, looks):
        # The level is read on the dialog opened again, nothing is pressed there
        closing.device.lags = (lag,)
        assert self.press(closing) == (2, 1, 2) and len(closing.opened) <= looks

    def test_dialog_closed_without_a_level(self, closing):
        closing.device.lags = (None, 0.)
        assert self.press(closing) == (None, 1, 1) and len(closing.opened) == 3

    def test_title_not_read(self, main):
        # bought, but its title stays unreadable: before, this bought a level every 3 s
        main.device.titles = lambda: '风语图腾' if main.device.clicks else '风语图腾·Lv1'
        assert self.press(main) == (None, 1, 2)

    def test_title_read_late(self, main, clock):
        start = clock.now
        main.device.titles = lambda: f'风语图腾·Lv{main.device.level}' if clock.now > start + 9 else ''
        assert self.press(main) == (2, 1, 2)

    def test_lost_press(self, main, clock):
        start = clock.now
        main.device.lags = (None, .5)
        assert self.press(main) == (2, 2, 2)
        assert clock.now - start >= 5

    def test_both_lost(self, main):
        main.device.lags = (None, None, None)
        assert self.press(main) == (None, 2, 1)

    def test_slow_server(self, main):
        # The coins went, the title is still the old one after 5 s: no second press
        main.device.lags = (1.,)
        main.device.titles = lambda: '风语图腾·Lv1'
        assert self.press(main) == (None, 1, 2)

    def test_very_slow_server(self, main):
        # Nothing at all changes for 7 s: the second press is made, never a third
        main.device.lags = (7., 7.)
        assert self.press(main)[:2] == (2, 2)

    def test_another_totem(self, main):
        main.device.titles = lambda: '炽烈图腾·Lv4'
        assert self.press(main)[:2] == (None, 1)

    @pytest.mark.parametrize('read, levels', [(True, 2), (False, 0)])
    def test_upgrade(self, main, monkeypatch, read, levels):
        # The whole run: Lv1 -> 3 for 1万 and 2万, each level bought after its own check; stopped when not read
        record = TotemRecord.__new__(TotemRecord)
        record.readonly, record.found, record.searched = True, {140002: (0., 0., 1)}, []
        record.complete, record.surveyed, record.dense = True, True, True
        monkeypatch.setattr('tasks.home.totem.TotemRecord', lambda config: record)
        monkeypatch.setattr('tasks.home.totem.team_stats', lambda config: {53})
        main.config.HomeTotem.Upgrade = True
        main.config.HomeTotem.MaxCost = 20000
        main.shop_reserve = lambda: 0
        main.totem_close = lambda: None
        main.totem_reach = lambda *a: main.device.screenshot() is not None and (140002, main.device.level)
        if not read:
            main.device.titles = lambda: ''
        assert main.totem_upgrade() == levels
        assert len(main.device.clicks) == (2 if read else 1)
        assert record.found[140002][2] == (3 if read else 1)

    def test_upgrade_with_a_dialog_that_closes(self, closing, monkeypatch):
        # Lv1 -> 3, one press a level, the coins of both booked
        record = TotemRecord.__new__(TotemRecord)
        record.readonly, record.found, record.searched = True, {140002: (0., 0., 1)}, []
        record.complete, record.surveyed, record.dense, record.facing = True, True, True, {}
        monkeypatch.setattr('tasks.home.totem.TotemRecord', lambda config: record)
        monkeypatch.setattr('tasks.home.totem.team_stats', lambda config: {53})
        closing.config.HomeTotem.Upgrade = True
        closing.config.HomeTotem.MaxCost = 20000
        closing.shop_reserve = lambda: 0
        closing.totem_reach = lambda *a: closing.totem_open()
        coins_counted(closing.config, 557222)
        assert closing.totem_upgrade() == 2
        assert len(closing.device.clicks) == 2 and record.found[140002][2] == 3
        assert closing.config.HomeCoin.Value == 527222


def main_record(main):
    from tasks.home import totem
    return totem.TotemRecord(main.config)


class TestCoins:
    RECORD = {140002: (0., 0., 1)}

    @pytest.fixture
    def main(self, clock, monkeypatch):
        main = Home(Config('template'), device=Dialog(clock))
        record = TotemRecord.__new__(TotemRecord)
        record.readonly, record.found, record.searched = True, dict(self.RECORD), []
        record.complete, record.surveyed, record.dense = False, True, True
        monkeypatch.setattr('tasks.home.totem.TotemRecord', lambda config: record)
        monkeypatch.setattr('tasks.home.totem.PlaceMemory', lambda config: SimpleNamespace(placed=[]))
        monkeypatch.setattr('tasks.home.totem.team_stats', lambda config: {53})
        return main

    def test_walk_is_not_repeated(self, main, monkeypatch):
        # 3.9 million on the dashboard, 2.5 of them spent by hand: one walk tells, the next visits stay at home
        monkeypatch.setattr(OCR_TOTEM_TITLE, 'ocr_single_line', lambda im: '风语图腾·Lv1')
        monkeypatch.setattr(OCR_TOTEM_COST, 'ocr_single_line', lambda im: '10000')
        monkeypatch.setattr(OCR_TOTEM_COINS, 'ocr_single_line', lambda im: OCR_TOTEM_COINS.format_result('1m'))
        main.config.HomeTotem.Upgrade = True
        main.config.HomeTotem.MaxCost = 20000
        main.shop_reserve = lambda: 1_500_000
        walks = []
        main.scene_enter = main.scene_leave = main.totem_close = lambda: None
        main.totem_reach = lambda *a: walks.append(a) or (main.device.screenshot() is not None and (140002, 1))
        coins_counted(main.config, 3_900_000)
        assert [main.totem_scene() for _ in range(3)] == [0, 0, 0] and len(walks) == 1
        assert main.config.HomeCoin.Value == 1_000_000 and main.config.HomeCoin.AtLeast

    @pytest.mark.parametrize('upgrade', (False, True))
    def test_a_search_only_for_an_upgrade(self, main, monkeypatch, upgrade):
        # HomeBuild put two buildings down: about four minutes of walking each
        monkeypatch.setattr('tasks.home.totem.PlaceMemory', lambda config: SimpleNamespace(
            placed=[(10., 10., 1), (20., 10., 1), (30., 10., 2)]))
        main.config.HomeTotem.Upgrade = upgrade
        main.shop_reserve = lambda: 0
        scenes, searched = [], []
        main.scene_enter, main.scene_leave = lambda: scenes.append(1), lambda: None
        main.totem_search = lambda record, spot: searched.append(spot) or 0
        coins_counted(main.config, 0)
        monkeypatch.setattr('tasks.home.totem.totem_steps', lambda *args: [])
        assert main.totem_upgrade() == 0 and len(searched) == 2 * upgrade
        searched.clear()
        main.config.HomeTotem.Upgrade = False
        assert main.totem_scene() == 0 and not searched and not scenes

    def test_a_stop_during_the_search(self, main, monkeypatch):
        # The building she was walking around is not noted as searched
        monkeypatch.setattr('tasks.home.totem.PlaceMemory', lambda config: SimpleNamespace(
            placed=[(10., 10., 1), (20., 10., 1)]))
        from tasks.home.totem import SEARCH_RINGS, SEARCH_STEPS
        stop = sum(1 if radius == 0 else SEARCH_STEPS for radius in SEARCH_RINGS) + 3
        visits = []
        monkeypatch.setattr('tasks.home.totem.turn_stopped', lambda config: len(visits) >= stop)
        main.config.HomeTotem.Upgrade = True
        main.shop_reserve = lambda: 0
        main.totem_visit = lambda record, spot, threshold: visits.append(spot) or (True, 0)
        main.totem_survey = main.totem_reach = None
        assert main.totem_upgrade() == 0
        assert len(visits) == stop and main_record(main).searched == [(10., 10.)]

    def test_balance_of_two_frames(self, main, monkeypatch):
        # 5.479m for 15.479m on one frame, before the totems and before the gifts
        given = []
        main.shiny_goto = lambda: None
        main.shop_trade = lambda grid, dialog, goods, balance, **kwargs: given.append(balance) or []
        main.shop_page_shown = lambda *args: False
        for buy in (main.totem_buy, lambda: Affinity.affinity_buy(gifts, record)):
            reads = iter([5_479_000] + [15_479_000] * 9)
            monkeypatch.setattr(SHINY_BALANCE, 'ocr_single_line', lambda im, r=reads: next(r))
            gifts = Affinity(Config('template', task='Affinity'), device=main.device)
            gifts.shiny_goto, gifts.shop_trade = main.shiny_goto, main.shop_trade
            monkeypatch.setattr(type(gifts.config.AffinitySpent), 'update', lambda self: None)
            record = SimpleNamespace(states=dict, stock={}, bought={})
            monkeypatch.setattr('tasks.affinity.affinity.plan_buy', lambda *args: (GIFTS, GIFT_CAPS))
            buy()
        assert given == [15_479_000] * 2


class TestBar:
    @image('home/scene_bar_two.webp')
    def test_two(self, main: Home):
        from assets.home.scene.asset import SHORTCUT_BAR
        assert main.appear(SHORTCUT_BAR)
        assert main.build_shortcut_cells() == {0: 1, 1: 1}
        assert not main.is_build_mode()

    @image('home/scene_bar_seeds.webp')
    def test_seeds(self, main: Home):
        # standing on a field the bar holds the seeds: it is not the 快捷栏
        from assets.home.scene.asset import SHORTCUT_BAR
        assert not main.appear(SHORTCUT_BAR)

    @image('home/scene_build_sky.webp')
    def test_build_mode_sky(self, main: Home):
        # the title 建造模式 fades into a bright sky, the rotate button tells it
        assert main.is_build_mode()


class TestSurvey:
    def survey(self, totems, found=None, searched=()):
        """Totems seen from spots (x, z) -> (build, level); the walk arrives everywhere"""
        from types import SimpleNamespace

        from tasks.home.totem import HomeTotem, TotemRecord
        main = HomeTotem.__new__(HomeTotem)
        main.config = SimpleNamespace(is_template_config=True)
        record = TotemRecord.__new__(TotemRecord)
        record.readonly, record.found, record.complete = True, dict(found or {}), True
        record.searched, record.surveyed, record.dense = list(searched), False, False
        state = SimpleNamespace(at=None, walks=0)

        def goto(plane, spot, threshold=None):
            state.at, state.walks, state.threshold = spot, state.walks + 1, threshold
            return True

        main.home_expansion = lambda: 2
        main.world_goto = goto
        main.totem_look = lambda: totems.get(state.at)
        main.totem_close = lambda: None
        main.world_position = lambda: (None, state.at)
        return main, record, state

    def test_finds_all(self):
        from tasks.home.place import place_areas, place_spots
        spots = place_spots(place_areas(2), (1, 1))
        builds = [g.id for g in totem_goods()]
        totems = {spots[i * 7]: (140001 + i, 1) for i in range(10)}
        main, record, state = self.survey(totems)
        found = sum(main.totem_survey(record) for _ in range(4))
        assert found == 10
        assert sorted(record.found) == list(range(140001, 140011))
        assert all(record.found[build][:2] == spot for spot, (build, _) in totems.items())
        # stops once all ten are known, before the end of the spots
        assert state.walks < len(spots) and not record.surveyed
        assert len(builds) == 10

    def test_a_stop(self, monkeypatch):
        # The spot she is on is the last one, and the rest is walked in the next run
        main, record, state = self.survey({})
        monkeypatch.setattr('tasks.home.totem.turn_stopped', lambda config: state.walks >= 5)
        assert main.totem_survey(record) == 0
        assert state.walks == len(record.searched) == 5 and not record.surveyed

    def test_bounded_and_resumed(self):
        from tasks.home.place import place_areas, place_spots
        spots = place_spots(place_areas(2), (1, 1))
        main, record, state = self.survey({})
        main.totem_survey(record)
        assert len(record.searched) == 60 and not record.surveyed
        # the next runs go on with the spots not seen, the last one marks the survey done
        for _ in range(3):
            main.totem_survey(record)
        assert len(record.searched) == len(spots) and record.surveyed


def test_dense_survey():
    # after the first survey, ~2.8 m apart and walked to 0.8 m; done when its 616 spots are walked
    survey = TestSurvey().survey
    main, record, state = survey({})
    record.surveyed = True
    for _ in range(11):
        main.totem_survey(record, dense=True)
    assert state.threshold == 0.8 and record.dense
    assert len(record.searched) >= 600


class Scene:
    """
    A totem in the homestead, a block of 1 m: its row shows to who stands before it and looks at it, the rows of a
    table beside it to the others
    """

    def __init__(self, totem, start=(0., 0.), offset=(0., 0.)):
        main = self.main = HomeTotem.__new__(HomeTotem)
        self.totem, self.at, self.toward, self.open, self.walked = totem, start, 0., False, []
        # What the minimap is off
        self.offset = offset
        main.config = SimpleNamespace(is_template_config=True)
        main.world_goto = self.goto
        main.totem_step = self.step
        main.appear = lambda button: button is TOTEM_ROW and self.row
        main.totem_open, main.totem_close = self.opened, self.closed
        main.world_position = lambda: (None, self.at)
        main.nav_riding = False

    @property
    def row(self):
        side = (math.degrees(math.atan2(self.totem[0] - self.at[0], self.totem[1] - self.at[1])) - self.toward) % 360
        return math.dist(self.at, self.totem) <= 1.1 and min(side, 360 - side) < 50

    def opened(self):
        self.open = self.row
        return (140002, 1) if self.open else None

    def closed(self):
        self.open = False

    def move(self, toward, metres):
        """Up to the totem and no further, not sliding along it"""
        assert not self.open
        self.toward = toward
        for _ in range(round(metres / .1)):
            x, z = (self.at[0] + .1 * math.sin(math.radians(toward)), self.at[1] + .1 * math.cos(math.radians(toward)))
            if math.dist((x, z), self.totem) < .8:
                break
            self.at = x, z

    def goto(self, plane, spot, threshold=None):
        """She ends where she was sent, with the bearing she came by"""
        self.walked.append(spot)
        spot = spot[0] + self.offset[0], spot[1] + self.offset[1]
        if math.dist(self.at, spot) > threshold:
            self.toward = math.degrees(math.atan2(spot[0] - self.at[0], spot[1] - self.at[1]))
            if math.dist(spot, self.totem) < .8:
                self.move(self.toward, math.dist(self.at, spot))
            else:
                self.at = spot
        return True

    def step(self, toward, metres):
        self.move(toward, metres)
        return self.row


class TestReach:
    def record(self, spot):
        record = TotemRecord.__new__(TotemRecord)
        record.readonly, record.found, record.facing = True, {140002: (*spot, 1)}, {}
        record.complete = record.surveyed = record.dense = True
        record.searched = []
        return record

    @pytest.mark.parametrize('side', range(0, 360, 45))
    def test_from_every_side(self, side):
        # Kept is where she stood, the totem 0.9 m off on any side of it (JP 12-31: 3 walks without its row)
        spot = (.9 * math.sin(math.radians(side)), .9 * math.cos(math.radians(side)))
        scene = Scene((0., 0.), start=(-9., 4.), offset=(.2, -.1))
        record = self.record(spot)
        assert scene.main.totem_reach(record, 140002) == (140002, 1) and scene.open
        # The next time at once
        if 140002 in record.facing:
            scene.closed()
            scene.at, scene.walked[:] = (20., -7.), []
            assert scene.main.totem_reach(record, 140002) == (140002, 1) and len(scene.walked) == 2

    def test_not_there(self):
        scene = Scene((30., 30.))
        assert scene.main.totem_reach(self.record((0., 0.)), 140002) is None and not scene.open

    @pytest.mark.parametrize('totem', [(1.4, 1.4), (-1.3, 1.5), (1.2, -1.2), (-1.4, -1.3)])
    def test_look_around(self, totem):
        # Beside the ways between the spots, with her back to it
        scene = Scene(totem)
        record = self.record((0., 0.))
        record.found.clear()
        assert scene.main.totem_visit(record, (0., 0.), 1.5) == (True, 1)
        assert list(record.found) == [140002] and not scene.open

    def test_on_the_way(self, monkeypatch):
        # The row that comes up on the way ends the walk, the walk goes on after it, a row seen before does not
        scene = Scene((0., 0.), start=(-9., 0.))
        record, calls = self.record((0., 0.)), []
        record.found.clear()
        main = scene.main
        main.minimap = SimpleNamespace(position=(-1., 0.))
        main.totem_look = lambda: None
        monkeypatch.setattr(ShinyShop, 'map_screenshot', lambda self: 1., raising=False)
        monkeypatch.setattr(HomeBuild, 'map_screenshot', lambda self: 1., raising=False)

        def goto(plane, spot, threshold=None):
            calls.append(spot)
            scene.at, scene.toward = (-1., 0.), 90.
            main.map_screenshot()
            return True

        main.world_goto = goto
        assert main.totem_visit(record, (5., 0.), 1.5) == (True, 1)
        assert calls == [(5., 0.)] * 2 and record.found[140002][:2] == (-1., 0.)
        # Any other walk is left alone
        assert main._totem_passed is None and main.map_screenshot() == 1.


def test_record_searched_before():
    # Records of 0.4.78: what was searched without a look around is searched again, the totems found stay
    old = {'found': {'140002': [1., 2., 3]}, 'complete': True, 'searched': [[1., 1.]], 'surveyed': True, 'dense': True}
    for turned in (False, True):
        kept = []
        record = TotemRecord.__new__(TotemRecord)
        data = old | ({'turned': True} if turned else {})
        file = SimpleNamespace(exists=lambda: True, load=lambda d=data: d, save=kept.append)
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr('tasks.home.totem.ConfigFile', lambda config, name, f=file: f)
            record.__init__(SimpleNamespace(is_template_config=False))
        assert (bool(record.searched), record.surveyed, record.dense) == (turned,) * 3
        assert record.found == {140002: (1., 2., 3)} and record.complete
        record.facing[140002] = 90
        record.save()
        assert kept[0]['turned'] and kept[0]['facing'] == {'140002': 90}


class TestSurveyDue:
    def main(self, coins, found=0, dense=False):
        from types import SimpleNamespace

        from tasks.home.totem import HomeTotem, TotemRecord
        main = HomeTotem.__new__(HomeTotem)
        main.config = SimpleNamespace(HomeCoin=SimpleNamespace(Value=coins))
        record = TotemRecord.__new__(TotemRecord)
        record.found = {140001 + i: (0., 0., 1) for i in range(found)}
        record.dense = dense
        return main, record

    def test_waits_for_coins(self):
        # 12-21: ~904k coins under the ~1.6M of the reserves, no walk for positions that buy nothing
        main, record = self.main(904482, found=3)
        assert not main.totem_survey_due(record, 1_600_000)
        main, record = self.main(3_700_000, found=3)
        assert main.totem_survey_due(record, 1_600_000)

    def test_done(self):
        main, record = self.main(9_000_000, found=10)
        assert not main.totem_survey_due(record, 0)
        main, record = self.main(9_000_000, found=3, dense=True)
        assert not main.totem_survey_due(record, 0)
