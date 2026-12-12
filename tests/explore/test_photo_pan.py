"""Reproduce the subject geometry without saving any private viewfinder screenshots."""

import cv2
import numpy as np
import pytest

from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.explore.minigames.photo import camera_order, photo_pan_steps
from tasks.explore.minigames.runner import t21_valid_camera_indices


def _frame():
    return np.full((720, 1280, 3), 91, dtype=np.uint8)


def _steps(playable, image):
    return list(photo_pan_steps(minigame_spec(playable), image))


def _alert(image, x, y):
    image[y:y + 16, x:x + 10] = (220, 54, 41)
    image[y + 23:y + 29, x + 3:x + 10] = (235, 65, 53)


def test_t21_priority_alert_reproduces_20247_and_falls_back_to_original_pattern():
    image = _frame()
    _alert(image, 575, 420)
    steps = _steps(20247, image)
    assert steps[0] == (0, 0)
    assert steps[1] == pytest.approx((-38, 43), abs=1)
    # Pans are relative. The extra probe must not drift the entire fallback grid.
    assert np.array_equal(np.cumsum(steps, axis=0)[2:], np.cumsum(_steps(20247, None), axis=0)[1:])
    # Moving the subject moves the pan. Never hard-code this stop's direction.
    other = _frame()
    _alert(other, 713, 261)
    dx, dy = _steps(20247, other)[1]
    assert dx > 0 and dy < 0


def test_t21_priority_wooden_crate_reproduces_20245():
    image = _frame()
    image[566:584, 447:461] = (165, 133, 95)
    image[575:579, 453:458] = (29, 19, 12)
    assert _steps(20245, image)[1] == (-100, 55)  # one opening only
    image[580:582, 449:452] = (26, 19, 16)
    assert _steps(20245, image)[1] == pytest.approx((-138, 82), abs=2)


def test_20248_checks_riverside_camera_then_original_without_changing_other_boards():
    for spec in minigame_specs(types=[21]):
        valid = t21_valid_camera_indices(spec)
        total = len(spec.objects_by_tag('1'))
        assert camera_order(spec, valid, total) == ([2, 3] if spec.id == 20248 else valid)
    spec = minigame_spec(20248)
    assert camera_order(spec, [3], 2) == [3]
    assert camera_order(spec, [2, 3], 3) == [2, 3]


def test_20248_riverside_crate_needs_both_openings_and_diagonal_brace():
    image = _frame()
    image[484:498, 637:653] = (96, 93, 73)
    # PL20248 camera 02. Dark openings at x=639 and x=646 under a wooden rim.
    for j in range(7):
        image[490 + j, 639 + max(0, j - 2):643 + j] = (23, 16, 11)
    assert _steps(20248, image)[1] == (-100, 55)
    for j in range(5):
        image[490 + j, 646 + min(j, 3):649 + min(j, 2)] = (20, 15, 11)
    assert _steps(20248, image)[1] == pytest.approx((4, 50), abs=2)
    moved = np.roll(image, shift=(24, -120), axis=(0, 1))
    assert _steps(20248, moved)[1] == pytest.approx((-85, 59), abs=2)
    # A missing brace merges the openings, leaving no reliable subject.
    image[490:497, 639:651] = (23, 16, 11)
    assert _steps(20248, image)[1] == (-100, 55)


def test_20248_plaza_sunflower_is_not_the_crate():
    image = _frame()
    image[210:228, 968:982] = (165, 133, 95)
    image[218:222, 975:980] = (56, 53, 31)
    image[223:225, 971:974] = (56, 53, 31)
    assert _steps(20248, image)[1] == (-100, 55)


def test_t21_lime_chick_near_bottom_reproduces_62053():
    image = _frame()
    cv2.ellipse(image, (420, 687), (37, 29), 0, 0, 360, (158, 192, 80), -1)
    assert _steps(62053, image)[1] == pytest.approx((-161, 100), abs=1)
    assert _steps(20245, image)[1] == (-100, 55)


