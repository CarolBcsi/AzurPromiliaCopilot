"""
The kibo list of 快捷编队 is told by the picture with the number of the house: the player may call a house what he likes
(12-26, a KiboSkill that tapped an open list four times and then reported that no kibo has a task left).
"""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from alasio.base.image.imfile import image_load
from alasio.ext import env
from alasio.ext.path import PathStr

import tasks.tool.team as team_module
from assets.home.labour.asset import LABOUR_FILTER_CHECK
from assets.team.asset import KIBO_PICK_CHECK, KIBO_PICK_HOUSE
from module.base.button import get_button
from module.config.config import Config
from tasks.tool.team import KIBO_NEXT, KIBO_PREV, OCR_KIBO_HOUSE, TeamSet
from tasks.tool.team_guide import Owned
from tests.jp_util import jp
from tests.sim import SimDevice


def frame(name):
    return image_load(f'{env.PROJECT_ROOT}/collection/{name}.webp')


def renamed(image, title):
    """The list with another name on its house"""
    image = image.copy()
    image[290:316, 575:722] = cv2.resize(image[292:294, 580:584], (147, 26))
    cv2.putText(image, title, (596, 308), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    return image


def team_of(image, clock):
    class Shown(SimDevice):
        def render(self):
            return image

    return TeamSet(Config('template', task='TeamSet'), device=Shown(clock))


@pytest.mark.parametrize('name, title, house', [
    ('kibo_skill/kibo_list_house10', None, 10), ('kibo_skill/kibo_list_house10', '7Home', 10),
    ('kibo_skill/kibo_list_house10', '', 10), ('kibo_skill/kibo_list_house10', '3 S', 10),
    ('kibo_skill/kibo_list_slot1_empty', 'No. 12', 2)])
def test_a_house_with_any_name(clock, name, title, house):
    image = frame(name)
    main = team_of(image if title is None else renamed(image, title), clock)
    assert main.appear(KIBO_PICK_CHECK) == (title is None)
    assert main.team_kibo_shown() and not main.team_kibo_filtered()
    assert main.team_kibo_page() == house
    assert main.team_kibo_open(1) and len(main.device.clicks) == 1


@pytest.mark.usefixtures(jp.__name__)
@pytest.mark.parametrize('name, title, filtered, house', [
    ('kibo_skill/jp_kibo_list', True, False, 1), ('team/jp_kibo_list_renamed', False, False, 1),
    # The number whose picture was read as 121 with the lines of the house behind it
    ('team/jp_kibo_list_house12', True, False, 12),
    ('team/jp_kibo_list_filtered', False, True, 1), ('team/jp_kibo_list_all_houses', False, True, 0)])
def test_houses_of_the_jp_client(clock, name, title, filtered, house):
    main = team_of(frame(name), clock)
    assert main.appear(KIBO_PICK_CHECK) == title and main.team_kibo_shown()
    assert main.team_kibo_filtered() == filtered
    assert main.team_kibo_page() == house


@pytest.mark.parametrize('name', ['team/kibo_editor_squad2', 'team/leave_preset_unset', 'kibo_skill/squad_list_top'])
def test_no_list(clock, name):
    main = team_of(frame(name), clock)
    assert main.team_kibo_shown() == main.appear(KIBO_PICK_CHECK)
    assert main.appear(KIBO_PICK_HOUSE) == main.appear(KIBO_PICK_CHECK)


def test_the_house_behind_the_number_is_not_read():
    page = frame('kibo_skill/kibo_list_house10')
    x1, y1, x2, y2 = OCR_KIBO_HOUSE.area
    seen = OCR_KIBO_HOUSE.pre_process(page[y1:y2, x1:x2])
    # the digits stand at 640-657, everything right and left of them is white
    assert seen[:, :9].min() == seen[:, 29:].min() == 255 and (seen < 60).any()


def test_the_number_has_two_digits():
    # House 12 (JP, 12-26): the scan ended there, 13 is less than 121
    assert [OCR_KIBO_HOUSE.format_result(text) for text in ('01', '12', '2O', '121', '1', '3 S', '')] == [
        1, 12, 20, 0, 0, 0, 0]


def test_a_misread_number_is_no_other_house(clock, monkeypatch):
    main = team_of(np.zeros((720, 1280, 3), np.uint8), clock)
    main.device.click_record_clear = lambda: None
    said = []
    monkeypatch.setattr(team_module, 'save_frame', lambda *args: 'log/team/kibo_house.png')
    monkeypatch.setattr(team_module.logger, 'warning', said.append)
    numbers = []
    monkeypatch.setattr(main, 'team_kibo_page', lambda: numbers.pop(0) if len(numbers) > 1 else numbers[0])

    def flip(arrow, current, *reads):
        numbers[:] = reads
        main.device.clicks.clear()
        return main.team_kibo_flip(arrow, current), len(main.device.clicks)

    assert flip(KIBO_NEXT, 11, 11, 0, 121, 17, 12) == (12, 1), 'read again'
    assert flip(KIBO_PREV, 11, 11, 12, 10) == (10, 1)
    assert flip(KIBO_NEXT, 12, 12) == (12, 3) and not said, 'the last house, the tap is lost'
    # one tap only: the next one would leave house 12 out
    for number in (121, 13, 0):
        assert flip(KIBO_NEXT, 11, number) == (0, 1) and ' 12 ' in said.pop()
    # the scan of the squads and the way to a house end there too
    monkeypatch.setattr(main, 'team_kibo_flip', lambda arrow, current: 0)
    numbers[:] = [11]
    assert not main.team_kibo_goto(20)


class FilteredList(SimDevice):
    """The list with a filter on, its popup slides in while the funnel fades already"""
    popup = 0
    chosen = True
    taps = True

    def __init__(self, clock):
        self.pages = {name: frame(f'team/jp_kibo_list_{name}') for name in ('renamed', 'filtered')}
        self.sliding = self.pages['filtered'].copy()
        self.sliding[662:698, 66:102] //= 2
        super().__init__(clock)

    def render(self):
        if self.popup:
            self.popup += 1
            return self.sliding
        return self.pages['filtered' if self.chosen else 'renamed']

    def on_click(self, button):
        if button.name == 'TEAM_KIBO_FILTER':
            self.popup = 1
        elif button.name == 'TEAM_KIBO_FILTER_RESET':
            self.chosen = False
        elif button.name == 'LABOUR_FILTER_CONFIRM':
            self.popup = 0


@pytest.fixture
def filtered(clock, monkeypatch, tmp_path):
    main = TeamSet(Config('template', task='TeamSet'), device=FilteredList(clock))
    appear = main.appear

    def seen(button, **kwargs):
        if button == LABOUR_FILTER_CHECK:
            return main.device.popup > 5
        return appear(button, **kwargs)

    def confirm(button, interval=5, **kwargs):
        assert button.name == 'LABOUR_FILTER_CONFIRM' and main.device.popup > 5
        return main.click_interval(button, interval=interval)

    monkeypatch.setattr(main, 'appear', seen)
    monkeypatch.setattr(main, 'appear_then_click', confirm)
    monkeypatch.setattr(team_module, 'save_frame', lambda *args: 'log/team/kibo_list.png')
    return main


@pytest.mark.usefixtures(jp.__name__)
def test_a_filter_is_taken_off(filtered):
    assert filtered.team_kibo_open(1) and not filtered.team_list_shut
    assert [get_button(click).name for click in filtered.device.clicks] == [
        'TEAM_KIBO_ICON_1', 'TEAM_KIBO_FILTER', 'TEAM_KIBO_FILTER_RESET', 'LABOUR_FILTER_CONFIRM']
    assert not filtered.team_kibo_filtered()


@pytest.mark.usefixtures(jp.__name__)
def test_a_filter_that_stays_is_no_list(filtered, monkeypatch):
    monkeypatch.setattr(filtered.device, 'on_click', lambda button: None)
    assert not filtered.team_kibo_open(1) and filtered.team_list_shut


def test_a_list_that_does_not_open(clock, monkeypatch):
    kept, said = [], []
    main = team_of(np.zeros((720, 1280, 3), np.uint8), clock)
    monkeypatch.setattr(team_module, 'save_frame', lambda *args: kept.append(args[1:]) or 'log/team/list.png')
    monkeypatch.setattr(team_module.logger, 'warning', said.append)
    assert not main.team_kibo_open(2) and main.team_list_shut
    assert len(main.device.clicks) == 4 and kept == [('team', 'kibo_list')]
    assert len(said) == 1 and 'log/team/list.png' in said[0]


# The squads
@pytest.fixture
def squads(monkeypatch, tmp_path):
    monkeypatch.setattr(env, 'PROJECT_ROOT', PathStr.new(str(tmp_path)))
    (tmp_path / 'config').mkdir()
    main = TeamSet.__new__(TeamSet)
    settings = SimpleNamespace(KiboMode='guide', KiboHome='skip', DryRun=False)
    main.config = SimpleNamespace(
        config_name='team_list_test', TeamSet=settings,
        cross_get=lambda task, group, name, default=None: getattr(settings, name, default))
    main.device = SimpleNamespace(screenshot=lambda: None, image=None)
    main.saved = []
    for name in ('team_land', 'team_goto', 'team_quick_open', 'team_confirm'):
        setattr(main, name, lambda *args: main.saved.append('confirm') or True)
    main.team_squad_active = lambda: 1
    main.team_squad_select = lambda index: True
    main.team_quick_close = main.ui_goto_main = lambda: None
    main.team_slots_kibo = lambda: [('菜鸡', 80), ('', 0), ('星云伊欧', 1)]
    main.said = []
    monkeypatch.setattr(team_module.logger, 'warning', main.said.append)

    def shut(slot):
        main.team_list_shut = True
        return False

    main.team_kibo_open = shut
    return main


NAMES = ('源千代', '兰香子', '星临者')


def test_a_squad_keeps_the_kibo_it_carries(squads):
    assert squads.team_kibo_assign(NAMES) == {'源千代': '菜鸡', '星临者': '星云伊欧'}
    assert len(squads.said) == 1 and '没有换' in squads.said[0]


def test_every_squad_as_it_was(squads):
    squads.team_squad_open_read = lambda index: {
        'names': list(NAMES), 'levels': {}, 'kibo': [['菜鸡', 80], ['', 0], ['', 0]]} if index == 1 else None
    assert squads.team_kibo_pass() == 0
    assert '奇波列表没有打开' in squads.said[-1]
    assert not team_module.team_file('team_list_test').load()


def test_the_combat_squad_is_chosen_again(squads, monkeypatch):
    """A list that did not open is no choice made: the next call looks for its kibo again"""
    cards = [SimpleNamespace(name=name, level=80, slot=slot) for slot, name in enumerate(NAMES, 1)]
    squads.team_read_all = lambda: cards
    monkeypatch.setattr(team_module, 'combat_squad', lambda roster, exclude=(): NAMES)
    state = {}
    assert squads.team_combat_fill(3, state) and state['combat']['kibo'] == {}

    def opened(slot):
        squads.team_list_shut = False
        return True

    squads.team_kibo_open = opened
    squads.team_kibo_scan = lambda identify_home=False, own=(): [Owned(1, 0, 0, '菜鸡', 80)]
    squads.team_kibo_choose = lambda names, pool, levels, mode, current=None: {NAMES[0]: pool[0]}
    assert squads.team_combat_fill(3, state) and state['combat']['kibo'] == {'源千代': '菜鸡', '星临者': '星云伊欧'}
