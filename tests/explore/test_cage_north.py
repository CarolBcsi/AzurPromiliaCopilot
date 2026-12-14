"""PL20398. The old east approach reached 3.42 m once, then bounced back outside the guard radius."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import cage_entrance, cage_north as north, cage_pursuit, escort
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED


@pytest.fixture
def field(monkeypatch):
    ui = Mock()
    spec = minigame_spec(20398)
    ui.pos = ui.minimap.position = north.PAD
    ui.minimap.plane = spec.plane
    ui.nav_fly_has_stamina = False
    ui.nav_walk.side_effect = load_walk
    ui._fly_plane_confirmed_set.return_value = {spec.plane}
    ui._has_nav_context.return_value = True
    ui.collectible_flight_enabled.return_value = ui.nav_fly_allowed.return_value = True
    ui._nav_target_has_roof.return_value = ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.is_hp_bar.return_value = ui.is_in_main.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.field_kibo_plates.return_value = []
    ui.field_special_kibo.return_value = None
    ui.joystick.is_down = False
    for fn in (ui.appear, ui.is_mounted, ui.is_flying, ui.is_fly_up_visible, ui.is_world_dead,
               ui.nav_interrupted, ui.is_field_locked_on, ui.is_field_combat, ui.is_combo, ui.is_auto_fighting):
        fn.return_value = False
    ui.clock = 0.
    ui.camera = 112.5
    ui.speed = MotionModel.WALK_SPEED
    ui.local = True
    ui.after = lambda i: None
    ui.views = []
    ui.moves = []
    ui.terrain = load_walk(spec.plane).mesh
    ui.nav_height_here.side_effect = lambda p: north._floor(ui.terrain, p)
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        plane=ui.minimap.plane, position=ui.pos, camera=ui.camera, local=ui.local, similarity=.95, inlier=.67)

    def frames(skip_first, **kw):
        assert not skip_first
        for i in range(24):
            ui.clock += .42
            ui.device.image = np.zeros((720, 1280, 3), np.uint8)
            ui.device.image[120:240, 240:420] = (i % 3) * 70
            ui.after(i)
            ui.views.append(ui.pos)
            yield None

    def pulse(device, direction, ms):
        assert device is ui.device and 0 < ms <= 810
        angle = math.radians(direction + ui.camera + GotoController.CONE_OFFSET)
        length = ui.speed * ms / 1000.
        ui.pos = ui.minimap.position = ui.pos[0] + length * math.sin(angle), ui.pos[1] + length * math.cos(angle)
        ui.moves.append(ui.pos)

    ui.loop.side_effect = frames
    monkeypatch.setattr(north, 'time', SimpleNamespace(monotonic=lambda: ui.clock))
    monkeypatch.setattr(north, '_saddle_colour', lambda _: 'white')
    monkeypatch.setattr(north, 'walk_pulse', pulse)
    monkeypatch.setattr(north, '_close_plate', lambda _: False)
    monkeypatch.setattr(north, 'engaged_after_walk', lambda _: False)
    monkeypatch.setattr(north, 'boss_hp_ratio', lambda _: None)
    monkeypatch.setattr(north, 'boss_active_layer_ratio', lambda _: None)
    ui.rescue = True
    monkeypatch.setattr(escort, '_rescue_frame', lambda _: ui.rescue)
    yield ui, spec
    ui.device.click.assert_not_called()
    ui.field_attack.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


def test_161733_east_stop_is_outside_the_original_trigger_and_guard_radius(field):
    ui, spec = field
    ui.pos = ui.minimap.position = (1101.33, 1373.53)
    assert math.dist(ui.pos, north.TRIGGER[:2]) == pytest.approx(4.13, abs=.02)
    assert math.dist(ui.pos, north.GROUP[:2]) == pytest.approx(5.51, abs=.02)
    assert not cage_pursuit._guard_view(ui, spec, load_walk(spec.plane), ui.minimap.update(), north.TRIGGER,
                                        north.GROUP, north.CAGE)
    assert north.approach_north(ui, spec) is None
    assert not ui.moves


def test_dry_north_bank_keeps_route_identity_and_room_for_coast(field):
    ui, spec = field
    target = spec.to_route_target()
    chosen = cage_entrance.entrance_target(ui, target)
    assert chosen.position == north.PAD
    assert chosen.height == pytest.approx(186.11, abs=.03)
    assert replace(chosen, position=target.position, height=target.height) == target
    assert min(math.dist(north.PAD, p) for p in north._obstacles()) > 13.6
    assert not north._clear_pad(load_walk(spec.plane), target.position, north._floor(ui.terrain, target.position))
    assert ui._nav_target_has_roof.call_count == 25
    assert cage_entrance.entrance_target(ui, chosen) is chosen


@pytest.mark.parametrize('bad', [
    'other', 'stale', 'jp', 'no_nav', 'flight_off', 'stamina', 'unconfirmed', 'blocked', 'roof', 'edge_roof',
    'gate', 'wall', 'no_mesh', 'lower', 'rim', 'hazard', 'no_census', 'detour',
])
def test_unverified_flight_or_ground_paths_never_shift_a_target(field, monkeypatch, bad):
    ui, spec = field
    target = spec.to_route_target()
    if bad == 'other':
        target = minigame_spec(20399).to_route_target()
    if bad == 'stale':
        target = replace(target, height=target.height - 4.)
    if bad == 'jp':
        monkeypatch.setattr(north, 'game_lang', lambda: 'jp')
    if bad == 'no_nav':
        ui._has_nav_context.return_value = False
    if bad == 'flight_off':
        ui.collectible_flight_enabled.return_value = False
    if bad == 'stamina':
        ui.nav_fly_has_stamina = True
    if bad == 'unconfirmed':
        ui._fly_plane_confirmed_set.return_value = set()
    if bad == 'blocked':
        ui.nav_fly_allowed.return_value = False
    if bad == 'roof':
        ui._nav_target_has_roof.return_value = True
    if bad == 'edge_roof':
        ui._nav_target_has_roof.side_effect = lambda _, p, **kw: p != north.PAD
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda _, p: p == north.GROUP[:2]
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'no_mesh':
        ui.nav_walk.side_effect = lambda _: None
    if bad == 'lower':
        monkeypatch.setattr(north, '_floor', lambda *a: 171.)
    if bad == 'rim':
        monkeypatch.setattr(north, '_clear_pad', lambda *a: False)
    if bad == 'hazard':
        monkeypatch.setattr(north, '_obstacles', lambda: [(1100., 1374.)])
    if bad == 'no_census':
        monkeypatch.setattr(north, '_obstacles', lambda: [])
    if bad == 'detour':
        monkeypatch.setattr(load_walk(spec.plane), 'plan', lambda *a, **kw: SimpleNamespace(status='mesh', points=[]))
    assert north.north_target(ui, target) is target


@pytest.mark.parametrize('dx,dz,speed', [
    (0., 0., 1.3), (0., 0., 1.5), (.7, .3, 1.3), (-1., .5, 1.3), (.45, -1.6, 1.2),
])
def test_actual_foot_positions_reach_the_original_guard_checks(field, dx, dz, speed):
    ui, spec = field
    ui.pos = ui.minimap.position = north.PAD[0] + dx, north.PAD[1] + dz
    ui.speed = speed
    assert north.approach_north(ui, spec)
    assert 1 <= len(ui.moves) <= 9
    assert ui.views[-2:] == [ui.pos, ui.pos]
    assert math.dist(ui.pos, north.TRIGGER[:2]) <= 3.6
    assert math.dist(ui.pos, north.GROUP[:2]) <= 3.5
    assert math.dist(ui.pos, north.CAGE[:2]) <= 5.
    assert min(math.dist(p, q) for q in north._obstacles() for p in ui.moves) >= 10.


@pytest.mark.parametrize('bad', [
    'stuck', 'slide', 'stale', 'ground', 'no_ground', 'roof', 'frozen', 'heading', 'weak', 'nest', 'gate', 'wall',
    'popup', 'mounted', 'flying', 'held', 'locked', 'hp', 'combat', 'wild', 'special', 'close', 'boss', 'late',
])
def test_interruptions_stop_the_approach_without_an_encounter(field, monkeypatch, bad):
    ui, spec = field
    if bad == 'stuck':
        ui.speed = 0.

    def change(i):
        if i < 2:
            return
        if bad == 'slide':
            ui.pos = (1103., 1374.)
        if bad == 'stale':
            ui.local = False
        if bad == 'ground':
            ui.nav_height_here.side_effect = lambda _: 191.
        if bad == 'no_ground':
            ui.nav_height_here.side_effect = lambda _: None
        if bad == 'roof':
            ui._nav_target_has_roof.return_value = True
        if bad == 'frozen':
            ui.device.image.fill(55)
        if bad == 'heading':
            ui.camera = None
        if bad == 'weak':
            ui.minimap.plane = 100000
        if bad == 'nest':
            ui.rescue = False
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad == 'wall':
            ui.nav_flight_clear_of_gates.return_value = False
        if bad == 'popup':
            ui.appear.return_value = True
        if bad == 'mounted':
            ui.is_mounted.return_value = True
        if bad == 'flying':
            ui.is_flying.return_value = True
        if bad == 'held':
            ui.joystick.is_down = True
        if bad == 'locked':
            ui.is_field_locked_on.return_value = True
        if bad == 'hp':
            ui.hp_ratio.return_value = .7
        if bad == 'combat':
            monkeypatch.setattr(north, 'engaged_after_walk', lambda _: True)
        if bad == 'wild':
            ui.field_kibo_plates.return_value = ['wild']
        if bad == 'special':
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'close':
            monkeypatch.setattr(north, '_close_plate', lambda _: True)
        if bad == 'boss':
            monkeypatch.setattr(north, 'boss_hp_ratio', lambda _: .8)
        if bad == 'late':
            ui.clock = 16.

    ui.after = change
    assert north.approach_north(ui, spec) is False
    assert len(ui.moves) == 1


@pytest.mark.parametrize('progress', [None, (0, 0), (1, 0)])
def test_arrival_never_substitutes_for_the_existing_escort_and_contact_reads(field, monkeypatch, progress):
    ui, spec = field
    monkeypatch.setattr(escort, '_at_delivery_chest', lambda *a: False)
    monkeypatch.setattr(escort, '_escort_progress', Mock(return_value=progress))
    monkeypatch.setattr(escort, '_cage_encounter', Mock(return_value=FAILED))
    assert escort.chick_escort(ui, spec) == FAILED
    escort._escort_progress.assert_called_once_with(ui, wait_s=6.)
    if progress == (0, 0):
        escort._cage_encounter.assert_called_once_with(ui, spec, north.CAGE, False)
    else:
        escort._cage_encounter.assert_not_called()
