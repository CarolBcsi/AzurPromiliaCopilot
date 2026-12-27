"""Replays of T03 waves, T12 elite fights and the exact golden chest interaction."""
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from tasks.combat.enemy import enemy_bars
from tasks.explore.minigames import camp_catch
from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.world.world import DONE, FAILED, SKIP


@pytest.fixture(autouse=True)
def guards_out_of_view(monkeypatch):
    """These camps are passive kibo camps (camp_roster.KIBO). The defeat path found no guard tag in view and did not
    reach the chest, so the ordinary approach goes on (camp_catch.catch_camp_guards returns None)."""
    monkeypatch.setattr(camp_catch, 'catch_camp_guards', lambda *args: None)
    from tasks.explore.minigames import camp_defeat

    monkeypatch.setattr(camp_defeat, 'defeat_camp_guards', lambda *args: None)
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda ui: [])


def _camp(pl, monkeypatch):
    spec = minigame_spec(pl)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(image=None)
    ui.loop = lambda **kw: range(4)
    ui._mg_dismount = Mock()
    ui._mg_settle = Mock()
    ui._mg_face_nearby = Mock()
    ui.camera_set = Mock()
    ui.is_in_main = lambda: True
    ui.is_auto_fighting = ui.is_combo = ui.is_field_combat = lambda: False
    ui.appear = lambda *a, **k: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.field_fight = Mock(return_value='win')
    ui.interact_until_gone = Mock(return_value=True)
    ui.minimap = SimpleNamespace(position=spec.pos[:2])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(position=ui.minimap.position, similarity=0.93, inlier=0.68)
    monkeypatch.setattr(camps, 'enemy_bars', lambda _im: [])

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly']
        ui.minimap.position = target[:2]
        return True

    ui._mg_move_to = Mock(side_effect=move)
    return ui, spec


@pytest.mark.parametrize('bad', ['gate', 'different_floor', 'height_gap', 'water', 'steep', 'no_path', None])
def test_20293_guard_and_reward_are_on_a_single_slope(monkeypatch, bad):
    from tasks.explore.minigames import cage_route
    from tasks.map.route.walk import load_walk

    ui, spec = _camp(20293, monkeypatch)
    ui._has_nav_context = lambda: True
    ui.nav_walk = load_walk
    ui.nav_flight_clear_of_gates = lambda *a: bad != 'gate'
    guard = camps._guards(spec)[0]
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    assert reward[2] - guard[2] > 4.
    if bad == 'different_floor':
        reward = (*reward[:2], reward[2] + 8)
    elif bad == 'height_gap':
        base = cage_route._floor
        monkeypatch.setattr(cage_route, '_floor', lambda m, p: None if 741 <= p[0] <= 743 else base(m, p))
    elif bad in ('water', 'steep'):
        line = SimpleNamespace(water=bad == 'water', steep=bad == 'steep', is_blocked=False)
        ui.nav_walk = lambda pid: SimpleNamespace(mesh=load_walk(pid).mesh, line=lambda *_: line)
    elif bad == 'no_path':
        monkeypatch.setattr(type(load_walk(spec.plane).mesh), 'reaches', lambda *a, **k: False)
    for origin in [guard, (752.26, 178.77)]:
        assert bool(camps._sloped_camp(ui, spec, origin, reward)) == (bad is None)
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('bad', ['plane', 'global', 'far', 'weak', 'air', 'wild', 'special', 'popup', None])
def test_20286_arrival_can_supply_only_the_first_observation(monkeypatch, bad):
    ui, spec = _camp(20286, monkeypatch)
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    ui.is_mounted = lambda: False
    ui.is_flying = lambda: bad == 'air'
    ui.appear = lambda a: bad == 'popup'
    ui.field_kibo_plates = lambda: [object()] if bad == 'wild' else []
    ui.field_special_kibo = lambda: 'special' if bad == 'special' else None
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(743.0, 4.3) if bad != 'far' else (730., 4.), local=bad != 'global',
        plane=spec.plane if bad != 'plane' else 100000, similarity=.98 if bad != 'weak' else .45, inlier=.7)
    monkeypatch.setattr(camps, 'enemy_bars', lambda _: [object()])
    assert camps._arrival_bars(ui, spec, reward) is (bad is None)
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('second,expected', [('enemy', 'combat'), ('clear', 'quiet'), ('wild', SKIP)])
def test_20286_two_frames_required_before_engagement(monkeypatch, second, expected):
    ui, _ = _camp(20286, monkeypatch)
    frames = [True, second == 'enemy', False, False]

    def observe(skip_first, **kw):
        assert skip_first
        for i, bars in enumerate(frames):
            ui.device.image = bars
            if second == 'wild' and i:
                ui.field_kibo_plates = lambda: [object()]
            yield

    ui.loop = observe
    monkeypatch.setattr(camps, 'enemy_bars', lambda img: [object()] if img else [])
    assert camps._observe(ui, 0, arrival=True) == (expected, None)
    ui.field_fight.assert_not_called()


