"""Ground approaches to the waterfall shelf and the covered rescue."""
import math
from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import cage_route
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.navmesh import LinkPoint
from tasks.map.route.planner import RouteStop
from tasks.map.route.walk import load_walk


@pytest.fixture
def waterfall():
    target = minigame_spec(20401).to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_walk = load_walk
    ui.nav_gates_closed = lambda _: []
    start = (-140.267, 88.819)
    ui.minimap = SimpleNamespace(plane=target.plane, position=start)
    ui.nav_height_set(248.57, start)
    plan = load_walk(target.plane).plan(start, stop.position, radius=3.6, heights=(248.57, target.height))
    return ui, stop, plan.points[:-1]


def test_20401_keeps_ground_route_across_the_last_four_pruned_bends(waterfall):
    ui, stop, via = waterfall
    mesh = ui.nav_walk(stop.target.plane).mesh
    # 15:38 walked to the cage. 19:08 flew from the same teleport, landed
    # below the cliff and then walked to within the 2-D arrival radius.
    assert cage_route._floor(mesh, (-119.32, 152.94)) == pytest.approx(240.55, abs=.05)
    assert cage_route._floor(mesh, (-118.33, 157.91)) == pytest.approx(231.60, abs=.05)
    assert math.dist((-118.33, 156.27), stop.position) < ui.route_threshold(stop)
    assert cage_route._floor(mesh, (-118.33, 156.27)) is None
    pruned = ui._cage_approach(via, stop)
    assert len(pruned) == 7 and pruned == via[:-4]
    assert cage_route.prefer_cage_walk(ui, stop, pruned)
    assert cage_route.prefer_cage_walk(ui, stop, via)


@pytest.mark.parametrize('bad,expected', [
    (None, 'arrive'), ('cutoff', 'timeout'), ('combat', 'combat'), ('gate', 'stuck'), ('low', 'stuck'),
    ('old_arrival', 'stuck'), ('global', 'stuck'), ('weak', 'stuck'), ('stale', 'stuck'), ('frozen', 'stuck'),
    ('mount', 'stuck'), ('wild', 'stuck'), ('popup', 'stuck'), ('special', 'stuck'), ('dead', 'stuck'),
    ('interrupt', 'lost'), ('drift', 'stuck'),
])
def test_20401_brakes_before_the_last_ground_run(waterfall, monkeypatch, bad, expected):
    from tasks.explore.collectibles import WorldCollectibles
    from tasks.explore.minigames import cage_waterfall, runner
    from tasks.map.control.waypoint import GotoController
    from tasks.map.resource.resource import bearing

    ui, stop, via = waterfall
    old_arrival = (-119.23, 157.83)
    mesh = ui.nav_walk(stop.target.plane).mesh
    assert math.dist(old_arrival, stop.position) < ui.route_threshold(stop)
    assert cage_route._floor(mesh, old_arrival) is None
    steps = []
    ui.NAV_FLY = True
    ui.joystick = nullcontext()
    ui.joystick.is_down = False
    ui.nav_walk = lambda plane=stop.target.plane: load_walk(plane)
    ui.is_in_main = lambda: True
    ui.is_flying = lambda: False
    ui.is_mounted = lambda: bad == 'mount'
    ui.appear = lambda a, **kw: bad == 'popup'
    ui.field_special_kibo = lambda: 'special' if bad == 'special' else None
    ui.field_kibo_plates = lambda: [object()] if steps and bad == 'wild' else []
    ui.is_hp_bar = lambda: True
    ui.hp_ratio = lambda: 1.
    ui.is_world_combat = lambda: steps and bad == 'combat'
    ui.is_world_dead = lambda: steps and bad == 'dead'
    ui.nav_interrupted = lambda: 'lost' if steps and bad == 'interrupt' else ''
    ui._mg_dismount = Mock()
    ui.handle_world_dead = Mock()
    ui.device = SimpleNamespace(image=np.zeros((720, 1280, 3), np.uint8))
    ui.nav_gate_at = lambda *a: None
    ui.minimap.update = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=bad != 'global', plane=stop.target.plane, similarity=.95,
        inlier=.31 if bad == 'weak' else .67, camera=49.)
    monkeypatch.setattr(cage_route, 'cage_landing', lambda *args: None)
    monkeypatch.setattr(runner, 'game_lang', lambda: 'cn')

    def frames(**kw):
        for i in range(2):
            ui.device.image[120:240, 240:420] = 100 if bad == 'frozen' else i * 75 + len(steps)
            yield None

    def route(self, points, dest, threshold, height):
        assert not self.NAV_FLY and dest.is_via and dest.position == cage_route.WATERFALL_BANK
        assert (not points or points[-1] == (-122.77, 126.99)) and threshold == 1.5
        assert height == pytest.approx(242.4, abs=.05)
        ui.minimap.position = (-122.5, 143.7)
        ui.nav_height_set(231.6 if bad == 'stale' else 242.2, ui.minimap.position)
        if bad == 'gate':
            ui.nav_flight_clear_of_gates = lambda *a: False
        return 'timeout' if bad == 'cutoff' else 'arrive'

    def pulse(device, heading, duration):
        assert not ui.NAV_FLY and device is ui.device and 0 < duration <= 650
        here = ui.minimap.position
        first, last = cage_route.WATERFALL_STEPS
        end = last if last in steps or math.dist(here, first) <= .8 else first
        assert heading == pytest.approx(bearing(here, end) - 49. - GotoController.CONE_OFFSET)
        steps.append(end)
        fraction = min(1., 1.15 / math.dist(here, end))
        point = tuple(a + (b - a) * fraction for a, b in zip(here, end))
        if end == last:
            point = {'old_arrival': old_arrival, 'low': (-118.33, 157.91), 'drift': (-120., 154.5)}.get(bad, point)
        ui.minimap.position = point

    ui.loop = frames
    # Continuous steering only for the last metres from a confident fix on the bank (21:06:36): a frozen
    # stream still reads the bank, then the navigator finish cannot reach the trigger and the leg stays stuck.
    ui._goto = Mock(side_effect=AssertionError('No continuous steering at the waterfall'))
    if bad == 'frozen':
        ui._mg_move_to = Mock(return_value=False)
    monkeypatch.setattr(cage_waterfall, 'walk_pulse', pulse)
    monkeypatch.setattr(WorldCollectibles, 'route_walk', route)
    # 06:23:32: guards at the bank are fought there, then the checked bank steps start over.
    ui.field_fight = Mock(return_value='win')
    assert ui.route_walk(via, stop) == expected
    assert ui.NAV_FLY and ui.handle_world_dead.call_count == int(bad == 'dead')
    # 14:13:22: contact after a won bout is fought again, up to three bouts in all.
    assert ui.field_fight.call_count == (3 if bad == 'combat' else 0)
    if not bad:
        assert list(dict.fromkeys(steps)) == list(cage_route.WATERFALL_STEPS)
        assert len(steps) > 2
        spec = minigame_spec(20401)
        trigger = spec.object_world_pos(spec.objects_by_tag('trigger02')[0])
        assert math.dist(ui.minimap.position, trigger[:2]) < 3.6
        assert math.dist(ui.minimap.position, stop.position) < ui.route_threshold(stop)
    elif bad not in ('old_arrival', 'low', 'drift'):
        assert len(steps) <= 1


