"""T24: a question mark with its mound is given to one hole or to none; a decoy sapling is never a mole."""
import math

import numpy as np
import pytest

from assets.explore.mole.asset import MG_MOLE_MOUND, MG_MOLE_QUESTION
from module.base.button import get_button
from tasks.explore.minigames import mole_sight as sight

# PL12055 05:16, standing at (-215.59, -573.70) with the camera at 1.3 deg: (metres, degrees) of the six holes
AFTER = [('D', 10.41, -6.1), ('E', 7.50, 4.7), ('F', 6.33, 52.2),
         ('G', 4.52, 15.7), ('H', 4.86, -24.3), ('I', 9.02, 22.6)]
# Before the 2.2 m step, at (-214.85, -575.75) with the camera at 359.1 deg
BEFORE = [('D', 12.52, -6.5), ('E', 9.51, 1.1), ('F', 7.27, 37.7),
          ('G', 6.40, 6.1), ('H', 7.03, -21.1), ('I', 10.70, 16.7)]


def _holes(polar, here=(0., 0.), camera=0., height=0.):
    """Catalogue-like holes at (metres, degrees right of the camera) from `here`, keyed by name."""
    out = {}
    for name, dist, angle in polar:
        a = math.radians(camera + angle)
        out[(here[0] + dist * math.sin(a), here[1] + dist * math.cos(a), height)] = name
    return out


def _night(*questions, leaves=False):
    """Dark ground with the recorded night question glyph centred at each (x, y)."""
    image = np.full((720, 1280, 3), (40, 48, 52), np.uint8)
    glyph = get_button(MG_MOLE_QUESTION).templates[0].image
    if leaves:
        # The same shape in the dark green of PL12056's leaves
        glyph = (glyph.astype(np.float32) * (.33, .55, .45)).astype(np.uint8)
    h, w = glyph.shape[:2]
    for x, y in questions:
        image[y - h // 2:y - h // 2 + h, x - w // 2:x - w // 2 + w] = glyph
    return image


def _read(image, polar, floor=None, height=0.):
    """Names of the holes read, each with the place of its question mark to a pixel."""
    holes = _holes(polar, height=height)
    return [(holes[hole], pytest.approx(q, abs=1.)) for _, hole, q in
            sight.visible_moles(image, (0., 0.), 0., list(holes), floor)]


def test_measured_projection_of_the_recorded_holes():
    # 66 px off its projection at 4.86 m, 24 deg off the axis: the old 65 px limit turned the left one away
    assert abs(483 - sight.project_x(4.86, -24.3)) == pytest.approx(66, abs=1.5)
    assert sight.mound_y(4.86) == pytest.approx(380, abs=2) and sight.mound_y(7.03) == pytest.approx(346, abs=8)
    # 1 m up at 4.86 m: 106 px higher on the screen
    assert sight.mound_y(4.86, 1.) == pytest.approx(sight.mound_y(4.86) - 940. / 8.86)


def test_question_over_the_left_near_hole():
    # 05:16 frame 100: the question at (504, 332) over the mound at (483, 380)
    assert _read(_night((504, 332)), AFTER) == [('H', (504, 332))]
    assert _read(_night((796, 338)), AFTER) == [('G', (796, 338))]
    # Before the step: the question over the left hole at 7 m
    assert _read(_night((441, 299)), BEFORE) == [('H', (441, 299))]


def test_two_moles_nearest_first():
    assert [name for name, _ in _read(_night((504, 332), (796, 338)), AFTER)] == ['G', 'H']


def test_far_hole_on_the_same_bearing_is_told_apart_by_its_ground_depth():
    # D 9.6 m away on nearly the bearing of the left hole: its mounds stand 46 rows higher
    holes = [('D', 9.6, -6.1), ('H', 4.86, -24.3)]
    assert sight.mound_y(4.86) - sight.mound_y(9.6) > 45
    assert _read(_night((504, 332)), holes[:1]) == []
    x, y = round(sight.project_x(9.6, -6.1)) + 24, round(sight.mound_y(9.6)) - 48
    assert _read(_night((x, y)), holes) == [('D', (x, y))]


def test_a_hole_above_the_floor_shows_higher():
    assert _read(_night((504, 332 - 106)), AFTER, floor=0., height=1.) == [('H', (504, 226))]
    assert _read(_night((504, 332)), AFTER, floor=0., height=1.) == []


def test_question_behind_the_character_or_off_its_hole_is_nobodys():
    # This question would float over a hole straight ahead, on the character's head
    assert sight.behind_player(660, 334)
    assert _read(_night((660, 334)), [('X', 4.8, 1.), ('Y', 3.0, 2.)]) == []
    assert _read(_night((504, 290)), AFTER) == []
    assert _read(_night((504, 332)), [('E', 7.50, 4.7)]) == []


def test_two_holes_explaining_one_question_equally_give_none():
    assert _read(_night((494, 332)), [('A', 4.8, -24.), ('B', 5.0, -22.)]) == []


def test_a_green_shape_is_no_question():
    """PL12056 19:15: dark leaves matched the shape of the glyph at .8 on one spot for 30 s."""
    assert sight.visible_moles(_night((504, 332), leaves=True), (0., 0.), 0., list(_holes(AFTER))) == []
    assert _read(_night((504, 332)), AFTER) == [('H', (504, 332))]


def test_no_question_no_mole():
    """A decoy sapling with its red bud, a mound and a yellow flower, without the question glyph."""
    image = _night()
    image[305:320, 470:490] = (215, 72, 39)
    image[320:360, 455:505] = (73, 162, 63)
    image[319:382, 450:521] = get_button(MG_MOLE_MOUND).templates[0].image
    image[280:300, 790:806] = (245, 196, 74)
    assert _read(image, AFTER) == []
    assert sight.visible_mole(image, (0., 0.), 0., list(_holes(AFTER))) is None
    assert sight.visible_moles(None, (0., 0.), 0., list(_holes(AFTER))) == []


def test_target_counts_on_its_second_sighting_at_the_same_hole():
    seen = sight.Sightings()
    assert seen.observe(('H', (504, 332))) is None
    assert seen.observe(('H', (506, 336))) == 'H'
    # Nothing in between, another hole, or a jump starts over
    assert seen.observe(None) is None
    assert seen.observe(('H', (504, 332))) is None
    assert seen.observe(('G', (796, 338))) is None
    assert seen.observe(('G', (796 + 20, 338))) is None
    assert seen.observe(('G', (796 + 22, 339))) == 'G'
    seen.clear()
    assert seen.observe(('G', (796 + 22, 339))) is None


