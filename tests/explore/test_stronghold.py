from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.explore.minigames import runner, stronghold
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import DONE, FAILED, SKIP


@pytest.mark.parametrize('digits, total, expected', [
    ('313', 3, 3), ('012', 2, 0), ('1/1', 1, 1), ('1/3', 3, 1),
    ('1/3', 2, None), ('3/2', 2, None), ('13', 3, None), ('1/10', 1, None),
])
def test_t29_hud_uses_known_number_of_groups(digits, total, expected):
    assert stronghold._counter(digits, total) == expected


def _scene(monkeypatch, pid=11018):
    spec = minigame_spec(pid)
    target = spec.object_world_pos(spec.objects_by_spawner(6040908, 6040909)[0])
    ui = Mock()
    ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    ui.device.image[254:273, 35:53] = (12, 168, 96)
    ui.is_in_main.return_value = True
    ui.appear.side_effect = lambda button, **kw: button != POPUP_CONFIRM
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.loop.side_effect = lambda **kw: range(5)
    ui._mg_move_to.return_value = True
    ui.is_field_combat.return_value = False
    ui.is_combo.return_value = False
    ui.nav_height_here.return_value = target[2]
    fix = SimpleNamespace(plane=spec.plane, position=target[:2], local=True, similarity=.94, inlier=.69)
    ui.minimap.update.return_value = fix
    row = SimpleNamespace(center=(811, 364), ocr_text='???', button='treasure')
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [row])
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: [])
    n = len(spec.objects_by_tag('monster'))
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', lambda _: f'{n}/{n}')
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_TREASURE, 'ocr_single_line',
                        lambda img: '1/1' if img[291, 40, 1] else '0/1')
    return ui, spec, fix, row


def test_t29_single_action_after_verified_hud_clear(monkeypatch):
    ui, spec, *_ = _scene(monkeypatch)

    def complete(button):
        assert button == 'treasure'
        ui.device.image[282:301, 35:53] = (12, 168, 96)

    ui.device.click.side_effect = complete
    assert runner.WorldMinigames.solve_t29_guarded_cage(ui, spec) == DONE
    ui.field_fight.assert_not_called()
    ui.device.click.assert_called_once_with('treasure')
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('reason', [
    'wrong_layer', 'wrong_plane', 'missing_height', 'unknown_fix', 'competing_egg', 'wrong_row',
    'dialog', 'unconfirmed_clear', 'not_full', 'no_treasure_hud', 'extra_124', 'stale',
])
def test_t29_never_selects_an_ambiguous_interaction(monkeypatch, reason):
    pid = 11021 if reason == 'competing_egg' else 11018
    ui, spec, fix, row = _scene(monkeypatch, pid)
    if reason == 'wrong_layer':
        ui.nav_height_here.return_value += 6
    elif reason == 'wrong_plane':
        fix.plane = 101000
    elif reason == 'missing_height':
        ui.nav_height_here.return_value = None
    elif reason == 'unknown_fix':
        fix.position = None
    elif reason == 'wrong_row':
        row.center = (810, 388)
    elif reason == 'dialog':
        ui.appear.side_effect = lambda *a, **k: True
    elif reason == 'unconfirmed_clear':
        ui.device.image[:] = 0
    elif reason == 'not_full':
        monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', lambda _: '1/3')
    elif reason == 'no_treasure_hud':
        ui.appear.side_effect = lambda *a, **k: False
    elif reason == 'extra_124':
        monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [row, row])
    elif reason == 'stale':
        fix.local = False
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


def test_t29_the_nearby_egg_requires_a_different_standing_point(monkeypatch):
    ui, spec, fix, row = _scene(monkeypatch, 11021)
    target = spec.object_world_pos(spec.objects[0])
    obstacles = stronghold._other_interactions(spec, target)
    assert obstacles and stronghold._position(ui, spec, target, obstacles) is None
    fix.position = stronghold.approach_point(target, obstacles)[:2]
    assert stronghold._position(ui, spec, target, obstacles) == fix.position