@pytest.mark.parametrize('bad', [
    'other', 'staged', 'lip', 'flight', 'plane', 'unknown', 'lower', 'stale', 'drop', 'detour', 'short', 'gate',
])
def test_20401_does_not_replace_other_approaches(waterfall, bad):
    ui, stop, via = waterfall
    if bad == 'other':
        stop.target = replace(stop.target, ref=20402)
    elif bad == 'staged':
        stop.position = via[-1]
    elif bad == 'lip':
        ui._last_fly_lip_target = (via[-1], stop.target.height)
    elif bad == 'flight':
        ui.nav_flying = True
    elif bad == 'plane':
        ui.minimap.plane = 100000
    elif bad == 'unknown':
        ui.minimap.position = None
    elif bad == 'lower':
        ui.minimap.position = (-118.33, 157.91)
    elif bad == 'stale':
        ui.nav_height_set(231.60, ui.minimap.position)
    elif bad == 'drop':
        via[1] = LinkPoint(*via[1], 'drop')
    elif bad == 'detour':
        via.pop(0)
    elif bad == 'short':
        via = via[:2]
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *a: False
    assert not cage_route.prefer_cage_walk(ui, stop, via)


@pytest.mark.parametrize('bad', ['clear_margin', 'ambiguous', 'cliff'])
def test_20401_needs_an_unsafe_overshoot_and_a_continuous_walk(waterfall, monkeypatch, bad):
    ui, stop, via = waterfall
    actual = cage_route._floor

    def floor(mesh, point):
        if bad == 'clear_margin' and point[1] > stop.position[1]:
            return stop.target.height
        if bad != 'clear_margin' and 135. < point[1] < 137.:
            return None if bad == 'ambiguous' else 231.6
        return actual(mesh, point)

    monkeypatch.setattr(cage_route, '_floor', floor)
    assert not cage_route.prefer_cage_walk(ui, stop, via)


@pytest.fixture
def passage():
    target = minigame_spec(11010).to_route_target()
    stop = RouteStop(target.position, 'minigame', target=target)
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_walk = lambda plane=target.plane: load_walk(plane)
    ui.nav_gates_closed = lambda _: []
    ui.minimap = SimpleNamespace(plane=target.plane, position=(-88.86, 355.05))
    ui.nav_height_set(162.43, ui.minimap.position)
    ui.is_in_main = lambda: True
    ui.appear = lambda *a: False
    ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.device = SimpleNamespace(image=None)
    ui.joystick = nullcontext()
    return ui, stop


