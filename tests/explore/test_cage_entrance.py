"""Verify the PL20399 entrance against the ground, nearby patrols and observed landing offsets."""
import math
from dataclasses import replace
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import cage_entrance as entry
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.route.walk import load_walk


@pytest.fixture(scope='module')
def terrain():
    spec = minigame_spec(20399)
    target = spec.to_route_target()
    original = entry.escort_route_target(target)
    assert original.position == (904.4, 1083.14)
    walk = load_walk(target.plane)
    nearby = [obj for obj in entry.select_targets(target.plane, categories=['enemy_fixed', 'enemy_random',
                                                                            'boss', 'kibo'])
              if math.dist(obj.position, entry.PAD) < 30.]
    return spec, target, original, walk, nearby


def _session(walk):
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.nav_fly_has_stamina = False
    ui.nav_walk = lambda plane: walk
    ui.nav_fly_allowed = ui.collectible_flight_enabled = lambda _: True
    ui.nav_gates_closed = lambda _: []
    return ui


def test_20399_offset_retains_all_first_contact_distances_under_the_recorded_coast(terrain):
    spec, target, original, walk, nearby = terrain
    ui = _session(walk)
    result = entry.entrance_target(ui, target)
    assert result.position == (905., 1083.1)
    assert result.height == pytest.approx(225.53, abs=.02)
    assert replace(result, position=target.position, height=target.height) == target
    assert entry.entrance_target(ui, result) is result
    guard = spec.object_world_pos(spec.objects_by_tag('group01')[0])
    assert math.dist((901.62, 1080.64), original.position) > 3.6
    # Distinct stops between 06:29:50 and 06:29:53, relative to trigger02.
    for dx, dz in ((0., 0.), (-1.45, -.80), (-2.16, -.73), (-2.23, -1.53), (-2.78, -2.50)):
        p = result.position[0] + dx, result.position[1] + dz
        assert math.dist(p, original.position) <= 3.6
        assert 1. <= math.dist(p, guard[:2]) <= 3.5
        assert math.dist(p, target.position) <= 8.5
        assert abs(entry._floor(walk.mesh, p) - result.height) <= 1.
        assert min(math.dist(p, t.position) for t in nearby) > 10.


@pytest.mark.parametrize('bad', [
    'cage', 'trigger02', 'outCagePoint', 'group01', 'pad', 'trigger_exit', 'pad_guard', 'pad_exit',
    'pad_trigger', 'pad_cage', 'glider', 'ground', 'unknown', 'roof', 'wet', 'stale', 'rim', 'hazard',
    'no_hazards', 'layer', 'different_group', 'indirect',
])
def test_20399_no_offset_without_the_original_trigger_and_all_new_checks(monkeypatch, terrain, bad):
    spec, target, original, walk, nearby = terrain
    ui = _session(walk)
    points = {o.tag: spec.object_world_pos(o)[:2] for o in spec.objects if o.tag}
    points['pad'] = entry.PAD
    lanes = {
        'trigger_exit': (original.position, points['outCagePoint']),
        'pad_guard': (entry.PAD, points['group01']),
        'pad_exit': (entry.PAD, points['outCagePoint']),
        'pad_trigger': (entry.PAD, original.position),
        'pad_cage': (entry.PAD, target.position),
    }
    ui.nav_gate_at = lambda _, p: points.get(bad) == p
    ui.nav_flight_clear_of_gates = lambda _, a, b: lanes.get(bad) != (a, b)
    # Reuse the already validated initial stop. Only the optional offset is under test here.
    monkeypatch.setattr(entry, 'escort_route_target', lambda _: original)
    monkeypatch.setattr(entry, 'select_targets', lambda *a, **k: nearby)
    if bad == 'glider':
        ui.nav_fly_has_stamina = True
    if bad == 'ground':
        ui.collectible_flight_enabled = lambda _: False
    if bad == 'unknown':
        ui._has_nav_context = lambda: False
    if bad == 'roof':
        ui._nav_target_has_roof = lambda *a, **kw: True
    if bad in ('wet', 'layer'):
        real = entry._floor
        changed = None if bad == 'wet' else 212.
        monkeypatch.setattr(entry, '_floor', lambda m, p: changed if p == points['group01'] else real(m, p))
    if bad == 'stale':
        original = replace(original, height=original.height + 5.)
    if bad == 'rim':
        monkeypatch.setattr(entry, '_clear_pad', lambda w, p, y: p == original.position)
    if bad == 'hazard':
        nearby = [*nearby, replace(nearby[0], position=(905., 1094.))]
    if bad == 'no_hazards':
        nearby = []
    if bad == 'different_group':
        changed = replace(spec, objects=tuple(replace(o, expand_id=9511) if o.tag == 'group01' else o
                                              for o in spec.objects))
        monkeypatch.setattr(entry, 'minigame_spec', lambda _: changed)
    if bad == 'indirect':
        monkeypatch.setattr(walk.mesh, 'route', lambda *a, **kw: SimpleNamespace(status='mesh', points=[]))
    assert entry.entrance_target(ui, target) is original


def test_20399_offset_never_replaces_a_refused_or_unrelated_route(monkeypatch, terrain):
    _, target, _, walk, _ = terrain
    ui = _session(walk)
    other = minigame_spec(20398).to_route_target()
    assert entry.entrance_target(ui, other) is other
    monkeypatch.setattr(entry, 'escort_route_target', lambda t: t)
    assert entry.entrance_target(ui, target) is target
