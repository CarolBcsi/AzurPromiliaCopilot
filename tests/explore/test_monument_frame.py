"""PL20388 step three, with the whole western emblem in view from the north."""
from types import SimpleNamespace
from unittest.mock import Mock, call

import cv2
import numpy as np
import pytest

from tasks.explore.minigames import monument, monument_fork as fork, monument_medallion as med
from tests.explore.test_monument_fork import _board


def _tile(raised=False, *, dx=0, dy=0, tick=0):
    tile = np.zeros((720, 1280, 3), np.uint8)
    blue, orange = (86, 177, 253), (253, 198, 159)
    x, y = 568 + dx, 588 + dy
    tile[y-1:y+2, 309:806] = 241
    if not raised:
        tile[y+29:y+63, x-193:x+189] = blue
        tile[y+42:y+108, x-239:x-152] = blue
        tile[y+42:y+108, x+148:x+246] = blue
        tile[y+50:y+107, x-14:x+14] = blue
    else:
        tile[y-1:y+2, 362:748] = 0
        y -= 43
        tile[y-1:y+2, 375:740] = 241
        tile[y+3:y+50, x-11:x+11] = orange
        cv2.ellipse(tile, (x, y+114), (121, 64), 0, 140, 400, orange, 13)
        cv2.ellipse(tile, (x, y+115), (46, 28), 0, 0, 360, orange, 9)
        cv2.ellipse(tile, (x, y+118), (21, 11), 0, 0, 360, orange, -1)
        tile[y+105:y+124, x-247:x-115] = orange
        tile[y+100:y+117, x+116:x+237] = orange
    image = cv2.warpAffine(tile, np.float32([[1., 0., 0.], [-.06, 1., 33.6]]), (1280, 720), flags=cv2.INTER_NEAREST)
    image[175:240, 396:474] = tick
    return image


@pytest.mark.parametrize('dx,dy', [(0, 0), (-15, -8), (20, 6)])
def test_the_blue_stripe_and_white_lip_locate_the_pattern_across_the_tile(dx, dy):
    prior = med.blue_frame(_tile(dx=dx, dy=dy))
    after = med.raised_frame(_tile(True, dx=dx, dy=dy), prior)
    assert after and after[0][0] == pytest.approx(288 + dx, abs=1.)
    assert prior[1] - after[0][1] == pytest.approx(43, abs=1.)


@pytest.mark.parametrize('bad', [
    'missing', 'already_orange', 'unchanged', 'short', 'wrong_type', 'no_lip', 'lost_left', 'lost_right',
    'rolled', 'shift', 'solid', 'dim', 'blue', 'stem', 'left', 'right', 'top', 'base', 'arc', 'glow',
    'no_stripe', 'no_before_edge', 'wrong_tile',
])
def test_new_rim_requires_stationary_corners_and_matching_changes_on_both_sides(bad):
    a, b = _tile(), _tile(True)
    if bad == 'missing':
        a = None
    if bad == 'already_orange':
        a = b
    if bad == 'unchanged':
        b = a
    if bad == 'short':
        b = b[:-4]
    if bad == 'wrong_type':
        b = b.astype(float)
    if bad == 'no_lip':
        b[525:565, 375:740] = 0
    if bad == 'lost_left':
        b[588:618, 305:360] = 0
    if bad == 'lost_right':
        b[550:597, 762:815] = 0
    if bad == 'rolled':
        b = np.roll(b, 10, axis=0)
    if bad == 'shift':
        b = _tile(True, dx=23)
    if bad == 'solid':
        b[560:709, 350:790] = (253, 198, 159)
    if bad == 'dim':
        b //= 2
    if bad == 'blue':
        b[610:640, 410:450] = (86, 177, 253)
    if bad == 'stem':
        b[552:588, 550:586] = 0
    if bad == 'left':
        b[647:701, 359:411] = 0
    if bad == 'right':
        b[622:664, 696:756] = 0
    if bad == 'top':
        b[621:642, 546:590] = 0
    if bad == 'base':
        b[655:676, 546:590] = 0
    if bad == 'arc':
        b[610:645, 650:683] = 0
    if bad == 'glow':
        b[559:579, 502:548] = (253, 198, 159)
    if bad == 'no_stripe':
        a[665:702, 548:588] = 0
    if bad == 'no_before_edge':
        a[562:605, 404:719] = 0
    if bad == 'wrong_tile':
        a[646:701, 355:430] = 0
    assert med.raised_frame(b, med.blue_frame(a)) is None


