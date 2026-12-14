"""PL20403 at 21:27: one tap in a sunlit first wave, the light fading, 8 of 14 with 11 needed."""
import cv2
import numpy as np
import pytest

from tasks.explore.minigames.cloud_afterglow import Afterglow, fading_field
from tasks.explore.minigames.cloud_sunlit import ROOM, sunlit_field, sunlit_flock
from tests.explore.test_cloud_sunlit import _body, _star, _straw

FADING = (110, 92, 62)


def _field(colour):
    return np.full((720, 1280, 3), colour, np.uint8)


@pytest.mark.parametrize('colour,fading', [
    # 21:27, from the end of the first wave through the second; dimmest under smoke and a storm.
    ((128, 107, 74), True), ((96, 82, 64), True), ((111, 89, 56), True), ((90, 82, 68), True),
    # Dusk and night are greener than red. The river, the result banner and a black screen are none of it.
    ((62, 77, 63), False), ((35, 44, 41), False), ((30, 45, 75), False), ((253, 249, 205), False), ((0, 0, 0), False),
])
def test_fading_straw_is_told_from_dusk_night_and_everything_else(colour, fading):
    assert fading_field(_field(colour)) == fading
    assert not fading or not sunlit_field(_field(colour))
    assert not fading_field(_field(colour)[:540, :960])


def test_search_goes_on_only_where_the_run_began_in_sunlight():
    # 14:39, 16:45 and 18:39 were played in this light from the first wave and stay with the older search.
    late = Afterglow()
    assert not late.light(_field(FADING), False)
    glow = Afterglow()
    assert not glow.light(_straw(), True)
    assert glow.light(_field(FADING), False)
    assert not glow.light(_field((62, 77, 63)), False)
    assert not glow.light(_straw(), True) and glow.light(_field(FADING), False)


@pytest.mark.parametrize('ground', [(224, 167, 77), FADING])
def test_mark_that_stood_alone_twice_is_scenery_when_a_cloud_walks_under_it(ground):
    # 21:27: the top of a hay bale, a star by its colours, moved with the pasture 8–21px a
    # screenshot. The leading cloud of the second group reached it on the eighth.
    glow = Afterglow()
    for step in range(3):
        frame = _field(ground)
        _star(frame, 700 - 12 * step, 328)
        assert glow.find(frame) == ([], [])
    for step in range(3, 6):
        frame = _field(ground)
        _star(frame, 700 - 12 * step, 328)
        _body(frame, 700 - 12 * step - 13, 360, 20)
        taken, = sunlit_flock(frame)[0]
        cloud, = glow.find(frame)[0]
        assert taken.counted and not cloud.counted
        assert cloud.coiled and cloud.room == ROOM and (cloud.x, cloud.y) == (taken.x, taken.y)
    # Two screenshots without it, then the same mark further along its path.
    for step in (6, 7):
        assert glow.find(_field(ground)) == ([], [])
    frame = _field(ground)
    _star(frame, 700 - 12 * 8, 328)
    _body(frame, 700 - 12 * 8 - 13, 360, 20)
    assert not glow.find(frame)[0][0].counted


def test_star_that_first_showed_on_a_cloud_stays_that_clouds_star():
    glow = Afterglow()
    frame = _straw()
    _body(frame, 400, 360, 20)
    assert not glow.find(frame)[0][0].counted
    for step in range(1, 5):
        frame = _straw()
        _body(frame, 400 + 10 * step, 360, 20)
        _star(frame, 413 + 10 * step, 328)
        assert glow.find(frame)[0][0].counted
    # The cloud turns its horn away for a screenshot and is a hornless body: the star is still its own.
    frame = _straw()
    _body(frame, 450, 360, 20, horn=0)
    _star(frame, 463, 328)
    clouds, bodies = glow.find(frame)
    assert not clouds and [body.counted for body in bodies] == [True]
    frame = _straw()
    _body(frame, 460, 360, 20)
    _star(frame, 473, 328)
    assert glow.find(frame)[0][0].counted


def test_star_too_small_for_a_large_cloud_is_another_clouds():
    # 21:27 wave 2: the largest cloud walked past one that had been counted. That star, a third
    # of its half height, held it for counted on eight screenshots while it crossed the pasture.
    glow = Afterglow()
    frame = _straw()
    _body(frame, 400, 380, 50)
    _star(frame, 432, 330)
    _body(frame, 900, 360, 20)
    _star(frame, 913, 328)
    plain = sorted(sunlit_flock(frame)[0])
    found = sorted(glow.find(frame)[0])
    assert [cloud.counted for cloud in plain] == [True, True]
    assert [cloud.counted for cloud in found] == [False, True]


def test_small_frame_is_left_to_the_daylight_search():
    assert Afterglow().find(_straw()[:540, :960].copy()) == ([], [])
    frame = np.zeros((720, 1280, 3), np.uint8)
    cv2.circle(frame, (640, 360), 5, (251, 178, 95), -1)
    assert Afterglow().find(frame) == ([], [])
