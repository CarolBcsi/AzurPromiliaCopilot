from types import SimpleNamespace

import cv2
import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.base.popup.asset import POPUP_CANCEL
from assets.home.hatch.asset import (
    HATCH_CANCEL, HATCH_CARD_SHORT, HATCH_CARDS_CHECK, HATCH_COLLECT, HATCH_EGG, HATCH_START, HATCH_TILE,
    SHOWCASE_CLOSE)
from module.base.button import get_button
from module.config.config import Config
from module.config.config_file import ConfigFile
from tasks.base.page import page_home_building, page_home_cook, page_home_hatch
from tasks.home.building import BUILDING_LIST_DRAG, LIST_LABEL
from tasks.home.hatch import (
    BADGE_COLORS, HATCHERY, NEST_COLUMNS, NEST_ORIGIN, NEST_PITCH, OCR_EGG_TITLE, OCR_HATCH_NAME, TITLE_TAPS,
    UNKNOWN_EGG, egg_candidates, nest_place)
from tasks.home.hatch_rows import HatchRows
from tasks.home.home import HomeHatchTask
from tasks.kibo.keywords import KiboEgg
from tests.sim import SimDevice


def center(button):
    x1, y1, x2, y2 = button.area
    return (x1 + x2) // 2, (y1 + y2) // 2


class TestBuildingList:
    @image('home/building.webp')
    def test_top(self, main: HomeHatchTask):
        # the top of the list has no hatchery
        assert main.ui_get_current_page() == page_home_building
        assert main.hatch_tiles() == []

    @image('home/hatch_building_end.webp')
    def test_end(self, main: HomeHatchTask):
        # NO.11, its name under the bubble of the hatched egg
        assert main.ui_get_current_page() == page_home_building
        tiles = main.hatch_tiles()
        assert len(tiles) == 1
        tile, state = tiles[0]
        x, y = center(tile)
        assert abs(x - 541) < 8 and abs(y - 237) < 8
        assert '待收取' in state

    @image('home/hatch_building_end.webp')
    def test_egg_moves(self, main: HomeHatchTask):
        # the egg on the nest is animated: 0.66 at its lowest in 68 looks, and here a bubble hides the name
        x1, y1, x2, y2 = main.match_multi(HATCH_TILE, search='full')[0].area
        nest = main.device.image[y1:y2, x1:x2]
        for height in (45, 42):
            frame = main.device.image.copy()
            frame[y1:y2, x1:x2] = nest[:1]
            frame[y2 - height:y2, x1:x2] = cv2.resize(nest, (x2 - x1, height), interpolation=cv2.INTER_AREA)
            main.device.image = frame
            assert not main.match_multi(HATCH_TILE, search='full')
            assert [state for _, state in main.hatch_tiles()] == ['待收取']

    @pytest.mark.parametrize('frame', ['building_mine_idle', 'building_collected'])
    def test_no_hatchery(self, frame):
        main = HomeHatchTask.__new__(HomeHatchTask)
        main.device = SimpleNamespace(image=image_load(f'collection/home/{frame}.webp'))
        assert main.hatch_tiles() == []

    @image('home/hatch_building_idle.webp')
    def test_idle(self, main: HomeHatchTask):
        # every kibo taken: no bubble, NO.11 孵化桩 shows; the name and the egg find the same tile
        tiles = main.hatch_tiles()
        assert len(tiles) == 1
        tile, state = tiles[0]
        x, y = center(tile)
        assert abs(x - 541) < 8 and abs(y - 487) < 8
        assert '空闲' in state


    @image('home/hatch_building_idle.webp')
    def test_idle_by_name(self, main: HomeHatchTask):
        # a hatchery whose egg has no template, e.g. a 高级孵化桩, is found by its name
        main.match_multi = lambda *args, **kwargs: []
        tiles = main.hatch_tiles()
        assert len(tiles) == 1
        tile, state = tiles[0]
        x, y = center(tile)
        assert abs(x - 541) < 12 and abs(y - 487) < 12
        assert '空闲' in state