def test_spawn_order_and_group_count_match_all_camps():
    for spec in minigame_specs(types=[3, 12]):
        assert len(camps._guards(spec)) == (3 if spec.type == 3 else 1)
        assert len(spec.objects_by_spawner(50030)) == 1
    spec = minigame_spec(10044)
    assert len(spec.objects_by_spawner(99016)) == 6
    assert camps._guards(spec) == [spec.object_world_pos(spec.objects_by_tag(f'monster_{i}')[0])
                                   for i in (1, 2, 3)]


def _river_camp(monkeypatch):
    from tasks.chest import indicator
    from tasks.map.route.walk import load_walk

    ui, spec = _camp(20300, monkeypatch)
    ui.nav_walk = lambda plane=None: load_walk(plane or spec.plane)
    ui.nav_gates_closed = lambda *a: []
    ui.nav_fly_has_stamina = False
    ui._nav_fly_plane_confirmed = {spec.plane}
    ui.is_mounted = ui.is_flying = lambda: False
    ui.minimap.plane = spec.plane
    ui.minimap.position = (-47.85, 287.9)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, plane=spec.plane, local=True, similarity=.98, inlier=.69)
    ui.is_auto_fighting = lambda: not ui.field_fight.called
    ui.interact_rows = Mock(return_value=[object()])
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    monkeypatch.setattr(indicator, 'chest_indicators', lambda _: [SimpleNamespace(distance=18)])

    def fly(wp, end):
        assert end and wp.precise and wp.height == pytest.approx(260.08, abs=.02)
        assert ui.nav_height == pytest.approx(253.11, abs=.02)
        assert ui.minimap.position == (-45., 292.) and wp.position == (-64., 277.)
        assert not wp.expected_end[0]()
        ui.minimap.position = (-64.34, 277.21)
        return ['arrive']

    ui._goto_fly = Mock(side_effect=fly)
    return ui, spec


@pytest.mark.parametrize('bad', ['absent', 'late_combat', 'wrong_bank', 'missed_walk', 'lost', None])
def test_20300_cliff_return_requires_upper_bank_and_independent_pickup(monkeypatch, bad):
    from tasks.explore.minigames.cage_route import _floor

    ui, spec = _river_camp(monkeypatch)
    grid = ui.nav_walk()
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    start = ui.minimap.position
    assert _floor(grid.mesh, start) is None and _floor(grid.mesh, (-24.64, 279.6)) is None
    assert not grid.line(start, reward[:2]).is_blocked
    detour = grid.mesh.route(start, reward[:2], heights=(None, reward[2]), radius=1.4)
    assert [p.kind for p in detour.points if hasattr(p, 'kind')] == ['drop', 'jump']
    assert grid.length(start, detour.points) > 90.
    if bad == 'absent':
        ui.interact_until_gone.return_value = False
    elif bad == 'late_combat':
        ui.is_field_combat = lambda: ui.minimap.position == (-64.34, 277.21)
    elif bad == 'wrong_bank':
        ui._goto_fly.side_effect = lambda *a, **k: ['arrive']
    elif bad == 'missed_walk':
        move = ui._mg_move_to.side_effect
        ui._mg_move_to.side_effect = lambda plane, p, **kw: p == reward or move(plane, p, **kw)
    elif bad == 'lost':
        ui._goto_fly.side_effect = lambda *a, **k: ['lost']
    assert camps.clear_camp(ui, spec) == (DONE if bad is None else FAILED)
    ui.field_fight.assert_called_once()
    ui._goto_fly.assert_called_once()
    assert ui._mg_move_to.call_args_list[0].args[1][:2] == (-45., 292.)
    assert all(c.kwargs['speed'] == 'walk' and not c.kwargs['allow_fly'] for c in ui._mg_move_to.call_args_list)
    assert ui.interact_until_gone.call_count == int(bad in (None, 'absent'))
    assert ui.chest_count == int(bad is None)