@pytest.mark.parametrize('after', ['unchanged', 'disappeared', 'dialog'])
def test_t29_no_credit_without_treasure_progress(monkeypatch, after):
    ui, spec, _, row = _scene(monkeypatch)
    row.ocr_text = '打开'

    def open_treasure(_):
        if after == 'disappeared':
            ui.appear.side_effect = lambda *a, **k: False
        elif after == 'dialog':
            ui.appear.side_effect = lambda *a, **k: True

    ui.device.click.side_effect = open_treasure
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui.device.click.assert_called_once_with('treasure')
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('guard', ['special', 'plates'])
def test_t29_never_provokes_wild_kibo(monkeypatch, guard):
    ui, spec, *_ = _scene(monkeypatch)
    ui.is_field_combat.return_value = True
    if guard == 'special':
        ui.field_special_kibo.return_value = (1, 2)
    else:
        ui.field_kibo_plates.return_value = [object()]
    assert stronghold.clear_stronghold(ui, spec) == SKIP
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


def test_pl11018_missing_hud_reapproaches_actual_nest_once_without_input(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 11018)
    fix.position = (429.87, -381.28)
    ui.nav_height_here.return_value = 102.
    ui.loop.side_effect = lambda **kw: range(14)
    elapsed = iter(range(20))
    monkeypatch.setattr(stronghold, 'time', SimpleNamespace(monotonic=lambda: next(elapsed)))
    monkeypatch.setattr(stronghold, 'progress', lambda *args: None)
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui._mg_move_to.assert_called_once()
    assert not ui._mg_move_to.call_args.kwargs['allow_fly']
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


