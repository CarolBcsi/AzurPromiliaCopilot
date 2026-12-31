"""
A special kibo right beside her with its plate under the sprint button (12-23 17:46, a 星彩松野鹿): no look reads it,
and only the colours of the word above it tell. No picture of it is in collection/, here the glow is painted.
"""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from tasks.combat import field
from tasks.combat.field import FieldCombat
from tasks.kibo import shiny
from tasks.kibo.plate_view import OPEN_X, is_plate_covered, plate_turn
from tasks.kibo.shiny import plate_word, sprint_plates
from tests.kibo.test_farm import BARE, GONE, PLAIN, Hunt
from tests.kibo.test_hunt_uncover import Uncover

WORLD = ['base/world_day', 'base/world_night', 'kibo/plate_world_day', 'kibo/plate_world_pink',
         'kibo/special_plate_far']


def world(name='kibo/plate_world_day'):
    return cv2.cvtColor(cv2.imread(f'collection/{name}.webp'), cv2.COLOR_BGR2RGB)


def glow(image, x, y):
    """The glow of a word 140 px wide, half through"""
    image = image.copy()
    for left, colour in ((x - 70, (30, 200, 170)), (x + 10, (200, 70, 230))):
        area = image[max(y - 18, 0):y + 18, left:left + 60]
        area[:] = (area * .3 + np.array(colour) * .7).astype(np.uint8)
    return image


@pytest.mark.parametrize('x, y', [(1062, 645), (1160, 668)])
def test_its_place(x, y):
    plate, = sprint_plates(glow(world(), x, y))
    assert plate.icon == pytest.approx((x + 60, y + 43), abs=45)
    # Never one that is read, and there is a turn to it
    assert is_plate_covered(plate.icon, plate.scale) and plate_word(world(), plate) == 'word'
    assert 90 < plate_turn(plate.icon[0], plate.scale, OPEN_X) < 180


@pytest.mark.parametrize('name', WORLD)
def test_nothing_there(name):
    assert sprint_plates(world(name)) == []


@pytest.mark.parametrize('x, y', [(1026, 525), (900, 585), (1070, 402)])
def test_the_other_buttons_are_not_covered(x, y):
    """A known limit: the attack button, a skill, the dodge button"""
    assert sprint_plates(glow(world(), x, y)) == []


@pytest.mark.parametrize('starting', [True, False])
def test_only_before_a_fight(monkeypatch, starting):
    main = FieldCombat.__new__(FieldCombat)
    main.device, main._field_starting = SimpleNamespace(image=glow(world(), 1062, 645)), starting
    monkeypatch.setattr(main, 'field_plates_shown', lambda starting: [])
    assert len(main.field_kibo_plates()) == starting


@pytest.mark.parametrize('covered, why', [(True, 'word'), (False, '')])
def test_the_picture_of_the_first_hit(monkeypatch, covered, why):
    main = FieldCombat.__new__(FieldCombat)
    image = glow(world(), 1062, 645) if covered else world()
    main.device = SimpleNamespace(image=image, frame_time=0., screenshot=lambda: None)
    monkeypatch.setattr(field, 'guard_plates', lambda image, area: [])
    monkeypatch.setattr(field, 'guard_levels', lambda image, area, known: [])
    main.field_special_now = lambda: False
    assert main.field_start_held() == why


def hunt_with(monkeypatch, shown, looks, after=(), words=()):
    """`shown`: (hunt) to whether the glow is on this look"""
    hunt = Uncover(monkeypatch, [], list(after), looks=looks, words=words)
    monkeypatch.setattr(shiny, 'sprint_plates', lambda image: [replaced()] if shown(hunt) else [])
    return hunt


def replaced():
    return shiny.KiboPlate((1121, 688), 0., scale=shiny.SPRINT_SIZE, level=True, name='')


@pytest.mark.parametrize('after, words, result', [
    # The special one is in the picture then
    ([([Hunt.PLATE], [])], {Hunt.PLATE.icon: ('special', 0.)}, 'missed'),
    # Violet flowers: a card and no strike. Neither does she turn again
    ([PLAIN], {}, 'unsure'), ([GONE], {}, 'unsure')])
def test_the_hunt_turns_to_it_once(monkeypatch, after, words, result):
    hunt = hunt_with(monkeypatch, lambda hunt: 'turn' not in hunt.done, [PLAIN], after)
    # Before the turn the plate beside it is plain
    word = hunt.word
    for module in ('shiny', 'kibo'):
        monkeypatch.setattr(f'tasks.kibo.{module}.plate_word', lambda image, plate: (
            'word' if plate.icon[1] > 600 else words.get(plate.icon, ('',))[0] if 'turn' in hunt.done else
            word(image, plate)))
    assert hunt.kill() == result and hunt.done == ['turn']


def test_still_there_after_the_turn(monkeypatch):
    hunt = hunt_with(monkeypatch, lambda hunt: True, [PLAIN], [PLAIN])
    assert hunt.kill() == 'unsure' and hunt.done == ['turn']


def test_in_the_hunt_up_to_the_first_strike(monkeypatch):
    # It comes after the lock-on: nothing is struck
    hunt = hunt_with(monkeypatch, lambda hunt: 'lock' in hunt.done, [PLAIN])
    assert hunt.kill() == 'unsure' and hunt.done == ['scan', 'lock']
    # The colours of her own strikes stop nothing
    hunt = hunt_with(monkeypatch, lambda hunt: 'strike' in hunt.done, [PLAIN] * 9 + [BARE] * 3 + [GONE] * 6)
    assert hunt.kill() == 'killed' and hunt.done.count('strike') > 1
