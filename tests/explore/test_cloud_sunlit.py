"""PL20403 and PL20406 in daylight: a 浮云 is a warm white body that carries a taupe horn."""
import cv2
import numpy as np
import pytest

from assets.explore.asset import MG_CLOUD_BANK_STAR
from module.base.button import get_button
from tasks.explore.minigames.cloud_sunlit import ROOM, sunlit_clouds, sunlit_field, sunlit_flock

FLEECE, HORN, STRAW = (247, 229, 205), (170, 142, 116), (224, 167, 77)


def _straw():
    return np.full((720, 1280, 3), STRAW, np.uint8)


def _body(frame, x, y, r=20, *, horn=1, colour=FLEECE):
    """Side view: the coil sits on the head at one end, with fleece showing through its centre."""
    cv2.ellipse(frame, (x, y), (round(1.3 * r), r), 0, 0, 360, colour, -1)
    for side in ((1,), (-1, 1))[horn - 1] if horn else ():
        centre = x + side * round(.65 * r), y - round(.1 * r)
        cv2.circle(frame, centre, round(.42 * r), HORN, -1)
        cv2.circle(frame, centre, max(2, round(.18 * r)), colour, -1)


def _star(frame, x, y, *, rim=True):
    if rim:
        cv2.circle(frame, (x, y), 9, (255, 214, 155), -1)
    cv2.circle(frame, (x, y), 5, (251, 178, 95), -1)


@pytest.mark.parametrize('radius', [10, 14, 20, 34, 58])
def test_horned_body_is_found_at_its_fleece_from_far_to_near(radius):
    frame = _straw()
    _body(frame, 640, 360, radius)
    found = sunlit_clouds(frame)
    assert len(found) == 1
    assert abs(found[0].x - 640) <= .35 * radius and abs(found[0].y - 360) <= .35 * radius
    assert not found[0].counted and radius * .7 <= found[0].size <= radius * 1.3


@pytest.mark.parametrize('decoy', ['white', 'blue', 'rainbow', 'rim_shade', 'sand', 'small_frame'])
def test_pale_kibo_scenery_and_shading_are_not_clouds(decoy):
    frame = _straw()
    if decoy == 'white':
        # A hornless ball of the same fleece stood beside the flock in every wave.
        _body(frame, 640, 360, 22, horn=0)
    elif decoy == 'blue':
        _body(frame, 640, 360, 22, colour=(212, 226, 245))
    elif decoy == 'rainbow':
        # 06:58 above the river: pale patches crossed by a 15x4 taupe streak.
        _body(frame, 640, 300, 16, horn=0)
        cv2.rectangle(frame, (630, 298), (645, 301), HORN, -1)
    elif decoy == 'rim_shade':
        # The shaded underside has the horn's colour but lies on the outline.
        _body(frame, 640, 360, 24, horn=0)
        cv2.ellipse(frame, (640, 360), (31, 24), 0, 40, 140, (188, 157, 139), 4)
    elif decoy == 'sand':
        cv2.rectangle(frame, (500, 300), (800, 330), (220, 190, 150), -1)
    else:
        frame = frame[:540, :960].copy()
    assert sunlit_clouds(frame) == []


def test_star_marks_only_its_own_host_and_needs_the_pale_rim():
    frame = _straw()
    _body(frame, 400, 360, 20)
    _body(frame, 640, 360, 20)
    _body(frame, 880, 360, 20)
    _star(frame, 413, 328)
    # Sunlit straw reaches the star's orange, never its rim.
    _star(frame, 893, 328, rim=False)
    found = sorted(sunlit_clouds(frame))
    assert [cloud.counted for cloud in found] == [True, False, False]


def test_both_coils_of_one_head_are_one_cloud_and_touching_animals_are_two():
    frame = _straw()
    _body(frame, 400, 360, 24, horn=2)
    assert len(sunlit_clouds(frame)) == 1
    frame = _straw()
    _body(frame, 400, 360, 20)
    _body(frame, 449, 362, 20)
    found = sorted(sunlit_clouds(frame))
    assert len(found) == 2 and found[1].x - found[0].x >= 30


