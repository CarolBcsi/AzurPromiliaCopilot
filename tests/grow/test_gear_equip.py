import os

import pytest
from alasio.base.image.imfile import image_load
from alasio.testing.screenshot import image

from assets.grow.gear.asset import GEAR_ONE_KEY
from assets.grow.soul.asset import SOUL_REPLACE_BACK
from module.config.config import Config
from tasks.grow.gear import GEAR_SLOTS, gear_slots_unseen
from tasks.grow.grow import Grow
from tests.sim import SimDevice

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestSlots:
    @image('grow/gear_tab.webp')
    def test_filled(self, main: Grow):
        assert gear_slots_unseen(main.device.image) == []

    @image('planner/jp_gear_tab.webp')
    def test_bright_weapon(self, main: Grow):
        assert gear_slots_unseen(main.device.image) == []

    @image('grow/gear_tab_empty.webp')
    def test_empty(self, main: Grow):
        assert gear_slots_unseen(main.device.image) == [0, 1, 2, 3, 4]

    @image('grow/gear_tab_fading.webp')
    def test_fading(self, main: Grow):
        assert gear_slots_unseen(main.device.image) == [1, 3, 4]


def frame(name):
    return image_load(os.path.join(ROOT, 'collection', name))


class GearSim(SimDevice):
    """The tab 装备, a slot opens 装备替换 with `replace` (卸下: in use, 装备: empty)"""

    def __init__(self, clock, tab, replace):
        self.frames = {'tab': frame(tab), 'replace': frame(replace)}
        self.page = 'tab'
        super().__init__(clock)

    def render(self):
        return self.frames[self.page]

    def on_click(self, button):
        if button in GEAR_SLOTS:
            self.page = 'replace'
        elif button.name == SOUL_REPLACE_BACK.name:
            self.page = 'tab'


def grow(clock, monkeypatch, tab, replace):
    main = Grow(Config('template'), device=GearSim(clock, tab, replace))
    monkeypatch.setattr(main, 'gear_tab_enter', lambda row: None)
    pressed = []
    monkeypatch.setattr(main, 'gear_one_key', pressed.append)
    return main, pressed


FULL, EMPTY = 'grow/gear_tab.webp', 'grow/gear_tab_empty.webp'
IN_USE, OFFERED = 'grow/gear_replace.webp', 'planner/soul_replace_empty.webp'


class TestGearEquip:
    @pytest.mark.parametrize('mode, tab, replace, expected', [
        ('empty', FULL, IN_USE, []),
        ('empty', EMPTY, OFFERED, [2]),
        # the tab shows no piece, 装备替换 has one to take off: a misread, the gear stays
        ('empty', EMPTY, IN_USE, []),
        # nothing in the bag for the slot: neither button
        ('empty', EMPTY, 'grow/gear_enhance.webp', []),
        ('one_key', FULL, IN_USE, [2]),
        ('keep', EMPTY, OFFERED, []),
    ])
    def test_modes(self, clock, monkeypatch, mode, tab, replace, expected):
        main, pressed = grow(clock, monkeypatch, tab, replace)
        monkeypatch.setattr(main.config.Grow, 'GearEquip', mode)
        if replace == 'grow/gear_enhance.webp':
            monkeypatch.setattr(main, 'gear_leave', lambda: setattr(main.device, 'page', 'tab'))
        main.gear_equip(2)
        assert pressed == expected
        assert main.device.page == 'tab'
        assert GEAR_ONE_KEY not in main.device.clicks

    def test_default(self):
        assert Config('template').Grow.GearEquip == 'empty'