def _observe(ui, position):
    ui.minimap.position = position
    ui.nav_height_track(position)
    ui.minimap.result = SimpleNamespace(
        position=position, plane=ui.minimap.plane, local=True, similarity=.97, inlier=.65)


def test_11010_brakes_at_passage_and_verifies_arrival_on_the_lower_floor(passage):
    ui, stop = passage
    visited = []

    def walk(wp, end):
        assert end and wp.speed == 'walk' and wp.precise
        assert wp.threshold == (.4 if wp.position in ((-85.91, 354.51), (-77.11, 352.19)) else 1.15)
        assert ui.is_world_dead in wp.expected_end
        assert 161.5 < wp.height < 166.
        visited.append(wp.position)
        # Feed intermediate fixes as the controller does during the long passage.
        for point in cage_route._samples(ui.minimap.position, wp.position, 1.5):
            _observe(ui, point)
        return ['arrive']

    ui._goto = walk
    assert cage_route.walk_to_covered_cage(ui, stop) == 'arrive'
    assert (-77.11, 352.19) in visited and (-65.2, 343.6) in visited
    assert math.dist(ui.minimap.position, stop.position) <= 3.6
    assert ui.nav_height_here(ui.minimap.position) == pytest.approx(164.56, abs=.2)


def test_11010_do_not_cut_the_corner_at_the_observed_short_stop(passage):
    ui, stop = passage
    walk = ui.nav_walk()
    start = (-90.9607, 353.5276)
    held = (-86.61, 354.27)
    ui.minimap.position = start
    ui.nav_height_set(163.2, start)
    first, doorway = (-85.91, 354.51), (-77.11, 352.19)
    assert math.dist(held, first) < 1.15 and walk.line(held, doorway).is_blocked
    turns = []

    def approach(wp, end):
        destination = wp.position
        if destination in (first, doorway):
            turns.append(destination)
            if destination == first:
                _observe(ui, held)
                assert wp.threshold < math.dist(held, first)
            # Stop just inside the new radius on the less favourable side.
            destination = (destination[0] - .8 * wp.threshold, destination[1] - .5 * wp.threshold)
        for point in cage_route._samples(ui.minimap.position, destination, 1.):
            _observe(ui, point)
        return ['arrive']

    ui._goto = approach
    assert cage_route.walk_to_covered_cage(ui, stop) == 'arrive'
    assert turns == [first, doorway]


@pytest.mark.parametrize('bad, expected', [
    ('timeout', 'timeout'), ('stuck', 'stuck'), ('lost', 'lost'), ('combat', 'combat'),
    ('is_world_combat', 'combat'), ('is_world_dead', 'stuck'), ('global', 'stuck'),
    ('weak', 'stuck'), ('other_plane', 'stuck'), ('overshoot', 'stuck'), ('wrong_layer', 'stuck'),
    ('missing', 'stuck'), ('popup', 'stuck'), ('special', 'stuck'), ('wild', 'stuck'),
])
def test_11010_interrupt_or_unconfirmed_turn_never_reaches_the_cage(passage, bad, expected):
    ui, stop = passage
    visited, revived = [], []
    ui.handle_world_dead = lambda: revived.append(True)

    def walk(wp, end):
        visited.append(wp.position)
        _observe(ui, wp.position)
        if bad == 'global':
            ui.minimap.result.local = False
        elif bad == 'weak':
            ui.minimap.result.inlier = .3
        elif bad == 'other_plane':
            ui.minimap.result.plane = 101000
        elif bad == 'overshoot':
            _observe(ui, (-69.5, 351.5))
        elif bad == 'wrong_layer':
            ui.nav_height_set(139.2, wp.position)
        elif bad == 'missing':
            ui.minimap.result.position = None
        elif bad == 'popup':
            ui.appear = lambda *a: True
        elif bad == 'special':
            ui.field_special_kibo = lambda: 'shiny'
        elif bad == 'wild':
            ui.field_kibo_plates = lambda: [object()]
        else:
            return [bad]
        return ['arrive']

    ui._goto = walk
    assert cage_route.walk_to_covered_cage(ui, stop) == expected
    assert len(visited) == 1 and bool(revived) == (bad == 'is_world_dead')


