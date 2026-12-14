"""Verify the third PL20388 switch when the character is standing on the tile."""
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.explore.minigames import monument_centre as centre, monument_fork as fork
from tests.explore.test_monument_fork import _board


def _scene(raised, tick=0):
    a = np.zeros((720, 1280, 3), np.uint8)
    a[220:295, 430:510] = tick
    rgb = a[544:709, 418:850]
    if not raised:
        rgb[50:] = (80, 138, 231)
        return a
    # The blue residue is under the circular orange strokes.
    rgb[63:84, :105] = (85, 140, 230)
    rgb[63:84, 339:424] = (85, 140, 230)
    for x, y, w, h in (
        (41, 114, 40, 50), (86, 121, 152, 14), (322, 138, 38, 19), (372, 96, 38, 11),
        (248, 118, 54, 10), (247, 91, 48, 5), (191, 85, 24, 13),
    ):
        rgb[y:y+h, x:x+w] = (253, 201, 155)
    return a


@pytest.mark.parametrize('bad', [
    None, 'no_prior', 'wrong_prior', 'already_orange', 'missing_foot', 'missing_arc', 'missing_emblem',
    'shifted', 'flash', 'blue', 'dim', 'small', 'wrong_colour', 'too_much_blue', 'no_overlap',
])
def test_234445_all_lit_strokes_must_replace_blue_on_the_same_tile(bad):
    a, b = _scene(False), _scene(True)
    if bad == 'wrong_prior':
        a = b.copy()
    if bad == 'already_orange':
        a[610:662, 552:655] = (252, 203, 151)
    if bad == 'missing_foot':
        b[650:709, 448:502] = 0
    if bad == 'missing_arc':
        b[670:709, 718:783] = 0
    if bad == 'missing_emblem':
        b[631:654, 652:734] = 0
    if bad == 'shifted':
        b = np.roll(b, 11, axis=1)
    if bad == 'flash':
        b[549:568, 462:484] = (249, 183, 142)
    if bad == 'blue':
        b = a
    if bad == 'dim':
        b //= 2
    if bad == 'small':
        b = b[:690]
    if bad == 'wrong_colour':
        b = b[:, :, ::-1]
    if bad == 'too_much_blue':
        b[580:610, 473:771] = (80, 138, 231)
    prior = centre.blue_centre(a)
    if bad == 'no_overlap':
        prior[114:141, 86:274] = 0
    result = centre.lifted_centre(b, None if bad == 'no_prior' else prior)
    assert (result is not None) is (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'other', 'solved', 'inactive', 'already_up', 'first', 'no_nav', 'popup', 'combat', 'wild', 'special',
    'gate', 'wall', 'lower', 'jp', 'progress', 'one', 'frozen', 'global', 'plane', 'weak', 'camera', 'missing',
    'stale', 'wrong', 'shift', 'confidence', 'double', 'outside', 'no_hp', 'low_hp', 'lock', 'flying', 'held',
    'new_angle', 'wrong_surface', 'continued_blue',
])
def test_20388_standing_on_the_west_switch_never_authorises_a_second_press(monkeypatch, bad):
    board, point = _board(monkeypatch, bad)
    ui = board.ui
    ui.is_world_dead.return_value = ui.is_fly_up_visible.return_value = False
    ui.is_field_locked_on.return_value = bad == 'lock'
    ui.is_flying.return_value = bad == 'flying'
    ui.joystick.is_down = bad == 'held'
    ui.is_hp_bar.return_value = bad != 'no_hp'
    ui.hp_ratio.return_value = .86 if bad == 'low_hp' else 1.
    raised = set(board.raised)

    def frames(**kw):
        for i in range(1, 2 if bad == 'one' else 3):
            ui.index = i
            ui.minimap.update.return_value = SimpleNamespace(
                position=(895.35, -17.92) if bad == 'outside' else (895.62, -17.93),
                local=bad != 'global', plane=100000 if bad == 'plane' else board.spec.plane,
                similarity=.96, inlier=.56 if bad == 'weak' else .64,
                camera=330. if bad == 'camera' else 354.6 if bad == 'new_angle' and i == 2 else 350.7)
            ui.device.image = _scene(bad != 'continued_blue', 42 if bad == 'frozen' else i*55)
            if bad == 'wrong_surface' and i == 2:
                ui.device.image = np.roll(ui.device.image, 3, axis=1)
            yield

    ui.loop.side_effect = frames
    assert fork.verify_west_lift(board, point, _scene(False)) is (bad is None)
    assert board.raised == raised
    ui.device.click.assert_not_called()
    ui.camera_set.assert_not_called()
    ui._mg_move_to.assert_not_called()
