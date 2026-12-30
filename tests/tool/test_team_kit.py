"""
The kibo of the combat preset. 12-30 14:47: a visit to a scarecrow put 叶冠驼 Lv9 / 9 / 1 in the place of three Lv.90
kibo and read all 20 houses for it, 4 minutes 12 seconds.
"""
from types import SimpleNamespace

import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env

import tasks.tool.team as team_module
from tasks.tool.team import KIT_DAYS, TeamSet, kit_key
from tasks.tool.team_guide import Owned

TRIO = ('源千代', '兰香子', '星临者')
SECOND = ('末音', '涂山小玉', '莉莉')
LEVELS = {**dict.fromkeys(TRIO, 90), **dict.fromkeys(SECOND, 70)}
# What the houses held then
HOUSES = [
    Owned(1, 0, 9, '蓬尾狐', 90), Owned(5, 0, 4, '影蝠', 80), Owned(5, 2, 3, '星云伊欧', 90),
    Owned(3, 1, 7, '星云伊欧', 45), Owned(6, 1, 3, '乐乐蛙', 80), Owned(9, 1, 6, '竖耳蝠', 80),
    Owned(10, 1, 6, '小黑小白', 90), Owned(15, 0, 4, '叶冠驼', 9), Owned(15, 0, 5, '叶冠驼', 9),
    Owned(16, 2, 5, '叶冠驼', 1), Owned(2, 1, 6, '音霸蛙', 70), Owned(4, 1, 8, '森彩灵蝶', 70),
]
BEST = {('蓬尾狐', 90), ('星云伊欧', 90), ('小黑小白', 90)}


@pytest.fixture
def squads(monkeypatch):
    """快捷编队 of the combat preset: the kibo in the houses, the ones on the slots, what was read and tapped"""
    tool = TeamSet.__new__(TeamSet)
    settings = {'KiboMode': 'guide', 'KiboHome': 'skip', 'Exclude': ''}
    tool.config = SimpleNamespace(
        config_name='test', cross_get=lambda task, group, name, default=None: settings.get(name, default))
    tool.device = SimpleNamespace(screenshot=lambda: None, image=None, click=lambda button: tool.tap(button))
    tool.houses = list(HOUSES)
    tool.members, tool.slots = list(TRIO), [('叶冠驼', 9), ('叶冠驼', 9), ('叶冠驼', 1)]
    tool.scans = tool.taps = 0
    for name in ('team_squad_select', 'team_confirm', 'team_toggle_names'):
        setattr(tool, name, lambda *args: True)
    for name in ('team_quick_close', 'team_settle', 'team_keep_frame'):
        setattr(tool, name, lambda *args: None)
    tool.team_quick_open = lambda: True
    tool.team_read_all = lambda: [
        SimpleNamespace(name=n, level=lv, slot=tool.members.index(n) + 1 if n in tool.members else 0)
        for n, lv in LEVELS.items()]

    def fill(names):
        tool.members = list(names)
        return True

    def scan(identify_home=False, own=()):
        tool.scans += 1
        return list(tool.houses)

    def opened(slot):
        tool.slot = slot
        tool.team_list_shut = False
        return True

    def goto(house):
        tool.house = house
        return True

    def tap(button):
        if button.name.startswith('TEAM_KIBO_') and button is not team_module.KIBO_CARD_CLOSE:
            tool.taps += 1
            kibo = next(k for k in tool.houses if k.house == tool.house and
                        team_module.team_picker.cell_xy(k.row, k.col)[0] - 35 == button.area[0] and
                        team_module.team_picker.cell_xy(k.row, k.col)[1] - 55 == button.area[1])
            tool.slots[tool.slot - 1] = (kibo.name, kibo.level)

    tool.team_fill, tool.team_kibo_scan = fill, scan
    tool.team_kibo_open, tool.team_kibo_goto, tool.tap = opened, goto, tap
    tool.team_slots_kibo = lambda: list(tool.slots)
    tool.team_kibo_there = lambda kibo, own=(): any(
        k.key == (tool.house, kibo.row, kibo.col) and k.name == kibo.name for k in tool.houses)
    monkeypatch.setattr(team_module, 'marks_drop', lambda *args: None)
    monkeypatch.setattr(team_module.team_picker, 'slot_window', lambda image, slot: np.zeros((2, 2)))
    monkeypatch.setattr(team_module.team_picker, 'slot_shows',
                        lambda image, slot, name: tool.slots[slot - 1][0] == name)
    return tool