@pytest.mark.parametrize('bad', ['other', 'staged', 'ambiguous', 'stale', 'riding', 'gate'])
def test_11010_walk_requires_a_verified_free_landing_and_clear_path(passage, bad):
    ui, stop = passage
    if bad == 'other':
        stop.target = replace(stop.target, ref=11011)
    elif bad == 'staged':
        stop.position = (-88.86, 355.05)
    elif bad == 'ambiguous':
        ui.minimap.position = (-63.7, 368.12)
        ui.nav_height_set(161.93, ui.minimap.position)
    elif bad == 'stale':
        ui.nav_height_set(139.2, ui.minimap.position)
    elif bad == 'riding':
        ui.nav_riding = True
    elif bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda *a: False
    ui._goto = lambda *a, **k: pytest.fail('walk started without a verified route')
    assert cage_route.walk_to_covered_cage(ui, stop) == 'stuck'


@pytest.mark.parametrize('position,inside', [
    ((-125.1, 130.6), True),    # 08:10:05, 18.7 m from the guards on the approach bank
    ((-124.95, 144.61), True),
    ((-136.6, 126.2), True),    # 10:17:33, 27 m from the guards where the bank rises to 246.2 m
    ((-129.3, 160.3), True),    # 12:03:59, the bank at 241.6 m under an overhang at 257.9 m
    ((-115.89, 148.69), True),  # 05:46:18, off the bank layer 7 m from the cage, still fighting
    ((-120.0, 163.0), False),   # past the gorge side of the cage
    ((-118.33, 157.91), False),  # the floor below the cage at 231.6 m
    ((-133.3, 95.6), False),    # beyond the approach
])
def test_20401_bank_fight_stops_only_off_the_bank(position, inside):
    spec = minigame_spec(20401)
    walk = load_walk(spec.plane)

    def fight(**kw):
        ui.minimap.observer(None, SimpleNamespace(local=True, position=position, similarity=.9, inlier=.7))
        return 'win'

    ui = SimpleNamespace(minimap=SimpleNamespace(observer=None), field_fight=fight,
                         device=SimpleNamespace(screenshot_interval_set=lambda: None))
    result = cage_route._fight_at_bank(ui, spec, walk, 242.7)
    assert result == ('win' if inside else 'boundary')
    assert ui.minimap.observer is None


@pytest.mark.parametrize('position,expected', [
    ((-86.01, 354.87), True),   # 06:14 brake, before the bend
    ((-85.4, 354.3), True),     # 07:50:48 brake, .55 m past the bend
    ((-85.0, 354.0), False),    # more than 1 m from the bend
])
def test_11010_brake_just_past_the_first_bend_is_the_passage(position, expected):
    target = minigame_spec(11010).to_route_target()
    walk = load_walk(target.plane)
    ui = SimpleNamespace(nav_flight_clear_of_gates=lambda *a: True, nav_gate_at=lambda *a: False,
                         nav_height_here=lambda _: 161.95)
    fix = SimpleNamespace(local=True, plane=target.plane, position=position, similarity=.95, inlier=.7)
    origin = (-90.8586, 355.7034)  # 07:50:42 start of the lower passage walk, y=163.1
    assert cage_route._passage_neighbour(ui, walk, target, origin, 163.1, fix) is expected


@pytest.mark.parametrize('contacts,expected', [(1, 'arrive'), (2, 'arrive'), (3, 'arrive'), (4, 'combat')])
def test_20401_bank_contact_after_a_won_bout_fights_again(monkeypatch, contacts, expected):
    """14:13:22: after the won bank fight, a second guard bar by the cage ended the leg."""
    from tasks.explore.minigames import cage_waterfall
    from tasks.map.route.planner import RouteStop

    spec = minigame_spec(20401)
    target = spec.to_route_target()
    trigger = spec.object_world_pos(spec.objects_by_tag('trigger02')[0])[:2]
    steps = ['combat'] * contacts + [trigger]
    fights = []
    monkeypatch.setattr(cage_route, '_bank_leg', lambda *a: 242.7)
    monkeypatch.setattr(cage_route, '_clear_pad', lambda *a: True)
    monkeypatch.setattr(cage_route, '_approach_bank', lambda *a: 'arrive')
    monkeypatch.setattr(cage_waterfall, 'walk_bank_steps', lambda *a: steps.pop(0))
    monkeypatch.setattr(cage_route, '_fight_at_bank',
                        lambda ui, spec, walk, y, provoke=False: fights.append(provoke) or 'win')
    monkeypatch.setattr('module.base.lang.game_lang', lambda: 'cn')
    walk = SimpleNamespace(mesh=SimpleNamespace(tags=[], vertex_y=[]))
    ui = SimpleNamespace(minimap=SimpleNamespace(plane=target.plane), NAV_FLY=False, nav_flying=False,
                         nav_walk=lambda plane: walk, _mg_dismount=lambda: None, route_threshold=lambda stop: 5.)
    stop = RouteStop(target.position, 'minigame', target=target)
    via = [(-122.77, 126.99), (-119.16, 151.2)]
    assert cage_route.walk_waterfall_entry(ui, via, stop, None) == expected
    assert fights == [False, True, True][:min(contacts, 3)]
