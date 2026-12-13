"""Reproduce the measured camera sweeps while the clock is still stopped."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import mole
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.world.world import FAILED, SKIP

SCENES = {
    20016: ((127.94, 573.33), 27., 85.7),
    20505: ((839.27, 96.46), 326., 54.7),
    20267: ((446.2, 1016.87), 114., 174.6),
}


def _scene(monkeypatch, pl, bad=None):
    spec = minigame_spec(pl)
    sign = spec.object_world_pos(spec.objects_by_spawner(6040761)[0])
    holes = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]
    here, initial, after = SCENES[pl]
    ui = Mock()
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.is_in_main.return_value = True
    ui.appear.side_effect = lambda _: bad == 'popup' and ui.index == 2
    ui.is_field_combat.side_effect = lambda: bad == 'combat' and ui.index == 3
    ui.is_mounted.side_effect = lambda: bad == 'mounted'
    ui.is_flying.return_value = ui._mg_is_challenge_hud.return_value = False
    monkeypatch.setattr(mole, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(mole, '_protected', lambda _: bad == 'plate' and ui.index == 3)
    monkeypatch.setattr(mole, '_locked', lambda _: bad == 'locked')
    monkeypatch.setattr(mole, 'enemy_bars', lambda _: [1] if bad == 'enemy' else [])
    monkeypatch.setattr(mole, 'walk_pulse', Mock(side_effect=AssertionError))

    def frames(**kw):
        indexes = [0, 1] if not ui.joystick.camera_turn.called else [2, 3]
        for ui.index in indexes:
            ui.device.image[120:512, 400:800] = 100 if bad == 'frozen' else ui.index * 50
            yield

    def update(*a, **k):
        position = here
        yaw = initial if ui.index < 2 else after
        if ui.index >= 2:
            if bad == 'drift':
                position = here[0] + .6, here[1]
            if bad == 'no_turn':
                yaw = initial
            if bad == 'unstable' and ui.index == 3:
                yaw = after - 9.
            if bad == 'already_aligned':
                yaw = 102.
            if bad == 'reversed':
                yaw = initial - 30.
        return SimpleNamespace(position=position, camera=yaw, local=bad != 'global', plane=spec.plane,
                               similarity=.92, inlier=.72)

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = update
    return ui, spec, sign, holes


@pytest.mark.parametrize('pl', [20016, 20505])
def test_measure_gain_before_correcting_one_undershoot(monkeypatch, pl):
    ui, spec, sign, holes = _scene(monkeypatch, pl)
    assert mole._face_field(ui, sign, holes, spec) is None
    first, second = [call.args[0] for call in ui.joystick.camera_turn.call_args_list]
    position, initial, after = SCENES[pl]
    gain = angle_diff(after, initial) / first
    goal = mole._view_hole(SimpleNamespace(position=position), holes)
    assert 0 < second <= 40.
    direction = bearing(position, goal)
    assert abs(angle_diff(direction, after)) > 14.
    assert abs(angle_diff(direction, after + second * gain)) < 14.
    ui.device.click.assert_not_called()
    ui.field_attack.assert_not_called()


@pytest.mark.parametrize('bad', [
    'plate', 'enemy', 'mounted', 'locked', 'combat', 'popup', 'jp', 'already_aligned',
    'no_turn', 'reversed', 'unstable', 'global', 'frozen', 'drift',
])
def test_no_second_camera_input_from_a_stale_or_unsafe_sign(monkeypatch, bad):
    ui, spec, sign, holes = _scene(monkeypatch, 20016, bad)
    result = mole._face_field(ui, sign, holes, spec)
    if bad not in ('jp', 'already_aligned', 'no_turn', 'reversed'):
        assert result in (SKIP, FAILED)
    ui.joystick.camera_turn.assert_called_once()
    ui.device.click.assert_not_called()
    ui.field_attack.assert_not_called()


def test_20267_keep_view_covering_two_nearby_holes_at_the_sign(monkeypatch):
    ui, spec, sign, holes = _scene(monkeypatch, 20267)
    assert mole._face_field(ui, sign, holes, spec) is None
    ui.joystick.camera_turn.assert_not_called()
    ui.device.click.assert_not_called()
    p, before, after = SCENES[20267]
    for angle, expected in ((before, True), (after, False)):
        fix = SimpleNamespace(position=p, camera=angle)
        aim = mole._view_hole(fix, holes)
        assert mole._plaza_framed(spec, fix, holes, angle_diff(bearing(p, aim), angle)) == expected