def test_the_kibo_put_on_for_the_scarecrow_go_and_the_strongest_come(squads):
    """The team file of 12-30 14:51. The main squad has the three Lv.90 too, one kibo serves in several presets"""
    state = {'kibo': {'4': {'源千代': '星云伊欧', '兰香子': '蓬尾狐', '星临者': '小黑小白'}},
             'combat': {'names': list(TRIO), 'kibo': dict.fromkeys(TRIO, '叶冠驼'), 'slot': 3,
                        'prefer': ['叶冠驼', '钻山蜥', '水岩卫', '水岩灵']}}
    assert squads.team_combat_fill(3, state)
    assert set(squads.slots) == BEST and squads.scans == 1
    assert 'prefer' not in state['combat'] and set(state['combat']['kibo']) == set(TRIO)
    # and they stay: nothing is read or put on the next time
    assert squads.team_combat_fill(3, state)
    assert (squads.scans, squads.taps) == (1, 3)


def changed_and_back(squads, state):
    """The combat preset is the second team of 日渡尘影 for a stage, then the strongest trio again"""
    squads.slots = [('', 0)] * 3
    assert squads.team_combat_fill(3, state)
    first = dict(zip(squads.members, squads.slots))
    assert squads.team_combat_fill(3, state, exclude=TRIO, taken=list(first.values()))
    assert set(squads.members) == set(SECOND) and squads.scans == 2
    # The first team fights beside it: none of its kibo
    assert not set(squads.slots) & set(first.values())
    return first


def test_a_trio_that_comes_back_gets_its_kibo_without_a_look_at_every_house(squads):
    state = {}
    first = changed_and_back(squads, state)
    second = list(squads.slots)
    assert squads.team_combat_fill(3, state)
    assert dict(zip(squads.members, squads.slots)) == first and squads.scans == 2
    assert squads.team_combat_fill(3, state, exclude=TRIO, taken=list(first.values()))
    assert squads.slots == second and squads.scans == 2


def test_a_member_missing_from_the_preset_is_no_reason_to_read_the_houses(squads):
    """12-25 00:38: squad 3 held two of its three, all houses were read for 8 minutes"""
    state = {}
    squads.slots = [('', 0)] * 3
    assert squads.team_combat_fill(3, state) and squads.scans == 1
    before = dict(zip(squads.members, squads.slots))
    squads.members, squads.slots[2] = squads.members[:2], ('', 0)
    assert squads.team_combat_fill(3, state)
    assert dict(zip(squads.members, squads.slots)) == before and squads.scans == 1


@pytest.mark.parametrize('change', ['moved', 'weaker', 'old', 'taken'])
def test_kibo_that_are_not_where_they_were_are_chosen_again(squads, change):
    state = {}
    first = changed_and_back(squads, state)
    place = next(i for i, k in enumerate(squads.houses) if (k.name, k.level) == ('星云伊欧', 90))
    taken = ()
    if change == 'moved':
        squads.houses[place] = Owned(7, 0, 0, '星云伊欧', 90)
    elif change == 'weaker':
        # Another one of its kind in its place
        squads.houses[place] = Owned(5, 2, 3, '星云伊欧', 12)
    elif change == 'old':
        state['combat']['kits'][kit_key(TRIO)]['time'] -= (KIT_DAYS + 1) * 86400
    else:
        taken = [('星云伊欧', 90)]
    assert squads.team_combat_fill(3, state, taken=taken)
    assert squads.scans == 3
    if change in ('moved', 'old'):
        assert set(squads.slots) == set(first.values())
    else:
        assert ('星云伊欧', 90) not in squads.slots and ('星云伊欧', 12) not in squads.slots
    # What was chosen now is remembered
    assert {n: tuple(k[:2]) for n, k in state['combat']['kits'][kit_key(TRIO)]['kibo'].items()} == dict(
        zip(squads.members, squads.slots))


def test_the_houses_are_read_once_for_all_squads(squads):
    houses = []
    for names in (TRIO, SECOND):
        squads.members, squads.slots = list(names), [('', 0)] * 3
        kibo = squads.team_kibo_assign(names, levels=LEVELS, found=houses)
        assert set(kibo) == set(names) and all(name for name, _ in squads.slots)
    assert squads.scans == 1


def test_a_place_is_looked_at_before_the_tap():
    tool = TeamSet.__new__(TeamSet)
    tool.device = SimpleNamespace(image=image_load(f'{env.PROJECT_ROOT}/collection/team/kibo_picker_names.webp'))
    own = [('影蝠', 80), ('嗔怨坊', 56), ('暗夜守望者', 80)]
    assert tool.team_kibo_there(Owned(5, 2, 3, '星云伊欧', 45), own)
    assert tool.team_kibo_there(Owned(5, 0, 3, '夜蝠', 32), own)
    assert not tool.team_kibo_there(Owned(5, 0, 3, '影蝠', 80), own)
    # One the squad carries, lit in its list
    assert tool.team_kibo_there(Owned(5, 0, 4, '影蝠', 80), own)
    assert not tool.team_kibo_there(Owned(5, 0, 4, '竖耳蝠', 80), own)
