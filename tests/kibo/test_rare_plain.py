"""
plate_rare(): a 珍迹 kibo is hit only if nothing says 异色 / 闪光 / 星彩 about it. No tagged one was ever recorded, so
the species on recorded plates of tagged kibo is taken for a 珍迹 one here, its tag shown, half hidden and hidden.
"""
import cv2
import numpy as np
import pytest

from tasks.kibo import shiny
from tasks.kibo.keywords import KiboSpecies
from tasks.kibo.shiny import NAME_GLYPH, NAME_GLYPH_JP, _name_line, plate_rare
from tests.kibo.test_name_glyphs import plates  # noqa: F401
from tests.kibo.test_plate_species import NAMES, flowers, jp, plate  # noqa: F401

# Plates of the JP sheet: plain ones, and 星彩のキャバード
JP_PLAIN = [(230, 120), (450, 120), (670, 120), (890, 120), (1110, 120), (450, 260)]
JP_TAGGED = [(890, 260), (1110, 260)]


@pytest.fixture(autouse=True)
def nothing_above(monkeypatch):
    """The names alone"""
    monkeypatch.setattr(shiny, 'plate_word', lambda image, plate: '')


def as_rare(monkeypatch, *ids):
    monkeypatch.setattr(shiny, 'RARE_SPECIES', frozenset(ids))


def without(image, found, first, last):
    """The line of the name with the colour behind it from `first` to `last`, px from the icon on a normal plate"""
    x, y = found.icon
    rows = slice(y + int(4 * found.scale), y + int(20 * found.scale))
    left, right = (int(round(x + off * found.scale)) for off in (first, last))
    hidden = image.copy()
    hidden[rows, left:right] = np.median(image[rows, left:right].reshape(-1, 3), axis=0)
    return hidden


def test_cn_tag(plates, monkeypatch):  # noqa: F811
    for image, found, name in plates[1]:
        as_rare(monkeypatch, NAMES[name])
        assert plate_rare(image, found)[1], name
        *_, middle = _name_line(image, found)
        first = middle - (len(name) + 2) * NAME_GLYPH / 2
        for share in (.5, 1., 1.5, 2.):
            hidden = without(image, found, first - 3, first + share * NAME_GLYPH)
            assert plate_rare(hidden, found)[1], (name, share)
            assert plate_rare(flowers(hidden, found, (-62, -44)), found)[1], (name, share)


def test_cn_plain(plates, monkeypatch):  # noqa: F811
    image, found, name = next(one for one in plates[0] if one[2] == '星云伊欧')
    assert plate_rare(image, found) == (name, '')
    monkeypatch.setattr(shiny, 'plate_word', lambda image, plate: 'word')
    assert plate_rare(image, found) == (name, 'word')
    monkeypatch.setattr(shiny, 'plate_word', lambda image, plate: 'special')
    assert plate_rare(image, found) == (name, 'special')
    # Any other species is none
    image, found, name = plates[0][0]
    assert plate_rare(image, found) == (name, 'other')


@pytest.mark.parametrize('at', JP_TAGGED)
def test_jp_tag(jp, monkeypatch, at):  # noqa: F811
    species = next(i for i, kibo in KiboSpecies.instances.items() if kibo.jp == 'キャバード')
    as_rare(monkeypatch, species)
    found = plate(jp, *at)
    first = -14.9 - 8 * NAME_GLYPH_JP / 2
    for share in (0, .5, 1., 1.5, 2., 2.5, 3.):
        shown = without(jp, found, first - 3, first + share * NAME_GLYPH_JP) if share else jp
        assert plate_rare(shown, found)[1], share


@pytest.mark.parametrize('at', JP_PLAIN)
@pytest.mark.parametrize('dot', [0, 3, 6])
def test_jp_tag_that_does_not_show(jp, monkeypatch, at, dot):  # noqa: F811
    """The same plate plain, and with its name moved by the half of a tag, a light on the leaf where the icon is"""
    found = plate(jp, *at)
    as_rare(monkeypatch, *KiboSpecies.instances)
    assert not plate_rare(jp, found)[1]
    x, y = found.icon
    line = slice(y + int(9 * found.scale), y + int(20 * found.scale))
    move = int(round(1.5 * NAME_GLYPH_JP * found.scale))
    shifted = jp.copy()
    shifted[line, x - 100 + move:x + 60] = jp[line, x - 100:x + 60 - move]
    if dot:
        cv2.circle(shifted, found.icon, int(round(dot * found.scale)), (240, 240, 240), -1)
    assert plate_rare(shifted, found)[1]
