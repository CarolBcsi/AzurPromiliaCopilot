"""Ground and obstacle checks for the east side of the PL12040 pen."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import cage_route, dulu, escort
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED


def _session(here):
    spec = minigame_spec(12040)
    ui = SimpleNamespace(
        minimap=SimpleNamespace(plane=spec.plane, position=here, reckon=lambda *a: None),
        nav_walk=load_walk,
        nav_flight_clear_of_gates=lambda *a: True,
        _has_nav_context=lambda: True,
    )
    herd = [spec.object_world_pos(o) for o in spec.objects_by_tag('qibo') if o.spawner == 112]
    props = [spec.object_world_pos(o)[:2] for o in spec.objects_by_spawner(6040750, 6021850)]
    pen = spec.object_world_pos(spec.objects_by_tag('trigger')[0])
    return ui, spec, escort._herd_order(herd, pen, props), props, pen


def _verify_chords(ui, spec, batch, here, props):
    walk = ui.nav_walk(spec.plane)
    prev = here
    for (x, z, y), radius in batch:
        point = x, z
        assert 0. < radius <= 1.5
        assert dulu._flank_clearance(prev, point, props) >= 1.65
        line = walk.line(prev, point)
        assert not line.is_blocked and not line.water and not line.steep
        heights = cage_route._floor(walk.mesh, prev), y
        assert walk.plan(prev, point, radius=radius, heights=heights).status == 'straight'
        for sample in cage_route._samples(prev, point, .25):
            floor = cage_route._floor(walk.mesh, sample)
            assert floor is not None and abs(floor - spec.pos[2]) < 1.
        assert y == pytest.approx(cage_route._floor(walk.mesh, point))
        prev = point


@pytest.mark.parametrize('start', [(-10.2, 484.4), (-10.41, 485.03), (-10.13, 484.46)])
def test_12040_approach_guagua_from_outside_the_fence_before_start(start):
    ui, spec, herd, props, pen = _session(start)
    npc = spec.object_world_pos(spec.objects_by_tag('npc')[0])
    old = (-10.13, 502.56)
    side, _ = escort.herd_approach(old, herd[0], pen, props + [p[:2] for p in herd])
    assert math.dist(old, herd[0][:2]) == pytest.approx(3.85, abs=.02)
    assert dulu._flank_clearance(old, side[:2], props) < .9
    route = dulu.pen_flank(ui, spec)
    assert len(route) == 3
    _verify_chords(ui, spec, route, start, props)
    stand, radius = route[-1]
    assert stand[0] > npc[0]
    assert math.dist(stand[:2], npc[:2]) + radius <= 2.6
    assert min(math.dist(stand[:2], p[:2]) for p in herd) - radius > 6.75
    assert abs(angle_diff(bearing(route[-2][0], stand), bearing(stand, npc))) < 30.


@pytest.mark.parametrize('actual', [(-5.83, 501.45), (-6.2, 501.55), (-5.53, 501.32)])
def test_12040_first_flank_uses_a_clear_chord_to_the_original_rear(actual):
    ui, spec, herd, props, pen = _session(actual)
    animal = herd[0]
    route = dulu.pen_flank(ui, spec, animal=animal)
    assert len(route) == 2
    _verify_chords(ui, spec, route, actual, props)
    side, rear = (p[:2] for p, _ in route)
    spawns = [p[:2] for p in herd]
    assert abs(angle_diff(bearing(actual, side), bearing(actual, animal))) >= 86.
    assert dulu._flank_clearance(actual, side, spawns) >= 6.75
    assert dulu._flank_clearance(side, rear, spawns) >= 9.
    assert math.dist(animal[:2], rear) == pytest.approx(10.)
    assert dulu._lineup(rear, animal[:2], pen[:2]) is None
    assert all(dulu.pen_flank(ui, spec, animal=other) is None for other in herd[1:])


@pytest.mark.parametrize('leg', [0, 1, 2, 3, 4])
@pytest.mark.parametrize('bad', ['closed_gate', 'detour', 'water', 'cliff', 'prop'])
def test_12040_validate_every_leg_before_dispatch(monkeypatch, leg, bad):
    here = (-10.2, 484.4) if leg < 3 else (-5.83, 501.45)
    ui, spec, herd, props, pen = _session(here)
    animal = None if leg < 3 else herd[0]
    route = dulu.pen_flank(ui, spec, animal=animal)
    index = leg if leg < 3 else leg - 3
    start = route[index - 1][0][:2] if index else here
    end = route[index][0][:2]
    middle = tuple((x + y) / 2 for x, y in zip(start, end))
    walk = ui.nav_walk(spec.plane)
    if bad == 'closed_gate':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b != end
    elif bad == 'detour':
        plan = walk.plan
        monkeypatch.setattr(walk, 'plan', lambda a, b, **kw: (
            SimpleNamespace(status='mesh', points=[middle, end]) if b == end else plan(a, b, **kw)))
    elif bad == 'water':
        line = walk.line
        monkeypatch.setattr(walk, 'line', lambda a, b: (
            SimpleNamespace(is_blocked=False, water=1., steep=0.) if b == end else line(a, b)))
    elif bad == 'cliff':
        floor = cage_route._floor
        monkeypatch.setattr(cage_route, '_floor', lambda m, p: (
            96. if math.dist(p, middle) < .26 else floor(m, p)))
    elif bad == 'prop':
        prop = spec.objects_by_spawner(6040750)[0]
        extra = replace(prop, idx=99, dx=middle[0] - spec.pos[0], dz=middle[1] - spec.pos[1])
        spec = replace(spec, objects=(*spec.objects, extra))
    assert dulu.pen_flank(ui, spec, animal=animal) is None


@pytest.mark.parametrize('bad', ['wrong_plane', 'no_nav', 'far', 'jp', 'changed_layout', 'no_mesh', 'fence_side'])
def test_12040_alternate_route_is_local_to_this_approach(monkeypatch, bad):
    ui, spec, herd, _, _ = _session((-10.2, 484.4))
    animal = None
    if bad == 'wrong_plane':
        ui.minimap.plane = 101000
    elif bad == 'no_nav':
        ui._has_nav_context = lambda: False
    elif bad == 'far':
        ui.minimap.position = (-10., 470.)
    elif bad == 'jp':
        monkeypatch.setattr(dulu, 'game_lang', lambda: 'jp')
    elif bad == 'changed_layout':
        spec = replace(spec, objects=tuple(o for o in spec.objects if o.idx != 13))
    elif bad == 'no_mesh':
        ui.nav_walk = lambda _: None
    elif bad == 'fence_side':
        ui.minimap.position = (-10.13, 502.56)
        animal = herd[0]
    assert dulu.pen_flank(ui, spec, animal=animal) is None


def test_no_other_herd_is_rerouted():
    ui, _, _, _, _ = _session((-10.2, 484.4))
    for spec in minigame_specs(types=[26]):
        if spec.id != 12040:
            assert dulu.pen_flank(ui, spec) is None


@pytest.mark.parametrize('bad', [
    'npc_walk', 'overlay', 'no_objective', 'lost_hud', 'first_walk', 'counter', 'no_gold', 'fallback', None,
])
def test_12040_sweep_uses_both_verified_batches_but_never_skips_the_objective(monkeypatch, bad):
    ui, spec, herd, _, pen = _session((-10.2, 484.4))
    npc = spec.object_world_pos(spec.objects_by_tag('npc')[0])
    ui.is_in_main = lambda: True
    ui._mg_trigger_prompt = Mock(return_value='overlay' if bad == 'overlay' else '对话')
    ui._mg_move_to = Mock(return_value=True)
    # The countdown wait after the objective: the panel is up on the first frame
    ui.loop = lambda **kw: range(1)
    ui.appear = lambda button: True
    if bad == 'fallback':
        ui.nav_flight_clear_of_gates = lambda *a: False
    batches = []
    driven = []
    checks = []

    def batch(plane, route, timeout):
        assert plane == spec.plane and timeout == 14.
        batches.append([point[:2] for point, _ in route])
        arrived = (len(batches), bad) not in ((1, 'npc_walk'), (2, 'first_walk'))
        if arrived:
            ui.minimap.position = route[-1][0][:2]
        return arrived

    def drive(ui, animal, destination, *, delivered, reference, **kw):
        assert reference is None and destination == pen
        driven.append(animal)
        return delivered()

    def count(ui, goal, total):
        checks.append((goal, total))
        return bad != 'counter'

    ui._mg_sprint_batch = batch
    opened = Mock(side_effect=lambda _, spec, tag: bad != 'no_gold' or tag != 'chest_2')
    monkeypatch.setattr(escort, '_start_herd', lambda *args: bad != 'no_objective')
    monkeypatch.setattr(escort, 'escort_hud', lambda _: bad != 'lost_hud')
    monkeypatch.setattr(escort, 'drive_dulu', drive)
    monkeypatch.setattr(escort, '_herd_advanced', count)
    monkeypatch.setattr(escort, '_open_reward', opened)
    # A won round is DONE even when the gold chest was not verified (12-19 12054 and 20115)
    assert escort.dulu_herding(ui, spec) == (DONE if bad in (None, 'fallback', 'no_gold') else FAILED)
    if bad != 'fallback':
        assert batches[0] == [(-4.65, 483.7), (-4.55, 500.1), (-5.83, 501.45)]
        ui._mg_move_to.assert_not_called()
        if len(batches) > 1:
            assert batches[1][0] == (2., 510.)
            assert math.dist(batches[1][1], herd[0][:2]) == pytest.approx(10.)
    else:
        ui._mg_move_to.assert_called_once_with(spec.plane, npc, threshold=2.6, allow_fly=False, timeout=15.)
        assert len(batches) == 3 and all(len(leg) == 2 for leg in batches)
    if bad in ('npc_walk', 'overlay', 'no_objective', 'lost_hud', 'first_walk'):
        assert ui._mg_trigger_prompt.call_count == int(bad != 'npc_walk')
        assert not driven and not checks and not opened.called
    elif bad == 'counter':
        assert driven == herd[:1] and checks == [(1, 3)] and not opened.called
    else:
        assert driven == herd and checks == [(1, 3), (2, 3), (3, 3)]
        assert [c.args[2] for c in opened.call_args_list][:3] == ['chest_2', 'chest_1', 'chest_0']
