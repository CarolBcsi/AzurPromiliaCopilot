import json
import os
import time
from dataclasses import asdict
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load

from module.base.words import has_word
from module.config.config import Config
from tasks.grow import wear
from tasks.grow.character import Stats
from tasks.grow.feed import swap_text
from tasks.grow.gear import GEAR_SLOT_IDS
from tasks.grow.grow import Grow
from tasks.grow.keywords import Gear
from tasks.grow.wear import (
    CELL_WEARER, REPLACE_LIST, WEAR_QUESTION, GearOffer, cell_area, cell_is_gear, cell_rarity, cell_worn, gear_icons,
    gear_outside, gear_same, gear_text, gear_wanted, replace_cells, replace_page)
from tasks.planner.gear import GearPlan
from tasks.planner.gear_value import Choice, Move, Outlook
from tasks.planner.model import UNI, GearState, Plan
from tests.jp_util import jp  # noqa: F401
from tests.sim import GuardDevice

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# 头饰: 截岳力 +0 史诗 is the first loose one, one more is worn
SHORT = 'planner/gear_replace_short.webp'
# 武器, only the list: 精良 covers the flower of the loose 暗华缭乱
WEAPONS = 'planner/gear_replace_weapon.webp'
# Lower right part of CELL_WEARER on the loose 暗华缭乱 while it is selected, 12-25: the shine of the frame, grey
SHINE = np.array([
    [75, 77, 82, 82, 84], [75, 78, 83, 86, 94], [79, 82, 86, 108, 125], [84, 86, 112, 120, 122],
    [84, 108, 117, 119, 111], [94, 116, 114, 108, 86], [112, 111, 111, 86, 80]], dtype=np.uint8)
# 普通的灵粹
SMALL = 'common_item', 1600031
JP_HEAD, JP_HAND = 'planner/jp_replace_swap.webp', 'planner/jp_replace_tab_HAND.webp'


def frame(name):
    return image_load(os.path.join(ROOT, 'collection', name))


def named(cn):
    return Gear.find(cn)


def shine(image, cell):
    """The cell is selected. For 25 s its shine was taken for a portrait, and 替换 was never pressed"""
    _, _, x2, y2 = cell_area(cell, CELL_WEARER)
    height, width = SHINE.shape
    image[y2 - height:y2, x2 - width:x2] = SHINE[:, :, None]


def piece(cn, level=0, quality=3):
    return GearState(named(cn).slot, named(cn).id, level, quality)


class TestList:
    def test_every_piece_has_a_picture(self):
        assert sum(len(gear_icons(slot)) for slot in GEAR_SLOT_IDS) == len(Gear.instances) == 147

    @pytest.mark.parametrize('name, pieces', [
        (SHORT, [('望月之芳', 1), ('断空印记', 1), ('截岳力', 1), ('截岳力', 0), ('卓行先锋耳饰', 1),
                 ('历战勇士耳饰', 0)]),
        (WEAPONS, [('燃铁之响', 1), ('暗华缭乱', 0), ('霜雪万年', 1), ('云啸风吟', 0), ('云啸风吟', 0),
                   ('洪流之怒', 1), ('逐风惊岚', 1), ('逐风惊岚', 1), ('洪流之怒', 1), ('深庭箴言', 1),
                   ('深庭箴言', 1), ('燃铁之响', 0)]),
        (JP_HEAD, [('朝雾蒸', 1), ('树海同契', 1), ('翠华响', 1), ('裂隙', 0), ('赤焰融星', 0), ('望月之芳', 0),
                   ('激流', 0), ('断空印记', 0), ('激流', 0)]),
        (JP_HAND, [('云霞涌', 1), ('青藤礼赞', 1), ('琉璃卷云', 1), ('碎雪之晶', 0), ('寒日照', 0), ('火华之绽', 0),
                   ('青流华', 0), ('汹潮', 0), ('鸣霆余烬', 0)]),
    ])
    def test_cells(self, name, pieces):
        image = frame(name)
        cells = replace_cells(image)
        assert len(cells) == 12
        for cell, (cn, worn) in zip(cells, pieces):
            assert cell_is_gear(image, cell, named(cn)), cn
            assert cell_worn(image, cell) == bool(worn), cn
            # The first one is selected, its frame shines over the color
            assert cell_rarity(image, cell) == (None if cell == cells[0] and name != JP_HEAD else named(cn).rarity) \
                or name == JP_HEAD and cell == cells[1]

    def test_shine_is_no_portrait(self):
        image = frame(WEAPONS).copy()
        cell = replace_cells(image)[1]
        assert cell == (271, 178) and not cell_worn(image, cell)
        shine(image, cell)
        assert not cell_worn(image, cell)

    def test_page(self):
        image = frame(SHORT)
        offers, drawn, below = replace_page(image, [named('截岳力')])
        # 4th cell; the one before it has a portrait. The page ends with pieces of a lower rarity
        assert [offer.piece for offer in offers] == [piece('截岳力', 0, 4)] and drawn and below == 2
        assert offers[0].cell == (158, 298) and offers[0].button.area == (133, 273, 183, 323)
        # Worn by others only, and not there
        assert replace_page(image, [named('断空印记'), named('裂隙')]) == ([], True, 2)
        offers, _, below = replace_page(frame(JP_HAND), [named('青流华')])
        assert [offer.piece for offer in offers] == [piece('青流华', 8, 4), piece('青流华', 0, 4)] and below == 3
        # 12-25 a run did not see it, it looked more like a 凌空 with the flower under the badge
        offers, drawn, below = replace_page(frame(WEAPONS), [named('暗华缭乱')])
        assert [offer.piece for offer in offers] == [piece('暗华缭乱')] and drawn and below == 3
        assert replace_page(frame(WEAPONS), [named('凌空')])[0] == []

    def test_selected(self, monkeypatch):
        # Its rarity is not known: a piece of another one may be what is in it
        alike = {named('凌空').id: 0.64, named('燃铁之响').id: 0.9}
        monkeypatch.setattr(wear, 'cell_alike', lambda image, cell, icon: alike.get(icon.item.id, 0))
        monkeypatch.setattr(wear, 'cell_rarity', lambda image, cell: None)
        assert not cell_is_gear(None, None, named('凌空')) and cell_is_gear(None, None, named('燃铁之响'))
        monkeypatch.setattr(wear, 'cell_rarity', lambda image, cell: 4)
        assert cell_is_gear(None, None, named('凌空'))

    def test_worn(self):
        image, both = frame(SHORT), [named('截岳力'), named('断空印记')]
        offers, drawn, _ = replace_page(image, [named('截岳力')], worn=both)
        assert drawn and [(offer.piece, offer.worn) for offer in offers] == [
            (piece('断空印记', 0, 4), True), (piece('截岳力', 0, 4), True), (piece('截岳力', 0, 4), False)]
        weapons = [offer.piece for offer in replace_page(frame(WEAPONS), [], worn=[named('逐风惊岚')])[0]]
        assert weapons == [piece('逐风惊岚', 8, 4), piece('逐风惊岚', 4, 4)]

    def test_not_drawn(self):
        # The cells come before their pictures: not the same as not there
        image = frame(SHORT).copy()
        image[266:306, 128:190] = image[180, 114]
        assert replace_page(image, [named('截岳力')]) == ([], False, 2)


