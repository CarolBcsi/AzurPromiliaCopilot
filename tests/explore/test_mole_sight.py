"""T24: a question mark with its mound is given to one hole or to none; a decoy sapling is never a mole."""
import math

import cv2
import numpy as np
import pytest

from assets.explore.mole.asset import MG_MOLE_MOUND, MG_MOLE_QUESTION
from module.base.button import get_button
from tasks.explore.minigames import mole_sight as sight

# PL12055 05:16, standing at (-215.59, -573.70), the cone of the minimap at 1.3 deg and the view 3 deg to its left:
# (metres, degrees right of the view) of the six holes
AFTER = [('D', 10.41, -3.1), ('E', 7.50, 7.7), ('F', 6.33, 55.2),
         ('G', 4.52, 18.7), ('H', 4.86, -21.3), ('I', 9.02, 25.6)]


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
    return [(holes[hole], pytest.approx(q, abs=1.)) for _, hole, q in
            sight.visible_moles(image, (0., 0.), 0., list(holes), floor)]


def _mark(dist, angle, rise=0.):
    return tuple(round(v) for v in sight.mark_at(dist, angle, rise)[:2])


def test_measured_projection_of_the_recorded_marks():
    # 05:16 frame 100, the marks of the left and the right near hole. The camera was fitted to 20267 alone
    assert _mark(4.86, -21.3) == pytest.approx((504, 332), abs=6)
    assert _mark(4.52, 18.7) == pytest.approx((796, 338), abs=6)
    # 20267 12-26 15:26:53 and 12-25 20:21:47, 20:22:25: 7.8, 4.9 and 9.1 m
    view, here, hole = 158.6 - 3., (452.9, 1017.), (454.4, 1009.4)
    angle = sight.angle_diff(sight.bearing(here, hole), view)
    assert _mark(math.dist(here, hole), angle, .7) == pytest.approx((775, 272), abs=15)


@pytest.mark.parametrize('dist, angle', [(4.86, -24.3), (2., 30.), (9., 5.), (1.5, -20.), (3., 75.)])
def test_screen_column_gives_back_the_angle(dist, angle):
    assert sight.screen_angle(sight.mark_at(dist, angle)[0], dist) == pytest.approx(angle, abs=.01)


def test_question_over_the_left_near_hole():
    assert _read(_night((504, 332)), AFTER) == [('H', (504, 332))]
    assert _read(_night((796, 338)), AFTER) == [('G', (796, 338))]


def test_two_moles_nearest_first():
    assert [name for name, _ in _read(_night((504, 332), (796, 338)), AFTER)] == ['G', 'H']


def test_a_mark_beside_her_is_not_the_one_of_a_far_hole():
    """20267 12-26 15:26:59: the mark of the hole 6 m off at the side was read for the one with a sapling, -2 points"""
    here, view = (452.9, 1018.5), 158.6 - 3.
    holes = [(454.4, 1009.4, 252.5), (449.3, 1014.1, 252.4), (453.1, 1014.6, 252.), (452.9, 1019.3, 251.4),
             (457.7, 1014.9, 251.3)]
    image = _night((453, 356), scale=.8)
    found = sight.visible_moles(image, here, view, holes, 251.6)
    assert [hole for _, hole, _ in found] == [holes[4]]


def test_far_hole_on_the_same_bearing_is_told_apart_by_its_row():
    holes = [('D', 9.6, -9.), ('H', 4.86, -21.3)]
    assert _mark(4.86, -21.3)[1] - _mark(9.6, -9.)[1] > 10
    assert _read(_night((504, 332)), holes[:1]) == []
    # At 9.6 m the glyph shows at about .65 of its recorded size (12056 18:42, H at 9 m)
    at = _mark(9.6, -9.)
    assert _read(_night(at, scale=.65), holes) == [('D', at)]
    # A full-size glyph there is too large for a hole that far: not tried
    assert sight._sizes(.6)[-1][0] < 1. and sight._sizes(1.4)[-1][0] == 1.7


def test_a_hole_above_the_floor_shows_higher():
    at = _mark(4.86, -21.3, 1.)
    assert at[1] < 332 - 70
    assert _read(_night(at), AFTER, floor=0., height=1.) == [('H', at)]
    assert _read(_night((504, 332)), AFTER, floor=0., height=1.) == []


def test_question_behind_the_character_or_off_its_hole_is_nobodys():
    # This question would float over a hole straight ahead, on the character's head
    assert sight.behind_player(660, 334)
    assert _read(_night((660, 334)), [('X', 4.8, 1.), ('Y', 3.0, 2.)]) == []
    assert _read(_night((504, 270)), AFTER) == []
    assert _read(_night((504, 332)), [('E', 7.50, 4.7)]) == []


def test_two_holes_explaining_one_question_equally_give_none():
    holes = [('A', 4.9, -24.), ('B', 4.9, -18.)]
    # Halfway between the marks of the two
    x = round((_mark(4.9, -24.)[0] + _mark(4.9, -18.)[0]) / 2)
    y = _mark(4.9, -21.)[1]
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
    """20267 09:17: the question of the 9 m hole read for the near one in line with it, a decoy stood there."""
    holes = [('C', 4.6, 9.), ('E', 9.0, 8.)]
    image = _night(_mark(9., 8.), scale=.65)
    assert [name for name, _ in _read(image, holes)] == ['E']