@pytest.mark.parametrize('bad', [
    'glider', 'unknown_plane', 'no_flight', 'combat', 'wild', 'gate', 'roof', 'global', 'ambiguous', 'far',
    'failed_step', 'drift', 'missing_floor', 'water',
])
def test_20300_no_launch_from_unverified_cliff_or_water(monkeypatch, bad):
    from tasks.chest import indicator
    from tasks.explore.minigames import cage_route

    ui, spec = _river_camp(monkeypatch)
    if bad == 'glider':
        ui.nav_fly_has_stamina = True
    elif bad == 'unknown_plane':
        ui._fly_plane_confirmed_set().clear()
    elif bad == 'no_flight':
        ui.map_mount = False
    elif bad == 'combat':
        ui.is_field_combat = lambda: ui._mg_move_to.called
    elif bad == 'wild':
        ui.field_kibo_plates = lambda: [object()] if ui._mg_move_to.called else []
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *a: False
    elif bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **k: True
    elif bad == 'global':
        ui.minimap.update = lambda *a, **k: SimpleNamespace(
            position=ui.minimap.position, plane=spec.plane, local=False, similarity=.97, inlier=.8)
    elif bad in ('ambiguous', 'far'):
        markers = [18, 19] if bad == 'ambiguous' else [38]
        monkeypatch.setattr(indicator, 'chest_indicators', lambda _: [SimpleNamespace(distance=d) for d in markers])
    elif bad in ('failed_step', 'drift'):
        ui._mg_move_to.side_effect = lambda *a, **k: bad == 'drift'
    elif bad == 'missing_floor':
        monkeypatch.setattr(cage_route, '_floor', lambda *a: None)
    elif bad == 'water':
        mesh = ui.nav_walk().mesh
        ui.nav_walk = lambda pid: SimpleNamespace(mesh=mesh, line=lambda *_: SimpleNamespace(
            is_blocked=False, steep=False, water=1.))
    assert camps.clear_camp(ui, spec) == FAILED
    ui.field_fight.assert_called_once()
    ui._goto_fly.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    assert not ui.chest_count


@pytest.mark.parametrize('result', ['timeout', 'none'])
def test_20300_unconfirmed_outcome_does_not_trigger_flight(monkeypatch, result):
    ui, spec = _river_camp(monkeypatch)
    ui.field_fight.return_value = result
    ui._mg_move_to.side_effect = lambda *a, **k: False
    assert camps.clear_camp(ui, spec) == FAILED
    ui._goto_fly.assert_not_called()
    ui._mg_move_to.assert_called_once()
    assert ui._mg_move_to.call_args.args[1][:2] == spec.pos[:2]
    ui.interact_until_gone.assert_not_called()


def test_wave_counter_needs_two_agreeing_reads(monkeypatch):
    ui, _ = _camp(10096, monkeypatch)
    ui.appear = lambda *a, **k: True
    current = iter(('1', '2', '2', '2'))
    total = iter(('3', '8', '3', '3'))
    monkeypatch.setattr(camps.OCR_WAVE_CURRENT, 'ocr_single_line', lambda _: next(current))
    monkeypatch.setattr(camps.OCR_WAVE_TOTAL, 'ocr_single_line', lambda _: next(total))
    assert camps._observe(ui, 3) == ('quiet', 2)
    monkeypatch.setattr(camps.OCR_WAVE_CURRENT, 'ocr_single_line', lambda _: '')
    monkeypatch.setattr(camps.OCR_WAVE_TOTAL, 'ocr_single_line', lambda _: '3')
    assert camps._observe(ui, 3) == (FAILED, None)