@pytest.mark.parametrize('bad', [
    None, 'solved', 'already_up', 'first', 'other', 'jp', 'popup', 'combat', 'wild', 'special', 'gate', 'wall',
    'one', 'frozen', 'lost', 'global', 'camera', 'turn', 'weak', 'floor', 'lower', 'away', 'drift', 'lock',
    'held', 'hurt', 'progress', 'missing', 'wrong', 'double', 'stale', 'confidence', 'shifted', 'no_prior',
])
def test_frontal_recheck_preserves_the_original_stance_plan_and_guards(monkeypatch, bad):
    board, point = _board(monkeypatch, bad)
    ui = board.ui
    ui.is_world_dead.return_value = ui.is_fly_up_visible.return_value = False
    ui.is_field_locked_on.return_value = bad == 'lock'
    ui.joystick.is_down = bad == 'held'
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = .92 if bad == 'hurt' else 1.
    board._pillar_state = lambda _: False
    before = set(board.raised)

    def frames(**kw):
        for i in range(1, 2 if bad == 'one' else 3):
            ui.index = i
            ui.device.image = _tile(True, dx=4 if bad == 'shifted' and i == 2 else 0,
                                    tick=55 if bad == 'frozen' else i*55)
            ui.minimap.update.return_value = SimpleNamespace(
                position=(895., -16.3) if bad == 'away' else (895.65, -16.61 if bad == 'drift' and i == 2 else -16.38),
                plane=100000 if bad == 'lost' else 101000, local=bad != 'global',
                camera=321. if bad == 'camera' else 353. if bad == 'turn' and i == 2 else 349.4,
                similarity=.97, inlier=.56 if bad == 'weak' else .68)
            if bad == 'floor' and i == 2:
                ui.nav_height_here.return_value = 245.99
            yield

    ui.loop.side_effect = frames
    assert fork.verify_west_lift(board, point, None if bad == 'no_prior' else _tile()) is (bad is None)
    assert board.raised == before
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.camera_set.assert_not_called()


@pytest.mark.parametrize('success', [True, False])
def test_pressed_once_then_recheck_without_repeating_the_action(monkeypatch, success):
    board, point = _board(monkeypatch)
    ui = board.ui
    ui.is_world_dead.return_value = ui.is_field_locked_on.return_value = ui.is_fly_up_visible.return_value = False
    ui.joystick.is_down = False
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.minimap.update.return_value = SimpleNamespace(position=(895.65, -16.38), plane=101000, local=True,
                                                    similarity=.96, inlier=.68, camera=349.4)
    ui.device.image = _tile()
    board._pillar_state = lambda _: False
    board._inspect_object = Mock(return_value=True)
    board._row = Mock(return_value=True)
    board._walk = Mock(return_value=False)  # stopped short of the side stance: inspected read
    ui.minimap.position = (897.9, -20.)

    def frames(**kw):
        for i in (1, 2):
            ui.index = i
            ui.device.image = _tile(success, tick=i*55)
            yield

    ui.loop.side_effect = frames
    assert board._toggle(point) is success
    assert (point in board.raised) is success
    board._inspect_object.assert_called_once_with(point, monument.PRESS, before=False)
    assert board._row.call_args_list == [call(monument.PRESS, click=True)]
    ui.device.click.assert_not_called()