class TestPanel:
    @image('home/hatch_panel_ready.webp')
    def test_ready(self, main: HomeHatchTask):
        assert main.ui_get_current_page() == page_home_hatch
        assert OCR_HATCH_NAME.ocr_single_line(main.device.image) == '孵化桩'
        assert main.hatch_ready_rows() == 4
        assert main.hatch_idle_rows() == 0
        # the first egg is selected, hatched
        assert main.appear(HATCH_COLLECT)
        assert not main.appear(HATCH_START)
        # 4 eggs in no slot, the 4 in the slots carry a 星结卡
        assert len(main.match_multi(HATCH_EGG, search=None)) == 4

    @image('home/hatch_panel_free_egg.webp')
    def test_free_egg(self, main: HomeHatchTask):
        # one kibo taken, an egg in no slot selected
        assert main.ui_get_current_page() == page_home_hatch
        assert main.hatch_ready_rows() == 3
        assert main.hatch_idle_rows() == 1
        assert main.appear(HATCH_START)
        assert not main.appear(HATCH_COLLECT)
        # 当前选择的星结卡不足
        assert main.appear(HATCH_CARD_SHORT)
        assert main.hatch_record() == (4, 3)

    @image('home/cook_finished.webp')
    def test_cook_is_no_hatchery(self, main: HomeHatchTask):
        assert main.ui_get_current_page() == page_home_cook
        assert not main.ui_page_appear(page_home_hatch)

    @image('home/hatch_showcase_new.webp')
    def test_showcase_new_species(self, main: HomeHatchTask):
        # The showcase of a kibo new to the codex (NEW, a lighter bottom): matched by brightness, the colour differs
        # (production 12-03 20:49 waited on it until GameStuckError)
        assert main.appear(SHOWCASE_CLOSE)
        x1, y1, x2, y2 = get_button(SHOWCASE_CLOSE).button
        assert y1 > 660 and x1 > 500
        assert not main.appear(HATCH_CARD_SHORT)


class TestPopup:
    @image('home/hatch_popup_cards_out.webp')
    def test_cards_out(self, main: HomeHatchTask):
        # 原本选定的星结卡已在游戏中被用尽，是否调整本次孵化使用的星结卡？ 取消 / 去调整: choose another card
        main.hatch_cards_out = False
        assert main.handle_hatch_popup()
        assert not main.hatch_cards_out
        assert str(main.device.clicks[-1]) == 'POPUP_ADJUST'
        # no card can be spared any more: cancel
        main.hatch_cards_out = True
        assert main.handle_hatch_popup()
        assert str(main.device.clicks[-1]) == str(get_button(POPUP_CANCEL))

    @image('home/hatch_showcase.webp')
    def test_showcase(self, main: HomeHatchTask):
        assert main.appear(SHOWCASE_CLOSE)
        # the close click lands on the blank bottom, below and away from 一键放生 (336..420, 625..648)
        x1, y1, x2, y2 = get_button(SHOWCASE_CLOSE).button
        assert y1 > 660 and x1 > 500
        assert not main.ui_page_appear(page_home_hatch)