class TestWanted:
    def test_wanted(self):
        plan = GearPlan(pieces={1: named('无瑕重刃'), 4: named('负岳之印'), 5: named('磐途遗痕')}, set=11)
        wanted = gear_wanted([((piece('汹潮', 12), piece('负岳之印')), plan),
                              ((), GearPlan(pieces={5: named('散月之华')}, set=9))])
        # The 负岳之印 of the plan is worn. A weapon has no set
        assert list(wanted) == [1, 5] and wanted[1] == ([named('无瑕重刃')], [])
        names, others = wanted[5]
        assert names == [named('磐途遗痕'), named('散月之华')]
        assert named('汹潮') in others and not set(names) & set(others) and {g.set for g in others} <= {9, 11}

    def test_texts(self):
        assert gear_text(piece('汹潮', 12)) == '汹潮 +12 精良' and gear_text(piece('汹潮', 0, 0)) == '汹潮 +0'
        assert gear_text(None) == gear_text(GearState(5, 0)) == 'nothing'
        assert gear_same(piece('汹潮', 3), piece('汹潮', 3, 0)) and not gear_same(piece('汹潮', 3), piece('汹潮', 3, 4))


RING, WORN = piece('截岳力', 0, 4), piece('望月之芳', 1)


class WearSim(GuardDevice):
    """装备替换 of 头饰: a tap on the 4th cell shows 截岳力 with 替换, which puts it on or asks"""
    # What goes wrong: a question, 替换 does nothing, the tap does nothing, somebody took it since
    asks = stays = dead = taken = False
    # No loose one on the 4th cell, only the one of the 3rd that somebody wears
    outsider = False
    selected = on = asking = False
    # Screenshots the button 卸下 of the piece before stays after the tap
    late = 0
    # Screenshots the button stays after it was pressed
    slow = 0
    # The slot has no piece: the button says 装备, not 替换
    empty = False

    def __init__(self, clock):
        self.list, self.popup = frame(SHORT), frame('base/popup_confirm.webp')
        self.equip = self.list.copy()
        self.equip[640:700, 900:1080] = frame('planner/soul_replace_empty.webp')[640:700, 900:1080]
        self.offer = self.equip.copy()
        self.offer[659:685, 968:1014] = image_load(os.path.join(ROOT, 'assets/planner/REPLACE_SWAP.webp'))
        super().__init__(clock)

    def render(self):
        if self.asking:
            return self.popup
        image = self.right_side().copy()
        if self.selected:
            shine(image, (158, 298))
        if self.outsider:
            # The 历战勇士耳饰 of the 6th
            image[240:357, 100:214] = image[240:357, 326:440]
        elif self.taken and self.selected:
            # The portrait of the first cell
            image[331:353, 184:203] = image[211:233, 184:203]
        return image

    def right_side(self):
        if self.selected and self.late:
            self.late -= 1
            return self.list
        if self.on and self.slow:
            self.slow -= 1
            return self.offer
        if self.empty and not self.on:
            return self.equip
        return self.offer if self.selected and not self.on else self.list

    def on_click(self, button):
        if button.name == 'REPLACE_CELL':
            assert button.area == ((359, 153, 409, 203) if self.outsider else (133, 273, 183, 323))
            self.selected = not self.dead
        elif button.name in ('REPLACE_EQUIP', 'REPLACE_SWAP'):
            self.asking = self.asks
            # With the piece on it says 卸下 there
            self.on = not self.on and not self.asks and not self.stays
        elif button.name in ('POPUP_CANCEL', 'POPUP_CONFIRM'):
            self.asking = False
            self.on = button.name == 'POPUP_CONFIRM'


