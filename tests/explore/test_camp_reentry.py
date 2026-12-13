"""Silent T12 sites in Harvest Valley must still show a real reward interaction."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import camps
from tasks.explore.minigames.data import minigame_spec
from tasks.map.minimap.radar import MIN_RADAR_RADIUS_PX
from tasks.map.resource.resource import load_map
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP


@pytest.mark.parametrize('pl, here', [
    (20066, (355.12, 954.64)), (20314, (64.87, 1128.04)), (10257, (-453.17, 318.01)),
    (20301, (800.4, 307.98)),
])
def test_surveyed_lookout_is_dry_and_outside_the_player_arrow(pl, here):
    spec = minigame_spec(pl)
    walk = load_walk(spec.plane)
    pad = camps._camp_lookout(walk, spec, here)
    assert pad is not None
    px = load_map(spec.plane).px_per_m
    assert (math.dist(spec.pos[:2], pad[:2]) - 2.5) * px > MIN_RADAR_RADIUS_PX
    assert abs(pad[2] - spec.pos[2]) < 3.
    line = walk.line(here, pad[:2])
    assert not line.is_blocked and not line.water and not line.steep
    assert camps._camp_lookout(None, spec, here) is None


def _session(monkeypatch, states, pl=20314):
    spec = minigame_spec(pl)
    chest = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    pad = (52.46, 1141.10, 256.84)
    ui = Mock()
    ui.device.image = None
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.appear.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.is_field_combat.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.chest_count = 0
    ui.minimap.position = chest[:2]
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=True, similarity=.98, inlier=.61)
    ui.interact_until_gone.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.loop.side_effect = lambda **kw: range(len(states))

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly']
        ui.minimap.position = target[:2]
        return True

    ui._mg_move_to.side_effect = move
    if pl == 20314:
        monkeypatch.setattr(camps, '_camp_lookout', lambda *args: pad)
    monkeypatch.setattr(camps, 'enemy_bars', lambda _: [])
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda _: [])
    monkeypatch.setattr('tasks.map.minimap.radar.minimap_check_target_icon', Mock(side_effect=states))
    return ui, spec, chest, pad


@pytest.mark.parametrize('states, returns', [
    ([False, False], False), ([None, True], False), ([True, None, True], False), ([True, True], True),
])
def test_reentry_does_not_count_radar_or_absence_as_a_clear(monkeypatch, states, returns):
    ui, spec, chest, pad = _session(monkeypatch, states)
    result = camps._quiet_reentry(ui, spec, chest[:2], chest)
    assert result == ('reentered' if returns else FAILED)
    assert ui._mg_move_to.call_count == 1 + returns
    assert ui._mg_move_to.call_args_list[0].args[1] == pad
    ui.field_fight.assert_not_called()
    assert not ui.chest_count


@pytest.mark.parametrize('guard', ['rare', 'wild', 'large', 'combat', 'popup', 'marker', 'gate'])
def test_never_probe_while_protected_or_near_another_box(monkeypatch, guard):
    ui, spec, chest, _ = _session(monkeypatch, [True, True])
    if guard == 'rare':
        ui.field_special_kibo.return_value = ('shiny',)
    elif guard == 'wild':
        ui.field_kibo_plates.return_value = [object()]
    elif guard == 'large':
        monkeypatch.setattr(camps, '_close_plate', lambda _: True)
    elif guard == 'combat':
        ui.is_field_combat.return_value = True
    elif guard == 'popup':
        ui.appear.return_value = True
    elif guard == 'marker':
        monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda _: [object()])
    else:
        ui.nav_flight_clear_of_gates.return_value = False
    assert camps._quiet_reentry(ui, spec, chest[:2], chest) in (SKIP, FAILED)
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('claimed', [False, True])
def test_still_present_retries_once_and_only_opening_can_complete(monkeypatch, claimed):
    ui, spec, chest, pad = _session(monkeypatch, [True, True])
    ui.interact_until_gone.side_effect = lambda *a, **kw: (
        claimed and ui._mg_move_to.call_count >= 4 and ui.minimap.position == chest[:2])
    assert camps.clear_camp(ui, spec) == (DONE if claimed else FAILED)
    assert sum(c.args[1] == pad for c in ui._mg_move_to.call_args_list) == 1
    ui.field_fight.assert_not_called()
    assert ui.chest_count == int(claimed)


@pytest.mark.parametrize('radar', [True, None])
def test_positive_tick_survives_tent_presence_or_inconclusive_radar(monkeypatch, radar):
    ui, spec, chest, pad = _session(monkeypatch, [radar, radar, radar])
    ticks = Mock(side_effect=[True, True])
    monkeypatch.setattr('tasks.explore.minigames.marker.completed_marker', ticks)
    assert camps._quiet_reentry(ui, spec, chest[:2], chest) == DONE
    assert ticks.call_count == 2 and ui._mg_checked_camp == spec.id
    assert ui._mg_move_to.call_count == 1 and ui._mg_move_to.call_args.args[1] == pad
    assert not ui.chest_count
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def test_one_tick_on_a_disappearing_tent_cannot_confirm(monkeypatch):
    ui, spec, chest, _ = _session(monkeypatch, [None, None, False, False])
    ticks = Mock(side_effect=[True, None, True, False])
    monkeypatch.setattr('tasks.explore.minigames.marker.completed_marker', ticks)
    assert camps._quiet_reentry(ui, spec, chest[:2], chest) == FAILED
    assert not ui.chest_count


def _tent_frames(spec, pad, states, neighbour=False):
    import numpy as np

    from assets.explore.marker.asset import MG_MARKER_COMPLETE, MG_MARKER_PENDING
    from module.base.button import get_button
    from tasks.map.resource.const import MINIMAP_CENTER, MINIMAP_CENTER_OFFSET

    mp = load_map(spec.plane)
    xy = mp.world_to_image(*spec.pos[:2])
    player = mp.world_to_image(*pad[:2])
    x, y = [round(a + b + c - d) for a, b, c, d in zip(MINIMAP_CENTER, MINIMAP_CENTER_OFFSET, xy, player)]
    if neighbour:
        x += 16
    for state in states:
        image = np.full((720, 1280, 3), (82, 124, 98), np.uint8)
        if state is not None:
            face = MG_MARKER_COMPLETE if state else MG_MARKER_PENDING
            image[y - 10:y + 11, x - 8:x + 9] = get_button(face).templates[0].image
        yield image


def _offset_session(monkeypatch, states, bad=None):
    ui, _, _, _ = _session(monkeypatch, states)
    spec = minigame_spec(10257)
    chest = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    guard = camps._guards(spec)[0]
    here = (-453.17, 318.01)  # 06:54:42.765. The old view still had the player arrow covering the tent.
    pad = (-444.655, 336.285, 104.595)
    mp = load_map(spec.plane)
    assert math.dist(here, spec.pos[:2]) * mp.px_per_m < MIN_RADAR_RADIUS_PX
    assert math.dist(here, chest[:2]) < .75 and math.dist(here, guard[:2]) < 1.1
    ui.minimap.position = (-457.38, 325.02)
    ui._mg_is_challenge_hud.return_value = bad == 'active'
    ui.interact_rows.return_value = [object()] if bad == 'row' else []
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, plane=spec.plane,
        local=not (bad == 'global' and ui.minimap.position == spec.pos[:2]),
        similarity=.96, inlier=.72,
    )
    ui.field_special_kibo.side_effect = lambda: (
        'special' if bad == 'special' and ui.minimap.position == pad[:2] else None)
    ui.field_kibo_plates.side_effect = lambda: [object()] if bad == 'wild' and ui.minimap.position == pad[:2] else []

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly']
        if target == spec.pos and bad == 'short':
            return True
        ui.minimap.position = here if target == guard else target[:2]
        return True

    def frames(**kw):
        if ui.minimap.position != pad[:2]:
            yield from range(4)
            return
        for image in _tent_frames(spec, pad, states, bad == 'neighbour'):
            ui.device.image = image
            yield None

    ui.loop.side_effect = frames
    ui._mg_move_to.side_effect = move
    monkeypatch.setattr(camps, '_camp_lookout', lambda *args: pad)
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators',
                        lambda _: [object()] if bad == 'indicator' and ui.minimap.position == pad[:2] else [])
    monkeypatch.setattr('tasks.map.minimap.radar.minimap_check_target_icon',
                        lambda *a: pytest.fail('A generic tent cannot verify an offset challenge'))
    return ui, spec, pad


@pytest.mark.parametrize('states,expected', [
    ([True, True], DONE), ([None, True, True], DONE), ([True, None, True], FAILED), ([False, False], FAILED),
])
def test_10257_rechecks_the_specific_tent_only_after_both_site_visits(monkeypatch, states, expected):
    ui, spec, pad = _offset_session(monkeypatch, states)
    assert camps.clear_camp(ui, spec) == expected
    assert [c.args[1] for c in ui._mg_move_to.call_args_list] == [spec.pos, camps._guards(spec)[0], pad]
    if expected == DONE:
        assert ui._mg_checked_camp == spec.id
    else:
        assert '_mg_checked_camp' not in vars(ui)
    assert not ui.chest_count
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [
    'short', 'global', 'gate', 'active', 'row', 'special', 'wild', 'indicator', 'neighbour',
])
def test_10257_unconfirmed_marker_or_protected_observation_cannot_count(monkeypatch, bad):
    ui, spec, pad = _offset_session(monkeypatch, [True, True], bad=bad)
    assert camps.clear_camp(ui, spec) in (FAILED, SKIP)
    if bad in ('short', 'global', 'gate', 'active', 'row'):
        assert all(c.args[1] != pad for c in ui._mg_move_to.call_args_list)
    assert not ui.chest_count
    ui.field_fight.assert_not_called()


def _ground_session(monkeypatch, pl, here):
    ui, spec, *_ = _session(monkeypatch, [None] * 4, pl)
    monkeypatch.setattr('tasks.explore.minigames.cage_route.enemy_bars', lambda _: [])
    monkeypatch.setattr('tasks.map.minimap.radar.minimap_check_target_icon',
                        lambda *a: pytest.fail('A generic tent is not a clearance check'))
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui.nav_gate_at.return_value = ui.nav_height_here.return_value = None
    ui.is_mounted.return_value = ui.is_flying.return_value = ui._mg_is_challenge_hud.return_value = False
    ui.interact_rows.return_value = []
    ui.minimap.position = here
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, plane=spec.plane, local=True, similarity=.96, inlier=.69)
    return ui, spec


@pytest.mark.parametrize('here', [(800.4, 307.98), (800.49, 306.27)])
@pytest.mark.parametrize('states,bad,expected', [
    ([True, True], None, DONE), ([False, False], None, FAILED), ([True, None, True], None, FAILED),
    ([True, True], 'neighbour', FAILED), ([True, True], 'special', SKIP), ([True, True], 'chest', FAILED),
])
def test_20301_rechecks_from_guard_before_the_ledge(monkeypatch, here, states, bad, expected):
    ui, spec = _ground_session(monkeypatch, 20301, (801.19, 311.39))
    guard = camps._guards(spec)[0]
    pad = camps._camp_lookout(ui.nav_walk(spec.plane), spec, here)
    assert camps._camp_lookout(ui.nav_walk(spec.plane), spec, (803.52, 304.03)) is None

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly'] and kw['speed'] == 'walk'
        ui.minimap.position = here if target == guard else target[:2]
        return True

    def frames(**kw):
        if ui.minimap.position != pad[:2]:
            yield from range(4)
            return
        for image in _tent_frames(spec, pad, states, bad == 'neighbour'):
            ui.device.image = image
            yield None

    ui._mg_move_to.side_effect = move
    ui.loop.side_effect = frames
    ui.field_special_kibo.side_effect = lambda: (
        'rare' if bad == 'special' and ui.minimap.position == pad[:2] else None)
    monkeypatch.setattr('tasks.chest.indicator.chest_indicators',
                        lambda _: [object()] if bad == 'chest' and ui.minimap.position == pad[:2] else [])
    assert camps.clear_camp(ui, spec) == expected
    assert [c.args[1] for c in ui._mg_move_to.call_args_list] == [guard, pad]
    assert vars(ui).get('_mg_checked_camp') == (spec.id if expected == DONE else None)
    assert not ui.chest_count
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def test_20301_inland_margin_only_applies_next_to_the_guard():
    spec = minigame_spec(20301)
    guard = camps._guards(spec)[0]
    assert camps._beside_ledge_guard((800.49, 306.27), guard, spec.pos)
    assert not camps._beside_ledge_guard((801.7, 307.05), guard, spec.pos)
    assert not camps._beside_ledge_guard((803.59, 304.05), guard, spec.pos)
    assert camps._beside_ledge_guard((801.1, 309.7), guard, spec.pos)
    assert not camps._beside_ledge_guard((800.0, 309.7), guard, spec.pos)
    assert not camps._beside_ledge_guard((801.98, 310.34), guard, spec.pos)


@pytest.mark.parametrize('bad', [
    None, 'dry_guard', 'dry_pad', 'wrong_pad', 'drift', 'stale_height', 'layer_on_arrival', 'gate_on_arrival',
    'special', 'missing', 'one_tick', 'unmarked', 'frozen', 'chest', 'row', 'other_tent', 'combat',
])
def test_20301_northeast_arrival_checks_the_same_bank_without_running_under_the_chest(monkeypatch, bad):
    here = (801.1, 309.7)
    ui, spec = _ground_session(monkeypatch, 20301, here)
    walk = ui.nav_walk(spec.plane)
    pad = camps._camp_lookout(walk, spec, here)
    guard = camps._guards(spec)[0]
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    assert 2. < math.dist(here, guard[:2]) < 3.
    assert pad[:2] == pytest.approx((811.953, 321.063), abs=.01)
    assert walk.mesh.route(here, reward[:2], heights=(202.46, reward[2]), radius=1.4).status == 'no_route'
    if bad == 'wrong_pad':
        monkeypatch.setattr(camps, '_camp_lookout', lambda *args: (811., 320., 203.))
    if bad in ('dry_guard', 'dry_pad'):
        real = camps._dry_camp_step
        blocked = guard if bad == 'dry_guard' else pad
        monkeypatch.setattr(camps, '_dry_camp_step', lambda *a: a[-1] != blocked and real(*a))
    if bad == 'drift':
        monkeypatch.setattr(camps, '_camp_ground', lambda *a: ((801., 309.2), 202.49))
    if bad == 'stale_height':
        ui.nav_height_here.return_value = reward[2]
    if bad == 'layer_on_arrival':
        ui.nav_height_here.side_effect = lambda point: 208. if point == pad[:2] else None
    if bad == 'gate_on_arrival':
        ui.nav_gate_at.side_effect = lambda plane, point: point == pad[:2]
    if bad == 'special':
        ui.field_special_kibo.side_effect = lambda: 'special' if ui.minimap.position == pad[:2] else None
    if bad == 'chest':
        monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda _: [object()])
    if bad == 'row':
        ui.interact_rows.side_effect = lambda _: [object()]
    if bad == 'combat':
        ui.is_field_combat.return_value = True

    def frames(**kw):
        if ui.minimap.position != pad[:2]:
            yield from range(4)
            return
        states = {'missing': [None, None], 'one_tick': [True, None, True],
                  'unmarked': [False, False]}.get(bad, [True, True])
        for i, image in enumerate(_tent_frames(spec, pad, states, bad == 'other_tent')):
            image[270:330, 510:600] = 50 if bad == 'frozen' else i * 75
            ui.device.image = image
            yield None

    ui.loop.side_effect = frames
    result = camps.clear_camp(ui, spec)
    assert (result == DONE) == (bad is None)
    assert vars(ui).get('_mg_checked_camp') == (spec.id if bad is None else None)
    blocked = bad in ('dry_guard', 'dry_pad', 'wrong_pad', 'drift', 'stale_height', 'chest', 'row', 'combat')
    assert [c.args[1] for c in ui._mg_move_to.call_args_list] == ([] if blocked else [pad])
    assert not ui.chest_count
    ui.interact_until_gone.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'gate', 'drift', 'stuck', 'plate', 'chest', 'pending', 'one_tick'])
def test_20301_recheck_from_the_dry_guard_side_of_the_bank(monkeypatch, bad):
    here = (799.53, 308.05)
    ui, spec = _ground_session(monkeypatch, 20301, here)
    guard = camps._guards(spec)[0]
    walk = ui.nav_walk(spec.plane)
    pad = camps._camp_lookout(walk, spec, guard[:2])
    assert not camps._camp_lookout(walk, spec, here)
    assert pad[:2] == pytest.approx((811.953, 321.063), abs=.01)
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'

    def move(plane, target, **kw):
        assert plane == spec.plane and not kw['allow_fly'] and kw['speed'] == 'walk'
        if bad == 'stuck':
            return False
        ui.minimap.position = here if bad == 'drift' else target[:2]
        return True

    def frames(**kw):
        if ui.minimap.position != pad[:2]:
            yield from range(4)
            return
        states = {'pending': [False, False], 'one_tick': [True, None]}.get(bad, [True, True])
        for image in _tent_frames(spec, pad, states):
            ui.device.image = image
            yield None

    ui._mg_move_to.side_effect = move
    ui.loop.side_effect = frames
    ui.field_kibo_plates.side_effect = lambda: [object()] if bad == 'plate' and ui.minimap.position == guard[:2] else []
    ui.interact_rows.side_effect = lambda _: [object()] if bad == 'chest' and ui.minimap.position == guard[:2] else []
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    result = camps._quiet_reentry(ui, spec, here, reward, at_guard=True)
    assert result == (DONE if bad is None else FAILED)
    steps = [c.args[1] for c in ui._mg_move_to.call_args_list]
    assert steps == ([] if bad == 'gate' else [guard, pad] if bad in (None, 'pending', 'one_tick') else [guard])
    assert vars(ui).get('_mg_checked_camp') == (spec.id if bad is None else None)
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'pending', 'single', 'different', 'neighbour', 'row', 'active', 'drift'])
def test_20293_quiet_uphill_chest_can_see_the_original_camp_tick_without_another_walk(monkeypatch, bad):
    here = (734.15, 161.98)
    ui, spec = _ground_session(monkeypatch, 20293, here)
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    assert camps._camp_lookout(ui.nav_walk(spec.plane), spec, here) is None
    states = {'pending': [False, False], 'single': [True], 'different': [True, False]}.get(bad, [True, True])

    def frames(**kw):
        for i, image in enumerate(_tent_frames(spec, here, states, bad == 'neighbour')):
            ui.device.image = image
            if i and bad == 'drift':
                ui.minimap.position = (here[0] + .65, here[1])
            if i and bad == 'row':
                ui.interact_rows.return_value = [object()]
            yield None

    ui.loop.side_effect = frames
    ui._mg_is_challenge_hud.return_value = bad == 'active'
    result = camps._quiet_reentry(ui, spec, here, reward)
    assert (result == DONE) == (bad is None)
    assert vars(ui).get('_mg_checked_camp') == (spec.id if bad is None else None)
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('bad', ['row', 'indicator', 'gate', 'challenge', 'wrong_layer', 'airborne', 'global'])
def test_20301_requires_a_quiet_grounded_local_visit(monkeypatch, bad):
    ui, spec = _ground_session(monkeypatch, 20301, (800.4, 307.98))
    if bad == 'row':
        ui.interact_rows.return_value = [object()]
    elif bad == 'indicator':
        monkeypatch.setattr('tasks.chest.indicator.chest_indicators', lambda _: [object()])
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates.return_value = False
    elif bad == 'challenge':
        ui._mg_is_challenge_hud.return_value = True
    elif bad == 'wrong_layer':
        ui.nav_height_here.return_value = 205.3
    elif bad == 'airborne':
        ui.is_flying.return_value = True
    else:
        ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
            position=ui.minimap.position, plane=spec.plane, local=False, similarity=.96, inlier=.69)
    assert camps.clear_camp(ui, spec) in (FAILED, SKIP)
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    assert '_mg_checked_camp' not in vars(ui)


@pytest.mark.parametrize('here,bad,expected', [
    ((1001.7, -70.2), None, True), ((1000.39, -70.23), None, True),
    ((1014.45, -68.4), None, False), ((1001.7, -70.2), 'drift', False),
    ((1001.7, -70.2), 'wild', False), ((1001.7, -70.2), 'combat', False),
    ((1001.7, -70.2), 'gate', False), ((1001.7, -70.2), 'wrong_floor', False),
    ((1001.7, -70.2), 'airborne', False), ((1001.7, -70.2), 'mounted', False),
])
def test_20294_one_short_grounded_return_requires_remeasured_arrival(monkeypatch, here, bad, expected):
    from tasks.map.route.planner import RouteStop

    ui, spec = _ground_session(monkeypatch, 20294, here)
    stop = RouteStop(spec.pos[:2], 'minigame', target=spec.to_route_target())
    ui.field_kibo_plates.return_value = [object()] if bad == 'wild' else []
    ui.is_field_combat.return_value = bad == 'combat'
    ui.nav_flight_clear_of_gates.return_value = bad != 'gate'
    ui.nav_height_here.return_value = 245. if bad == 'wrong_floor' else None
    ui.is_flying.return_value = bad == 'airborne'
    ui.is_mounted.return_value = bad == 'mounted'
    if bad == 'drift':
        ui._mg_move_to.side_effect = None
        ui._mg_move_to.return_value = True
    assert camps.retry_camp_approach(ui, stop) is expected
    if expected or bad == 'drift':
        ui._mg_move_to.assert_called_once_with(
            spec.plane, spec.pos, threshold=2.5, speed='walk', allow_fly=False, timeout=8.)
    else:
        ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    assert '_mg_checked_camp' not in vars(ui) and not ui.chest_count


@pytest.mark.parametrize('pl,first,threshold,height,recovered', [
    (20294, 'timeout', None, None, True), (20294, 'timeout', None, None, False),
    (20294, 'arrive', None, None, None), (20294, 'combat', None, None, None),
    (20294, 'timeout', 3., None, None), (20294, 'timeout', None, 237.3, None),
    (20316, 'timeout', None, None, None),
])
def test_20294_only_retries_the_default_timed_out_route(monkeypatch, pl, first, threshold, height, recovered):
    from tasks.explore.collectibles import WorldCollectibles
    from tasks.explore.minigames.runner import WorldMinigames
    from tasks.map.route.planner import RouteStop

    ui = WorldMinigames.__new__(WorldMinigames)
    target = minigame_spec(pl).to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    route = Mock(return_value=first)
    retry = Mock(return_value=recovered)
    monkeypatch.setattr(WorldCollectibles, 'route_walk', route)
    monkeypatch.setattr(camps, 'retry_camp_approach', retry)
    assert ui.route_walk([], stop, threshold=threshold, height=height) == ('arrive' if recovered else first)
    route.assert_called_once()
    if recovered is None:
        retry.assert_not_called()
    else:
        retry.assert_called_once_with(ui, stop)
