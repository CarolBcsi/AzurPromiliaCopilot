"""T24: a question mark with its mound is given to one hole or to none; a decoy sapling is never a mole."""
import math

import cv2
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


def _night(*questions, leaves=False, scale=1.):
    """Dark ground with the recorded night question glyph centred at each (x, y)."""
    image = np.full((720, 1280, 3), (40, 48, 52), np.uint8)
    glyph = get_button(MG_MOLE_QUESTION).templates[0].image
    if scale != 1.:
        glyph = cv2.resize(glyph, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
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
    return [(holes[hole], pytest.approx(q, abs=1.)) for _, hole, q, _ in
            sight.visible_moles(image, (0., 0.), 0., list(holes), floor)]


def test_measured_projection_of_the_recorded_holes():
    # 05:16 frame 100, the left mole at 4.86 m 24 deg off the axis stood at column 483: 13 px from the projection
    # (66 px with the 940 px focal length before). 09:14 frame 48: column 483 at 5.3 m, 29 deg off the axis.
    assert sight.project_x(4.86, -24.3) == pytest.approx(467, abs=2)
    assert sight.project_x(5.3, -29.) == pytest.approx(423, abs=3)
    assert sight.mound_y(4.86) == pytest.approx(380, abs=2) and sight.mound_y(7.03) == pytest.approx(346, abs=8)
    # 1 m up at 4.86 m: 82 px higher on the screen
    assert sight.mound_y(4.86, 1.) == pytest.approx(sight.mound_y(4.86) - 730. / 8.86)


@pytest.mark.parametrize('dist, angle', [(4.86, -24.3), (2., 30.), (9., 5.), (1.5, -20.)])
def test_screen_column_gives_back_the_angle(dist, angle):
    assert sight.screen_angle(sight.project_x(dist, angle), dist) == pytest.approx(angle, abs=.01)


def test_question_over_the_left_near_hole():
    # 05:16 frame 100: the question at (504, 332) over the mound at (483, 380)
    assert _read(_night((504, 332)), AFTER) == [('H', (504, 332))]
    assert _read(_night((796, 338)), AFTER) == [('G', (796, 338))]
    # Before the step: the question over the left hole at 7 m
    assert _read(_night((441, 299)), BEFORE) == [('H', (441, 299))]


def test_two_moles_nearest_first():
    assert [name for name, _ in _read(_night((504, 332), (796, 338)), AFTER)] == ['G', 'H']


def test_far_hole_on_the_same_bearing_is_told_apart_by_its_ground_depth():
    # D 9.6 m away towards the bearing of the left hole: its mounds stand 46 rows higher
    holes = [('D', 9.6, -12.), ('H', 4.86, -24.3)]
    assert sight.mound_y(4.86) - sight.mound_y(9.6) > 45
    assert _read(_night((504, 332)), holes[:1]) == []
    # At 9.6 m the glyph shows at about .65 of its recorded size (12056 18:42, H at 9 m)
    x, y = round(sight.project_x(9.6, -12.) + 24 * .65), round(sight.mound_y(9.6) - 48 * .65)
    assert _read(_night((x, y), scale=.65), holes) == [('D', (x, y))]
    # A full-size glyph there is too large for a hole that far: not tried
    assert sight._sizes(9.6)[-1][0] < 1. and sight._sizes(2.7)[-1][0] == 1.7


def test_a_hole_above_the_floor_shows_higher():
    assert _read(_night((504, 332 - 82)), AFTER, floor=0., height=1.) == [('H', (504, 250))]
    assert _read(_night((504, 332)), AFTER, floor=0., height=1.) == []


def test_question_behind_the_character_or_off_its_hole_is_nobodys():
    # This question would float over a hole straight ahead, on the character's head
    assert sight.behind_player(660, 334)
    assert _read(_night((660, 334)), [('X', 4.8, 1.), ('Y', 3.0, 2.)]) == []
    assert _read(_night((504, 290)), AFTER) == []
    assert _read(_night((504, 332)), [('E', 7.50, 4.7)]) == []


def test_two_holes_explaining_one_question_equally_give_none():
    holes = [('A', 4.9, -27.), ('B', 4.9, -21.)]
    # Its mole would stand halfway between the two holes on the screen, at their common depth
    x = round((sight.project_x(4.9, -27.) + sight.project_x(4.9, -21.)) / 2) + 24
    y = round(sight.mound_y(4.9)) - 48
    assert _read(_night((x, y)), holes) == []
    assert _read(_night((x, y)), holes[:1]) == [('A', (x, y))]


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
    assert sight.visible_moles(None, (0., 0.), 0., list(_holes(AFTER))) == []


def test_a_far_hole_in_line_keeps_its_question_from_the_near_one():
    """20267 09:17 frame 90: the question of the 9 m hole read for the near one in line with it, a decoy stood there."""
    holes = [('C', 4.6, 19.), ('E', 9.0, 8.)]
    # A small far glyph, its mound at (722, 350): 0.85 of the near hole's band, 0.29 of the far one's
    image = _night((738, 319), scale=.65)
    # Alone, the near hole takes it; with the far one in the reading, the far one explains it better
    assert [name for name, _ in _read(image, holes[:1])] == ['C']
    assert [name for name, _ in _read(image, holes)] == ['E']


def _left(image, dist, angle):
    hole = next(iter(_holes([('T', dist, angle)])))
    return sight.question_left(image, (0., 0.), 0., hole)


def test_question_left_after_the_run():
    x, y = round(sight.project_x(2., 30.)) + 24, round(sight.mound_y(2.)) - 48
    assert _left(_night((x, y)), 2., 30.) is True
    # Gone where it would show clear of the character: no swing
    assert _left(_night(), 2., 30.) is False
    # Straight ahead it floats behind the character, off the view or no frame: cannot tell, the tap goes
    assert _left(_night(), 1., 2.) is None
    assert _left(_night(), 2., 80.) is None
    assert _left(None, 2., 30.) is None