@pytest.mark.parametrize('playable', [10147, 20248])
def test_t21_ambiguous_or_missing_subject_keeps_original_grid_and_extends_below(playable):
    image = _frame()
    _alert(image, 575, 420)
    if playable == 20248:
        _alert(image, 760, 475)
    steps = _steps(playable, image)
    assert steps == _steps(playable, None)
    assert steps[:9] == [
        (0, 0), (-100, 55), (100, 0), (100, 0), (0, -55), (-200, 0),
        (0, -55), (100, 0), (100, 0),
    ]
    assert max(np.cumsum(steps, axis=0)[:, 1]) >= 95
    assert all(0 < 640 + dx < 1280 and 0 < 360 + dy < 720 for dx, dy in steps)


def test_20247_alert_seen_only_after_several_drags_inserts_correction():
    frames = [_frame() for _ in range(20)]
    _alert(frames[6], 561, 544)
    samples = iter(frames)
    spec = minigame_spec(20247)
    steps = list(photo_pan_steps(spec, _frame(), latest=lambda: next(samples)))
    base = _steps(20247, None)
    # The opening view has no alert. Its later appearance must not shift later scan points.
    assert steps[:8] == base[:8]
    assert steps[8] == pytest.approx((-47, 91), abs=3)
    assert np.array_equal(np.cumsum(steps, axis=0)[9:], np.cumsum(base, axis=0)[8:])


@pytest.mark.parametrize('playable, pos, width, marker, colour, expected', [
    (20247, (582, 467), 28, (580, 428, 4, 8), (178, 107, 58), (-37, 42)),
    (20245, (453, 576), 15, (451, 553, 5, 15), (210, 105, 103), (-139, 82)),
])
def test_dim_alert_requires_a_matching_shaded_crate(playable, pos, width, marker, colour, expected):
    frame = _frame()
    x, y, w, h = marker
    frame[y:y + h, x:x + w] = colour
    assert _steps(playable, frame)[1] == (-100, 55)
    cx, cy = pos
    half = width // 2
    region = frame[cy - half:cy + half, cx - half:cx + half]
    region[:] = (58, 61, 58)
    region[:width // 4] = (120, 97, 77)
    assert _steps(playable, frame)[1] == (-100, 55)
    region[half:half + 3, half:half + 4] = (20, 15, 10)
    assert _steps(playable, frame)[1] == pytest.approx(expected, abs=1)
    frame[cy + half:cy + width, cx - half:cx + half] = 50
    assert _steps(playable, frame)[1] == (-100, 55)


def _river_frame(x=636, y=482, light=0):
    from tasks.explore.minigames import photo

    frame = _frame()
    face = photo.get_button(photo.MG_PHOTO_RIVER_CRATE).templates[0].image
    frame[y:y + 19, x:x + 18] = face
    frame[y:y + 8, x:x + 18] += light
    return frame


@pytest.mark.parametrize('light', [0, 30, 40])
def test_pl20248_river_camera_matches_shaded_crate_at_measured_zoom(light):
    from tasks.explore.minigames import photo

    image = _river_frame(light=light)
    if light:
        assert not photo.get_button(photo.MG_PHOTO_RIVER_CRATE).match(image)
    assert _steps(20248, image)[1] == (7, 81)


@pytest.mark.parametrize('damage', ['brace', 'left', 'right'])
def test_pl20248_lookalike_must_retain_two_recesses_and_brace(damage):
    from tasks.explore.minigames import photo

    image = _river_frame()
    face = image[482:501, 636:654]
    if damage == 'brace':
        face[range(8, 13), range(8, 13)] = 9
    elif damage == 'left':
        face[8:11, 4:7] = 45
    else:
        face[8:12, 10:14] = 45
    assert photo.get_button(photo.MG_PHOTO_RIVER_CRATE).match(image, similarity=.72)
    assert photo._river_crate(image) is None


def test_pl20248_recheck_closer_camera_after_drag_before_advancing():
    def steps(first, second):
        return list(photo_pan_steps(minigame_spec(20248), first, latest=lambda: second, supplemental=True))

    opening = _river_frame(light=30)
    # 05:46: a missed opening caused (-100,55). The crate remained visible
    # at (723,411) but the old runner switched to the plaza without rechecking.
    shifted = _river_frame(714, 402, light=40)
    assert steps(_frame(), shifted) == [(0, 0), (-100, 55), (109, 32)]
    assert steps(opening, _river_frame(631, 370)) == [(0, 0), (7, 81), (0, 12)]
    for frame in (opening, _frame(), shifted, _river_frame(631, 351)):
        assert steps(opening, frame) == [(0, 0), (7, 81)]
