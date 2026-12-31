"""The direction of the rear view from the barrels on screen, on drawn views: the tops of the templates on noise."""
import math

import cv2
import numpy as np
import pytest

from tasks.explore.minigames import bowling_view as view
from tasks.explore.minigames.bowling import _barrels
from tasks.explore.minigames.bowling_rolls import view_bearing
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff


def _board(pid):
    spec = minigame_spec(pid)
    origin = spec.object_world_pos(spec.objects_by_tag('start')[0])
    return spec, origin, [spec.object_world_pos(o) for o in _barrels(spec)]


def _draw(pid, yaw, *, night=0, gone=0, contrast=1., moved=(0., 0.)):
    """A view along yaw, the first `gone` barrels knocked over."""
    _, origin, barrels = _board(pid)
    rng = np.random.default_rng(3)
    gray = cv2.GaussianBlur(rng.normal(110, 60, (720, 1280)).astype(np.float32), (0, 0), 3) * 1.
    top = view._tops()[night]
    for x, y, depth in sorted(view.project(origin, barrels[gone:], yaw, moved).tolist(), key=lambda p: -p[2]):
        if not depth > 0:
            continue
        width = view.BARREL * view.FOCAL / depth
        face = cv2.resize(top, None, fx=width / view.TEMPLATE_WIDTH, fy=width / view.TEMPLATE_WIDTH)
        left, upper = round(x - face.shape[1] / 2), round(y - view.ABOVE * width)
        if left < 0 or upper < 0 or left + face.shape[1] > 1280 or upper + face.shape[0] > 720:
            continue
        gray[upper:upper + face.shape[0], left:left + face.shape[1]] = 110 + (face - 110.) * contrast
    return cv2.cvtColor(np.clip(gray, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2RGB)


# By day, by night, and with the sun on the lids
@pytest.mark.parametrize('night', (0, 1, 2))
def test_the_barrels_tell_the_direction_where_the_minimap_is_off(night):
    # 20202 12-24 14:24:55: the minimap read 339.2°, the view was 336.5°
    spec = minigame_spec(20202)
    assert view.barrel_yaw(_draw(20202, 336.5, night=night), spec, 339.2) == pytest.approx(336.5, abs=.5)


@pytest.mark.parametrize('pid', (12035, 12036, 20009, 20095, 20202, 20203))
def test_every_board_is_read_with_the_view_on_its_barrels(pid):
    spec = minigame_spec(pid)
    middle = view_bearing(spec)
    for off in (-6., -4., 0., 5.):
        seen = view.barrel_yaw(_draw(pid, middle + off), spec, middle)
        assert seen is not None and abs(angle_diff(seen, middle + off)) < .7


def test_two_barrels_knocked_over_do_not_matter():
    spec = minigame_spec(20202)
    assert view.barrel_yaw(_draw(20202, 336.5, gone=2), spec, 339.5) == pytest.approx(336.5, abs=.5)


def test_a_reading_far_from_the_expected_direction_is_not_taken():
    # The barrels repeat their pattern 6 to 9° aside: such a repeat is no reading
    spec = minigame_spec(20202)
    image = _draw(20202, 336.5)
    assert view.barrel_yaw(image, spec, 336.5 + 7.) == pytest.approx(336.5, abs=.5)
    assert view.barrel_yaw(image, spec, 336.5 + 10.) is None


@pytest.mark.parametrize('pid', (12035, 12036, 20009, 20095, 20202, 20203))
def test_every_board_tells_where_she_was_pushed_to(pid):
    spec = minigame_spec(pid)
    yaw = view_bearing(spec)
    for moved in ((0., 0.), (1.2, -.9), (-1.5, 2.)):
        place, looks = view.barrel_place(_draw(pid, yaw, moved=moved), spec, yaw, (moved[0] + .8, moved[1] - .6))
        # Some of them stand behind each other
        assert math.dist(place, moved) < .55 and np.nanmedian(looks) > .45


def test_the_barrels_that_are_gone_look_less_like_one():
    spec = minigame_spec(12036)
    yaw = view_bearing(spec)
    _, looks = view.barrel_place(_draw(12036, yaw, gone=3, moved=(1., 0.)), spec, yaw, (.5, .5), missing=3)
    assert looks[:3].max() < .45 < .7 < looks[3:].min()


def test_a_place_out_of_reach_or_without_barrels_is_none():
    spec = minigame_spec(12036)
    yaw = view_bearing(spec)
    assert view.barrel_place(_draw(12036, yaw, moved=(4., 0.)), spec, yaw, (0., 0.)) is None
    assert view.barrel_place(_draw(12036, yaw, gone=10), spec, yaw, (0., 0.)) is None
    assert view.barrel_place(_draw(12036, yaw), spec, yaw + 180., (0., 0.)) is None
    assert view.barrel_place(None, spec, yaw, (0., 0.)) is None


def test_a_view_without_the_barrels_tells_nothing():
    spec = minigame_spec(20202)
    # Another direction than expected, an empty meadow, a wrong picture
    assert view.barrel_yaw(_draw(20202, 336.5), spec, 270.) is None
    assert view.barrel_yaw(_draw(20202, 336.5, gone=10), spec, 336.5) is None
    assert view.barrel_yaw(None, spec, 336.5) is None
    assert view.barrel_yaw(np.zeros((360, 640, 3), np.uint8), spec, 336.5) is None


def _meadow(line=None, *, far=6., colour=(40, 90, 190), hidden=True, seed=4):
    """The ground before her in the rear view, with the blue line along `line` degrees from the view"""
    rng = np.random.default_rng(seed)
    image = np.clip(cv2.GaussianBlur(rng.normal(0, 40, (720, 1280, 3)), (0, 0), 2) + (90, 130, 70), 0, 255)
    if line is not None:
        a = np.radians(line)
        corners = [(m, side) for m, side in ((0., -1.), (far, -1.), (far, 1.), (0., 1.))]
        tilt = np.tan(np.radians(view.PITCH))
        points = []
        for m, side in corners:
            ahead = max(m * np.cos(a) - side * np.sin(a) + view.BACK, .8)
            across = m * np.sin(a) + side * np.cos(a) - view.SIDE
            points.append((640 + view.FOCAL * across / ahead,
                           360 + view.FOCAL * (view.GROUND - ahead * tilt) / (ahead + view.GROUND * tilt)))
        mask = np.zeros((720, 1280), np.uint8)
        cv2.fillPoly(mask, [np.array(points, np.int32)], 255)
        image[mask > 0] = image[mask > 0] * .6 + np.array(colour) * .4
    if hidden:
        # Her back
        cv2.ellipse(image, (610, 660), (95, 130), 0, 0, 360, (120, 95, 85), -1)
    return image.astype(np.uint8)


@pytest.mark.parametrize('line', (-60, -36, -28, -5, 0, 13, 45, 60))
def test_the_line_on_the_ground_tells_where_she_will_roll(line):
    # On the films of 12-24 and 12-25 it was read at -26, -37 and 13 where the roll went at -31, -36 and 13.5
    assert view.aim_line(_meadow(), _meadow(line)) == pytest.approx(line, abs=4.)


def test_no_line_no_direction():
    assert view.aim_line(_meadow(), _meadow()) is None
    # Another light, a cloud over everything
    assert view.aim_line(_meadow(), np.clip(_meadow().astype(int) + (0, 5, 20), 0, 255).astype(np.uint8)) is None
    # Behind her
    assert view.aim_line(_meadow(), _meadow(180.)) is None
    assert view.aim_line(None, _meadow(10.)) is None
    assert view.aim_line(_meadow(), None) is None
