"""Reproduce the two competing PL12054 entry angles and the reversal at 14:43:36."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import camps, dulu, dulu_gate as gate, escort
from tasks.explore.minigames.dulu_flank import FIRST, PEN, SECOND, THIRD
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk

STOP = (-11.18, -478.93)
SHEEP = (-4.66, -485.13)
LATER = (-9.59, -477.44)
AGAIN = (-4.58, -484.91)
SHORT = (-16.594, -474.684)
FIRST_STOP = (-11.72, -477.54)
FIRST_SIGHT = (-8.908, -481.082)
NEXT_SIGHT = (-6.566, -484.918)


@pytest.fixture
def field(monkeypatch):
    ui = Mock()
    spec = gate.minigame_spec(12054)
    ui.props = [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)]
    ui.nav_walk.side_effect = load_walk
    ui.minimap.position = STOP
    ui.minimap.plane = spec.plane
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = ui._has_nav_context.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.joystick.is_down = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.field_kibo_plates.return_value = []
    ui.field_special_kibo.return_value = None
    ui.map_camera = 117.
    for fn in (ui.appear, ui.nav_gate_at, ui.is_field_combat, ui.is_combo, ui.is_auto_fighting,
               ui.is_mounted, ui.is_field_locked_on, ui.is_flying, ui.budget.reached):
        fn.return_value = False
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.markers = [dulu.ChestIndicator((955, 284), 36), dulu.ChestIndicator((758, 322), 9)]
    ui.frames = [40, 100]

    def frames(**kw):
        for value in ui.frames:
            ui.device.image[120:280, 280:350] = value
            yield None

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=True, plane=spec.plane, camera=116., similarity=.98, inlier=.82)
    monkeypatch.setattr(camps, '_close_plate', lambda _: False)
    monkeypatch.setattr(gate, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(gate, '_saddle_colour', lambda _: 'white')
    monkeypatch.setattr(dulu, '_markers', lambda *a, **k: ui.markers)
    monkeypatch.setattr(dulu, 'escort_hud', lambda _: True)
    monkeypatch.setattr(dulu, '_step', Mock())
    monkeypatch.setattr(escort, '_herd_count', Mock(return_value=1))
    yield ui, spec
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    ui.field_fight.assert_not_called()


def test_stable_pen_entrance_across_the_two_measured_positions(field):
    ui, _ = field
    old = [dulu._entry_aim(p, PEN, ui.props) for p in (SHEEP, AGAIN)]
    assert math.dist(SHEEP, AGAIN) < .25 and math.dist(*old) > 3.7
    assert math.dist(dulu._lineup(LATER, AGAIN, old[1]), STOP) < 2.
    bends = [gate.north_aim(here, animal, ui.props, prior)
             for here, animal, prior in zip((STOP, LATER), (SHEEP, AGAIN), old)]
    assert math.dist(*bends) < .2
    for bend, animal in zip(bends, (SHEEP, AGAIN)):
        assert math.dist(bend, PEN[:2]) <= 3.25
        assert dulu._flank_clearance(animal, bend, ui.props) >= 1.65
        assert dulu._flank_clearance(bend, PEN[:2], ui.props) >= 1.65
    assert dulu._lineup(STOP, SHEEP, bends[0]) is None
    # This later view is no longer aligned. The player must remain outside the flight zone.
    rear = dulu._lineup(LATER, AGAIN, bends[1])
    assert rear and dulu._flank_clearance(LATER, rear, [AGAIN]) >= 6.75


@pytest.mark.parametrize('bad', [
    None, 'plate', 'rare', 'lock', 'frozen', 'one', 'missing_far', 'wrong_far', 'gate', 'wall', 'health',
    'held', 'saddle', 'mounted', 'battle', 'wrong_count', 'already_delivered', 'no_mesh', 'off_site',
])
def test_second_drive_checks_every_frame_and_never_credits_the_bend(field, monkeypatch, bad):
    ui, spec = field
    if bad == 'plate':
        ui.field_kibo_plates.return_value = ['wild']
    if bad == 'rare':
        ui.field_special_kibo.side_effect = [None, ('rare',)]
    if bad == 'lock':
        ui.is_field_locked_on.return_value = True
    if bad == 'frozen':
        ui.frames = [45, 45]
    if bad == 'one':
        ui.frames = [45]
    if bad == 'missing_far':
        ui.markers.pop(0)
    if bad == 'wrong_far':
        ui.markers[0] = dulu.ChestIndicator((955, 284), 46)
    if bad == 'gate':
        ui.nav_gate_at.return_value = True
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'health':
        ui.hp_ratio.return_value = .7
    if bad == 'held':
        ui.joystick.is_down = True
    if bad == 'saddle':
        monkeypatch.setattr(gate, '_saddle_colour', lambda _: None)
    if bad == 'mounted':
        ui.is_mounted.return_value = True
    if bad == 'battle':
        ui.is_field_combat.return_value = True
    if bad in ('wrong_count', 'already_delivered'):
        escort._herd_count.return_value = None if bad == 'wrong_count' else 2
    if bad == 'no_mesh':
        ui.nav_walk.side_effect = lambda _: None
    if bad == 'off_site':
        ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
            local=True, plane=100001, position=STOP, camera=116., similarity=.95, inlier=.6)
    delivered = Mock(return_value=True)
    result = dulu.drive_dulu(ui, SECOND, PEN, budget=ui.budget, delivered=delivered, props=ui.props, reference=THIRD)
    if bad in ('missing_far', 'wrong_far'):
        # Wave 9 13:11:29-32: without a matching far reference the cone reading drives (c58cdf0c)
        assert result
        delivered.assert_called_once()
        dulu._step.assert_called_once()
    elif not bad:
        assert result
        delivered.assert_called_once()
        dulu._step.assert_called_once()
        assert dulu._step.call_args.args[2] == pytest.approx((-7.18, -483.51), abs=.05)
    else:
        assert not result
        delivered.assert_not_called()
        dulu._step.assert_not_called()


@pytest.mark.parametrize('bad', ['other', 'third', 'props', 'wrong_pen', 'jp', 'no_nav', 'wrong_plane'])
def test_north_gate_only_on_the_second_animal_and_exact_layout(field, monkeypatch, bad):
    ui, _ = field
    if bad == 'props':
        ui.props.remove(gate.POSTS[0])
    if bad == 'jp':
        monkeypatch.setattr(gate, 'game_lang', lambda: 'jp')
    if bad == 'no_nav':
        ui._has_nav_context.return_value = False
    if bad == 'wrong_plane':
        ui.minimap.plane = 101000
    assert gate.north_pen(ui, FIRST if bad == 'other' else SECOND, SECOND if bad == 'wrong_pen' else PEN,
                          FIRST if bad == 'third' else THIRD, ui.props) is None


def test_a_reversal_never_turns_into_a_blind_midpoint_push(field, monkeypatch):
    ui, _ = field
    monkeypatch.setattr(dulu, '_reacquire', Mock(side_effect=[SHEEP, AGAIN]))
    monkeypatch.setattr(gate, 'north_aim', lambda *a: None)
    monkeypatch.setattr(dulu, '_step', Mock(side_effect=lambda *a: setattr(ui.minimap, 'position', LATER)))
    assert not dulu.drive_dulu(ui, SECOND, PEN, budget=ui.budget, delivered=lambda: False,
                               props=ui.props, reference=THIRD)
    assert dulu._step.call_count == 1
    ui.camera_set.assert_not_called()


def test_12054_old_short_drive_ended_before_the_gap_and_could_not_circle_back(field):
    ui, spec = field
    walk = load_walk(spec.plane)
    aim = dulu._entry_aim(FIRST_SIGHT, PEN, ui.props)
    old = dulu._early_target(SHORT, FIRST_SIGHT, aim)
    assert math.dist(FIRST_STOP, old) < .24
    assert dulu._flank_clearance(FIRST_SIGHT, aim, ui.props) == pytest.approx(1.38, abs=.01)
    bend = gate.north_aim(FIRST_STOP, NEXT_SIGHT, ui.props, dulu._entry_aim(NEXT_SIGHT, PEN, ui.props))
    side = dulu._lineup(FIRST_STOP, NEXT_SIGHT, bend)
    assert side == pytest.approx((-14.63, -480.93), abs=.02)
    assert not gate._dry_lane(ui, walk, FIRST_STOP, side)
    assert not gate.safe_step(ui, spec, FIRST_STOP, NEXT_SIGHT, bend, side, ui.props, circle=True)


@pytest.mark.parametrize('bad', [
    None, 'one', 'popup', 'locked', 'wild', 'health', 'held',
    'count', 'overrun', 'lane', 'destination', 'deadline',
])
def test_12054_north_gate_shortening_keeps_the_two_full_views_and_rechecks_after_release(field, bad):
    ui, spec = field
    ui.minimap.position = SHORT
    ui.markers = [dulu.ChestIndicator((845, 274), 43), dulu.ChestIndicator((684, 305), 10)]
    walk = load_walk(spec.plane)
    rear = (-15.17523, -474.05221)
    ui.nav_height_here.return_value = gate._floor(walk.mesh, SHORT)
    if bad == 'one':
        ui.frames = [40]
    if bad == 'popup':
        ui.appear.return_value = True
    if bad == 'locked':
        ui.is_field_locked_on.return_value = True
    if bad == 'wild':
        ui.field_kibo_plates.side_effect = [[], [object()]]
    if bad == 'health':
        ui.hp_ratio.return_value = .7
    if bad == 'held':
        ui.joystick.is_down = True
    if bad == 'count':
        escort._herd_count.return_value = 0
    if bad in ('overrun', 'lane'):
        blocked = (-12.58, -478.24) if bad == 'overrun' else (-12.81, -478.04)
        ui.nav_flight_clear_of_gates.side_effect = lambda plane, a, b: math.dist(b, blocked) > .05
    if bad == 'destination':
        ui.nav_gate_at.side_effect = lambda plane, p: math.dist(p, (-12.81, -478.04)) < .07
    if bad == 'deadline':
        ui.budget.reached.return_value = True

    def release(*args):
        ui.minimap.position = args[2]
        ui.frames = []  # No next sighting. The simulated move alone cannot advance the objective.

    dulu._step.side_effect = release
    delivered = Mock(return_value=False)
    assert not dulu.drive_dulu(ui, SECOND, PEN, budget=ui.budget, delivered=delivered, props=ui.props,
                               reference=THIRD, rear_plan=(spec, (*rear, gate._floor(walk.mesh, rear))))
    if bad:
        dulu._step.assert_not_called()
        delivered.assert_not_called()
    else:
        dulu._step.assert_called_once()
        delivered.assert_called_once()
        assert dulu._step.call_args.args[2] == pytest.approx((-12.81, -478.04), abs=.02)
        assert ui.loop.call_count == 2
        ui.camera_set.assert_not_called()


@pytest.mark.parametrize('drift', [-.3, 0., .3])
@pytest.mark.parametrize('yaw', [-5., 0., 5.])
def test_shortened_push_and_next_checked_lane_on_the_actual_northern_mesh(field, drift, yaw):
    ui, spec = field
    aim = dulu._entry_aim(FIRST_SIGHT, PEN, ui.props)
    old = dulu._early_target(SHORT, FIRST_SIGHT, aim)
    bend, stop = gate.north_opening(ui, spec, SHORT, FIRST_SIGHT, ui.props, aim, old)
    assert 0. < angle_diff(bearing(SHORT, stop), bearing(SHORT, old)) < 15.
    assert not dulu._lineup(SHORT, FIRST_SIGHT, bend)
    assert math.dist(FIRST_SIGHT, stop) == pytest.approx(4.95, abs=.03)
    assert dulu._flank_clearance(FIRST_SIGHT, bend, ui.props) > 1.8
    assert gate.safe_step(ui, spec, SHORT, FIRST_SIGHT, bend, stop, ui.props, circle=False)
    # Vary coast and the animal's heading independently. The following
    # points are geometry probes, never passed to the live tracker.
    here = tuple(x + (x-y)*drift/math.dist(stop, SHORT) for x, y in zip(stop, SHORT))
    angle = math.radians(bearing(here, FIRST_SIGHT) + yaw)
    moved = FIRST_SIGHT[0] + 4.7*math.sin(angle), FIRST_SIGHT[1] + 4.7*math.cos(angle)
    bend = gate.north_aim(here, moved, ui.props, dulu._entry_aim(moved, PEN, ui.props))
    assert bend and not dulu._lineup(here, moved, bend)
    target = dulu._drive_target(here, moved, bend)
    assert gate.safe_step(ui, spec, here, moved, bend, target, ui.props, circle=False)


@pytest.fixture(autouse=True)
def _lock_is_a_lock(monkeypatch):
    """These cases model a real lock. herd_locked's enemy check is covered in test_dulu_markers."""
    from tasks.explore.minigames import dulu as herd, dulu_west

    monkeypatch.setattr(herd, 'herd_locked', lambda ui: ui.is_field_locked_on())
    monkeypatch.setattr(dulu_west, 'herd_locked', lambda ui: ui.is_field_locked_on())
