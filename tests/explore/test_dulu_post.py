"""Reproduce the 23:03 unmoving first run and the unobstructed 18:56 approach."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import dulu, dulu_flank as flank, escort
from tasks.map.control.waypoint import GotoController, MotionModel
from tests.explore.test_dulu_arrival import herd as herd


@pytest.fixture
def corner(herd, monkeypatch):
    ui, spec, props, side, rear = herd
    ui.minimap.position = flank.BLOCKED
    ui.camera = 25.5
    ui.facing = 223.
    ui.coast = .2
    ui.yaw = 0.
    ui.now = 0.
    ui.fresh = True
    ui.check = lambda: None
    view = ui.minimap.update.side_effect

    def update(*a, **k):
        fix = view(*a, **k)
        fix.rotation = ui.facing if k.get('rotation') else None
        return fix

    ui.minimap.update.side_effect = update
    ui.markers = [(239, 294), (1039, 423)]
    monkeypatch.setattr(dulu, 'marker_centres', lambda _: ui.markers)
    monkeypatch.setattr(flank, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    run = flank._run.side_effect

    def measured(obj, heading, gap):
        if flank._run.call_count == 1:
            return
        ui.camera += ui.yaw
        run(obj, heading, gap)
        ui.camera -= ui.yaw

    flank._run.side_effect = measured

    def east(device, direction, ms):
        assert device is ui.device and 0 < ms < 2000
        assert flank._run.call_count == 1 and escort._herd_count.call_count >= 4
        r = math.radians(direction + ui.camera + GotoController.CONE_OFFSET + ui.yaw)
        d = MotionModel.WALK_SPEED * ms/1000 + ui.coast
        x, z = ui.minimap.position
        ui.minimap.position = x+d*math.sin(r), z+d*math.cos(r)
        ui.positions.append(ui.minimap.position)

    monkeypatch.setattr(flank, 'walk_pulse', Mock(side_effect=east))

    def frames(**kw):
        for i in range(5):
            ui.now += .46
            ui.check()
            if ui.fresh:
                ui.device.image[120:240, 280:370] = 45 if i % 2 else 215
            yield

    ui.loop.side_effect = frames
    yield ui, spec, props, side, rear
    ui._mg_sprint_batch.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('coast', [0., .20, .45])
@pytest.mark.parametrize('yaw', [-3., 0., 3.])
def test_three_stationary_facing_reads_allow_one_outward_step_and_a_checked_return(corner, coast, yaw):
    ui, spec, props, side, rear = corner
    ui.coast, ui.yaw = coast, yaw
    assert dulu._flank_clearance(flank.BLOCKED, flank.FLANK, [flank.POST]) < .06
    assert dulu._flank_clearance((-2.4, -494.1), flank.FLANK, [flank.POST]) > 1.65
    assert ui.approach()
    flank.walk_pulse.assert_called_once()
    assert math.dist(ui.positions[0], flank.EAST) <= .4
    assert math.dist(ui.positions[-1], rear[:2]) <= 1.5
    assert min(math.dist(p, flank.FLANK) for p in ui.positions) <= 1.5
    for a, b in zip([flank.BLOCKED, *ui.positions], ui.positions):
        assert dulu._flank_clearance(a, b, props) >= 1.65
        assert dulu._flank_clearance(a, b, flank.ANIMALS) >= 6.75
        if a != flank.BLOCKED:
            assert dulu._flank_clearance(a, b, [flank.POST, flank.GUAGUA]) >= 1.65


@pytest.mark.parametrize('bad', [
    'frozen', 'clock', 'heading', 'facing', 'missing', 'wrong_arrow', 'one_marker', 'shifted_marker',
    'third_marker', 'no_count', 'count_changed', 'wild', 'rare', 'damage', 'saddle', 'locked',
    'popup', 'enemy', 'route_gate', 'coast_gate', 'stalled', 'overshoot', 'late_plate',
])
def test_no_retry_after_unverified_departure_or_drift(corner, monkeypatch, bad):
    ui = corner[0]
    if bad == 'facing':
        ui.facing = 188.
    if bad == 'missing':
        ui.facing = None
    if bad == 'wrong_arrow':
        ui.facing = math.nan
    if bad == 'heading':
        ui.camera = 126.
    if bad == 'one_marker':
        ui.markers.pop()
    if bad == 'shifted_marker':
        ui.markers[0] = (251, 293)
    if bad == 'third_marker':
        ui.markers.append((516, 311))
    if bad == 'no_count':
        escort._herd_count.side_effect = lambda *a: None if flank._run.called else 0
    if bad == 'count_changed':
        escort._herd_count.side_effect = lambda *a: int(escort._herd_count.call_count >= 4)
    if bad == 'route_gate':
        ui.nav_flight_clear_of_gates.side_effect = lambda _, a, b: b != flank.TURN
    if bad == 'coast_gate':
        ui.nav_flight_clear_of_gates.side_effect = lambda _, a, b: not (1.13 < b[0] < 2.)
    if bad == 'stalled':
        flank.walk_pulse.side_effect = None
    if bad == 'overshoot':
        ui.coast = 1.4
    if bad == 'enemy':
        monkeypatch.setattr(flank, 'enemy_bars', lambda _: [1] if flank._run.called else [])
    if bad == 'saddle':
        monkeypatch.setattr(flank, '_saddle_colour', lambda _: 'red' if flank._run.called else 'white')

    def change():
        if not flank._run.called:
            return
        if bad == 'clock':
            ui.now = 43.
        if bad == 'frozen':
            ui.fresh = False
        if bad == 'wild' or (bad == 'late_plate' and flank.walk_pulse.called):
            ui.field_kibo_plates.return_value = [object()]
        if bad == 'rare':
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'damage':
            ui.hp_ratio.return_value = .95
        if bad == 'locked':
            ui.is_field_locked_on.return_value = True
        if bad == 'popup':
            ui.appear.return_value = True

    ui.check = change
    assert not ui.approach()
    flank._run.assert_called_once()
    assert flank.walk_pulse.call_count == int(bad in ('late_plate', 'overshoot', 'stalled'))
    ui.nav_height_set.assert_not_called()
