"""Replay the first PL20010 transfer from the real town position and check the ground on every turn."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import chick, chick_courtyard
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED
from tests.explore.test_minigame_chick import _transformed

START = (673.49, 517.64)


def _session():
    ui = _transformed()
    spec = minigame_spec(20010)
    ui._has_nav_context = lambda: True
    ui.nav_walk = load_walk
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui.device.image = object()
    return ui, spec, [spec.object_world_pos(o) for o in spec.objects_by_tag('zz')]


@pytest.mark.parametrize('bad', [
    None, 'west', 'jp', 'other', 'south', 'channel', 'gate', 'lost', 'no_mesh', 'changed', 'column',
])
def test_south_lane_only_on_the_original_courtyard_floor(monkeypatch, bad):
    ui, spec, seeds = _session()
    start = START
    if bad == 'jp':
        monkeypatch.setattr(chick_courtyard, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = minigame_spec(20011)
    if bad == 'west':
        # 12-15 11:25: the chick began at (672.73, 517.69), 0.4 m off the mesh
        # beside the garden post. Go round the north side of Guagua first.
        start = (672.73, 517.69)
    if bad == 'south':
        start = (673.4, 516.1)
    if bad == 'channel':
        monkeypatch.setattr(chick_courtyard, '_floor', lambda *args: None)
    if bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b[1] > 506.
    if bad == 'lost':
        ui._has_nav_context = lambda: False
    if bad == 'no_mesh':
        ui.nav_walk = lambda _: None
    if bad == 'changed':
        seeds.pop()
    if bad == 'column':
        seeds[7] = (*seeds[7][:2], 209.)
    plan = chick_courtyard.opening(ui, spec, start, seeds)
    if bad and bad != 'west':
        assert plan is None
        return
    target, via = plan
    assert (via[0] == (673.85, 518.6)) == (bad == 'west')
    assert target == seeds[6]
    assert not chick_courtyard.courtyard_step(ui, spec, start, seeds[0][:2])
    assert not chick_courtyard.courtyard_step(ui, spec, start, seeds[6][:2])
    route = [start, *via, target[:2]]
    for a, b in zip(route, route[1:]):
        assert chick_courtyard.courtyard_step(ui, spec, a, b)


@pytest.mark.parametrize('speed', [4.2, 5.3])
@pytest.mark.parametrize('bad', [None, 'never_counted', 'popup', 'lost_path'])
def test_real_joystick_logic_preserves_the_score_and_does_not_cut_the_wall(monkeypatch, clock, speed, bad):
    ui, spec, seeds = _session()
    original = list(seeds)
    route = [START]
    destination = seeds[6]

    def fix(*args, **kw):
        return SimpleNamespace(position=route[-1], local=True, plane=spec.plane,
                               camera=87., similarity=.97, inlier=.75)

    def frames(**kw):
        for _ in range(50):
            clock.tick(.42)
            ui.device.image = object()
            yield

    def pulse(device, direction, ms):
        assert ms <= 1150
        angle = math.radians(direction + 87. + GotoController.CONE_OFFSET)
        p = route[-1]
        q = p[0] + speed * ms / 1000 * math.sin(angle), p[1] + speed * ms / 1000 * math.cos(angle)
        assert chick_courtyard.courtyard_step(ui, spec, p, q)
        route.append(q)
        clock.tick(ms / 1000)
        if bad == 'lost_path':
            ui.nav_flight_clear_of_gates = lambda *_: False

    ui.minimap.update.side_effect = fix
    ui.loop.side_effect = frames
    previous = ui.appear.side_effect
    ui.appear.side_effect = lambda btn: previous(btn) or (
        btn == chick.POPUP_CONFIRM and ((bad == 'popup' and len(route) > 1) or len(seeds) < 26))
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', lambda *_: int(not bad and math.dist(route[-1], destination[:2]) < 1.))
    monkeypatch.setattr(chick, '_can_change_target', Mock(return_value=False))
    assert chick._collect(ui, spec, seeds) == FAILED
    assert len(route) > 1 and route[1][0] > START[0]
    if not bad:
        original.remove(destination)
        assert math.dist(route[-1], destination[:2]) < 1.
    if bad in ('popup', 'lost_path'):
        assert len(route) == 2
    assert seeds == original
    ui._mg_claim_all_rewards.assert_not_called()