def choices(better):
    """A gear_choices() that takes the first loose piece, or would not"""
    def gear_choices(wearers, loose, stock, guide=True):
        return [Choice(moves=(Move(0, own),), levels=(3,), outlook=Outlook(1.2 if better else 0.9, {'源千代': 0.95}))
                for own in loose[:1]]
    return gear_choices


@pytest.fixture
def main(clock, monkeypatch):
    main = Grow(Config('template'), device=WearSim(clock))
    monkeypatch.setattr(main.config.Grow, 'GearEquip', 'plan')
    plan = GearPlan(pieces={4: named('截岳力')}, set=1)
    monkeypatch.setattr(wear, 'gear_plan', lambda name, squad, level: plan)
    monkeypatch.setattr(wear, 'gear_choices', choices(better=True))
    monkeypatch.setattr(wear, 'next_choice', lambda wearers, loose: None)
    monkeypatch.setattr(main, 'grow_gear_read', lambda rows: {0: ('源千代', (WORN,))})
    monkeypatch.setattr(main, 'gear_page_stats', lambda row, crit: Stats(13095, 1866, 355))
    monkeypatch.setattr(main, 'gear_title_read', lambda: ('截岳力', 0) if main.device.selected else ('望月之芳', 1))
    main.opened = []
    monkeypatch.setattr(main, 'character_show', main.opened.append)
    monkeypatch.setattr(main, 'soul_replace_open', lambda: True)
    monkeypatch.setattr(main, 'gear_leave', lambda: main.opened.append('left'))
    main.gear_pages = {0: {4: main.device.list}}
    main.record, read = {}, Plan(time=int(time.time()))
    monkeypatch.setattr(wear, 'plan_load', lambda config: read)
    monkeypatch.setattr(wear, 'grow_file', lambda config: SimpleNamespace(load=lambda: main.record))
    monkeypatch.setattr(wear, 'apc_version', lambda: '1.0')
    monkeypatch.setattr(wear, 'save_frame', lambda image, folder, name: f'{folder}/{name}.png')
    return main


def next_run(main):
    """What Grow notes at the end of a run is all that the next one knows"""
    main.record = json.loads(json.dumps({'refused': main.gear_refused}))
    del main.gear_refused
    main.gear_wait = None
    main.device.selected = main.device.asking = False
    main.device.clicks.clear()
    main.grow_gear_wear([0], 60)
    return main.gear_wait, clicks(main)


def clicks(main):
    return [button.name for button in main.device.clicks]


