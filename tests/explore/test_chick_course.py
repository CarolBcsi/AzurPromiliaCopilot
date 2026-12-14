"""PL10105: the 11/19 flight, an isolated west pickup, and the original stack-only recovery."""
import math
from dataclasses import replace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import chick, chick_course as course
from tasks.map.control.waypoint import GotoController
from tasks.map.minimap.minimap import MinimapResult
from tasks.map.route.walk import load_walk
from tests.explore.test_minigame_chick import _transformed

APPROACHES = (
    ((159.13, -469.67), 223.), ((159.17, -469.61), 218.), ((159.15, -469.63), 226.),
    ((159.12, -469.71), 224.), ((159.15, -469.73), 231.),
)


@pytest.fixture
def field(monkeypatch):
    ui = _transformed()
    spec = course.minigame_spec(10105)
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = ui._has_nav_context.return_value = True
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.fix = MinimapResult(plane=100000, position=APPROACHES[-1][0], camera=231.,
                           local=True, similarity=.97, inlier=.74)
    ui.minimap.update.side_effect = lambda *a, **k: ui.fix
    monkeypatch.setattr(course, 'game_lang', lambda: 'cn')
    yield ui, spec
    ui.device.click.assert_not_called()
    ui.nav_height_set.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('point,camera', APPROACHES)
def test_five_confirmed_positions_first_choose_the_west_seed_without_modifying_the_inventory(field, point, camera):
    ui, spec = field
    fix = replace(ui.fix, position=point, camera=camera)
    remaining = [course.WEST, *course.STACK, *course.FAR]
    original = remaining.copy()
    assert math.dist((*point, course.ENTRY[2]), course.BASE) < math.dist((*point, course.ENTRY[2]), course.WEST)
    assert course.ledge_target(ui, spec, fix, remaining, course.ENTRY[2],
                               course.ENTRY[:2], True, course.BASE) == course.WEST
    assert remaining == original
    assert abs(course.ENTRY[2] - course.WEST[2]) < .21
    assert abs(course.WEST[2] - course.BASE[2]) < 1.1
    west = replace(fix, position=(156.66, -474.93))
    assert course.ledge_target(ui, spec, west, remaining[1:], course.WEST[2],
                               course.WEST[:2], True, course.FAR[1]) == course.BASE
    assert course.ledge_target(ui, spec, west, remaining[1:], course.WEST[2],
                               course.WEST[:2], False, course.FAR[1]) == course.FAR[1]


@pytest.mark.parametrize('bad', [
    'other', 'changed', 'jp', 'unconfirmed', 'height', 'column', 'camera', 'missing', 'plane', 'global',
    'weak', 'off_course', 'duplicate', 'missing_seed', 'target', 'popup', 'lost_hud', 'wall', 'inbound',
    'return', 'context', 'no_mesh', 'lower_layer', 'obstruction', 'old_east',
])
def test_no_change_to_ambiguous_routes_or_the_original_12_of_19_stack(field, monkeypatch, bad):
    ui, spec = field
    seeds = [course.WEST, *course.STACK, *course.FAR]
    height, last, original = course.ENTRY[2], course.ENTRY[:2], course.BASE
    fix = ui.fix
    if bad == 'other':
        spec = course.minigame_spec(10106)
    if bad == 'changed':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'jp':
        monkeypatch.setattr(course, 'game_lang', lambda: 'jp')
    if bad == 'height':
        height = 126.9
    if bad == 'column':
        last = course.WEST[:2]
    if bad == 'duplicate':
        seeds[1] = seeds[0]
    if bad == 'missing_seed':
        seeds.pop()
    if bad == 'target':
        original = course.FAR[0]
    if bad == 'popup':
        ui.appear.side_effect = lambda _: True
    if bad == 'lost_hud':
        ui.appear.side_effect = lambda _: False
    if bad == 'wall':
        ui.nav_gate_at.side_effect = lambda _, p: math.dist(p, course.WEST[:2]) < .5
    if bad == 'inbound':
        ui.nav_flight_clear_of_gates.side_effect = lambda plane, p, q: q != course.WEST[:2]
    if bad == 'return':
        ui.nav_flight_clear_of_gates.side_effect = lambda plane, p, q: q != course.BASE[:2]
    if bad == 'context':
        ui._has_nav_context.return_value = False
    if bad == 'no_mesh':
        ui.nav_walk.side_effect = lambda _: None
    if bad in ('lower_layer', 'obstruction'):
        mesh = load_walk(100000).mesh
        monkeypatch.setattr(mesh, 'height', lambda *args: 127. if bad == 'lower_layer' else 135.)
    if bad == 'old_east':
        seeds.remove(course.BASE)
        height, last, original = course.BASE[2], course.BASE[:2], course.STACK[1]
        fix = replace(fix, position=(161.15, -475.25))
    fix = replace(fix, **{
        'camera': {'camera': 13.}, 'missing': {'camera': None}, 'plane': {'plane': 101000},
        'global': {'local': False}, 'weak': {'inlier': .41}, 'off_course': {'position': (159., -478.)},
    }.get(bad, {}))
    assert course.ledge_target(ui, spec, fix, seeds, height, last, bad != 'unconfirmed', original) == original


