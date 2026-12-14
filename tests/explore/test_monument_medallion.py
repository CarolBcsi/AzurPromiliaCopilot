"""Reproduce the two western stops and the switch rising below the HP strip on PL20388."""
from types import SimpleNamespace

import numpy as np
import pytest

from tasks.explore.minigames import monument_corner as corner, monument_fork as fork, monument_medallion as med
from tests.explore.test_monument_corner import _session
from tests.explore.test_monument_fork import _board


def _scene(raised, tick=0):
    a = np.zeros((720, 1280, 3), np.uint8)
    a[170:225, 325:410] = tick
    rgb = a[535:711, 272:890]
    if not raised:
        blue = (88, 178, 252)
        rgb[55:169, 40:135] = blue
        rgb[42:176, 274:355] = blue
        rgb[47:175, 505:565] = blue
        rgb[123:176, 202:530] = blue
        return a
    orange = (253, 203, 165)
    rgb[76:115, 303:321] = orange
    rgb[76:79, 321:326] = orange
    for i in range(52):
        x = 219+round((51-i)*72/51)
        rgb[i+124, x:x+16] = orange
    rgb[159:165, 282:356] = orange
    rgb[165:176, 300:302] = orange
    rgb[123:134, 320:535] = orange
    rgb[134:176, 512:520] = orange
    return a


@pytest.mark.parametrize('bad', [
    None, 'shape', 'no_blue', 'blue', 'dim', 'flash', 'shift', 'left', 'right', 'top', 'bottom', 'other_tile',
])
def test_025452_all_four_orange_strokes_replace_the_blue_at_the_same_position(bad):
    a, b = _scene(False), _scene(True)
    if bad == 'shape':
        a = a[:660]
    if bad == 'no_blue':
        a[:] = 0
    if bad == 'blue':
        b = a.copy()
    if bad == 'dim':
        b //= 2
    if bad == 'flash':
        b[550:685, 389:639] = (253, 216, 159)
    if bad == 'shift':
        b = np.roll(b, 23, axis=1)
    if bad == 'left':
        b[659:, 491:579] = 0
    if bad == 'right':
        b[659:, 651:820] = 0
    if bad == 'top':
        b[598:650, 571:603] = 0
    if bad == 'bottom':
        b[694:, 554:629] = 0
    before = med.lowered(a)
    if bad == 'other_tile':
        before[70:116, 296:332] = 0
    assert (med.lifted(b, before) is not None) is (bad is None)


@pytest.mark.parametrize('bad', [
    None, 'other', 'solved', 'inactive', 'already_up', 'first', 'no_nav', 'popup', 'combat', 'wild', 'special',
    'gate', 'wall', 'lower', 'jp', 'progress', 'one', 'frozen', 'global', 'plane', 'weak', 'camera', 'missing',
    'stale', 'wrong', 'shift', 'confidence', 'double', 'held', 'hp', 'lock', 'no_prior', 'flash', 'drift',
])
def test_025457_lift_review_is_read_only_and_needs_two_matching_new_views(monkeypatch, bad):
    board, point = _board(monkeypatch, bad)
    ui = board.ui
    ui.is_world_dead.return_value = ui.is_fly_up_visible.return_value = False
    ui.is_field_locked_on.return_value = bad == 'lock'
    ui.joystick.is_down = bad == 'held'
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = .85 if bad == 'hp' else 1.
    board._pillar_state = lambda _: False
    raised = set(board.raised)

    def frames(**kw):
        for i in range(1, 2 if bad == 'one' else 3):
            ui.index = i
            image = _scene(True, 55 if bad == 'frozen' else i*55)
            if bad == 'flash' and i == 2:
                image[564:626, 345:577] = (253, 206, 154)
            ui.minimap.update.return_value = SimpleNamespace(
                plane=100000 if bad == 'plane' else board.spec.plane, local=bad != 'global',
                position=(896.19, -17.04) if bad == 'drift' and i == 2 else (895.70, -17.04),
                similarity=.97, inlier=.56 if bad == 'weak' else .69, camera=320. if bad == 'camera' else 349.5)
            ui.device.image = image
            yield

    ui.loop.side_effect = frames
    assert fork.verify_west_lift(board, point, None if bad == 'no_prior' else _scene(False)) is (bad is None)
    assert board.raised == raised
    ui.device.click.assert_not_called()
    ui.camera_set.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'layer', 'gate', 'late_gate', 'lock', 'special', 'stalled'])
def test_025444_first_arrival_beyond_the_bend_never_walks_back_to_it(monkeypatch, bad):
    board, target, _ = _session(monkeypatch, 20388)
    ui = board.ui
    ui.minimap.position = (891.44, -10.50)
    ui.yaw = 349.5
    ui.is_field_locked_on.return_value = ui.joystick.is_down = False
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = 1.
    points = [(890.74, -11.23), (891.65, -11.11), (892.44, -11.25), (893.25, -12.19),
              (894.15, -12.95), (895.02, -13.76), (895.76, -14.68), (895.63, -16.36)]

    def pulse(device, direction, ms):
        n = corner.walk_pulse.call_count
        if n == len(points):
            if bad == 'layer':
                ui.nav_height_here.return_value = 234.
            if bad in ('gate', 'late_gate'):
                blocked = target[:2] if bad == 'gate' else (895.6, -16.76)
                ui.nav_gate_at.side_effect = lambda plane, p: p == blocked
            if bad == 'lock':
                ui.is_field_locked_on.return_value = True
            if bad == 'special':
                monkeypatch.setattr(corner, '_protected', lambda _: True)
            if bad == 'stalled':
                return
        ui.minimap.position = points[n-1]

    corner.walk_pulse.side_effect = pulse
    assert corner.approach_corner(board, target) is (bad is None)
    assert corner.walk_pulse.call_count == len(points)
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