class TestWear:
    def test_put_on(self, main):
        assert main.grow_gear_wear([0], 60) == {}
        assert main.gear_worn[0] == (RING,)
        assert main.raised == {0} and main.opened == [0, 'left']
        assert clicks(main) == ['REPLACE_CELL', 'REPLACE_SWAP']
        # Nothing waits, the piece is raised in its turn
        assert main.gear_wait is None

    def test_told_why(self, main, monkeypatch):
        # +0 for +1: the log and the report of the day say from which level on it is better, a frame shows it on
        frames = []
        monkeypatch.setattr(wear, 'save_frame', lambda image, folder, name: frames.append((folder, name)) or 'worn.png')
        main.grow_gear_wear([0], 60)
        swap, = main.gear_swaps
        assert (swap['who'], swap['old'], swap['new'], swap['level']) == ('源千代', '望月之芳 +1', '截岳力', 0)
        assert swap['what'] == 'damage' and swap['set'] == '' and frames == [('grow', 'worn')]
        # The level of the end of the run
        monkeypatch.setattr(main, 'grow_gear_plan', lambda rows, level: [(0, RING, 8)])
        monkeypatch.setattr(main, 'gear_enhance', lambda *args, **kwargs: 5)
        main.grow_gear_guide([0], 60)
        assert swap['level'] == 5

    def test_not_told(self, main, monkeypatch):
        main.device.stays = True
        main.grow_gear_wear([0], 60)
        assert main.gear_swaps == []

    def test_set_of_the_plan(self, main):
        # Three of four: that is what the piece is for
        names = '激流', '汹潮', '夜幕终曲'
        wearer, = wear.wearers_of([(2, '星临者', tuple(map(piece, names)), GearPlan(set=11), Stats(9000, 1300, 300))],
                                  ['星临者'])
        main.gear_swaps_note([wearer], Choice(moves=(Move(0, piece('未尽的荒路')),), levels=(0,)))
        swap, = main.gear_swaps
        assert (swap['set'], swap['pieces']) == ('行旅磨锋', 3)
        assert '规划的套装行旅磨锋有 3 件了' in swap_text(swap) and '3 pieces of' in swap_text(swap, 'en-US')

    def test_only_noted(self, main, monkeypatch):
        # The default: nothing is opened for it
        monkeypatch.setattr(main.config.Grow, 'GearEquip', 'empty')
        left = main.grow_gear_wear([0], 60)
        assert left['pieces'] == {'源千代': ['截岳力']}
        assert left['better'] == {'damage': 1.2, 'who': '源千代', 'hp': 0.95, 'pieces': ['截岳力']}
        assert main.opened == [] and clicks(main) == []

    def test_weaker(self, main, monkeypatch):
        # Nothing changes, and what the next step lacks is not spent on other gear
        monkeypatch.setattr(wear, 'gear_choices', choices(better=False))
        monkeypatch.setattr(wear, 'next_choice', lambda wearers, loose: Choice(
            moves=(Move(0, loose[0]),), levels=(3,), outlook=Outlook(1.1, {'源千代': 1.0})))
        monkeypatch.setattr(main, 'gear_stock', lambda: {SMALL: 4})
        left = main.grow_gear_wear([0], 60)
        assert left['whole']['damage'] == 0.9 and 'better' not in left
        assert left['next']['pieces'] == ['截岳力 +3'] and left['next']['missing'] == {'普通的灵粹': 10}
        # What was never in a bill of the Planner is not known to be missing. Once Grow has told, it is in one
        assert left['next']['unread'] and left['next']['waits'] == {'源千代': [(asdict(RING), 3)]}
        assert 'gear' in main.grow_short
        assert main.opened == [] and clicks(main) == []
        row, slot, kept = main.gear_wait
        assert (row, slot) == (0, 4) and SMALL in kept

    def test_its_turn(self, main, monkeypatch):
        # Only what comes behind the waiting piece leaves its materials alone
        raised = []
        plan = GearPlan(pieces={1: named('暗华缭乱'), 4: named('彼岸之影')}, set=9, weapons=(named('暗华缭乱').id,))
        monkeypatch.setattr('tasks.grow.grow.gear_plan', lambda name, squad, level: plan)
        monkeypatch.setattr(main, 'grow_gear_read', lambda rows: {
            0: ('源千代', (piece('暗华缭乱'), piece('激流'))), 1: ('兰香子', (piece('汹潮'),))})
        monkeypatch.setattr(main, 'gear_enhance', lambda row, slot, *a, **k: raised.append((row, slot)) or 0)
        main.gear_wait = 0, 4, {SMALL}
        order = [(row, own and own.slot, goal) for row, own, goal in main.grow_gear_plan([0, 1], 60)]
        assert order[:4] == [(0, 1, 8), (0, None, 0), (0, 4, 8), (1, 5, 8)]
        main.grow_gear_guide([0, 1], 60)
        assert raised == [(0, GEAR_SLOT_IDS.index(1))]
        # 尤尼 short: nothing behind it, as with a piece that is worn
        main.gear_wait, main.gear_items_short = (0, 4, {UNI}), set()
        raised.clear()
        main.grow_gear_guide([0, 1], 60)
        assert raised == [(0, GEAR_SLOT_IDS.index(1))]
        # Without one as before
        main.gear_wait, main.gear_items_short = None, set()
        raised.clear()
        main.grow_gear_guide([0, 1], 60)
        assert raised == [(row, GEAR_SLOT_IDS.index(slot)) for row, slot in ((0, 1), (0, 4), (1, 5))]

    def test_its_turn_all(self, main, monkeypatch):
        # Every piece to its end: at the turn of the one that was not put on it is over
        raised = []
        monkeypatch.setattr(main.config.Grow, 'GearOrder', 'all')
        monkeypatch.setattr(main, 'character_enter', lambda: None)
        monkeypatch.setattr(main, 'roster_team_rows', lambda: [0, 1])
        monkeypatch.setattr(main, 'gear_equip', lambda row: False)
        monkeypatch.setattr(main, 'gear_worn_read', lambda row: None)
        monkeypatch.setattr(main, 'grow_gear_wear', lambda rows, level: {})
        monkeypatch.setattr(main, 'gear_enhance', lambda row, slot, *a, **k: raised.append((row, slot)) or 0)
        main.grow_team_gear(60)
        assert raised == [(row, slot) for row in (0, 1) for slot in range(5)]
        main.gear_wait = 1, GEAR_SLOT_IDS[2], {SMALL}
        raised.clear()
        main.grow_team_gear(60)
        assert raised == [(0, slot) for slot in range(5)] + [(1, 0), (1, 1)]

    def test_member_not_read(self, main, monkeypatch):
        monkeypatch.setattr(main, 'grow_gear_read', lambda rows: {0: ('源千代', (WORN,)), 1: ('末音', None)})
        assert main.grow_gear_wear([0, 1], 60) == {} and main.opened == []
        # Nor one whose name was not read
        monkeypatch.setattr(main, 'grow_gear_read', lambda rows: {0: ('源千代', (WORN,))})
        assert main.grow_gear_wear([0, 1], 60) == {} and main.opened == []

    @pytest.mark.parametrize('wrong, taps, presses', [
        ('asks', 1, 1), ('stays', 1, wear.WEAR_PRESSES), ('dead', wear.CELL_TAPS, 0), ('taken', 1, 0)])
    def test_not_put_on(self, main, monkeypatch, wrong, taps, presses):
        setattr(main.device, wrong, True)
        monkeypatch.setattr(main, 'gear_stock', lambda: {SMALL: 4})
        left = main.grow_gear_wear([0], 60)
        # It lies there still, for the next run, and what it takes is not spent on the gear behind it
        assert left['pieces'] == {'源千代': ['截岳力']} and left['better']
        row, slot, kept = main.gear_wait
        assert (row, slot) == (0, 4) and SMALL in kept
        names = clicks(main)
        assert (names.count('REPLACE_CELL'), names.count('REPLACE_SWAP')) == (taps, presses)
        assert 'POPUP_CONFIRM' not in names
        assert not main.gear_worn and main.raised == set() and main.opened == [0, 'left']

    def test_given_up(self, main, monkeypatch):
        # Refused in two runs in a row: its materials go on, and it is tried again by another version only
        main.device.stays = True
        monkeypatch.setattr(main, 'gear_stock', lambda: {SMALL: 4})
        main.grow_gear_wear([0], 60)
        assert main.gear_wait and [row['runs'] for row in main.gear_refused] == [1]
        wait, tapped = next_run(main)
        assert wait and 'REPLACE_SWAP' in tapped
        row, = main.gear_refused
        assert (row['who'], row['name'], row['runs']) == ('源千代', '截岳力', 2)
        wait, tapped = next_run(main)
        assert wait is None and tapped == [] and main.gear_refused == [row]
        # It is named all the same, it lies there
        assert main.grow_gear_wear([0], 60)['pieces'] == {'源千代': ['截岳力']}
        # A piece like it that somebody raised is another one
        assert main.gear_given_up(RING) and not main.gear_given_up(piece('截岳力', 1, 4))
        monkeypatch.setattr(wear, 'apc_version', lambda: '1.1')
        main.device.stays = False
        wait, tapped = next_run(main)
        assert wait is None and 'REPLACE_SWAP' in tapped and main.gear_refused == []

    @pytest.mark.parametrize('plan', [None, Plan(time=int(time.time()) - 4 * 86400)])
    def test_nothing_kept_without_a_stock(self, main, monkeypatch, plan):
        # All of it would seem to be missing, and the gear behind it never be raised
        monkeypatch.setattr(wear, 'plan_load', lambda config: plan)
        main.device.stays = True
        assert main.grow_gear_wear([0], 60)['better'] and main.gear_wait is None
        monkeypatch.setattr(wear, 'gear_choices', choices(better=False))
        monkeypatch.setattr(wear, 'next_choice', lambda wearers, loose: Choice(
            moves=(Move(0, loose[0]),), levels=(3,), outlook=Outlook(1.1, {'源千代': 1.0})))
        assert main.grow_gear_wear([0], 60)['next'] and main.gear_wait is None

    def test_page_not_opened(self, main, monkeypatch):
        # That says nothing about the piece
        monkeypatch.setattr(main, 'soul_replace_open', lambda: False)
        assert main.grow_gear_wear([0], 60)['better'] and main.gear_refused == [] and main.gear_wait

    def test_not_in_a_row(self, main):
        main.device.stays = True
        main.grow_gear_wear([0], 60)
        main.device.stays = False
        next_run(main)
        assert main.gear_refused == []

    def test_saved_for_more(self, main, monkeypatch):
        # A change that is worth nothing goes on, but the materials wait for the one behind it that is worth 10 %
        stocks = []

        def gear_choices(wearers, loose, stock, guide=True):
            stocks.append(stock)
            return [Choice(moves=(Move(0, own),), levels=(0,), outlook=Outlook(damage, {'源千代': 1.0}))
                    for own, damage in ((RING, 1.0), (weapon, 0.97)) if own in loose]

        weapon = piece('暗华缭乱')
        plan = GearPlan(pieces={1: named('暗华缭乱'), 4: named('截岳力')}, set=1)
        monkeypatch.setattr(wear, 'gear_plan', lambda name, squad, level: plan)
        monkeypatch.setattr(wear, 'gear_choices', gear_choices)
        monkeypatch.setattr(wear, 'next_choice', lambda wearers, loose: Choice(
            moves=(Move(0, weapon),), levels=(8,), outlook=Outlook(1.1, {'源千代': 1.0})))
        monkeypatch.setattr(main, 'gear_loose_read', lambda rows, wanted, look: [
            GearOffer(RING, (158, 298)), GearOffer(weapon, (271, 298))])
        monkeypatch.setattr(main, 'gear_stock', lambda: {SMALL: 4, ('common_item', 1600034): 8})
        left = main.grow_gear_wear([0], 60)
        assert main.gear_worn[0] == (RING,) and left['next']['waits'] == {'源千代': [(asdict(weapon), 8)]}
        # The choice is made without them. What the weapon does not need is free
        assert SMALL in stocks[0] and [list(stock) for stock in stocks[1:]] == [[('common_item', 1600034)]] * 2
        row, slot, kept = main.gear_wait
        assert (row, slot) == (0, 1) and SMALL in kept

    def test_slot_not_empty(self, main, monkeypatch):
        # Read as empty before, but the tab opens with a piece that can be taken off
        monkeypatch.setattr(main, 'grow_gear_read', lambda rows: {0: ('源千代', ())})
        assert main.grow_gear_wear([0], 60)['pieces'] and clicks(main) == []

    def test_not_in_the_bag(self, main, monkeypatch):
        # The page seen before says it all: 裂隙 is not there, and what follows has a lower rarity
        monkeypatch.setattr(wear, 'gear_plan', lambda *args: GearPlan(pieces={4: named('裂隙')}))
        assert main.grow_gear_wear([0], 60) == {}
        assert main.opened == []

    def test_all_or_nothing(self, main, monkeypatch):
        # 星临者 is to take what 源千代 takes off. It is refused, so she gets it back
        worn = []

        def put_on(own, old, **kwargs):
            if own == piece('激流', 9) and old == piece('朝雾蒸', 2):
                return False
            worn.append((gear_text(old), gear_text(own)))
            return True

        monkeypatch.setattr(main, 'gear_put_on', put_on)
        wearers = [wear.wearers_of([(row, name, (own,), GearPlan(), Stats(9000, 1300, 300))], [name])[0]
                   for row, name, own in ((0, '源千代', piece('激流', 9)), (2, '星临者', piece('朝雾蒸', 2)))]
        choice = Choice(moves=(Move(0, piece('彼岸之影')), Move(1, piece('激流', 9))), levels=(0, 9))
        assert main.gear_wear_choice(wearers, choice) is False
        assert worn == [('激流 +9 精良', '彼岸之影 +0 精良'), ('彼岸之影 +0 精良', '激流 +9 精良')]
        # What they wear is read again
        assert main.gear_worn == {}
        assert main.opened == [0, 'left', 2, 'left', 0, 'left']

    def test_empty_slot_last(self, main, monkeypatch):
        worn = []
        monkeypatch.setattr(main, 'gear_put_on', lambda own, old, **kwargs: worn.append(own.slot) or True)
        wearer = wear.wearers_of([(0, '源千代', (piece('激流', 9),), GearPlan(), Stats(9000, 1300, 300))], ['源千代'])
        choice = Choice(moves=(Move(0, piece('暗华缭乱')), Move(0, piece('彼岸之影'))), levels=(0, 0))
        assert main.gear_wear_choice(wearer, choice) and worn == [4, 1]
        assert main.gear_worn[0] == (piece('暗华缭乱'), piece('彼岸之影'))

    def test_name_before_the_button(self, main):
        # The name is the new one already, the button still 卸下 of the piece before: not worn yet
        main.device.late = 2
        assert main.gear_put_on(RING, WORN) and clicks(main) == ['REPLACE_CELL', 'REPLACE_SWAP']

    def test_pressed_once(self, main):
        main.device.slow = 3
        assert main.gear_put_on(RING, WORN) and clicks(main) == ['REPLACE_CELL', 'REPLACE_SWAP']

    def test_pressed_once_jp(self, main, monkeypatch, jp):  # noqa: F811
        # 入れ替え is what both buttons say in the pictures there are: a second press would take the piece off again
        device = main.device
        device.list, device.offer = frame('planner/jp_replace_equipped.webp'), frame(JP_HEAD)
        device.slow = 3
        monkeypatch.setattr(main, 'gear_title_read', lambda: ('裂隙', 0) if device.selected else ('朝雾蒸', 0))
        rift = piece('裂隙')
        monkeypatch.setattr(main, 'gear_offer_find', lambda own, worn: GearOffer(rift, (158, 298), False))
        assert main.gear_put_on(rift, WORN) and clicks(main) == ['REPLACE_CELL', 'REPLACE_SWAP'] and device.on

    def test_into_an_empty_slot(self, main):
        main.device.empty = True
        assert main.gear_put_on(RING, None) and clicks(main) == ['REPLACE_CELL', 'REPLACE_EQUIP']


