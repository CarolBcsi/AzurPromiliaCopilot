"""Reproduce the dim third beam and the measured delay on the dry second leg."""
import math
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import wind_melody as melody
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController, MotionModel
from tests.explore.test_wind_melody import _session

SECOND = (3.89, 724.91)


def _dim(n, bad=None):
    a = np.full((720, 1280, 3), (28, 54, 68), np.uint8)
    a[134:230, 725:733] = (54, 91, 143)
    if bad == 'duplicate':
        a[134:230, 480:488] = (54, 91, 143)
    if bad == 'wide':
        a[134:230, 700:754] = (54, 91, 143)
    if bad != 'leaf':
        a[231:263, 718:743] = (42, 138, 95)
    shift = n*12 if bad != 'frozen' else 0
    if bad != 'gold':
        a[233:239, 714+shift:723+shift] = (181, 222, 129)
    if bad != 'sparkle':
        a[225:231, 726+shift:735+shift] = (196, 224, 240)
    a[355:390, 320:389] = n*115
    return a


@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'wide', 'leaf', 'gold', 'sparkle', 'frozen', 'one', 'missing', 'shift', 'moved',
    'other', 'camera', 'plate', 'lock', 'row', 'old_marker', 'late', 'same', 'stale',
])
def test_10114_only_two_live_dim_beams_can_confirm_the_third_flower(monkeypatch, bad):
    ui, spec = _session(monkeypatch)
    if bad == 'other':
        spec = minigame_spec(20219)
    ui.following = True
    ui.minimap.position = SECOND
    ui.camera = 254. if bad != 'camera' else 260.
    ui.now = 0.
    monkeypatch.setattr(melody.time, 'monotonic', lambda: ui.now)
    obs = melody.Melody(ui, spec, ui.walk, ui.path)

    def frames(**kw):
        for i in range(1 if bad == 'one' else 2):
            ui.now += {'same': .02, 'late': 1.8}.get(bad, .55)
            a = _dim(i, bad)
            if i:
                if bad == 'missing':
                    a[:] = 0
                if bad == 'shift':
                    a = np.roll(a, 21, axis=1)
                if bad == 'plate':
                    ui.field_kibo_plates.return_value = [object()]
                if bad == 'lock':
                    ui.is_field_locked_on.return_value = True
                if bad == 'moved':
                    ui.minimap.position = (4.22, 724.91)
                if bad == 'old_marker':
                    a[175:218, 528:550] = (221, 78, 64)
                    a[175:218, 550:574] = 241
                if bad == 'stale':
                    ui.now = 25.
            ui.device.image = a
            yield

    ui.loop.side_effect = frames
    if bad == 'row':
        monkeypatch.setattr(melody, '_rows', lambda _: [ui.row])
    assert not melody._columns(_dim(0))
    result = obs._lit(SECOND, 2)
    assert bool(result) == (bad is None)
    ui.device.click.assert_not_called()
    melody.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'hazard', 'gate', 'height', 'turn', 'near', 'wrong_board', 'untracked', 'layer'])
def test_10114_longer_dry_step_checks_drift_radius_and_all_three_lanes(monkeypatch, bad):
    ui, spec = _session(monkeypatch)
    start = (5.09, 717.27)
    if bad != 'untracked':
        ui.nav_height_here.side_effect = lambda p: 126. if bad == 'layer' else melody._surface(ui.walk.mesh, p, 10114)
    if bad == 'near':
        start = (4.35, 722.)
    if bad == 'hazard':
        monkeypatch.setattr('tasks.map.route.target.select_targets', lambda *a, **k: [Mock(position=(5.65, 720.))])
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: 720. < p[1] < 721.
    if bad == 'height':
        monkeypatch.setattr('tasks.explore.minigames.cage_route._floor', lambda *a: None)
    if bad == 'turn':
        monkeypatch.setattr(ui.walk.mesh, 'route', lambda *a, **k: Mock(status='mesh', points=[start]))
    if bad == 'wrong_board':
        spec = minigame_spec(10191)
    ui.minimap.position = start
    ui.camera = 355.
    obs = melody.Melody(ui, spec, ui.walk, ui.path)
    obs._settled = lambda *a: ui.minimap.update()

    def move(device, heading, duration):
        d = duration*MotionModel.WALK_SPEED/1000
        x, z = ui.minimap.position
        a = math.radians(ui.camera+GotoController.CONE_OFFSET+heading)
        ui.minimap.position = x+math.sin(a)*d, z+math.cos(a)*d

    melody.walk_pulse.side_effect = move
    obs._approach(ui.minimap.update(), ui.path[1])
    times = [c.args[2] for c in melody.walk_pulse.call_args_list]
    if not bad:
        assert times[0] == 2154 and len(times) <= 4
    else:
        assert max(times, default=0) <= 1231
    ui.device.click.assert_not_called()