@pytest.mark.parametrize('case', ['real_pair', 'single', 'never', 'popup'])
@pytest.mark.parametrize('error', [-4., 0., 4.])
def test_west_and_return_use_the_ordinary_airborne_control_and_need_two_counter_reads(
        field, monkeypatch, clock, case, error):
    ui, spec = field
    seeds = [course.WEST, *course.STACK, *course.FAR]
    ui.sightings = 0
    ui.collected = 11

    def frames(**kw):
        for _ in range(10):
            clock.tick(.38)
            ui.device.image = object()
            yield

    def pulse(device, direction, ms):
        assert 0 < ms <= 2200
        x, z = ui.fix.position
        angle = math.radians(direction + ui.fix.camera + GotoController.CONE_OFFSET + error)
        step = 2.65 * ms/1000
        ui.fix = replace(ui.fix, position=(x + step*math.sin(angle), z + step*math.cos(angle)))
        clock.tick(ms/1000)

    def score(*args):
        if math.dist(ui.fix.position, target[:2]) < 1.35:
            ui.sightings += 1
            if case == 'real_pair' or (case == 'single' and ui.sightings == 1):
                return ui.collected + 1
        return ui.collected

    ui.loop.side_effect = frames
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', score)
    active = ui.appear.side_effect
    ui.appear.side_effect = lambda button: (
        (case == 'popup' and button == chick.POPUP_CONFIRM and ui.sightings) or active(button))
    budget = chick.Timer(150).start()
    previous = course.ENTRY
    for stop in (course.WEST, course.BASE):
        target = course.ledge_target(ui, spec, ui.fix, seeds, previous[2], previous[:2], True, course.BASE)
        assert target == stop
        ui.sightings = 0
        count = chick._pick_up(ui, spec, target, 19, ui.collected, previous[2], budget,
                               remaining=seeds, airborne=True, previous_fix=ui.fix)
        if case != 'real_pair':
            assert count is None
            break
        assert count == ui.collected + 1 and ui.sightings >= 2
        seeds.remove(target)
        previous, ui.collected = target, count
    assert ui.collected == (13 if case == 'real_pair' else 11)


def test_collector_preserves_the_east_bottom_for_a_distinct_thirteenth_check(field, monkeypatch, clock):
    ui, spec = field
    seeds = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz')]
    ui.fix = replace(ui.fix, position=spec.pos[:2])
    moves = []
    counts = iter((1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13))

    def pickup(ui, spec, target, total, collected, height, budget, **kw):
        moves.append((collected, target, kw['airborne'], kw['same_column']))
        if collected == 13:
            return None
        count = next(counts)
        ui.fix = replace(ui.fix, position=APPROACHES[-1][0] if count == 11 else target[:2])
        ui.device.image = object()
        clock.tick(.5)
        return count

    monkeypatch.setattr(chick, '_pick_up', pickup)
    monkeypatch.setattr(chick, '_can_change_target', Mock(return_value=False))
    assert chick._collect(ui, spec, seeds) == chick.FAILED
    assert moves[-3:] == [
        (11, course.WEST, True, False), (12, course.BASE, True, False), (13, course.STACK[1], False, True),
    ]
    assert sorted(seeds) == sorted((*course.STACK[1:], *course.FAR))


@pytest.mark.parametrize('bad', [
    None, 'wrong_site', 'jp', 'other_column', 'missing', 'old_height', 'changed', 'inaccurate', 'no_camera',
    'global', 'off_course', 'unknown', 'gate', 'popup', 'lost_hud', 'wall',
])
def test_last_stack_requires_the_verified_lower_pickup(field, monkeypatch, bad):
    ui, spec = field
    fix = replace(ui.fix, position=(177.95, -459.35), camera=220.4)
    remaining = list(course.FAR[1:])
    dest = course.FAR[0]
    if bad == 'wrong_site':
        spec = course.minigame_spec(10106)
    if bad == 'jp':
        monkeypatch.setattr(course, 'game_lang', lambda: 'jp')
    if bad == 'other_column':
        dest = course.BASE
    if bad == 'missing':
        remaining.pop()
    if bad == 'changed':
        remaining[0] = course.WEST
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda _, p: 173. <= p[0] <= 175.
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'popup':
        ui.appear.side_effect = lambda _: True
    if bad == 'lost_hud':
        ui.appear.side_effect = lambda _: False
    fix = replace(fix, **{
        'no_camera': {'camera': None}, 'off_course': {'position': (171.02, -458.54)},
        'unknown': {'position': None}, 'global': {'local': False}, 'inaccurate': {'inlier': .45},
    }.get(bad, {}))
    assert course.return_to_last_stack(ui, spec, fix, remaining, dest,
                                       140.286 if bad == 'old_height' else dest[2]) is (bad is None)


def test_new_height_reopens_the_final_column_after_a_return_pass(field, monkeypatch, clock):
    ui, spec = field
    seeds = [spec.object_world_pos(o) for o in spec.objects_by_tag('zz')]
    ui.fix = replace(ui.fix, position=spec.pos[:2])
    counts = iter((1, 2, 4, 5, 6, 8, 9, 10, 11, 12, 13, None, None, None, 15, None, 16, None))
    stops = []

    def pickup(ui, spec, target, total, collected, height, budget, **kw):
        stops.append((collected, target, height))
        value = next(counts)
        p = {
            11: APPROACHES[-1][0], 12: (157.05, -474.65), 13: (161.18, -475.34),
            15: (161.79, -475.4), 16: (177.95, -459.35),
        }.get(value, target[:2])
        if value is None and collected == 13:
            p = (161.78, -475.39)
        if value is None and collected == 15:
            p = (171.02, -458.54)
        ui.fix = ui.minimap.result = replace(ui.fix, position=p, camera=220.)
        ui.device.image = object()
        clock.tick(.5)
        return value

    monkeypatch.setattr(chick, '_pick_up', pickup)
    monkeypatch.setattr(chick, '_can_change_target', lambda *_: True)
    assert chick._collect(ui, spec, seeds) == chick.FAILED
    assert stops[-3:] == [
        (15, course.FAR[1], 140.286), (15, course.FAR[0], 140.286), (16, course.FAR[2], 133.101),
    ]
    assert sorted(seeds) == sorted(course.FAR[1:])