class TestOutside:
    def test_who_wears_it(self):
        eight, four = piece('逐风惊岚', 8, 4), piece('逐风惊岚', 4, 4)
        hammer = piece('洪流之怒')
        assert gear_outside([eight, four, hammer], [eight, piece('激流')]) == [four, hammer]
        # The team wears one that is not in the list like that: which of them it is cannot be told
        assert gear_outside([eight, four, hammer], [piece('逐风惊岚', 6, 4)]) == [hammer]
        # Nor which of two alike
        assert gear_outside([eight, eight], [eight]) == []

    @pytest.fixture
    def main(self, main, monkeypatch):
        main.device.outsider = True
        main.gear_pages = {0: {4: main.device.render()}}
        return main

    def test_only_reported(self, main):
        # The default
        assert main.config.Grow.GearOutside == 'report'
        better = {'damage': 1.2, 'who': '源千代', 'hp': 0.95, 'pieces': ['截岳力']}
        assert main.grow_gear_wear([0], 60) == {
            'pieces': {}, 'outside': {'pieces': {'源千代': ['截岳力']}, 'better': better}}
        assert main.opened == [] and clicks(main) == []

    def test_one_in_the_bag(self, main, monkeypatch):
        # One like it is loose: that one is put on
        main.device.outsider = False
        main.gear_pages = {0: {4: main.device.list}}
        monkeypatch.setattr(main.config.Grow, 'GearOutside', 'take')
        assert main.grow_gear_wear([0], 60) == {} and clicks(main) == ['REPLACE_CELL', 'REPLACE_SWAP']

    @pytest.mark.parametrize('asks', [True, False])
    def test_taken(self, main, monkeypatch, asks):
        monkeypatch.setattr(main.config.Grow, 'GearOutside', 'take')
        monkeypatch.setattr(main, 'wear_question', lambda: True)
        main.device.asks = asks
        assert main.grow_gear_wear([0], 60) == {} and main.gear_worn[0] == (RING,)
        assert clicks(main) == ['REPLACE_CELL', 'REPLACE_SWAP'] + ['POPUP_CONFIRM'] * asks

    def test_another_question(self, main, monkeypatch):
        # The dialog of the frame asks something else
        monkeypatch.setattr(main.config.Grow, 'GearOutside', 'take')
        main.device.asks = True
        left = main.grow_gear_wear([0], 60)
        assert left['pieces'] == {} and left['outside'] == {'pieces': {'源千代': ['截岳力']}} and left['better']
        assert clicks(main) == ['REPLACE_CELL', 'REPLACE_SWAP', 'POPUP_CANCEL'] and not main.gear_worn

    def test_question(self):
        assert has_word('此装备已被其他角色穿戴,是否替换?', WEAR_QUESTION)
        assert has_word('この装備は他のキャラクターが装備中です。入れ替えますか？', WEAR_QUESTION)

    @pytest.mark.parametrize('quality', [4, 0])
    def test_two_alike(self, main, monkeypatch, quality):
        # Two of them outside the team, two members who want one: neither is taken, see gear_wear_choice()
        monkeypatch.setattr(main.config.Grow, 'GearOutside', 'take')
        monkeypatch.setattr(main, 'grow_gear_read', lambda rows: {0: ('源千代', (WORN,)), 1: ('兰香子', (WORN,))})
        alike = [GearOffer(piece('截岳力', 0, grade), (0, 0), worn=True) for grade in (4, quality)]
        monkeypatch.setattr(main, 'gear_loose_read', lambda rows, wanted, look: list(alike))
        left = main.grow_gear_wear([0, 1], 60)
        assert left['outside']['pieces'] == {'源千代': ['截岳力'], '兰香子': ['截岳力']} and left['outside']['better']
        assert 'better' not in left and clicks(main) == [] and main.opened == []

    @pytest.fixture
    def put_on(self, main, monkeypatch):
        """What gear_wear_choice() puts on, and if it may be worn by somebody. `refused`: what is not put on"""
        def gear_put_on(own, old, worn=False):
            if own in gear_put_on.refused:
                return False
            gear_put_on.seen.append((gear_text(own), worn))
            return True

        gear_put_on.seen, gear_put_on.refused = [], []
        monkeypatch.setattr(main, 'gear_put_on', gear_put_on)
        return gear_put_on

    @staticmethod
    def squad(*pieces):
        return [wear.wearers_of([(row, name, (own,), GearPlan(), Stats(9000, 1300, 300))], [name])[0]
                for row, (name, own) in enumerate(zip(('源千代', '兰香子', '星临者'), pieces))]

    def test_not_from_the_team(self, main, put_on):
        # The one 源千代 has by now looks the same as the one 兰香子 is to get
        choice = Choice(moves=(Move(0, RING), Move(1, RING)), levels=(0, 0))
        main.gear_wear_choice(self.squad(piece('激流', 9), piece('朝雾蒸', 2)), choice, [RING])
        assert put_on.seen == [('截岳力 +0 史诗', True), ('截岳力 +0 史诗', False)]

    def test_in_exchange(self, main, put_on):
        # What 源千代 took off may be with the one who lost the piece: it still goes to 兰香子
        squad = self.squad(piece('激流', 9), piece('朝雾蒸', 2))
        choice = Choice(moves=(Move(0, RING), Move(1, piece('激流', 9))), levels=(0, 9))
        assert main.gear_wear_choice(squad, choice, [RING])
        assert put_on.seen == [('截岳力 +0 史诗', True), ('激流 +9 精良', True)]
        # Not where nothing was taken from anybody
        put_on.seen.clear()
        assert main.gear_wear_choice(squad, choice)
        assert put_on.seen == [('截岳力 +0 史诗', False), ('激流 +9 精良', False)]

    def test_in_exchange_like_one_of_the_team(self, main, put_on):
        # 星临者 wears one like it already: only a loose one then
        squad = self.squad(piece('激流', 9), piece('朝雾蒸', 2), piece('激流', 9))
        choice = Choice(moves=(Move(0, RING), Move(1, piece('激流', 9))), levels=(0, 9))
        assert main.gear_wear_choice(squad, choice, [RING])
        assert put_on.seen == [('截岳力 +0 史诗', True), ('激流 +9 精良', False)]

    def test_taken_last(self, main, put_on):
        # Nobody loses a piece for a change that is refused before
        squad = self.squad(piece('激流', 9), piece('朝雾蒸', 2))
        choice = Choice(moves=(Move(0, RING), Move(1, piece('彼岸之影'))), levels=(0, 0))
        assert main.gear_wear_choice(squad, choice, [RING])
        assert put_on.seen == [('彼岸之影 +0 精良', False), ('截岳力 +0 史诗', True)]
        put_on.seen.clear()
        put_on.refused.append(piece('彼岸之影'))
        assert not main.gear_wear_choice(squad, choice, [RING]) and put_on.seen == []