def _opening(ui, monkeypatch):
    clock = SimpleNamespace(seconds=0.)
    monkeypatch.setattr(camps, 'time', SimpleNamespace(monotonic=lambda: clock.seconds))
    ui.appear = lambda *a, **k: True
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, camera=30. + ui.camera_set.call_count * 120., similarity=0.98, inlier=0.75)
    monkeypatch.setattr(camps.OCR_WAVE_CURRENT, 'ocr_single_line', lambda _: '0')
    monkeypatch.setattr(camps.OCR_WAVE_TOTAL, 'ocr_single_line', lambda _: '3')

    def frames(**kw):
        while clock.seconds < kw['timeout']:
            clock.seconds += 1.
            yield None

    ui.loop = frames
    return clock


def test_20122_opening_waits_for_hostile_activity_and_turns_on_measured_camera(monkeypatch):
    ui, _ = _camp(20122, monkeypatch)
    clock = _opening(ui, monkeypatch)
    ui.is_combo = lambda: clock.seconds >= 11.
    assert camps._observe(ui, 3, opening=True) == ('combat', 0)
    assert clock.seconds == 12.
    assert [c.args[0] for c in ui.camera_set.call_args_list] == [150., 270.]
    ui.field_fight.assert_not_called()


def test_20122_opening_times_out_quietly_or_stops_immediately_for_a_kibo(monkeypatch):
    ui, _ = _camp(20122, monkeypatch)
    clock = _opening(ui, monkeypatch)
    assert camps._observe(ui, 3, opening=True) == ('quiet', 0)
    assert 8.27 < clock.seconds <= 18.
    clock.seconds = 0.
    ui.camera_set.reset_mock()
    ui.field_kibo_plates = lambda: [object()] if clock.seconds >= 6. else []
    assert camps._observe(ui, 3, opening=True) == (SKIP, None)
    assert clock.seconds == 6. and ui.camera_set.call_count == 1
    ui.field_fight.assert_not_called()


def test_20126_grey_shield_does_not_hide_bar_or_change_the_image_seen_by_guards(monkeypatch):
    ui, _ = _camp(20126, monkeypatch)
    _opening(ui, monkeypatch)
    # Measured 01:47:04. The 72x2 core has a red peak of 203 over a 172-bright edge.
    image = np.full((720, 1280, 3), 172, np.uint8)
    image[272:274, 854:926] = (203, 105, 115)
    image[259:265, 858:878] = 220
    ui.device.image = image.copy()
    assert not enemy_bars(image)
    monkeypatch.setattr(camps, 'enemy_bars', enemy_bars)
    assert camps._observe(ui, 3, opening=True) == ('combat', 0)
    assert np.array_equal(ui.device.image, image)
    # The same scene outside an active wave must not trigger the additional detector.
    ui.appear = lambda *a, **k: False
    assert camps._observe(ui, 3) == ('quiet', None)
    ui.appear = lambda *a, **k: True
    ui.field_special_kibo = lambda: ('shiny',)
    assert camps._observe(ui, 3) == (SKIP, None)


def test_t03_20126_single_win_or_timeout_is_not_the_end(monkeypatch):
    ui, spec = _camp(20126, monkeypatch)
    states = iter([('combat', 0), ('combat', 1), ('combat', 2), ('quiet', None)])
    monkeypatch.setattr(camps, '_observe', lambda *_a: next(states))
    ui.field_fight.side_effect = ('win', 'timeout', 'win')
    assert ui.solve_t03_enemy_camp(spec) == DONE
    assert ui.field_fight.call_count == 3
    for call in ui.field_fight.call_args_list:
        assert not call.kwargs['provoke'] and call.kwargs['shiny_action'] == 'abort'
    assert ui._mg_settle.call_count == 2
    ui.interact_until_gone.assert_called_once()
    assert ui.chest_count == 1


def test_t03_waits_for_next_tagged_wave_and_requires_reward(monkeypatch):
    ui, spec = _camp(10096, monkeypatch)
    states = iter([('combat', 1), ('quiet', 2), ('combat', 2), ('quiet', None), ('quiet', None)])
    monkeypatch.setattr(camps, '_observe', lambda *_a: next(states))
    ui.field_fight.side_effect = ('timeout', 'win')
    ui.interact_until_gone.return_value = False
    assert ui.solve_t03_enemy_camp(spec) == FAILED
    assert ui._mg_move_to.call_args_list[0].args[1] == spec.object_world_pos(spec.objects_by_tag('monster_3')[0])
    assert ui._mg_move_to.call_args_list[-1].args[1] == spec.object_world_pos(spec.objects_by_tag('chest')[0])
    assert ui.field_fight.call_count == 2 and ui.chest_count == 0


