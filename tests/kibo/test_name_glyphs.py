"""
Where the glyphs of a name stand on its plate. collection/kibo/name_places.webp, without any loss: from the 1,068 plates
in the recordings of 12-22 to 12-26 the ordinary names that stand farthest off (of those read whole), and of every
species seen with a tag the ones nearest to the place of an ordinary name once the tag is covered. 170 x 64 px each with
the icon at (115, 26), six in a row.
"""
from pathlib import Path

import cv2
import numpy as np
import pytest

from tasks.explore.minigames.challenge_plates import PlateGate
from tasks.kibo.plate import KiboPlate
from tasks.kibo.shiny import NAME_MIDDLE, NAME_OFF_GLYPHS, _name_line, name_glyphs, plate_icon, plate_reading

NAMES = PlateGate(None, species=[], label='test').known
WIDE, HIGH, ICON, EACH = 170, 64, (115, 26), 6
# Name, size of the plate, and if it was found by its icon
ORDINARY = [
    ('浮云', 0.98, True), ('哈加', 1.49, True), ('苗鸡', 1.29, True), ('苗鸡', 0.98, True), ('浮云', 0.98, True),
    ('浮云', 1.12, True), ('松野鹿', 1.48, True), ('布鲁达', 0.98, True), ('猪古力', 1.49, False),
    ('松野鹿', 1.12, True), ('库库尔', 1.12, False), ('松野鹿', 1.29, True), ('星云伊欧', 1.12, True),
    ('小黑小白', 1.12, True), ('炎灼角羊', 0.98, False), ('库库尔克', 0.98, False), ('库库尔克', 1.12, False),
    ('库库尔克', 1.12, False),
]
TAGGED = [
    ('蓝羽西格尼', 1.12, False), ('蓝羽西格尼', 0.98, True), ('蓝羽西格尼', 1.12, False), ('浮云', 1.49, True),
    ('浮云', 1.12, True), ('浮云', 1.29, True), ('黑白无安', 0.98, False), ('黑白无安', 1.12, False),
    ('黑白无安', 0.98, False), ('尾火羊', 0.98, True), ('尾火羊', 0.98, True), ('松野鹿', 0.98, True),
    ('松野鹿', 1.12, True), ('松野鹿', 1.29, True), ('苗鸡', 1.29, True), ('苗鸡', 1.48, True), ('苗鸡', 1.29, True),
]


@pytest.fixture(scope='module')
def plates():
    path = Path(__file__).parents[2] / 'collection' / 'kibo' / 'name_places.webp'
    sheet = cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)
    found = []
    for number, (name, scale, proven) in enumerate(ORDINARY + TAGGED):
        # Each on a picture of its own, nothing of the next one beside it
        x, y = number % EACH * WIDE, number // EACH * HIGH
        image = np.zeros((720, 1280, 3), np.uint8)
        image[300:300 + HIGH, 500:500 + WIDE] = sheet[y:y + HIGH, x:x + WIDE]
        found.append((image, KiboPlate((500 + ICON[0], 300 + ICON[1]), 1., scale, level=not proven), name))
    return found[:len(ORDINARY)], found[len(ORDINARY):]


def covered(image, plate, name, flowers=False):
    """
    The plate with its tag hidden by something of the colour behind it, or by that and flowers, whose white strokes are
    taken for a part of the line
    """
    x, y = plate.icon
    first = NAME_MIDDLE[bool(plate_icon(image, plate))] - (len(name) + 2) * 3.75
    left, right = (int(round(x + (first + off) * plate.scale)) for off in (-3, 15))
    rows = slice(y + int(4 * plate.scale), y + int(20 * plate.scale))
    hidden = image.copy()
    hidden[rows, left:right] = np.median(image[rows, left:right].reshape(-1, 3), axis=0)
    for number, off in enumerate(range(-62, -28, 4) if flowers else ()):
        at = [(int(round(x + (off + dx) * plate.scale)), int(round(y + dy * plate.scale)))
              for dx, dy in ((0, 8 + number % 3), (3, 14 - number % 2))]
        cv2.line(hidden, *at, (225, 232, 240), max(int(round(plate.scale)), 1), cv2.LINE_AA)
    return hidden


def glyphs_off(image, plate, name):
    box, _, _, _, middle = _name_line(image, plate)
    return name_glyphs(image, plate, box, name, middle)[0]


@pytest.mark.parametrize('size', ['two', 'more'])
def test_a_hidden_tag_is_beyond_every_error(plates, size):
    """The limit and the largest error on an ordinary plate together do not reach the name of a tagged one"""
    ordinary, tagged = ([one for one in some if (len(one[2]) == 2) == (size == 'two')] for some in plates)
    assert len(ordinary) >= 6 and len(tagged) >= 3
    error = max(-NAME_OFF_GLYPHS[0], *(abs(glyphs_off(*one)) for one in ordinary))
    nearest = min(glyphs_off(covered(image, plate, name, flowers), plate, name)
                  for image, plate, name in tagged for flowers in (False, True))
    assert nearest >= NAME_OFF_GLYPHS[1] + error


def test_no_name_with_a_hidden_tag_is_ordinary(plates, monkeypatch):
    monkeypatch.setattr('tasks.kibo.shiny.plate_word', lambda image, plate: '')
    for image, plate, name in plates[1]:
        for shown in (image, covered(image, plate, name), covered(image, plate, name, flowers=True)):
            assert not plate_reading(shown, plate, NAMES)[0], name
    assert all(plate_reading(image, plate, NAMES)[0] in (0, NAMES[name]) for image, plate, name in plates[0])