def test_pale_kibo_in_front_cannot_pull_the_tap_off_the_horned_animal():
    # 06:58 wave 4: a winged white kibo joined the outline of the cloud behind it.
    frame = _straw()
    _body(frame, 600, 360, 40, horn=0)
    _body(frame, 668, 372, 16)
    found = sunlit_clouds(frame)
    assert len(found) == 1
    horn = 668 + round(.65 * 16), 372 - round(.1 * 16)
    assert np.hypot(found[0].x - horn[0], found[0].y - horn[1]) <= 1.1 * 2 * round(.42 * 16) + 2


def test_daylight_is_recognised_by_the_straw_not_by_the_flock():
    assert sunlit_field(_straw())
    dusk = np.full((720, 1280, 3), (64, 87, 48), np.uint8)
    _body(dusk, 640, 360, 30)
    assert not sunlit_field(dusk)


@pytest.mark.parametrize('width', [13, 17, 20, 26])
def test_recorded_star_is_recognised_at_every_size_it_was_seen(width):
    frame = _straw()
    _body(frame, 640, 360, 24)
    tile = cv2.resize(get_button(MG_CLOUD_BANK_STAR).templates[0].image, (width, width), interpolation=cv2.INTER_AREA)
    frame[322 - width:322, 648:648 + width] = tile
    assert [cloud.counted for cloud in sunlit_clouds(frame)] == [True]


def test_small_upright_kibo_with_grey_marks_is_not_a_cloud():
    # 06:58 waves 3–4, 20x30: horn-coloured marks enclosed by a warm white coat.
    frame = _straw()
    cv2.ellipse(frame, (640, 360), (10, 15), 0, 0, 360, FLEECE, -1)
    cv2.circle(frame, (641, 355), 4, HORN, -1)
    assert sunlit_flock(frame) == ([], [])
    # The same marks on an outline as wide as a far cloud are a horn.
    cv2.ellipse(frame, (640, 360), (15, 15), 0, 0, 360, FLEECE, -1)
    cv2.circle(frame, (641, 355), 4, HORN, -1)
    assert len(sunlit_clouds(frame)) == 1


def test_hornless_warm_body_is_reported_apart_and_a_neutral_one_not_at_all():
    frame = _straw()
    _body(frame, 400, 360, 22, horn=0)
    _body(frame, 800, 360, 22, horn=0, colour=(227, 222, 218))
    _star(frame, 410, 326)
    clouds, bodies = sunlit_flock(frame)
    assert clouds == [] and len(bodies) == 1
    assert abs(bodies[0].x - 400) <= 3 and bodies[0].counted and bodies[0].confidence == 0.


def test_lamb_with_cream_horns_and_a_shaded_face_is_horned_but_never_coiled():
    # 09:03: ten such 咩嗷仔 were tapped as 浮云. Their horn-coloured pixels are
    # paler than a grown horn and close around nothing.
    frame = _straw()
    _body(frame, 640, 360, 20, horn=0)
    cv2.ellipse(frame, (652, 364), (9, 7), 0, 0, 360, (198, 174, 152), -1)
    cv2.circle(frame, (640, 350), 5, (236, 226, 160), -1)
    lamb, = sunlit_clouds(frame)
    assert not lamb.coiled and lamb.room == 0
    grown = _straw()
    _body(grown, 640, 360, 20)
    cloud, = sunlit_clouds(grown)
    assert cloud.coiled and cloud.room == ROOM
    # A solid horn without the pale centre, as on a head turned away, is not enough either.
    cv2.circle(grown, (653, 358), 5, HORN, -1)
    assert not sunlit_clouds(grown)[0].coiled


