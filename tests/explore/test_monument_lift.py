"""PL20388 step three. Rechecking the north view is read-only."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import cv2
import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_fork as fork
from tasks.explore.minigames.monument_lift import lifted_tile, lowered_tile
from tests.explore.test_monument_fork import _board


def _surface(raised=False):
    image = np.full((720, 1280, 3), 34, np.uint8)
    tile = image[523:708, 248:563]
    if not raised:
        points = np.array([[0, 132], [146, 39], [195, 38], [314, 73], [314, 184], [0, 184]])
        cv2.fillPoly(tile, [points], (82, 154, 249))
        return image
    warm = (253, 199, 155)
    tile[128:, 30:295] = (104, 139, 223)
    for line, width in [
        ([(15, 48), (42, 54), (74, 77), (47, 122), (55, 171), (130, 158), (205, 148), (249, 114)], 14),
        ([(279, 8), (242, 39), (267, 74), (265, 119)], 14),
        ([(71, 75), (126, 49), (177, 38), (234, 43)], 5),
        ([(44, 171), (35, 182)], 19),
    ]:
        cv2.polylines(tile, [np.array(line)], False, warm, width)
    cv2.ellipse(tile, (156, 100), (17, 12), 0, 0, 360, warm, -1)
    cv2.ellipse(tile, (156, 100), (36, 24), 0, 180, 360, warm, 3)
    return image


@pytest.mark.parametrize('bad', [
    None, 'missing', 'already_orange', 'purple', 'other_tile', 'wrong_size', 'unchanged', 'flash', 'flat',
    'left', 'right', 'centre', 'bottom', 'shift', 'dim', 'blocked',
])
def test_raise_requires_the_same_lit_pixels_and_complete_new_pattern(bad):
    a, b = _surface(), _surface(True)
    if bad == 'missing':
        a = None
    if bad == 'already_orange':
        a = b.copy()
    if bad == 'purple':
        a[a[:, :, 2] > 170] = (138, 139, 216)
    if bad == 'other_tile':
        a[610:640, 381:427] = 0
    if bad == 'wrong_size':
        b = b[:-1]
    if bad == 'unchanged':
        b = a.copy()
    if bad == 'flash':
        b = np.roll(b, 36, axis=0)
    if bad == 'flat':
        b[524:708, 248:563] = (253, 199, 155)
    if bad == 'left':
        b[568:591, 252:348] = 0
    if bad == 'right':
        b[529:544, 508:545] = 0
    if bad == 'centre':
        b[613:643, 375:430] = 0
    if bad == 'bottom':
        b[657:707, 293:483] = 0
    if bad == 'shift':
        b = np.roll(b, 20, axis=1)
    if bad == 'dim':
        b[b[:, :, 0] > 190] = (201, 140, 101)
    if bad == 'blocked':
        b[534:551, 370:405] = (253, 199, 155)
    assert (lifted_tile(b, lowered_tile(a)) is not None) is (bad is None)


def _north(monkeypatch, bad=None):
    board, point = _board(monkeypatch, bad)
    ui = board.ui

    def frames(**kw):
        for i in range(1, 2 if bad == 'one' else 3):
            ui.index = i
            image = _surface(True)
            image[186:256, 485:568] = 75 if bad == 'frozen' else i*55
            if i == 2 and bad == 'lost':
                image[610:635, 377:438] = 0
            if i == 2 and bad == 'turn':
                image[125:365, 260:650] = 158
            if i == 2 and bad == 'moved_tile':
                image = np.roll(image, 3, axis=1)
            p = (895.88 if bad == 'drift' and i == 2 else 895.65, -16.42)
            ui.minimap.update.return_value = SimpleNamespace(
                position=(895., -16.5) if bad == 'away' else p, local=bad != 'global', plane=101000,
                similarity=.97, inlier=.56 if bad == 'weak' else .67,
                camera=330. if bad == 'camera' else (318.7 if i == 1 else 324.2))
            ui.device.image = image
            yield

    ui.loop.side_effect = frames
    # Blue scenery dominates the ordinary detector even after the press.
    board._pillar_state = lambda _: False
    return board, point


@pytest.mark.parametrize('bad', [
    None, 'missing_before', 'one', 'frozen', 'lost', 'drift', 'global', 'camera', 'away', 'weak', 'lower',
    'first', 'already_up', 'jp', 'other', 'solved', 'progress', 'popup', 'combat', 'wild', 'special', 'gate',
    'wall', 'wrong', 'stale', 'double', 'inactive', 'turn', 'moved_tile',
])
def test_north_observation_needs_original_blue_and_two_fresh_confirmations(monkeypatch, bad):
    board, point = _north(monkeypatch, bad)
    original = set(board.raised)
    before = None if bad == 'missing_before' else _surface()
    assert fork.verify_west_lift(board, point, before) is (bad is None)
    assert board.raised == original
    board.ui.device.click.assert_not_called()
    board.ui.camera_set.assert_not_called()
    board.ui._mg_move_to.assert_not_called()


def test_third_switch_keeps_the_blue_frame_before_exactly_one_press(monkeypatch):
    board, point = _north(monkeypatch)
    ui = board.ui
    ui.device.image = _surface()
    board._inspect_object = Mock(return_value=True)
    board._walk = Mock(return_value=False)  # stopped short of the side stance: inspected read
    ui.minimap.position = (897.9, -20.)

    def press(*args, **kwargs):
        ui.device.image[:] = 0
        return True

    board._row = Mock(side_effect=press)
    assert board._toggle(point)
    board._inspect_object.assert_called_once_with(point, monument.PRESS, before=False)
    assert board._row.call_args_list == [call(monument.PRESS, click=True)]
    assert point in board.raised
    ui.device.click.assert_not_called()
