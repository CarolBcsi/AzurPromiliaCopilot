"""Short T26 rear stops from the two first-delivery runs. No private captures."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from alasio.base.timer import Timer
from tasks.explore.minigames import camps, dulu, escort
from tasks.explore.minigames.cage_route import _floor
from tasks.explore.minigames.data import minigame_spec
from tasks.map.resource.resource import bearing
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED

STOPS = {
    (20115, 0): ((716.7, -104.1), (728.9, -66.8)),
    (20115, 1): ((722.5, -100.), (766.2, -110.1)),
    (12054, 1): ((.1, -502.5), (-17.2, -473.8)),
    (12054, 0): ((-2.5, -494.1), (-10.9, -520.5)),
}


def _session(monkeypatch, pid, index):
    start, here = STOPS[pid, index]
    spec = minigame_spec(pid)
    pen = spec.object_world_pos(spec.objects_by_tag('trigger')[0])
    props = [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)]
    animals = escort._herd_order([spec.object_world_pos(o) for o in spec.objects_by_tag('qibo')], pen, props)
    animal = animals[index]
    side, rear = escort.herd_approach(start, animal, pen, props + [a[:2] for a in animals])
    walk = load_walk(spec.plane)
    ui = Mock()
    ui.map_camera = None
    ui.minimap.plane, ui.minimap.position = spec.plane, here
    ui.nav_walk.return_value = walk
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = ui._has_nav_context.return_value = True
    ui.nav_height_here.return_value = _floor(walk.mesh, rear[:2])
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.is_in_main.return_value = True
    ui.appear.return_value = ui.is_mounted.return_value = ui.is_flying.return_value = False
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = ui.is_field_combat.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.minimap.update.return_value = SimpleNamespace(plane=spec.plane, position=here, local=True,
                                                     similarity=.97, inlier=.65, camera=bearing(here, animal) + 4)
    ui._mg_move_to.return_value = False
    ui.views = [32, 90]

    def frames(**kw):
        assert not kw['skip_first']
        for value in ui.views:
            ui.device.image[120:200, 320:400] = value
            yield None

    ui.loop.side_effect = frames
    monkeypatch.setattr(dulu, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(dulu, 'escort_hud', lambda _: True)
    monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda _: [])
    monkeypatch.setattr(camps, '_close_plate', lambda _: False)
    marker = dulu.ChestIndicator((640, 280), int(math.dist(here, animal[:2])))
    monkeypatch.setattr(dulu, '_markers', lambda *a, **k: [marker])
    monkeypatch.setattr(dulu, '_step', Mock())
    return ui, spec, animal, pen, props, side, rear


@pytest.mark.parametrize('pid,index', STOPS)
def test_surveyed_rears_and_first_pushes_use_the_actual_dry_floor(monkeypatch, pid, index):
    ui, spec, animal, pen, props, side, rear = _session(monkeypatch, pid, index)
    early = dulu.short_rear(ui, spec, animal, side, rear, props)
    here = ui.minimap.position
    aim = dulu._entry_aim(animal, pen, props)
    if (pid, index) == (12054, 0):
        assert early is None and _floor(ui.nav_walk(spec.plane).mesh, here) is None
        assert dulu._early_target(here, animal[:2], aim) is None
        return
    assert early[:2] == rear[:2] and 1.5 < math.dist(here, early[:2]) <= 3.25
    assert early[2] == ui.nav_height_here(here)
    point = dulu._rear_opening(ui, spec, animal, animal[:2], aim, early, props)
    assert math.dist(point, animal[:2]) == pytest.approx(4.3)
    delivered = Mock(return_value=True)
    assert dulu.drive_dulu(ui, animal, pen, budget=Timer(12).start(), props=props,
                           delivered=delivered, rear_plan=(spec, early))
    assert ui.minimap.update.call_count == 2
    ui._mg_move_to.assert_not_called()
    dulu._step.assert_called_once()
    delivered.assert_called_once()
    assert math.dist(dulu._step.call_args.args[2], point) <= 1.3


@pytest.mark.parametrize('bad', [
    'one', 'frozen', 'same', 'noise', 'global', 'plane', 'plate', 'rare', 'close', 'popup', 'combat', 'cliff', 'gate',
])
def test_shortened_stop_never_moves_on_an_unsafe_or_repeated_frame(monkeypatch, bad):
    ui, spec, animal, pen, props, side, rear = _session(monkeypatch, 20115, 1)
    early = dulu.short_rear(ui, spec, animal, side, rear, props)
    assert early
    if bad == 'one':
        ui.views = [100]
    if bad == 'frozen':
        ui.views = [32, 32, 32]
    if bad == 'same':
        ui.views = [0, 32]
    if bad == 'noise':
        ui.views = [32, 39]
    if bad == 'cliff':
        ui.nav_height_here.return_value -= 4.
    if bad == 'plane':
        ui.minimap.update.return_value.plane = 100000
    if bad == 'rare':
        ui.field_special_kibo.side_effect = [None, 'rare']
    if bad == 'plate':
        ui.field_kibo_plates.side_effect = [[], [object()]]
    ui.minimap.update.return_value.local = bad != 'global'
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.appear.return_value = bad == 'popup'
    ui.is_field_combat.return_value = bad == 'combat'
    monkeypatch.setattr(camps, '_close_plate', lambda _: bad == 'close')
    delivered = Mock(return_value=True)
    assert not dulu.drive_dulu(ui, animal, pen, budget=Timer(12).start(), props=props,
                               delivered=delivered, rear_plan=(spec, early))
    ui.camera_set.assert_not_called()
    ui._mg_move_to.assert_not_called()
    dulu._step.assert_not_called()
    delivered.assert_not_called()


@pytest.mark.parametrize('guard', ['gate', 'prop', 'neighbour', 'jp', 'no_mesh'])
def test_no_short_rear_if_the_larger_arrival_area_is_not_clear(monkeypatch, guard):
    ui, spec, animal, _, props, side, rear = _session(monkeypatch, 20115, 0)
    if guard == 'gate':
        ui.nav_flight_clear_of_gates.return_value = False
    elif guard == 'prop':
        props.append((rear[0] + 3.25, rear[1]))
    elif guard == 'neighbour':
        other = spec.objects_by_tag('qibo')[1]
        original = type(spec).object_world_pos
        monkeypatch.setattr(type(spec), 'object_world_pos',
                            lambda s, o: (rear[0]+8., rear[1], rear[2]) if o == other else original(s, o))
    elif guard == 'jp':
        monkeypatch.setattr(dulu, 'game_lang', lambda: 'jp')
    else:
        ui.nav_walk.return_value = None
    assert dulu.short_rear(ui, spec, animal, side, rear, props) is None


def test_large_projection_error_restores_the_original_approach(monkeypatch):
    ui, spec, animal, pen, props, side, rear = _session(monkeypatch, 20115, 1)
    early = dulu.short_rear(ui, spec, animal, side, rear, props)
    monkeypatch.setattr(dulu, '_markers', lambda *a, **k: [dulu.ChestIndicator((640, 280), 10)])
    assert not dulu.drive_dulu(ui, animal, pen, budget=Timer(12).start(), delivered=lambda: False,
                               props=props, rear_plan=(spec, early))
    ui._mg_move_to.assert_called_once_with(spec.plane, early, threshold=1.5, allow_fly=False, timeout=14.)
    dulu._step.assert_not_called()


@pytest.mark.parametrize('far_only', [False, True])
def test_two_fresh_off_axis_views_can_turn_but_only_the_next_pair_can_move(monkeypatch, far_only):
    ui, spec, animal, pen, props, side, rear = _session(monkeypatch, 20115, 1)
    early = dulu.short_rear(ui, spec, animal, side, rear, props)
    target = bearing(ui.minimap.position, animal)
    ui.views = iter([32, 90, 150, 210])
    facing = ui.minimap.update.return_value
    away = SimpleNamespace(**{**vars(facing), 'camera': target - 73.})
    ui.minimap.update.side_effect = [away, away, facing, facing]
    distant = [dulu.ChestIndicator((494, 257), 56)] if far_only else []
    near = [dulu.ChestIndicator((640, 280), 12)]
    readings = iter([distant, distant, near, near])
    monkeypatch.setattr(dulu, '_markers', lambda *a, **k: next(readings))
    assert dulu.drive_dulu(ui, animal, pen, budget=Timer(12).start(), props=props, delivered=lambda: True,
                           reference=(696.8, -115.21, 235.66), rear_plan=(spec, early))
    assert ui.minimap.update.call_count == 4
    ui.camera_set.assert_called_once_with(target, threshold=10, trials=0)
    dulu._step.assert_called_once()


@pytest.mark.parametrize('behind,lateral,accepted', [
    (11.23, 2.96, True), (11.83, 1.89, True), (9., 3., False), (12., 3.1, False), (12.34, 4.57, False),
])
def test_alignment_reserves_room_for_marker_error_and_drift(behind, lateral, accepted):
    target = dulu._early_target((lateral, behind), (0., 0.), (0., -20., 0.))
    assert (target is not None) == accepted
    if accepted:
        assert target == (0., 4.3)
        assert (6. - target[1]) * (lateral + .8) / (behind - .55 - target[1]) <= 1.2


@pytest.mark.parametrize('bad', [
    None, 'no_far', 'wrong_far', 'shift', 'merged', 'arrow', 'no_pair', 'frozen', 'gate', 'plate', 'prop',
])
def test_20115_start_the_second_drive_before_the_discs_overlap(monkeypatch, bad):
    ui, spec, spawn, pen, props, side, rear = _session(monkeypatch, 20115, 1)
    early = dulu.short_rear(ui, spec, spawn, side, rear, props)
    assert early
    fix = ui.minimap.update.return_value
    fix.position = ui.minimap.position = (763.93, -110.)
    fix.camera = 261.4
    pair = [dulu.ChestIndicator((736, 249), 67), dulu.ChestIndicator((681, 262), 9)]
    reference = (696.8, -115.21, 235.66)
    camera = dulu._reference_camera(pair, fix.position, reference)
    animal, _ = dulu._track(pair, fix.position, camera, spawn)
    assert math.dist(spawn[:2], animal) < .8
    assert dulu._early_target(fix.position, animal, pen) is None
    check = {
        'no_far': pair[1:], 'wrong_far': [dulu.ChestIndicator((736, 249), 59), pair[1]],
        'shift': [pair[0], dulu.ChestIndicator((650, 262), 9)],
        'merged': [pair[0], dulu.ChestIndicator((733, 262), 9)],
        'arrow': [pair[0], dulu.ChestIndicator((681, 262), 9, 'right')],
    }.get(bad, pair)
    if bad == 'frozen':
        ui.views = [32, 32]
    if bad == 'no_pair':
        ui.views = [32]
    if bad == 'gate':
        ui.nav_gate_at.return_value = True
    if bad == 'plate':
        ui.field_kibo_plates.return_value = [object()]
    if bad == 'prop':
        props.append((761., -111.))
    readings = iter([pair, pair, check])
    monkeypatch.setattr(dulu, '_markers', lambda *a, **k: next(readings))
    delivered = Mock(return_value=True)
    ok = dulu.drive_dulu(ui, spawn, pen, budget=Timer(12).start(), props=props, delivered=delivered,
                         reference=reference, rear_plan=(spec, early))
    assert ok == (bad is None)
    if bad is None:
        ui._mg_move_to.assert_not_called()
        dulu._step.assert_called_once()
        assert dulu._step.call_args.args[2] == pytest.approx((759.317, -111.387), abs=.01)
        delivered.assert_called_once()
    else:
        dulu._step.assert_not_called()
        delivered.assert_not_called()


@pytest.mark.parametrize('pid,limit', [(20115, 3.25), (12054, 1.5)])
def test_herding_only_widens_a_certified_rear_leg(monkeypatch, pid, limit):
    ui, spec, _, _, _, _, rear = _session(monkeypatch, pid, 0)
    ui.minimap.position = STOPS[pid, 0][0]
    ui._mg_move_to.return_value = True
    ui._mg_trigger_prompt.return_value = '对话'
    ui._mg_sprint_batch.return_value = True
    monkeypatch.setattr(escort, '_start_herd', lambda *a: True)
    monkeypatch.setattr(escort, 'escort_hud', lambda _: True)
    monkeypatch.setattr(escort, 'game_lang', lambda: 'cn')
    drive = Mock(return_value=False)
    monkeypatch.setattr(escort, 'drive_dulu', drive)
    assert escort.dulu_herding(ui, spec) == FAILED
    batch = ui._mg_sprint_batch.call_args.args[1]
    assert batch[0][1] == 2. and batch[1][1] == limit and batch[1][0][:2] == rear[:2]
    assert bool(drive.call_args.kwargs.get('rear_plan')) == (limit == 3.25)