class ListSim(GuardDevice):
    """手饰: two rows of worn ones, `blocks` times five rows of others, then two rows of loose ones"""
    ROW, TOP = 120, 120
    blocks = 1

    def __init__(self, clock, blocks=1):
        x1, self.y1, x2, self.y2 = REPLACE_LIST.area
        self.columns = slice(x1, x2)
        self.page = frame(JP_HAND)
        self.offset = 0

        def row(image, index):
            y = (178, 298, 417, 537)[index] - 58
            return image[y:y + self.ROW, self.columns]

        head, short = frame(JP_HEAD), frame(SHORT)
        others = [row(head, 0), row(head, 1), row(head, 2), row(short, 0), row(short, 1)]
        self.strip = np.concatenate([row(self.page, 0), row(self.page, 1), *others * blocks, row(self.page, 2),
                                     row(self.page, 3)])
        self.end = len(self.strip) - (self.y2 - self.y1)
        super().__init__(clock)

    def render(self):
        image = self.page.copy()
        image[self.y1:self.y2, self.columns] = self.strip[self.offset:self.offset + self.y2 - self.y1]
        return image

    def on_drag(self, p1, p2):
        self.offset = int(np.clip(self.offset + p1[1] - p2[1], 0, self.end))


@pytest.mark.usefixtures('jp')
class TestScrolled:
    def test_to_the_end(self, clock):
        # More drags than the click record of a device allows on a list that stands still
        main = Grow(Config('template'), device=ListSim(clock, blocks=9))
        found = main.gear_offers_find(5, [named('汹潮')], [named('青流华')])
        assert main.device.offset == main.device.end and len(main.device.drags) > 12
        assert sorted((Gear.find(offer.piece.gear).cn, offer.piece.level) for offer in found) \
            == [('汹潮', 0), ('青流华', 0), ('青流华', 8)]

    def test_no_further_than_its_rarity(self, clock):
        main = Grow(Config('template'), device=ListSim(clock))
        # 碎雪之晶 is on the first page. The next one ends with a row of a lower rarity: no more of them behind it
        found = main.gear_offers_find(5, [named('碎雪之晶')])
        assert [offer.piece.level for offer in found] == [0]
        assert len(main.device.drags) == 1 and main.device.offset < main.device.end

    def test_from_the_top_again(self, clock):
        main = Grow(Config('template'), device=ListSim(clock))
        ring = main.gear_offers_find(5, [named('汹潮')])[0].piece
        # Seen on the page in sight
        main.device.drags.clear()
        assert main.gear_offer_find(ring).piece == ring and not main.device.drags
        main.device.offset = 0
        first = main.gear_offers_find(5, [named('碎雪之晶')])[0].piece
        assert main.gear_offer_find(first).cell == (158, 298) and main.device.offset == 0
        main.device.drags.clear()
        assert main.gear_offer_find(ring).piece == ring and main.device.offset > 0
        assert main.gear_offer_find(piece('历战勇士之戒')) is None

    def test_worn(self, clock):
        # A 云霞涌 +0 with a portrait on the first page, one like it lies loose on the last: that one
        main = Grow(Config('template'), device=ListSim(clock))
        offer = main.gear_offer_find(piece('云霞涌', 0, 4), worn=True)
        assert not offer.worn and main.device.offset > 0
        # Only with a portrait
        glaze = piece('琉璃卷云', 8, 0)
        assert main.gear_offer_find(glaze) is None
        assert main.gear_offer_find(glaze, worn=True).worn and main.device.offset == 0

    def test_two_worn(self, clock):
        # Whose is whose cannot be told
        main = Grow(Config('template'), device=ListSim(clock))
        main.device.strip = np.concatenate([main.device.strip[:ListSim.ROW], main.device.strip])
        assert main.gear_offer_find(piece('琉璃卷云', 8, 0), worn=True) is None