def test_t03_no_attacks_outside_own_objective_or_claim_during_waves(monkeypatch):
    ui, spec = _camp(10044, monkeypatch)
    ui.is_combo = lambda: True
    assert ui.solve_t03_enemy_camp(spec) == FAILED
    ui.field_fight.assert_not_called()
    monkeypatch.setattr(camps, '_observe', lambda *_a: ('quiet', 1))
    assert ui.solve_t03_enemy_camp(spec) == FAILED
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('pl', [10096, 10185])
@pytest.mark.parametrize('hazard', ['special', 'plate'])
def test_special_or_wild_kibo_aborts_before_any_attack(monkeypatch, pl, hazard):
    ui, spec = _camp(pl, monkeypatch)
    if hazard == 'special':
        ui.field_special_kibo = lambda: ('shiny',)
    else:
        ui.field_kibo_plates = lambda: [object()]
    ui.is_auto_fighting = lambda: True
    assert ui.solver_for_type(spec.type)(spec) == SKIP
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('result, expected', [
    ('retreat', FAILED), ('shiny', SKIP), ('avoid', SKIP), ('shiny_starlink', SKIP), ('timeout', FAILED),
])
def test_t12_never_loots_or_attacks_again_on_retreat_or_protection(monkeypatch, result, expected):
    ui, spec = _camp(20287, monkeypatch)
    ui.is_combo = lambda: True
    ui.field_fight.return_value = result
    assert ui.solve_t12_guarded_chest(spec) == expected
    assert ui.field_fight.call_count == (2 if result == 'timeout' else 1)
    ui.interact_until_gone.assert_not_called()


def test_t12_rechecks_kibo_between_fights(monkeypatch):
    ui, spec = _camp(20287, monkeypatch)
    ui.is_combo = lambda: True
    ui.field_special_kibo = lambda: ('special',) if ui.field_fight.called else None
    assert ui.solve_t12_guarded_chest(spec) == SKIP
    ui.field_fight.assert_called_once()
    ui.interact_until_gone.assert_not_called()


def test_t12_empty_camp_or_unavailable_position_cannot_claim_field_chests(monkeypatch):
    ui, spec = _camp(10195, monkeypatch)
    ui.interact_until_gone.return_value = False
    assert ui.solve_t12_guarded_chest(spec) == FAILED
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.reset_mock()
    ui.minimap.position = None
    assert ui.solve_t12_guarded_chest(spec) == FAILED
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('pl', [20323, 10168, 10311, 20290, 20291])
def test_t12_nearby_combo_cannot_authorise_combat_at_a_non_chasing_kibo_group(monkeypatch, pl):
    ui, spec = _camp(pl, monkeypatch)
    ui.is_combo = lambda: True
    assert ui.solve_t12_guarded_chest(spec) == SKIP
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    ui._mg_move_to.assert_not_called()


def test_t12_new_hostile_evidence_required_to_extend_a_monster_fight(monkeypatch):
    ui, spec = _camp(20287, monkeypatch)
    ui.is_combo = lambda: ui.field_fight.call_count < 2
    ui.field_fight.side_effect = ('timeout', 'win')
    assert ui.solve_t12_guarded_chest(spec) == DONE
    assert ui.field_fight.call_count == 2 and ui.chest_count == 1


def test_t12_pl10168_moves_off_the_lid_and_requires_real_interaction(monkeypatch):
    from tasks.chest.indicator import ChestIndicator

    ui, spec = _camp(10168, monkeypatch)
    ui.minimap.position = (238.71, -165.39)
    ui.device.image = object()
    ui.interact_until_gone.side_effect = [False, True]
    guard = camps._guards(spec)[0]
    chest = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda _: [ChestIndicator((878, 555), 1)])
    assert ui.solve_t12_guarded_chest(spec) == DONE
    moves = ui._mg_move_to.call_args_list
    assert [move.args[1] for move in moves] == [guard, chest]
    assert moves[0].kwargs['threshold'] == .85 and moves[0].kwargs['timeout'] == 5.
    assert ui.chest_count == 1 and ui.interact_until_gone.call_count == 2
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', ['distance', 'missing', 'ambiguous', 'cross', 'height', 'combat'])
def test_t12_cannot_move_off_an_unconfirmed_lid(monkeypatch, bad):
    from tasks.chest.indicator import ChestIndicator

    ui, spec = _camp(10168, monkeypatch)
    ui.device.image = object()
    here = (238.71, -165.39)
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    guard = camps._guards(spec)[0]
    markers = [ChestIndicator((878, 555), 0 if bad == 'distance' else 1)]
    if bad == 'missing':
        markers.clear()
    if bad == 'ambiguous':
        markers.append(ChestIndicator((385, 314), 2))
    if bad == 'cross':
        guard = (240.69, -167.1, reward[2])
    if bad == 'height':
        guard = (*guard[:2], reward[2] + 8)
    ui.is_field_combat = lambda: bad == 'combat'
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda _: markers)
    assert not camps._t12_lid_blocks_view(ui, here, reward, guard)


