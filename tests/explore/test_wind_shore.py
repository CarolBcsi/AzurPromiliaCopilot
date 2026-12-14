"""Reproduce the two shoreline entrances and the safe north ramp of PL20219."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import wind_chime as chime, wind_melody as melody, wind_shore as shore
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.minimap.minimap import MinimapTracker
from tests.explore.test_wind_melody import _session

SOUTH = (-471.61, -257.52)


def _after_light():
    a = np.full((720, 1280, 3), (40, 62, 55), np.uint8)
    a[154:266, 596:601] = (51, 75, 88)
    a[174:258, 596:601] = (51, 75, 100)
    a[235:258, 596:601] = (56, 88, 132)
    a[154:266, 598, 2] += 6
    a[283:328, 584:599] = (57, 145, 82)
    a[280:288, 570:576] = (238, 241, 134)
    a[281:287, 582:588] = (238, 241, 134)
    return a


@pytest.mark.parametrize('bad', [
    None, 'angle', 'place', 'one', 'missing', 'extra', 'weak', 'plant', 'marker', 'other_column',
    'global', 'moved', 'short', 'frozen_peak', 'wrong_light',
])
def test_fading_shoreline_column_needs_prior_full_light_and_two_yellow_sparks(bad):
    a = _after_light()
    fix = SimpleNamespace(plane=101000, local=True, camera=115., position=(-473.26, -255.90))
    old = SimpleNamespace(plane=101000, local=bad != 'global', camera=115.,
                          position=(-473.26, -255.90) if bad != 'moved' else (-473.01, -255.90))
    if bad == 'angle':
        fix.camera = 120.
    if bad == 'place':
        fix.position = old.position = (-472.6, -256.)
    if bad == 'one':
        a[280:289, 566:577] = 90
    if bad == 'extra':
        a[283:290, 554:564] = (245, 237, 130)
    if bad == 'weak':
        a[154:266, 596:601, 2] = 86
    if bad == 'plant':
        a[283:332, 561:609] = 42
    if bad == 'short':
        a[154:218, 590:606] = 100
    if bad == 'frozen_peak':
        a[154:266, 596:601] = (130, 162, 241)
    if bad == 'wrong_light':
        a[281:287, 582:588] = (238, 241, 238)
    last = (old, (618 if bad == 'other_column' else 600, 324, False), 1.)
    result = shore.fading_first(a, fix, 617 if bad == 'marker' else 586, None if bad == 'missing' else last)
    assert result == ((598, 324, True) if bad is None else None)


def _tent():
    a = np.full((720, 1280, 3), (30, 65, 72), np.uint8)
    a[348:408, 868:934] = 224
    paint = (207, 63, 53)
    a[352:402, 871:891] = paint
    a[397:402, 890:931] = paint
    return a


def test_both_real_entrance_bands_are_distinct_from_the_legacy_chest(monkeypatch):
    ui, spec = _session(monkeypatch, 20219)
    a = _tent()
    assert not chime._sprite_badge(a)
    assert shore.shore_badge(a)
    assert not shore.shore_badge(a[:520])
    assert not shore.shore_badge(np.zeros_like(a))
    run = shore.ShoreMelody(ui, spec, ui.walk, ui.path)
    assert not run._chest(SOUTH)
    assert not run._chest((-472.47, -255.89))
    assert math.dist(shore.CHEST[:2], SOUTH) > 110.
    ui.interact_until_gone.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'only_once', 'plate', 'wrong_row'])
def test_real_entry_rechecks_the_low_marker_after_facing_flower_one(monkeypatch, bad):
    ui, spec = _session(monkeypatch, 20219)
    ui.minimap.position = SOUTH
    ui.camera = 228.
    frames = ui.loop.side_effect

    def shore_views(**kw):
        for _ in frames(**kw):
            if not ui.following:
                a = _tent()
                a[170:225, 300:340] = 34 if ui.number % 2 else 174
                if bad == 'only_once' and ui.number > 6:
                    a[305:460, 805:985] = 55
                if bad == 'plate' and ui.number > 5:
                    ui.field_kibo_plates.return_value = [object()]
                if bad == 'wrong_row':
                    ui.row.ocr_text = '领取'
                ui.device.image = a
            yield

    ui.loop.side_effect = shore_views
    starter, = spec.objects_by_spawner(6021220)
    outcome = chime.start_trail(ui, spec, starter)
    if bad:
        assert outcome is not True
        ui.device.click.assert_not_called()
    else:
        assert outcome is True and isinstance(ui._wind_melody, shore.ShoreMelody)
        ui.device.click.assert_called_once_with('reread')
    ui.interact_until_gone.assert_not_called()
    melody.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'no_red', 'missing', 'wrong', 'extra', 'no_white'])
def test_occluded_marker_requires_three_aligned_red_folds(monkeypatch, bad):
    a = np.full((720, 1280, 3), (30, 65, 72), np.uint8)
    a[351:401, 866:935] = 225
    paint = (207, 63, 53)
    a[380:397, 870:876] = paint
    a[383, 876:883] = paint
    a[378:399, 884:891] = paint
    a[382:384, 891:899] = paint
    a[361:400, 900:908] = paint
    a[393:396, 908:932] = paint
    if bad == 'missing':
        a[375:402, 869:883] = 225
    if bad == 'extra':
        a[344:364, 862:867] = paint
    if bad == 'no_red':
        a[:] = 216
    if bad == 'no_white':
        a[a.min(axis=2) > 180] = 50
    if bad == 'wrong':
        a = np.roll(a, -40, axis=1)
    assert shore.shore_badge(a) == (bad is None)


@pytest.mark.parametrize('bad', [None, 'weak', 'conflict', 'missing', 'position', 'border', 'unknown'])
def test_outer_flip_does_not_override_two_independent_inner_measurements(monkeypatch, bad):
    a = _tent()
    tracker = MinimapTracker()
    tracker.map = SimpleNamespace(screen_to_bearing=lambda x: x)
    fix = SimpleNamespace(plane=101000, position=SOUTH, camera=69.4, local=bad != 'unknown',
                          inlier=.61, similarity=.95)
    match = SimpleNamespace(position=SOUTH if bad != 'position' else shore.START[:2], border=bad == 'border',
                            similarity=.79 if bad == 'weak' else .94, inlier=.67)
    monkeypatch.setattr(tracker, '_locate', lambda *args: match)
    monkeypatch.setattr(tracker, 'get_mask', lambda *args: None)
    values = iter([228.5, {'missing': None, 'conflict': 70.}.get(bad, 229.4)])
    monkeypatch.setattr(tracker, 'update_camera', lambda *args: next(values))
    measured = shore._shore_camera(tracker, a, fix)
    assert measured == (None if bad else pytest.approx(228.95))
    assert fix.camera == 69.4


@pytest.mark.parametrize('coast', [0., .20, .40])
@pytest.mark.parametrize('yaw', [-3., 0., 3.])
def test_verified_first_three_flowers_on_the_shallow_shelf_and_ramp(monkeypatch, coast, yaw):
    ui, spec = _session(monkeypatch, 20219)
    ui.minimap.position = SOUTH
    run = shore.ShoreMelody(ui, spec, ui.walk, ui.path)
    assert melody._surface(ui.walk.mesh, shore.SECOND[:2], spec.id) is None
    assert not melody._lane(ui, spec, ui.walk, shore.FIRST[:2], shore.SECOND[:2])
    assert ui.walk.line((-451.4, -248.9), (-446.35, -248.55)).is_blocked
    assert melody._surface(ui.walk.mesh, shore.RAMP[-1], spec.id) == pytest.approx(226.52, abs=.05)
    ui.event = []

    def pulse(device, direction, ms):
        x, z = ui.minimap.position
        a = math.radians(direction+ui.camera+GotoController.CONE_OFFSET+yaw)
        d = MotionModel.WALK_SPEED*ms/1000+coast
        ui.minimap.position = x+d*math.sin(a), z+d*math.cos(a)
        ui.event.append(ui.minimap.position)

    monkeypatch.setattr(melody, 'walk_pulse', pulse)
    run._settled = lambda *a: ui.minimap.update()
    for stop in ui.path[:3]:
        current = run._approach(ui.minimap.update(), stop)
        assert current and math.dist(current.position, stop[:2]) <= .95
    assert max(p[1] for p in ui.event) > -246.
    ui.device.click.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('bad', ['blocked', 'late_gate', 'hazard', 'stale', 'stuck', 'far', 'steep', 'wrong_floor'])
def test_no_shortcut_across_a_broken_or_unverified_approach(monkeypatch, bad):
    ui, spec = _session(monkeypatch, 20219)
    ui.minimap.position = SOUTH if bad == 'far' else shore.FIRST[:2]
    run = shore.ShoreMelody(ui, spec, ui.walk, ui.path)
    if bad == 'blocked':
        ui.nav_flight_clear_of_gates.side_effect = lambda _, a, b: b != shore.RAMP[1]
    if bad == 'late_gate':
        ui.nav_gate_at.side_effect = lambda *a: bool(ui.steps)
    if bad == 'hazard':
        monkeypatch.setattr(shore, 'select_targets', lambda *a, **k: [Mock(position=shore.RAMP[-1])])
    if bad == 'stale':
        run._settled = lambda *a: None
    if bad == 'stuck':
        melody.walk_pulse.side_effect = None
    if bad == 'steep':
        monkeypatch.setattr(ui.walk, 'line', lambda *a: SimpleNamespace(steep=1., is_blocked=False))
    if bad == 'wrong_floor':
        ui.nav_height_here.return_value = 120.
    assert not run._approach(ui.minimap.update(), shore.SECOND)
    assert melody.walk_pulse.call_count == int(bad in ('late_gate', 'stale', 'stuck', 'wrong_floor'))
    ui.device.click.assert_not_called()
    ui.interact_until_gone.assert_not_called()