class EggGrid(SimDevice):
    """
    The egg grid of a hatchery, put together from frames. The eggs: 'pale' ones, which look different once selected,
    and 'dark' ones, which do not; `busy` is in the queue of another hatchery, which only its card tells. A started egg
    goes behind the ones of this hatchery, which are the first of the grid.
    """
    BUTTON = (860, 590, 1150, 630)
    # What a started egg is from then on: 'busy' if its pill is not seen
    mark = 'own'
    LAG = 2
    TITLES = {'pale': '普通的恩赞奇波蛋', 'dark': '曦光之蛋'}

    def __init__(self, clock, eggs):
        frame = image_load('collection/home/hatch_unstaffed_free_egg.webp')
        self.look = {('pale', False): self.cell(frame, 0).copy(), ('pale', True): self.cell(frame, 3).copy(),
                     ('dark', False): self.cell(frame, 7).copy(), ('dark', True): self.cell(frame, 7).copy(),
                     None: self.cell(frame, 8).copy()}
        x1, y1, x2, y2 = self.BUTTON
        self.button = {'free': frame[y1:y2, x1:x2].copy(),
                       'busy': image_load('collection/home/hatch_unstaffed.webp')[y1:y2, x1:x2].copy()}
        self.frame = frame
        self.eggs = [list(egg) for egg in eggs]
        self.selected = 0
        self.taps = []
        self.started = []
        super().__init__(clock)

    @staticmethod
    def cell(image, place):
        x = round(NEST_ORIGIN[0] + NEST_PITCH[0] * (place % NEST_COLUMNS))
        y = NEST_ORIGIN[1] + NEST_PITCH[1] * (place // NEST_COLUMNS)
        return image[y - 62:y + 28, x - 2:x + 80]

    def render(self):
        image = self.frame.copy()
        for place in range(15):
            egg = self.eggs[place] if place < len(self.eggs) else None
            cell = self.cell(image, place)
            cell[:] = self.look[(egg[0], place == self.selected)] if egg else self.look[None]
            if egg and egg[1] == 'own':
                # the pill 队列中
                cell[52:61, 18:62] = BADGE_COLORS[1]
        x1, y1, x2, y2 = self.BUTTON
        image[y1:y2, x1:x2] = self.button['free' if self.eggs[self.selected][1] == 'free' else 'busy']
        return image

    def on_click(self, button):
        x, y = center(button)
        self.selected = round((x - 402) / NEST_PITCH[0]) + NEST_COLUMNS * round((y - 166) / NEST_PITCH[1])
        self.taps.append(self.eggs[self.selected][2])

    def title(self):
        return self.TITLES[self.eggs[self.selected][0]]

    def start(self):
        """hatch_start() of the selected egg"""
        kind, state, name = self.eggs.pop(self.selected)
        assert state == 'free'
        self.started.append(name)
        self.selected = len(self.started) - 1
        self.eggs.insert(self.selected, [kind, self.mark, name])
        return True


class TestIncubate:
    @staticmethod
    def incubate(clock, monkeypatch, eggs, elsewhere=()):
        """`elsewhere`: names of the eggs that lie in the rows of another hatchery by the record"""
        main = HomeHatchTask.__new__(HomeHatchTask)
        main.config = Config('template', task='HomeHatch')
        main._hatch_rows, main.hatch_number = HatchRows(), 10
        main._hatch_rows.left(11, 0, [[egg.id for egg in KiboEgg.find_all(name)] for name in elsewhere])
        main.interval_timer = {}
        main.device = device = EggGrid(clock, eggs)
        main.hatch_idle_rows = lambda: 4 - len(device.started)
        main.hatch_start = device.start
        # the title of the card follows the tap LAG looks later
        shown = []

        def title(image):
            shown.append(device.title())
            return shown[max(len(shown) - 1 - device.LAG, 0)]

        monkeypatch.setattr(OCR_EGG_TITLE, 'ocr_single_line', title)
        return main.hatch_incubate(), device

    def test_busy_eggs_are_tapped_once(self, clock, monkeypatch):
        # five in the queues of other hatcheries, three free ones behind them (production 12-25: 13 taps of 2.5 s on
        # five eggs, the grid moves on with every start)
        eggs = [('pale', 'busy', f'busy{i}') for i in range(5)] + [('pale', 'free', f'free{i}') for i in range(3)]
        started, device = self.incubate(clock, monkeypatch, eggs)
        assert started == 3 and device.started == ['free0', 'free1', 'free2']
        assert sorted(tap for tap in device.taps if 'busy' in tap) == [f'busy{i}' for i in range(5)]

    def cut_labels(self, clock, monkeypatch, eggs, gains, misread=None):
        """
        Eggs of the label 普通奇波蛋..., the last part of each is its element. The first look at the title of
        `misread` gives another one.
        """
        names = {egg[2]: f'普通奇波蛋·{egg[2][-1]}' for egg in eggs}
        misread = dict(misread or {})
        monkeypatch.setattr(HomeHatchTask, '_hatch_egg_gains', gains)
        monkeypatch.setattr('tasks.home.hatch.Ocr', lambda *args, **kwargs: SimpleNamespace(
            ocr_single_line=lambda image: '普通奇波蛋...'))
        tap = EggGrid.on_click

        def on_click(grid, button):
            # Production 12-25 08:47: the title was the old one 0.4 s after the tap, the new one after 0.6 s
            grid.before, grid.tapped = names[grid.eggs[grid.selected][2]], clock.now
            tap(grid, button)

        def title(grid):
            if clock.now - getattr(grid, 'tapped', -1) < 0.6:
                return grid.before
            name = grid.eggs[grid.selected][2]
            return misread.get(name) if name in misread and grid.taps.count(name) < 2 else names[name]
        monkeypatch.setattr(EggGrid, 'on_click', on_click)
        monkeypatch.setattr(EggGrid, 'title', title)
        monkeypatch.setattr(EggGrid, 'LAG', 0)
        return self.incubate(clock, monkeypatch, eggs)

    @staticmethod
    def gains(**elements):
        eggs = {element: KiboEgg.find_all(f'普通奇波蛋·{element}') for element in elements}
        assert all(len(found) == 2 for found in eggs.values())
        return {egg.id: elements[element] for element, found in eggs.items() for egg in found}

    @pytest.mark.parametrize('noted, taps', [
        # All known: none of them is tapped
        (5, 0),
        # Some, or none: those behind the known ones, each once
        (3, 2), (0, 5),
        # More than there are, as after eggs taken out by hand: a free one waits for the others
        (6, 5), (8, 5),
    ])
    def test_eggs_known_from_other_hatcheries(self, clock, monkeypatch, noted, taps):
        eggs = [('pale', 'busy', f'busy{i}') for i in range(5)] + [('pale', 'free', f'free{i}') for i in range(3)]
        started, device = self.incubate(clock, monkeypatch, eggs, ['普通的恩赞奇波蛋'] * noted)
        # Whatever is noted, no free egg stays behind, and a busy one is tapped once at most
        assert started == 3 and sorted(device.started) == ['free0', 'free1', 'free2']
        busy = [tap for tap in device.taps if 'busy' in tap]
        assert len(busy) == len(set(busy))
        # The end, when no other egg is left, takes the ones that are left over
        first = device.taps[:device.taps.index(device.started[-1]) + 1]
        assert len([tap for tap in first if 'busy' in tap]) == taps

    def test_known_eggs_of_another_kind(self, clock, monkeypatch):
        # The one egg of the better kind lies elsewhere: it is not tapped before the free ones
        eggs = [('dark', 'busy', 'dawn'), ('pale', 'free', 'free0'), ('pale', 'free', 'free1')]
        started, device = self.incubate(clock, monkeypatch, eggs, ['曦光之蛋'])
        assert started == 2 and device.taps.index('dawn') > device.taps.index('free1')

    def test_the_element_the_exploration_wants_first(self, clock, monkeypatch):
        eggs = [('dark', 'busy', 'a水'), ('dark', 'free', 'b水'), ('dark', 'free', 'c冰'), ('dark', 'free', 'd火'),
                ('dark', 'free', 'e雷')]
        started, device = self.cut_labels(clock, monkeypatch, eggs, self.gains(冰=.5, 火=.1))
        assert started == 4 and device.started[:2] == ['c冰', 'd火'] and set(device.started[2:]) == {'b水', 'e雷'}
        # c冰 is started at once, the ones behind it are not looked at before the next row
        assert device.taps[:4] == ['a水', 'b水', 'c冰', 'd火'] and len(device.taps) <= 8

    def test_first_tap_is_the_start_without_a_choice(self, clock, monkeypatch):
        eggs = [('dark', 'free', 'a水'), ('dark', 'free', 'b冰')]
        # No species is open, one egg only, and the best one is the first
        assert self.cut_labels(clock, monkeypatch, eggs, {})[1].taps == ['a水', 'b冰']
        assert self.cut_labels(clock, monkeypatch, eggs[:1], self.gains(冰=.5))[1].taps == ['a水']
        assert self.cut_labels(clock, monkeypatch, eggs, self.gains(水=.5))[1].taps == ['a水', 'b冰']

    def test_few_places_left(self, clock, monkeypatch):
        # Only the eggs that can hatch a first star-link, by their title: the last one of the grid too
        gains = self.gains(冰=.5)
        monkeypatch.setattr(HomeHatchTask, 'hatch_wanted', lambda main: set(gains))
        eggs = [('dark', 'busy', 'a冰'), ('dark', 'free', 'b水'), ('dark', 'free', 'c冰'), ('dark', 'free', 'd火'),
                ('dark', 'free', 'e雷')]
        started, device = self.cut_labels(clock, monkeypatch, eggs, gains)
        assert started == 1 and device.started == ['c冰']
        # Each title is read once
        assert sorted(tap for tap in device.taps if tap != 'c冰') == ['a冰', 'b水', 'd火', 'e雷']

    def test_few_places_left_and_no_title(self, clock, monkeypatch):
        gains = self.gains(冰=.5)
        monkeypatch.setattr(HomeHatchTask, 'hatch_wanted', lambda main: set(gains))
        monkeypatch.setattr('tasks.home.hatch.TITLE_TAPS', 3)
        eggs = [('dark', 'free', f'{name}水') for name in 'abcdef'] + [('dark', 'free', 'g冰')]
        # The looks have an end, what was not read is not started
        started, device = self.cut_labels(clock, monkeypatch, eggs, gains)
        assert started == 0 and len(device.taps) == 3

    def test_few_places_left_and_a_title_not_read(self, clock, monkeypatch):
        # It does not count as wanted, in the next row of the queue neither
        gains, read = self.gains(冰=.5), HomeHatchTask.hatch_selected
        monkeypatch.setattr(HomeHatchTask, 'hatch_wanted', lambda main: set(gains))
        monkeypatch.setattr(HomeHatchTask, 'hatch_selected', lambda main: (
            read(main) if main.device.taps[-1] != 'a水' else (UNKNOWN_EGG, [])))
        eggs = [('dark', 'free', 'a水'), ('dark', 'free', 'b冰'), ('dark', 'free', 'c冰')]
        started, device = self.cut_labels(clock, monkeypatch, eggs, gains)
        assert started == 2 and device.started == ['b冰', 'c冰'] and device.taps.count('a水') == 1

    def test_title_read_wrong(self, clock, monkeypatch):
        # It is still a free egg: started as every other one
        eggs = [('dark', 'free', 'a水'), ('dark', 'free', 'b冰'), ('dark', 'free', 'c雷')]
        for wrong in ('普通奇波蛋·火', '普通奇波蛋', ''):
            started, device = self.cut_labels(clock, monkeypatch, eggs, self.gains(冰=.5), misread={'a水': wrong})
            assert started == 3 and set(device.started) == {'a水', 'b冰', 'c雷'}

    def test_taps_for_titles_have_an_end(self, clock, monkeypatch):
        monkeypatch.setattr('tasks.home.hatch.TITLE_TAPS', 3)
        eggs = [('dark', 'free', f'{name}水') for name in 'abcdefghij']
        started, device = self.cut_labels(clock, monkeypatch, eggs, self.gains(冰=.5))
        # The three that were read go first, the fourth one is started whatever it is
        assert started == 4 and device.started == ['a水', 'b水', 'c水', 'd水']
        assert device.taps == ['a水', 'b水', 'c水'] + device.started

    def test_next_label_not_read(self, clock, monkeypatch):
        """Any egg that was read is better than one that was not: no tap on that one"""
        main = HomeHatchTask.__new__(HomeHatchTask)
        main.config, main.interval_timer, main.device = Config('template', task='HomeHatch'), {}, SimDevice(clock)
        monkeypatch.setattr(HomeHatchTask, '_hatch_egg_gains', self.gains(冰=.5))
        tapped = []
        main.hatch_select = lambda option: tapped.append(option) or True
        main.hatch_selected = lambda: (main.hatch_rank(water), water)
        water = KiboEgg.find_all('普通奇波蛋·水')
        first, second = (SimpleNamespace(nest=(round(NEST_ORIGIN[0] + NEST_PITCH[0] * place), NEST_ORIGIN[1]))
                         for place in range(2))
        label = egg_candidates('普通奇波蛋...')
        options = [(main.hatch_rank(label), first, label), (main.hatch_rank([]), second, [])]
        assert main.hatch_pick(options, set(), {}) == options[0] and tapped == options[:1]

    @pytest.mark.parametrize('title, started', [('冰', 'label'), ('水', 'named')])
    def test_a_named_egg_waits_for_one_that_can_hatch_a_new_species(self, clock, monkeypatch, title, started):
        """With room for any egg too. The card tells if the cut label is one, else the named egg has its turn"""
        main = HomeHatchTask.__new__(HomeHatchTask)
        main.config, main.interval_timer, main.device = Config('template', task='HomeHatch'), {}, SimDevice(clock)
        monkeypatch.setattr(HomeHatchTask, '_hatch_egg_gains', self.gains(冰=.5))
        tapped, eggs = [], KiboEgg.find_all(f'普通奇波蛋·{title}')
        main.hatch_select = lambda option: tapped.append(option) or True
        main.hatch_selected = lambda: (main.hatch_rank(eggs), eggs)
        first, second = (SimpleNamespace(nest=(round(NEST_ORIGIN[0] + NEST_PITCH[0] * place), NEST_ORIGIN[1]))
                         for place in range(2))
        options = {'label': egg_candidates('普通奇波蛋...'), 'named': egg_candidates('柔风鹰蛋')}
        options = {name: (main.hatch_rank(rows), nest, rows)
                   for (name, rows), nest in zip(options.items(), (first, second))}
        order = sorted(options.values(), key=lambda option: option[0])
        assert order[0] is options['label']
        assert main.hatch_pick(order, set(), {}) == options[started] and tapped[0] == options['label']

    @pytest.mark.parametrize('taps, started', [(0, 'label'), (TITLE_TAPS, 'named')])
    def test_no_tap_left_to_read_a_label(self, clock, monkeypatch, taps, started):
        """The taps count for the whole run, the titles for one hatchery: the next one starts no unread egg first"""
        monkeypatch.setattr(HomeHatchTask, '_hatch_egg_gains', self.gains(冰=.5))
        rows = {'label': egg_candidates('普通奇波蛋...'), 'other': egg_candidates('普通奇波蛋...'),
                'named': egg_candidates('柔风鹰蛋')}
        for _ in range(2):
            main = HomeHatchTask.__new__(HomeHatchTask)
            main.config, main.interval_timer, main.device = Config('template', task='HomeHatch'), {}, SimDevice(clock)
            main.hatch_title_taps, tapped, ice = taps, [], KiboEgg.find_all('普通奇波蛋·冰')
            main.hatch_select = lambda option: tapped.append(option) or True
            main.hatch_selected = lambda: (main.hatch_rank(ice), ice)
            options = {name: (main.hatch_rank(eggs), SimpleNamespace(
                nest=(round(NEST_ORIGIN[0] + NEST_PITCH[0] * place), NEST_ORIGIN[1])), eggs)
                for place, (name, eggs) in enumerate(rows.items())}
            order = sorted(options.values(), key=lambda option: option[0])
            assert main.hatch_pick(order, set(), {})[1] is options[started][1] and len(tapped) == 1
        # With nothing but labels one of them is started all the same
        labels = [options['label'], options['other']]
        assert main.hatch_pick(labels, set(), {})[1] is options['label'][1]

    def test_started_egg_without_its_pill(self, clock, monkeypatch):
        # production 12-25 08:46: the hatching egg looked free, it was tapped after the first start and again after the
        # second one
        monkeypatch.setattr(EggGrid, 'mark', 'busy')
        eggs = [('pale', 'busy', 'other')] + [('pale', 'free', f'free{i}') for i in range(3)]
        started, device = self.incubate(clock, monkeypatch, eggs)
        assert started == 3
        assert device.taps.count('other') == 1 and device.taps.count('free0') == 2

    def test_egg_without_the_look(self, clock, monkeypatch):
        # production 12-22: the title was still the one of the egg before, a free egg was taken for one in a slot
        eggs = [('dark', 'busy', 'busy'), ('dark', 'free', 'free'), ('pale', 'free', 'pale')]
        started, device = self.incubate(clock, monkeypatch, eggs)
        assert started == 2 and sorted(device.started) == ['free', 'pale']

    def test_none_left(self, clock, monkeypatch):
        started, device = self.incubate(clock, monkeypatch, [('pale', 'busy', 'a'), ('dark', 'busy', 'b')])
        assert started == 0 and sorted(set(device.taps)) == ['a', 'b']


class TestRows:
    def test_left_and_others(self, tmp_path):
        file = ConfigFile('apc', 'hatch_rows', folder=str(tmp_path))
        rows = HatchRows(file)
        rows.left(10, 0, [[1], [2], [3], [4]], now=1000)
        rows.left(19, 0, [[5, 6], [7]], now=1000)
        # The first two hatched and were taken, one was started; read by the next run
        rows = HatchRows(file)
        rows.left(10, 2, [[8]], now=2000)
        rows = HatchRows(file)
        assert rows.others(19, now=2000) == [[3], [4], [8]]
        assert rows.others(10, now=2000) == [[5, 6], [7]]
        # On screen is a hatchery whose number is not read: nothing is noted, all count
        rows.left(0, 0, [[9]], now=2000)
        assert rows.others(0, now=2000) == [[3], [4], [8], [5, 6], [7]]
        # All taken, and one not seen for days
        rows.left(10, 0, [], now=2000)
        assert rows.others(19, now=2000) == [] and rows.others(10, now=1000 + 48 * 3600) == []

    def test_bought_eggs_until_they_are_hatched(self, tmp_path):
        """tasks/shop/missing_eggs.py buys no second one before"""
        file, day = ConfigFile('apc', 'hatch_rows', folder=str(tmp_path)), 86400
        noon = 1798344000
        assert not HatchRows(file).waiting([1, 2], now=noon)
        HatchRows(file).bought(1, now=noon)
        assert HatchRows(file).waiting([1, 2], now=noon + day) and not HatchRows(file).waiting([2], now=noon + day)
        # Another egg starts, then this one: 14 hours in the last row
        rows = HatchRows(file)
        rows.start([2], now=noon + day)
        assert rows.shop[0]['started'] == 0
        rows.start([1, 5], now=noon + day)
        assert HatchRows(file).waiting([1], now=noon + 2 * day - 60)
        assert not HatchRows(file).waiting([1], now=noon + 2 * day)
        # The player took it out of the bag: seen by the hatchery, or by the time
        for seen in (True, False):
            rows = HatchRows(file)
            rows.bought(1, now=noon + 3 * day)
            assert rows.waiting([1], now=noon + 9 * day)
            rows.bag_empty(now=noon + 3 * day)
            assert rows.waiting([1], now=noon + 3 * day)
            if seen:
                rows.bag_empty(now=noon + 4 * day)
            assert not HatchRows(file).waiting([1], now=noon + (4 if seen else 10) * day)
        # An egg of the player in a row, but not a label that may be another one
        rows = HatchRows(file)
        rows.left(10, 0, [[8, 9]], now=noon + 11 * day)
        assert rows.waiting([8, 9], now=noon + 11 * day) and not rows.waiting([8], now=noon + 11 * day)

    def test_the_template_keeps_none(self):
        assert HatchRows.for_config(Config('template')).file is None


class TestCard:
    @image('home/hatch_unstaffed.webp')
    def test_egg_of_another_hatchery(self, main: HomeHatchTask):
        # nothing in the grid tells it from a free egg, its card does
        assert main.appear(HATCH_CANCEL)
        assert not main.appear(HATCH_START)

    @image('home/hatch_unstaffed_free_egg.webp')
    def test_free(self, main: HomeHatchTask):
        assert main.appear(HATCH_START)
        assert not main.appear(HATCH_CANCEL)
        assert [nest_place(nest.area) for nest in main.hatch_free_eggs()] == list(range(8))


class TestViews:
    """The hatcheries by their places in the building list, NO.11, 18 and 20 of 31 buildings as on 12-25"""

    @pytest.fixture(autouse=True)
    def place(self, monkeypatch):
        monkeypatch.setattr(BUILDING_LIST_DRAG, 'offset', 0)

    @staticmethod
    def views(known, standing=(11, 18, 20), end=31, complete=True, outdated=False, misread=None, lost=None,
              short=(), downs=3):
        """
        Args:
            known (list[int]): Hatcheries of the layout, which ends at NO.31
            standing (tuple[int]): Hatcheries of the homestead
            end (int): Last NO.x of the homestead
            misread (dict[int, int]): NO.x -> what its label is read as
            lost (int): The place of the list is not known any more on the way to this NO.x, never
            short (list[int]): Rows the list went further than measured, on each of its first ways
            downs (int): Drags from the top of the list to its end

        Returns:
            tuple[list, set[int]]: Where the list went, the hatcheries seen
        """
        main = HomeHatchTask.__new__(HomeHatchTask)
        main.device = SimDevice()
        layout = SimpleNamespace(slots={no: HATCHERY.id if no in known else 0 for no in range(1, 32)},
                                 is_complete=lambda: complete, outdated=outdated)
        layout.slots_of = lambda ident: [no for no, building in layout.slots.items() if building == ident]
        went, seen = [], set()

        def inventory():
            went.append('inventory')
            layout.slots = {no: HATCHERY.id if no in standing else 0 for no in range(1, end + 1)}
            layout.outdated = False

        main.building_layout = lambda: layout
        main.building_inventory = inventory
        main.building_list_open = lambda: None
        main.building_list_enter = lambda: went.append('top') or at.__setitem__(0, 0)
        short, at = list(short), [0]

        def building_row(slot, near):
            if slot == lost:
                BUILDING_LIST_DRAG.offset = None
                return False
            went.append(slot)
            # its row and the one after it are in view, at the end of the list the last two
            row = min((slot - 1) // 3, (end - 1) // 3 - 1)
            BUILDING_LIST_DRAG.offset = LIST_LABEL[1] + 256 * row - 200
            at[0] = min(row + (short.pop(0) if short else 0), (end - 1) // 3 - 1)
            return True

        def scroll(down):
            went.append('down')
            at[0] += 1
            return went.count('down') < downs

        main.building_row = building_row
        main.building_scroll = scroll
        for _ in main.hatch_views(seen):
            if went[-1:] != ['inventory']:
                row = at[0]
                numbers = [no for no in range(1, end + 1) if row <= (no - 1) // 3 <= row + 1]
                main.hatch_list_labels = [
                    ((misread or {}).get(no, no), (171 + 289 * ((no - 1) % 3), 200 + 255 * ((no - 1) // 3 - row)))
                    for no in numbers]
                seen.update(no for no in standing if no in numbers)
        return went, seen

    def test_known_places(self):
        # it took 10 drags and as many readings of the whole view, 45 s
        assert self.views([11, 18, 20]) == ([11, 18, 32], {11, 18, 20})

    @pytest.mark.parametrize('new', [32, 34])
    def test_new_hatchery(self, new):
        # the player built it after the list was read: it has the next number, in the last row or in a new one
        went, seen = self.views([11, 18, 20], standing=(11, 18, 20, new), end=32)
        assert went == [11, 18, 32] and (new in seen) == (new == 32)

    def test_several_new_buildings(self):
        # NO.39 is below the row of NO.32 and the one after it
        went, seen = self.views([11, 18, 20], standing=(11, 18, 20, 39), end=39)
        assert went == [11, 18, 32, 'inventory', 39] and seen == {11, 18, 20, 39}

    def test_placed_by_the_script(self):
        # HomeBuild placed a hatchery and it got the number of a building taken back: nothing at the end tells of it
        went, seen = self.views([11, 18, 20], standing=(5, 11, 18, 20))
        assert 5 not in seen
        went, seen = self.views([11, 18, 20], standing=(5, 11, 18, 20), outdated=True)
        assert went == ['inventory', 5, 11, 18, 32] and seen == {5, 11, 18, 20}

    def test_taken_back(self):
        # one row less may be labels under bubbles, two rows are not
        assert 'inventory' not in self.views([11, 18, 20], end=28)[0]
        went, seen = self.views([11, 18, 20], end=27)
        assert went.count('inventory') == 1 and seen == {11, 18, 20}

    def test_misread_label(self):
        # NO.31 read as NO.37 or NO.33: no other label agrees with it
        for number in (33, 37):
            assert self.views([11, 18, 20], misread={31: number})[0] == [11, 18, 32]

    def test_end_not_shown(self):
        # the way to the end got lost, the labels are the ones of the row before
        assert self.views([11, 18, 20], lost=32)[0] == [11, 18]

    def test_measured_short(self):
        # production 12-25 08:46: a drag of 438 px measured as 158, NO.11 was not in view where it was looked for and
        # the whole list was read, 26 drags and 60 s
        assert self.views([11, 18, 20], short=[2]) == ([11, 11, 32], {11, 18, 20})
        assert self.views([11, 18, 20], short=[0, -2]) == ([11, 18, 18, 32], {11, 18, 20})
        # never where it is looked for: the whole list tells
        assert self.views([11, 18, 20], short=[2, 2, 2])[0][:4] == [11, 11, 11, 'top']

    def test_whole_list_ends_with_the_last_known(self):
        # the place got lost: the hatcheries are found on the way down, then only the end is looked at
        assert self.views([11, 18, 20], lost=11, downs=9) == (['top'] + ['down'] * 5 + [32], {11, 18, 20})
        # several buildings were placed after it, one of them a hatchery
        went, seen = self.views([11, 18, 20], standing=(11, 18, 20, 38), end=39, lost=11, downs=9)
        assert went[6:8] == [32, 'down'] and seen == {11, 18, 20, 38}

    def test_measured_a_little_off(self, monkeypatch):
        # less than half a row: the place is corrected, and the row is gone to again only if it was not in view
        main = HomeHatchTask.__new__(HomeHatchTask)
        main.hatch_list_labels = [(16, (171, 100)), (17, (460, 100))]
        place = LIST_LABEL[1] + 256 * 5 - 100
        for measured, moved in ((place + 4, False), (place + 100, True), (None, True)):
            monkeypatch.setattr(BUILDING_LIST_DRAG, 'offset', measured)
            assert main.hatch_list_moved() == moved
            assert BUILDING_LIST_DRAG.offset == place

    def test_whole_list(self):
        whole = ['top', 'down', 'down', 'down']
        assert self.views([])[0] == whole
        assert self.views([11, 18, 20], complete=False)[0] == whole
        # something else stands at NO.11 now
        assert self.views([11, 18, 20], standing=(18, 20))[0] == [11, 18, 32, *whole]


class TestStart:
    """hatch_start() with the default card used up: the dialog, the chooser, the dialog of the cost"""

    def test_no_wait_after_the_card(self, clock, monkeypatch):
        main = HomeHatchTask.__new__(HomeHatchTask)
        main.config = Config('template', task='HomeHatch')
        main.interval_timer = {}
        main.device = SimDevice(clock)
        state = ['page']
        clicks = []

        def popup():
            if state[0] not in ('short', 'cost'):
                return False
            state[0] = {'short': 'cards', 'cost': 'started'}[state[0]]
            return True

        def choose():
            state[0] = 'chosen'
            return True

        def start(button, interval=0):
            if button is not HATCH_START or state[0] not in ('page', 'chosen'):
                return False
            clicks.append(clock.now)
            state[0] = {'page': 'short', 'chosen': 'cost'}[state[0]]
            return True

        main.handle_hatch_popup = popup
        main.hatch_card_choose = choose
        main.appear = lambda button, **kwargs: button is HATCH_CARDS_CHECK and state[0] == 'cards'
        main.appear_then_click = start
        main.on_page = lambda page: True
        main.hatch_idle_rows = lambda: 3 if state[0] == 'started' else 4
        main.hatch_selected = lambda: (None, [])
        assert main.hatch_start()
        assert len(clicks) == 2 and clicks[1] - clicks[0] < 2