@pytest.mark.parametrize('neighbour,near', [
    ('lamb', True), ('blue', True), ('grey', True),
    ('tail', False), ('shadow', False), ('star', False), ('far', False),
])
def test_room_is_the_free_ground_between_the_head_and_anything_that_is_not_this_animal(neighbour, near):
    frame = _straw()
    if neighbour == 'shadow':
        cv2.ellipse(frame, (640, 386), (30, 9), 0, 0, 360, (58, 64, 34), -1)
    _body(frame, 640, 360, 20)
    if neighbour == 'lamb':
        # 09:03 f86: the tap for a coiled head landed on the lamb standing against it.
        _body(frame, 700, 372, 14, horn=0)
    elif neighbour == 'blue':
        cv2.circle(frame, (700, 366), 14, (212, 226, 245), -1)
    elif neighbour == 'grey':
        cv2.circle(frame, (690, 335), 7, (118, 118, 124), -1)
    elif neighbour == 'tail':
        cv2.circle(frame, (604, 362), 8, FLEECE, -1)
    elif neighbour == 'star':
        _star(frame, 656, 326)
    elif neighbour == 'far':
        _body(frame, 790, 372, 14, horn=0)
    cloud = next(found for found in sunlit_clouds(frame) if found.coiled)
    assert (cloud.room < 50) == near
    assert near or cloud.room == ROOM


def test_tap_point_stays_on_the_head_within_half_a_coil_of_the_horn():
    # 09:02: the middle of an outline shared with a lamb was the lamb.
    frame = _straw()
    _body(frame, 640, 360, 30)
    cloud, = sunlit_clouds(frame)
    horn = 640 + round(.65 * 30), 360 - round(.1 * 30)
    assert np.hypot(cloud.x - horn[0], cloud.y - horn[1]) <= .5 * 2 * round(.42 * 30) + 2


def test_coil_is_judged_on_its_own_piece_so_a_pale_flank_and_a_tail_cannot_hide_it():
    # 14:37 PL20406 wave 2: a cloud flying along the river showed its coil for
    # thirty screenshots and was never tapped. Tail and flank shared its outline.
    frame = _straw()
    cv2.ellipse(frame, (640, 360), (52, 34), 0, 0, 360, FLEECE, -1)
    cv2.circle(frame, (700, 356), 20, FLEECE, -1)
    cv2.ellipse(frame, (640, 382), (40, 9), 0, 0, 360, (198, 174, 152), -1)
    cv2.circle(frame, (604, 352), 12, HORN, -1)
    cv2.circle(frame, (604, 352), 4, FLEECE, -1)
    cloud, = sunlit_clouds(frame)
    assert cloud.coiled and abs(cloud.x - 610) <= 10
    # The lamb's shaded cream closes around a few pixels at most, and is paler.
    lamb = _straw()
    _body(lamb, 640, 360, 20, horn=0)
    cv2.circle(lamb, (652, 360), 8, (198, 176, 156), -1)
    cv2.circle(lamb, (652, 360), 1, FLEECE, -1)
    assert not sunlit_clouds(lamb)[0].coiled
    dark = _straw()
    _body(dark, 640, 360, 20, horn=0)
    cv2.circle(dark, (652, 360), 8, HORN, -1)
    cv2.circle(dark, (652, 360), 1, FLEECE, -1)
    # Horn-dark, but closed around nothing a coil would show.
    assert not sunlit_clouds(dark)[0].coiled