def test_pl11021_five_delayed_objective_frames_do_not_trigger_a_blind_approach(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 11021)
    fix.position = (-490.54, 129.30)
    times = (0., .5, 1.1, 1.9, 2.8, 4.4, 5.2)
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(stronghold, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    readings = iter([None] * 5 + [(1, 0), (1, 0)])
    monkeypatch.setattr(stronghold, 'progress', lambda *args: next(readings))
    monkeypatch.setattr(stronghold, '_claim', Mock(return_value=FAILED))

    def frames(**kw):
        for clock.now in times:
            yield None

    ui.loop.side_effect = frames
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    stronghold._claim.assert_called_once()
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


def test_pl11021_landing_on_true_ground_rechecks_near_the_nest_once(monkeypatch):
    from tasks.map.route.walk import load_walk

    ui, spec, fix, _ = _scene(monkeypatch, 11021)
    fix.position = (-490.54, 129.30)
    ui.nav_height_here.return_value = spec.pos[2]
    ui.nav_walk.return_value = load_walk(spec.plane)
    elapsed = iter(range(30))
    monkeypatch.setattr(stronghold, 'time', SimpleNamespace(monotonic=lambda: next(elapsed)))
    ui.loop.side_effect = lambda **kw: range(20)
    monkeypatch.setattr(stronghold, 'progress', lambda *args: None)
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui._mg_move_to.assert_called_once()
    call = ui._mg_move_to.call_args
    assert call.kwargs['allow_fly'] is False
    assert call.args[1] == pytest.approx((-489.87, 140.05, 159.795), abs=.01)
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', ['height', 'uncertain', 'water', 'wrong_plane', 'gate', 'lost'])
def test_t29_no_long_reentry_on_uncertain_surface_or_fix(monkeypatch, bad):
    from tasks.map.route.navmesh import WATER_TAG

    ui, spec, fix, _ = _scene(monkeypatch, 11021)
    fix.position = (-490.54, 129.30)
    mesh = ui.nav_walk.return_value.mesh
    mesh.candidates.return_value = [0, 1]
    mesh.contains.return_value = True
    mesh.tags = [WATER_TAG if bad == 'water' else 0, 0]
    mesh.height.side_effect = [139.36 if bad in ('height', 'uncertain') else 159.2,
                               139.36 if bad == 'height' else 159.2]
    target = spec.object_world_pos(spec.objects[0])
    mesh.route.return_value = SimpleNamespace(status='mesh', points=[target[:2]])
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    if bad == 'wrong_plane':
        fix.plane = 101000
    if bad == 'lost':
        fix.local = False
    assert not stronghold._reenter(ui, spec, target)
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()


def test_pl11021_rechecks_guard_after_detour_before_last_walk(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 11021)
    target = fix.position
    fix.position = spec.pos[:2]
    attempts = []

    def step(plane, point, **kw):
        attempts.append(kw['speed'])
        fix.position = (target[0] - 3., target[1] - 4.)
        ui.field_special_kibo.return_value = 'protected'
        return False

    ui._mg_move_to.side_effect = step
    assert stronghold.clear_stronghold(ui, spec) == SKIP
    assert attempts == ['run']
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('after, active, expected', [
    ([(3, 1), None], False, DONE),
    ([(3, 1), (3, 1)], True, DONE),
    ([(3, 1), (3, 0)], True, FAILED),
    ([(3, 1), None], True, FAILED),
    ([None, None], False, FAILED),
])
def test_pl11018_one_frame_green_completion_then_quest_tracker(monkeypatch, after, active, expected):
    ui, spec, *_ = _scene(monkeypatch)
    ui._mg_is_challenge_hud.return_value = active
    readings = iter(after)
    monkeypatch.setattr(stronghold, 'progress',
                        lambda *args: next(readings, None) if ui.device.click.called else (3, 0))
    assert stronghold.clear_stronghold(ui, spec) == expected
    ui.device.click.assert_called_once_with('treasure')


def test_pl11021_settled_on_outer_side_of_nest_can_claim_only_after_double_read(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 11021)
    # PL11021 06:47, the coarse run and jump reached the egg, then the short
    # walk coasted to the side of the nest opposite that competing interaction.
    fix.position = (-490.04, 140.48)
    ui.nav_height_here.return_value = 160.37
    ui.device.click.side_effect = lambda _: ui.device.image.__setitem__(
        (slice(282, 301), slice(35, 53)), (12, 168, 96))
    assert stronghold.clear_stronghold(ui, spec) == DONE
    ui.device.click.assert_called_once_with('treasure')
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('point, height', [
    ((-490.04, 140.48), 139.36),  # same x,z but the lower layer
    ((-490.18, 140.54), 160.37),  # beyond the reserved 0.5 m margin
    ((-488.58, 139.54), 160.37),  # next to the egg after the jump
    ((-489.16, 140.79), 160.37),  # 1.44 m but a closer competing prompt
])
def test_pl11021_checks_layer_and_egg_separation_before_acting(monkeypatch, point, height):
    ui, spec, fix, _ = _scene(monkeypatch, 11021)
    # Use a slightly closer alternative obstacle for the last case, within 1.8 m.
    target = spec.object_world_pos(spec.objects[0])
    obstacles = stronghold._other_interactions(spec, target)
    if point == (-489.16, 140.79):
        obstacles.append(((-489.16, 139.13), 1.3))
    fix.position = point
    ui.nav_height_here.return_value = height
    assert stronghold._position(ui, spec, target, obstacles) is None


@pytest.mark.parametrize('bad', ['none', 'plate', 'special', 'stale', 'no_hud'])
def test_pl20094_flyby_during_arrival_requires_current_guard_and_objective(monkeypatch, bad):
    from tasks.combat.field import FIELD_ENGAGE

    ui, spec, fix, _ = _scene(monkeypatch, 20094)
    fix.position = (662.77, 1308.84)
    fix.camera = 45.
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(stronghold, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    # The only matching red bar (428,150,72,2) passed through the
    # camera 0.8s into the previous one-second blind settle.
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: [object()] if clock.now == 1.4 else [])
    monkeypatch.setattr(stronghold, 'progress', lambda *args: None if bad == 'no_hud' and clock.now >= 1. else (0, 0))

    def frames(**kw):
        for clock.now in (0., .6, 1., 1.4):
            if clock.now == 1.4:
                ui.field_kibo_plates.return_value = [object()] if bad == 'plate' else []
                ui.field_special_kibo.return_value = 'protected' if bad == 'special' else None
                fix.local = bad != 'stale'
            yield None

    ui.loop.side_effect = frames
    ui.field_fight.return_value = 'none'
    assert stronghold.clear_stronghold(ui, spec) == (SKIP if bad in ('special', 'plate') else FAILED)
    ui._mg_move_to.assert_called_once()
    ui._mg_settle.assert_not_called()
    if bad == 'none':
        ui.field_fight.assert_called_once_with(provoke=False, timeout=FIELD_ENGAGE - 1., shiny_action='abort')
    else:
        ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('miss', [(664.4, 1033.5), (671., 977.9)])
def test_pl20091_stop_chasing_before_and_after_leaving_the_objective(monkeypatch, miss):
    ui, spec, fix, _ = _scene(monkeypatch, 20091)
    fix.position = (656.74, 1080.79)
    ui.is_combo.return_value = True
    monkeypatch.setattr(stronghold, 'progress', lambda *args: (0, 0))

    def chase(**kwargs):
        # 12:45: even with the goal still displayed the nearest guard
        # was already 44m away. The final fix was 111m from the centre.
        fix.position = miss
        return 'timeout'

    ui.field_fight.side_effect = chase
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui.field_fight.assert_called_once_with(provoke=False, timeout=24., shiny_action='abort')
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()


def test_pl20322_short_pursuit_can_continue_but_two_groups_cannot_claim(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 20322)
    fix.position = (675.9, -83.3)
    fix.camera = 354.
    ui.field_fight.return_value = 'win'
    ui.is_combo.side_effect = lambda: not ui.field_fight.called
    monkeypatch.setattr(stronghold, 'progress', lambda *args: (2, 0) if ui.field_fight.called else (0, 0))
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui.field_fight.assert_called_once_with(provoke=False, timeout=24., shiny_action='abort')
    ui._mg_move_to.assert_called_once()
    ui.device.click.assert_not_called()


def test_pl20320_off_camera_win_requires_another_look_and_fresh_reads(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 20320)
    fix.position = (334.29, -104.98)
    fix.camera = 285.
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(stronghold, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(stronghold, 'progress', lambda *args: (0, 0))
    ui.field_fight.return_value = 'win'
    ui.is_combo.side_effect = lambda: clock.now in (1.7, 7.)

    def frames(**kw):
        for clock.now in (0., .6, 1.1, 1.7, 3., 5., 7.):
            yield None

    ui.loop.side_effect = frames
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui._mg_move_to.assert_called_once()
    ui.field_fight.assert_called_once()
    ui.camera_set.assert_called_once()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('returns', [True, False])
def test_pl11015_arrival_bars_delay_walking_but_cannot_authorize_fighting(monkeypatch, returns):
    ui, spec, fix, _ = _scene(monkeypatch, 11015)
    fix.position = (-274.7, -117.3)
    fix.camera = 120.
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(stronghold, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(stronghold, 'progress', lambda *args: (0, 0))
    bars = [object(), object()]
    monkeypatch.setattr(stronghold, 'enemy_bars',
                        lambda _: bars if clock.now == 0. or (returns and clock.now == 2.8) else [])
    ui.field_fight.return_value = 'none'

    def frames(**kw):
        for clock.now in (.7, 1.6, 2.8):
            yield None
        if not returns:
            clock.now = 4.2
            yield None

    ui.loop.side_effect = frames
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    assert ui.field_fight.call_count == int(returns)
    assert ui._mg_move_to.call_count == int(not returns)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pid', [11017, 11019, 20090, 20091, 20092, 20259, 20322])
def test_t29_route_far_markers_to_a_dry_standing_point_without_changing_identity(pid):
    import math

    from tasks.map.route.walk import load_walk

    spec = minigame_spec(pid)
    original = spec.to_route_target()
    stage = stronghold.stronghold_route_target(original)
    assert stage.key == original.key and stage.ref == original.ref and stage.region == original.region
    assert original.position == spec.pos[:2]
    nest = spec.object_world_pos(spec.objects_by_spawner(6040908, 6040909)[0])
    assert math.dist(stage.position, nest[:2]) == pytest.approx(4., abs=.01)
    assert min(math.dist(stage.position, spec.object_world_pos(g)[:2])
               for g in spec.objects_by_tag('monster')) >= 5.
    mesh = load_walk(spec.plane).mesh
    x, z = stage.position
    for p in (stage.position, (x + 1, z), (x - 1, z), (x, z + 1), (x, z - 1)):
        assert stronghold._dry_height(mesh, p) == pytest.approx(stage.height, abs=1.)
    point = stronghold.approach_point(nest, stronghold._other_interactions(spec, nest))
    path = mesh.route(stage.position, point[:2], heights=(stage.height, point[2]), radius=.6)
    assert path.status == 'mesh' and path.points and not any(hasattr(q, 'kind') for q in path.points)
    assert stronghold.stronghold_route_target(stage) is stage


@pytest.mark.parametrize('pid', [10149, 11015, 11021, 11025, 20094, 20320])
def test_t29_keep_an_unrelated_nearby_or_ambiguous_marker(pid):
    target = minigame_spec(pid).to_route_target()
    assert stronghold.stronghold_route_target(target) is target


@pytest.mark.parametrize('bad', ['water', 'overlap', 'lip', 'jump', 'detour', 'egg', 'unreachable'])
def test_t29_never_select_a_hazardous_alternate_landing(monkeypatch, bad):
    import math

    from tasks.map.route import walk
    from tasks.map.route.navmesh import WATER_TAG

    spec = minigame_spec(20090)
    original = spec.to_route_target()
    nest = spec.object_world_pos(spec.objects[0])
    mesh = Mock()
    mesh.tags = [WATER_TAG if bad == 'water' else 0, 0]
    mesh.candidates.return_value = [0, 1] if bad == 'overlap' else [0]
    mesh.contains.side_effect = lambda t, p: (
        bad != 'lip' or math.dist(p, nest[:2]) < 1. or abs(math.dist(p, nest[:2]) - 4.) < .02)
    mesh.height.side_effect = lambda t, p: nest[2] + t * 5.
    points = [nest[:2]]
    if bad == 'jump':
        points.insert(0, SimpleNamespace(kind='jump'))
    if bad == 'detour':
        points.insert(0, original.position)
    if bad == 'egg':
        monkeypatch.setattr(stronghold, '_other_interactions',
                            lambda s, p: [] if p == nest else [(p[:2], 1.3)])
    mesh.route.return_value = SimpleNamespace(status='no_route' if bad == 'unreachable' else 'mesh', points=points)
    monkeypatch.setattr(walk, 'load_walk', lambda _: SimpleNamespace(mesh=mesh))
    assert stronghold.stronghold_route_target(original) is original


def test_t29_recheck_closed_gate_even_on_a_short_nest_approach(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 20090)
    nest = spec.object_world_pos(spec.objects[0])
    fix.position = (-38.56, 1195.03)
    ui.nav_flight_clear_of_gates.return_value = False
    assert not stronghold._reenter(ui, spec, nest)
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()


def test_sweep_checks_gate_at_both_the_original_marker_and_the_adjusted_stance(tmp_path, monkeypatch):
    from module.config.config_file import ConfigFile
    from tasks.explore.minigames import runner
    from tasks.map.route.record import RouteRecord

    ui = runner.WorldMinigames.__new__(runner.WorldMinigames)
    ui.mg_rest_enabled = False
    ui._region_options = lambda: (None, None, False)
    ui.nav_fly_has_stamina = False
    ui.nav_fly_plane_allowed = lambda plane: True
    targets = [minigame_spec(i).to_route_target() for i in (20090, 20259)]
    alternate = stronghold.stronghold_route_target(targets[1])
    assert alternate.position != targets[1].position
    closed = {targets[0].position, alternate.position}
    ui.nav_gates_closed = lambda _: [SimpleNamespace(covers=lambda x, z: (x, z) in closed)]
    ui.bigmap_plane_set = lambda _: pytest.fail('must not travel into a closed region')
    visited = []

    def adjust(target):
        visited.append(target.key)
        return alternate

    monkeypatch.setattr(runner, 'minigame_targets', lambda *a, **k: targets)
    monkeypatch.setattr(stronghold, 'stronghold_route_target', adjust)
    record = RouteRecord(ConfigFile('apc', 'route', folder=str(tmp_path)))
    ui.sweep_minigame_types([29], planes=[101000], record=record)
    assert visited == [targets[1].key]
    assert not record.entries