def test_t12_check_plates_again_after_stepping_away(monkeypatch):
    from tasks.chest.indicator import ChestIndicator

    ui, spec = _camp(10168, monkeypatch)
    ui.minimap.position = (238.71, -165.39)
    ui.device.image = object()
    ui.interact_until_gone.return_value = False
    ui.field_kibo_plates = lambda: [object()] if ui._mg_move_to.called else []
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda _: [ChestIndicator((878, 555), 1)])
    assert ui.solve_t12_guarded_chest(spec) == SKIP
    ui.field_fight.assert_not_called()
    assert not ui.chest_count and ui._mg_move_to.call_count == 1


def test_pl10254_guard_appears_during_last_chest_row_wait(monkeypatch):
    ui, spec = _camp(10254, monkeypatch)
    chest = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    ui.minimap.position = (chest[0] + 4., chest[1])
    ui.interact_until_gone.side_effect = [False, True]
    ui.is_combo = lambda: ui.interact_until_gone.call_count == 1 and not ui.field_fight.called
    assert camps.clear_camp(ui, spec) == DONE
    ui.field_fight.assert_called_once()
    assert ui.field_fight.call_args.kwargs['provoke'] is False
    assert ui.chest_count == 1


def test_pl10254_special_guard_after_empty_chest_row_is_protected(monkeypatch):
    ui, spec = _camp(10254, monkeypatch)
    ui.interact_until_gone.return_value = False
    ui.field_special_kibo = lambda: 'special' if ui.interact_until_gone.called else None
    ui.is_combo = lambda: ui.interact_until_gone.called
    assert camps.clear_camp(ui, spec) == SKIP
    ui.field_fight.assert_not_called()
    assert not ui.chest_count


@pytest.mark.parametrize('bad', ['none', 'distant', 'ambiguous', 'combat', 'no_reward', 'special'])
def test_pl20282_return_reaches_the_chest_at_the_deadline(monkeypatch, bad):
    ui, spec = _camp(20282, monkeypatch)
    ui.minimap.position = (653.8, -3.5)
    now = [0.]
    monkeypatch.setattr(camps, 'time', SimpleNamespace(monotonic=lambda: now[0]))
    ui.is_auto_fighting = lambda: not ui.field_fight.called or (bad == 'combat' and now[0] > 180)
    ui.field_special_kibo = lambda: 'special' if bad == 'special' and now[0] > 180 else None
    ui.interact_rows = lambda _: [object()] * (2 if bad == 'ambiguous' else 1)
    ui.interact_until_gone.return_value = bad != 'no_reward'

    def arrive(plane, target, **kw):
        now[0] = 181.
        ui.minimap.position = (656.12, -7.96) if bad != 'distant' else spec.pos[:2]
        return True

    ui._mg_move_to.side_effect = arrive
    assert (camps.clear_camp(ui, spec) == DONE) == (bad == 'none')
    assert ui.chest_count == int(bad == 'none')
    assert ui.interact_until_gone.call_count == int(bad in ('none', 'no_reward'))
    ui.field_fight.assert_called_once()
    ui._mg_move_to.assert_called_once()