def _facing(frame, x, y, gap, r=9):
    cv2.ellipse(frame, (x, y), (gap // 2 + 2 * r, 22), 0, 0, 360, FLEECE, -1)
    cv2.ellipse(frame, (x, y + 6), (10, 6), 0, 0, 360, (83, 68, 63), -1)
    for side in (-1, 1):
        cv2.circle(frame, (x + side * gap // 2, y - 4), r, HORN, -1)
        cv2.circle(frame, (x + side * gap // 2, y - 4), 3, FLEECE, -1)


def test_cloud_facing_the_camera_is_one_head_with_the_tap_on_its_face():
    # 14:37 f76: coils three diameters apart on either side of the face were read as two animals.
    frame = _straw()
    _facing(frame, 640, 360, 54)
    cloud, = sunlit_clouds(frame)
    assert cloud.coiled and abs(cloud.x - 640) <= 9 and abs(cloud.y - 358) <= 9
    # Twice as far apart is two animals sharing an outline. Neither is tapped.
    wide = _straw()
    _facing(wide, 640, 360, 110)
    found = sunlit_clouds(wide)
    assert len(found) == 2 and not any(cloud.coiled for cloud in found)


@pytest.mark.parametrize('where,free', [('behind', True), ('beside', False)])
def test_ball_a_fifth_of_the_body_is_its_tail_only_straight_behind_it(where, free):
    # 14:37: such a tail kept a clear cloud waiting for eight screenshots.
    # 22:28: a pale kibo of that size stood beside one.
    frame = _straw()
    _body(frame, 640, 360, 20)
    centre = (598, 362) if where == 'behind' else (668, 398)
    cv2.circle(frame, centre, 11, FLEECE, -1)
    cloud = next(found for found in sunlit_clouds(frame) if found.coiled)
    assert (cloud.room == ROOM) == free


@pytest.mark.parametrize('colour', [(148, 158, 131), (119, 140, 125), (165, 160, 140)])
def test_shallows_and_wet_sand_along_the_bank_are_ground(colour):
    frame = _straw()
    frame[300:346] = colour
    _body(frame, 640, 372, 20)
    cloud, = sunlit_clouds(frame)
    assert cloud.coiled and cloud.room == ROOM


def test_speck_beside_a_cloud_is_ignored_and_a_small_grey_kibo_is_not():
    frame = _straw()
    _body(frame, 640, 360, 20)
    cv2.circle(frame, (690, 340), 2, (118, 118, 124), -1)
    assert sunlit_clouds(frame)[0].room == ROOM
    cv2.circle(frame, (690, 340), 4, (118, 118, 124), -1)
    assert sunlit_clouds(frame)[0].room < 50


WHITE = (248, 239, 226)


@pytest.mark.parametrize('companion,tappable', [
    # 18:36: a white kibo against the cloud, below it or half behind it, cost a point four times in thirty taps.
    ('white_below', False), ('white_behind', False),
    # A cloud's own highlights, its white tail ball, and another cream body in the outline do not.
    ('highlight', True), ('tail', True), ('cream', True), (None, True),
])
def test_white_kibo_in_the_outline_of_a_cloud_withholds_the_tap(companion, tappable):
    frame = _straw()
    if companion == 'white_below':
        cv2.ellipse(frame, (636, 388), (24, 16), 0, 0, 360, WHITE, -1)
    elif companion == 'white_behind':
        cv2.ellipse(frame, (612, 364), (18, 13), 0, 0, 360, WHITE, -1)
    elif companion == 'cream':
        cv2.ellipse(frame, (636, 388), (24, 16), 0, 0, 360, FLEECE, -1)
    _body(frame, 640, 360, 20)
    if companion == 'highlight':
        cv2.ellipse(frame, (632, 350), (10, 4), 0, 0, 360, WHITE, -1)
    elif companion == 'tail':
        cv2.circle(frame, (612, 352), 5, WHITE, -1)
    cloud, = sunlit_clouds(frame)
    assert cloud.coiled == tappable and abs(cloud.x - 650) <= 12
    assert not tappable or cloud.room == ROOM


def _evening_star(frame, x, y, *, outer=8, inner=5):
    """18:36: the rim is as orange as the core and only a shade paler."""
    cv2.circle(frame, (x, y), outer, (236, 190, 122), -1)
    cv2.circle(frame, (x, y), inner, (246, 186, 104), -1)


def test_evening_star_whose_rim_is_orange_marks_its_cloud():
    frame = _straw()
    _body(frame, 400, 360, 20)
    _body(frame, 640, 360, 20)
    _body(frame, 880, 360, 20)
    _evening_star(frame, 413, 328)
    # A patch of lit straw that size is no star, with or without a brighter middle.
    _evening_star(frame, 653, 326, outer=16, inner=5)
    cv2.circle(frame, (893, 328), 8, (236, 190, 122), -1)
    found = sorted(sunlit_clouds(frame))
    assert [cloud.counted for cloud in found] == [True, False, False]
    assert all(cloud.coiled for cloud in found)
