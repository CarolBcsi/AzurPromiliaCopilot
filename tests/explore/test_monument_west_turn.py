"""PL20389: a single enemy bar appeared while coasting out of the west turn at 05:10:56."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import monument_gap as gap
from tasks.map.control.waypoint import GotoController
from tests.explore.test_monument_northeast import entry as entry


@pytest.mark.parametrize('bad', [
    None, 'one_after', 'early_bar', 'last_bar', 'plate', 'rare', 'close', 'alert', 'hp', 'combat', 'locked',
    'mount', 'popup', 'lost', 'wrong_plane', 'height', 'gate',
])
def test_051056_check_every_frame_after_the_west_turn(entry, monkeypatch, clock, bad):
    ui, board, step = entry
    points = [(987.73, 1379.2), (987.15, 1378.13), (986.93, 1376.78), (986.97, 1375.7),
              (986.13, 1374.72), (987.08, 1373.99)]
    ui.minimap.position = points[0]
    ui.hp_ratio.return_value = 1.
    ui.nav_walk.side_effect = lambda _: SimpleNamespace(mesh=SimpleNamespace(tags=[0], vertex_y=[171.88]))
    ui.danger = False
    monkeypatch.setattr(gap, 'time', SimpleNamespace(monotonic=clock.perf_counter))
    monkeypatch.setattr(gap, '_northern_leg', lambda *args: True)
    monkeypatch.setattr(gap, '_floor', lambda *args: 168. if ui.danger and bad == 'height' else 171.88)
    monkeypatch.setattr(gap, '_close_plate', lambda _: ui.danger and bad == 'close')
    monkeypatch.setattr(gap, '_alert_plate', lambda _: ui.danger and bad == 'alert')
    reader = Mock(side_effect=AssertionError('The original heading was consistent on this segment'))
    monkeypatch.setattr(gap, '_bend_yaw', reader)
    ui.nav_gate_at.side_effect = lambda *a: ui.danger and bad == 'gate'
    ui.is_mounted.side_effect = lambda: ui.danger and bad == 'mount'
    ui.is_field_locked_on.side_effect = lambda: ui.danger and bad == 'locked'
    ui.is_field_combat.side_effect = lambda: ui.danger and bad == 'combat'
    ui.appear.side_effect = lambda b, **_: ui.danger and bad == 'popup' and b == gap.POPUP_CONFIRM
    ui.field_special_kibo.side_effect = lambda: 'rare' if ui.danger and bad == 'rare' else None
    ui.field_kibo_plates.side_effect = lambda: [object()] if ui.danger and bad == 'plate' else []
    ui.hp_ratio.side_effect = lambda: .95 if ui.danger and bad == 'hp' else 1.
    monkeypatch.setattr(
        gap, 'enemy_bars', lambda _: [object()] if ui.danger and bad in ('early_bar', 'last_bar') else [])

    def locate(*args, **kwargs):
        return SimpleNamespace(position=ui.minimap.position, camera=56.6,
                               local=not (ui.danger and bad == 'lost'), similarity=.863, inlier=.815,
                               plane=100000 if ui.danger and bad == 'wrong_plane' else 101000)

    def pulse(device, direction, ms):
        ui.steps.append((ui.tick, direction, ms))
        if len(ui.steps) < len(points):
            ui.minimap.position = points[len(ui.steps)]

    def frames(**kw):
        for ui.tick in range(15 if bad == 'one_after' else 16):
            clock.tick(.25)
            ui.device.image = np.zeros((720, 1280, 3), np.uint8)
            ui.device.image[120:240, 240:420] = ui.tick % 3 * 70
            ui.danger = ui.tick == (13 if bad == 'last_bar' else 11)
            yield

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = locate
    monkeypatch.setattr(gap, 'walk_pulse', pulse)
    assert not gap.start_from_east(board, step)
    expected = gap.bearing(points[4], gap._PAD_ROUTE[1]) - 56.6 - GotoController.CONE_OFFSET
    assert ui.steps[4] == (9, pytest.approx(expected), 900)
    assert len(ui.steps) == (6 if bad is None else 5)
    if bad is None:
        assert ui.steps[-1][0] == 15
    elif bad != 'one_after':
        assert ui.tick == (13 if bad == 'last_bar' else 11)
    reader.assert_not_called()
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()
