"""
The species a plate surely names. collection/kibo/plate_names.webp: plates cut out of frames of 12-23, of a camp of
木兜兜 and of a 星彩松野鹿 with plain ones around it.
"""
from pathlib import Path

import cv2
import pytest

from tasks.explore.minigames.challenge_plates import PlateGate
from tasks.kibo.plate import KiboPlate, guard_plates
from tasks.kibo.shiny import plate_species

NAMES = PlateGate(None, species=[], label='test').every


@pytest.fixture(scope='module')
def image():
    path = Path(__file__).parents[2] / 'collection' / 'kibo' / 'plate_names.webp'
    return cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)


def plate(image, x, y):
    plates = guard_plates(image, area=(x - 130, y - 40, x + 70, y + 50))
    return plates[0] if plates else KiboPlate((x, y), 1., level=True)


@pytest.mark.parametrize('at, species', [
    # Without the icon of a species that was caught, 500518 with the blue box of an elite
    ((230, 120), 500516), ((450, 120), 500516), ((670, 120), 500518), ((890, 120), 500518),
    # Half behind a flower
    ((230, 260), 0),
    # With the icon
    ((450, 260), 500208), ((670, 260), 500208),
    # 星彩松野鹿
    ((890, 260), 0), ((1110, 260), 0), ((230, 400), 0),
])
def test_plates(image, at, species):
    assert plate_species(image, plate(image, *at), NAMES) == species


@pytest.mark.parametrize('at', [(230, 120), (450, 260)])
def test_a_tag_that_does_not_show(image, at):
    """The name shifted by the half of a tag of two glyphs, as if a leaf hid the tag"""
    found = plate(image, *at)
    x, y = at
    shifted = image.copy()
    line = slice(y + int(5 * found.scale), y + int(20 * found.scale))
    move = int(round(7.5 * found.scale))
    shifted[line, x - 100 + move:x + 60] = image[line, x - 100:x + 60 - move]
    assert plate_species(shifted, found, NAMES) == 0


def test_a_name_of_another_colour(image):
    """As the level and the name on the big map: gold"""
    found = plate(image, 230, 120)
    gold = image.copy()
    gold[125:145, 150:250, 2] = gold[125:145, 150:250, 2] // 2
    assert plate_species(gold, found, NAMES) == 0


def test_the_word_special_on_screen(image, monkeypatch):
    gate = PlateGate(None, species=[500516], label='test')
    found = plate(image, 230, 120)
    # The row of the 木兜兜 alone, and with the 星彩松野鹿 on the same screen
    camp = image.copy()
    camp[200:] = 0
    assert gate.is_own(camp, found) and not gate.is_own(image, found)
    monkeypatch.setattr('tasks.explore.minigames.challenge_plates.special_plates', lambda image: ['SPECIAL'])
    assert not gate.is_own(camp.copy(), found)


def test_jp_names():
    gate = PlateGate(None, species=[500516, 500024], label='test')
    assert gate.names == {'ウッダ': 500516, '木兜兜': 500516, 'キャバード': 500024, '菜鸡': 500024}
    assert gate.every['菜鸡'] == 500024 and gate.every['フォーリー'] == 500518