@pytest.mark.parametrize('bad', ['drift', 'global', 'plane', 'duplicate', 'missing', 'combat', None])
def test_pl20284_stationary_single_chest_does_not_need_a_turn(monkeypatch, bad):
    ui, spec = _camp(20284, monkeypatch)
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=(679.32, -106.62) if bad != 'drift' else (678.46, -98.30),
        local=bad != 'global', plane=spec.plane if bad != 'plane' else 100000, similarity=.98, inlier=.74)
    ui.is_combo = lambda: bad == 'combat'
    ui.interact_rows = lambda _: [object()] * (2 if bad == 'duplicate' else 0 if bad == 'missing' else 1)
    assert camps._reward_in_view(ui, spec, reward) == (bad is None)
    ui.interact_until_gone.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('next_frame', ['clear', 'protected', 'wild_on_arrival'])
def test_pl20284_reward_row_does_not_skip_the_next_safety_check(monkeypatch, next_frame):
    ui, spec = _camp(20284, monkeypatch)
    ui.minimap.position = (678.46, -98.30)
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=True, plane=spec.plane, similarity=.98, inlier=.74)
    ui.is_auto_fighting = lambda: not ui.field_fight.called
    ui.interact_rows = Mock(return_value=[object()])
    ui.field_kibo_plates = lambda: [object()] if next_frame == 'wild_on_arrival' and ui._mg_move_to.called else []
    ui.field_special_kibo = lambda: 'special' if next_frame == 'protected' and ui.interact_rows.called else None
    assert camps.clear_camp(ui, spec) == (DONE if next_frame == 'clear' else SKIP)
    ui._mg_face_nearby.assert_not_called()
    if next_frame == 'wild_on_arrival':
        ui.interact_rows.assert_not_called()
    ui.field_fight.assert_called_once()
    assert ui.chest_count == ui.interact_until_gone.call_count == int(next_frame == 'clear')


def test_pl10168_close_plate_prevents_engagement_even_with_a_red_bar(monkeypatch):
    ui, _ = _camp(10168, monkeypatch)
    frame = np.full((720, 1280, 3), (50, 70, 30), np.uint8)
    # The camera was between the two birds. A cyan highlight alone isn't a name plate.
    cv2.ellipse(frame, (388, 159), (16, 16), 0, -90, 187, (65, 188, 234), 2)
    assert not camps._close_plate(frame)
    icon = camps.get_button(camps.KIBO_PLATE_ICON).templates[0].image
    frame[134:174, 370:410] = cv2.resize(icon, (40, 40), interpolation=cv2.INTER_CUBIC)
    cv2.ellipse(frame, (388, 159), (16, 16), 0, -90, 187, (65, 188, 234), 2)
    assert camps._close_plate(frame)
    ui.device.image = frame
    monkeypatch.setattr(camps, 'enemy_bars', lambda _: [object()])
    assert camps._observe(ui, 0) == (SKIP, None)
    ui.field_fight.assert_not_called()


def test_close_plate_interrupts_both_reads(monkeypatch):
    ui, _ = _camp(10168, monkeypatch)
    monkeypatch.setattr(camps, 'enemy_bars', lambda _: [object()])
    plates = iter([False, True, False])
    ui.loop = lambda **kw: range(3)
    monkeypatch.setattr(camps, '_close_plate', lambda _: next(plates))
    assert camps._observe(ui, 0) == (SKIP, None)
    plates = iter([True, False, False])
    assert camps._observe(ui, 0) == ('combat', None)


@pytest.mark.parametrize('when', ['arrival', 'after_return'])
def test_pl10168_rechecks_late_marker_and_steps_off_lid_once(monkeypatch, when):
    from tasks.chest.indicator import ChestIndicator

    ui, spec = _camp(10168, monkeypatch)
    ui.device.image = object()
    ui.minimap.position = (238.63, -164.69)  # 1.88 m from lid, 1.47 m from group.
    chest = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    guard = camps._guards(spec)[0]

    def move(plane, target, **kw):
        assert not kw['allow_fly']
        ui.minimap.position = (239.25, -165.26) if target == chest else target[:2]
        return True

    def markers(_):
        if ui.minimap.position == (239.25, -165.26):
            return [ChestIndicator((638, 598), 1)]
        return [ChestIndicator((880, 554), 2)] if when == 'arrival' else []

    ui._mg_move_to.side_effect = move
    ui.interact_until_gone.return_value = False
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators', markers)
    assert camps.clear_camp(ui, spec) == FAILED
    expected = [guard, chest] if when == 'arrival' else [chest, guard, chest]
    assert [c.args[1] for c in ui._mg_move_to.call_args_list] == expected
    assert ui.chest_count == 0
    ui.field_fight.assert_not_called()


