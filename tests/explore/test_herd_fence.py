"""PL12054 at 05:14:22, 1.59 m from the fence with both 0/3 counters visible."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import dulu_flank as flank, escort
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import bearing
from tests.explore.test_dulu_arrival import herd as herd
from tests.explore.test_herd_countdown import ZERO, _banner


def _point(start, angle, distance):
    a = math.radians(angle)
    return start[0]+distance*math.sin(a), start[1]+distance*math.cos(a)


@pytest.fixture
def fence(herd, monkeypatch):
    ui, _, props, _, _ = herd
    ui.minimap.position = flank.FENCE_STOP
    ui.camera = 24.7
    ui.nav_height_here.return_value = 122.6
    ui.yaw = 0.
    ui.coast = .22
    ui.step = 0
    ui.change = lambda: None
    ui.labels = [(243, 287), (1037, 427)]
    ui.rotation = 173.
    ui.score = ui.left = ZERO
    ui.guard = flank.HerdView(ui, ui.nav_walk(100000), ui.budget, 42.)
    ui.acquire = lambda: flank._pair(ui.guard, props)
    update = ui.minimap.update.side_effect
    regular = ui.loop.side_effect

    def locate(*args, **kw):
        fix = update(*args, **kw)
        fix.rotation = ui.rotation if kw.get('rotation') else None
        return fix

    def loop(**kw):
        if flank._run.called:
            yield from regular(**kw)
            return
        assert not kw['skip_first']
        for _ in range(2):
            ui.step += 1
            ui.device.image = _banner() if ui.step == 1 else np.zeros((720, 1280, 3), np.uint8)
            ui.device.image[120:240, 280:370] = 45 if ui.step % 2 else 215
            ui.change()
            yield

    def step(device, direction, ms):
        assert ui.step == 4 and device is ui.device and 0 < ms <= 125
        start = ui.minimap.position
        world = direction + ui.camera + GotoController.CONE_OFFSET
        assert world == pytest.approx(bearing(start, flank.EAST))
        ui.minimap.position = _point(start, world + ui.yaw, ms * MotionModel.WALK_SPEED / 1000 + ui.coast)

    ui.loop.side_effect = loop
    ui.minimap.update.side_effect = locate
    monkeypatch.setattr(escort.OCR_HERD, 'ocr_single_line', Mock(side_effect=lambda _: ui.left))
    monkeypatch.setattr(escort.OCR_HERD_SCORE, 'ocr_single_line', Mock(side_effect=lambda _: ui.score))
    monkeypatch.setattr(flank.dulu, 'marker_centres', lambda _: ui.labels)
    monkeypatch.setattr(flank, 'walk_pulse', Mock(side_effect=step))
    yield ui, props
    ui.device.click.assert_not_called()
    ui.joystick.camera_turn.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.field_attack.assert_not_called()
    ui._mg_sprint_batch.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('point', [flank.FENCE_STOP, (-1.78, -494.69), (-1.77, -494.71)])
@pytest.mark.parametrize('yaw', [-5., 0., 5.])
def test_two_clean_pairs_and_only_one_step_leave_the_measured_fence(fence, point, yaw):
    ui, props = fence
    ui.minimap.position, ui.yaw = point, yaw
    fix = ui.acquire()
    assert fix and ui.step == 6
    flank.walk_pulse.assert_called_once()
    assert escort.OCR_HERD.ocr_single_line.call_count == escort.OCR_HERD_SCORE.ocr_single_line.call_count == 6
    assert min(math.dist(fix.position, q) for q in props) >= 1.65
    assert flank._path(ui.guard, fix.position, flank.FLANK, props)
    last = point
    for p in flank._samples(point, fix.position, .02):
        for obstacle in (flank.FENCE, flank.GUAGUA, flank.NPC_PAD):
            assert math.dist(p, obstacle) > math.dist(last, obstacle)
        assert min(math.dist(p, q) for q in props if q != flank.FENCE) >= 1.65
        assert math.dist(p, flank.POST) >= .9
        assert min(math.dist(p, a) for a in flank.ANIMALS) >= 6.75
        last = p


def test_original_guarded_route_starts_after_clearance(fence):
    ui, _ = fence
    assert ui.approach()
    flank.walk_pulse.assert_called_once()
    assert ui.step == 6 and math.dist(ui.positions[-1], flank.REAR) <= 1.5


def test_stationary_reread_that_clears_the_fence_needs_no_step(fence):
    ui, _ = fence
    ui.change = lambda: setattr(ui.minimap, 'position', (-1.78, -494.79)) if ui.step >= 3 else None
    assert ui.acquire().position == (-1.78, -494.79)
    assert ui.step == 4
    flank.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [
    'lock', 'counter', 'left', 'damage', 'dialogue', 'wild', 'rare', 'close', 'enemy', 'clock', 'stale',
    'same', 'heading', 'held', 'changed',
])
@pytest.mark.parametrize('at', [4, 6])
def test_no_repeat_and_no_run_on_unverified_frame(fence, monkeypatch, at, bad):
    ui, _ = fence
    if bad == 'close':
        monkeypatch.setattr(flank, '_close_plate', lambda _: ui.step == at)
    if bad == 'enemy':
        monkeypatch.setattr(flank, 'enemy_bars', lambda _: [1] if ui.step == at else [])

    def change():
        if ui.step != at:
            return
        if bad == 'lock':
            ui.is_field_locked_on.return_value = True
        if bad == 'counter':
            ui.score = (1, 2, 3)
        if bad == 'left':
            ui.left = (0, 0, 0)
        if bad == 'damage':
            ui.hp_ratio.return_value = .99
        if bad == 'dialogue':
            ui.appear.return_value = True
        if bad == 'wild':
            ui.field_kibo_plates.return_value = [1]
        if bad == 'rare':
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'clock':
            ui.budget.reached.return_value = True
        if bad == 'stale':
            ui.nav_height_here.return_value = 125.
        if bad == 'same':
            ui.device.image[120:240, 280:370] = 45
        if bad == 'heading':
            ui.camera = 39.
        if bad == 'held':
            ui.joystick.is_down = True
        if bad == 'changed':
            escort._herd_count.return_value = 1

    ui.change = change
    assert ui.acquire() is None
    assert flank.walk_pulse.call_count == int(at == 6)
    flank._run.assert_not_called()


def test_drift_back_towards_the_fence_stops_even_above_the_normal_threshold(fence):
    ui, _ = fence

    def drift():
        if ui.step == 6:
            origin = flank.FENCE_STOP
            ui.minimap.position = _point(origin, bearing(origin, flank.EAST), .35)

    ui.change = drift
    assert ui.acquire() is None
    assert math.dist(ui.minimap.position, flank.FENCE) > 1.65
    flank.walk_pulse.assert_called_once()


@pytest.mark.parametrize('bad', ['marker', 'rotation', 'gate', 'detour', 'water', 'other_prop', 'post', 'animal'])
def test_preflight_holds_even_on_the_coast_and_steering_margin(fence, monkeypatch, bad):
    ui, props = fence
    walk = ui.guard.walk
    here = flank.FENCE_STOP
    outer = _point(here, bearing(here, flank.EAST) + 6., .90)
    if bad == 'marker':
        ui.labels.pop()
    if bad == 'rotation':
        ui.rotation = None
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda _, p: math.dist(outer, p) < .02
    if bad == 'detour':
        monkeypatch.setattr(walk, 'plan', lambda *a, **k: SimpleNamespace(status='mesh', points=[outer]))
    if bad == 'water':
        monkeypatch.setattr(walk, 'line', lambda *a: SimpleNamespace(water=True))
    if bad == 'other_prop':
        props.append(outer)
    if bad == 'post':
        monkeypatch.setattr(flank, 'POST', outer)
    if bad == 'animal':
        monkeypatch.setattr(flank, 'ANIMALS', (*flank.ANIMALS, outer))
    assert ui.acquire() is None
    flank.walk_pulse.assert_not_called()


@pytest.mark.parametrize('coast,yaw', [(0., 0.), (.22, 7.), (.22, 180.), (.7, 0.), (1., 0.)])
def test_insufficient_clearance_or_a_line_through_the_post_never_starts_the_run(fence, coast, yaw):
    ui, _ = fence
    ui.coast, ui.yaw = coast, yaw
    assert ui.acquire() is None
    flank.walk_pulse.assert_called_once()
    flank._run.assert_not_called()