def test_pl10257_visits_offset_marker_and_watches_both_directions(monkeypatch):
    ui, spec = _camp(10257, monkeypatch)
    ui.minimap.position = (-457.38, 325.02)
    ui.interact_until_gone.return_value = False
    guard = camps._guards(spec)[0]
    assert camps.clear_camp(ui, spec) == FAILED
    assert [c.args[1] for c in ui._mg_move_to.call_args_list] == [spec.pos, guard]
    assert ui._mg_move_to.call_args_list[0].kwargs['threshold'] == .75
    assert [c.args[0] for c in ui.camera_set.call_args_list] == [
        camps.bearing(spec.pos, guard), camps.bearing(guard, spec.pos)]
    assert ui.chest_count == 0
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('case, nobody', [
    ('empty', True), ('chest', False), ('fight', False),
    # Kibo do not come by themselves: the look all round counts, that found a guard or did not end
    ('guard', False), ('cut short', None), ('kibo gone', True),
    # After the look round a plate stood there, and she did not get to where the guards spawn
    ('plate', None), ('stuck', None)])
def test_a_quiet_camp_without_its_chest_has_nobody(monkeypatch, case, nobody):
    from tasks.explore.minigames import camp_defeat

    kibo = case in ('guard', 'cut short', 'kibo gone', 'plate')
    ui, spec = _camp(20288 if kibo else 20284, monkeypatch)
    ui.minimap.position = spec.object_world_pos(spec.objects_by_spawner(50030)[0])[:2]
    ui.interact_until_gone.return_value = False
    ui._has_nav_context = lambda: False
    seen = {'guard': False, 'kibo gone': True, 'plate': True}.get(case)
    monkeypatch.setattr(camp_defeat, 'defeat_camp_guards', lambda ui, *a: setattr(ui, '_mg_nobody', seen))
    if case == 'chest':
        monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda ui: [SimpleNamespace(distance=1)])
    if case == 'fight':
        ui.is_auto_fighting = lambda: not ui.field_fight.called
    if case == 'plate':
        monkeypatch.setattr(camps, '_observe', lambda *a: (SKIP, None))
    if case == 'stuck':
        # The guards spawn 6 m from the chest, all walks end where they began
        (x, z), y = ui.minimap.position, camps._guards(spec)[0][2]
        monkeypatch.setattr(camps, '_guards', lambda spec: [(x + 6., z, y)])
        ui._mg_move_to = Mock()
    assert camps.clear_camp(ui, spec) != DONE and ui._mg_nobody is nobody


def test_pl10257_checks_safety_again_on_the_marker(monkeypatch):
    ui, spec = _camp(10257, monkeypatch)
    ui.minimap.position = (-457.38, 325.02)
    ui.field_special_kibo = lambda: ('shiny',) if ui._mg_move_to.called else None
    assert camps.clear_camp(ui, spec) == SKIP
    assert ui._mg_move_to.call_count == 1
    ui.camera_set.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def test_pl10257_normal_fight_requires_post_marker_evidence(monkeypatch):
    ui, spec = _camp(10257, monkeypatch)
    ui.minimap.position = (-457.38, 325.02)
    ui.is_auto_fighting = lambda: ui.camera_set.called and not ui.field_fight.called
    assert camps.clear_camp(ui, spec) == DONE
    ui.field_fight.assert_called_once()
    assert ui.field_fight.call_args.kwargs['provoke'] is False
    ui.interact_until_gone.assert_called_once()
    assert ui.chest_count == 1


@pytest.mark.parametrize('bad_fix', [False, True])
def test_pl10257_anchor_walk_requires_a_fresh_fix_not_a_success_flag(monkeypatch, bad_fix):
    ui, spec = _camp(10257, monkeypatch)
    ui.minimap.position = (-457.38, 325.02)
    ui.interact_until_gone.return_value = False

    def move(plane, target, **kw):
        ui.minimap.position = None if bad_fix else target[:2]
        return False

    ui._mg_move_to.side_effect = move
    assert camps.clear_camp(ui, spec) == FAILED
    assert ui.camera_set.called is not bad_fix
    assert ui.interact_until_gone.called is not bad_fix
    ui.field_fight.assert_not_called()
