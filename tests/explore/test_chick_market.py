"""Reproduce the two approaches to the PL10101 market after landing on the log."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.explore.minigames import chick, chick_market as market
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController
from tasks.map.route.walk import load_walk
from tests.explore.test_minigame_chick import _transformed

START = (-368.16, -338.11)
STALL = (-359.11, -347.06)


def _session():
    spec = minigame_spec(10101)
    ui = _transformed()
    ui._has_nav_context = lambda: True
    ui.nav_walk = load_walk
    ui.nav_flight_clear_of_gates = lambda *a: True
    ui.device.image = object()
    return ui, spec, [spec.object_world_pos(o) for o in spec.objects_by_tag('zz')]


def _fix(position=START, camera=323.):
    return SimpleNamespace(position=position, camera=camera, local=True, plane=100000, similarity=.94, inlier=.68)


def test_stall_and_missing_ground_are_not_shortcuts():
    ui, spec, seeds = _session()
    target = seeds[9]
    via = market.market_transfer(ui, spec, _fix(), seeds[9:], target, seeds[1][2], 18)
    assert len(via) == 3 and via[0][0] < -371. and via[1] == seeds[7][:2]
    route = [START, *via, target[:2]]
    for a, b in zip(route, route[1:]):
        assert market.market_step(ui, spec, a, b)
    assert not market.market_step(ui, spec, (-360.54, -344.53), target[:2])
    assert not market.market_step(ui, spec, STALL, target[:2])
    assert not market.market_step(ui, spec, START, target[:2])
    assert market.market_corner(ui, spec, (-357.8, -355.3), via[2], target[:2])
    # Within 2.5 m, but a turn here cuts across the gap at the base of the ramp.
    assert not market.market_corner(ui, spec, (-359.17, -355.55), via[2], target[:2])
    assert not market.market_corner(ui, spec, via[0], via[0], via[2])


@pytest.mark.parametrize('bad', [
    'jp', 'other', 'total', 'inventory', 'target', 'layer', 'west', 'old_heading', 'stall',
    'camera', 'missing', 'global', 'weak', 'plane', 'context', 'no_mesh', 'gate', 'water',
])
def test_10101_preserve_other_transfers_and_reject_unverified_detours(monkeypatch, bad):
    ui, spec, seeds = _session()
    fix = _fix()
    if bad == 'jp':
        monkeypatch.setattr(market, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = minigame_spec(10106)
    if bad == 'inventory':
        seeds[-1] = seeds[2]
    if bad == 'west':
        fix = _fix((-368.74, -338.04), 215.4)
    if bad == 'old_heading':
        fix = _fix(camera=215.4)
    if bad == 'stall':
        fix = _fix(STALL)
    if bad == 'camera':
        fix.camera = None
    if bad == 'missing':
        fix.position = None
    if bad == 'global':
        fix.local = False
    if bad == 'weak':
        fix.inlier = .46
    if bad == 'plane':
        fix.plane = 101000
    if bad == 'context':
        ui._has_nav_context = lambda: False
    if bad == 'no_mesh':
        ui.nav_walk = lambda _: None
    if bad == 'gate':
        ui.nav_flight_clear_of_gates = lambda plane, a, b: b[1] > -356.
    if bad == 'water':
        monkeypatch.setattr(market, '_floor', lambda *args: None)
    dest = seeds[10 if bad == 'target' else 9]
    assert not market.market_transfer(ui, spec, fix, seeds[9:], dest, 109.7 if bad == 'layer' else 107.256,
                                      19 if bad == 'total' else 18)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('speed,error', [(4.2, 0.), (5.3, -4.), (5.6, 0.), (6.1, 4.)])
@pytest.mark.parametrize('bad', [None, 'no_score', 'popup', 'lost_gate', 'one_score'])
def test_market_walk_requires_the_real_double_counter(monkeypatch, clock, speed, error, bad):
    ui, spec, seeds = _session()
    target = seeds[9]
    remaining = seeds[9:]
    via = market.market_transfer(ui, spec, _fix(), remaining, target, 107.256, 18)
    route = [START]

    def frames(**kw):
        deadline = clock.now + kw['timeout']
        while clock.now < deadline:
            clock.tick(.55)
            ui.device.image = object()
            yield

    def pulse(device, direction, ms):
        assert ms <= 1150
        x, z = route[-1]
        angle = math.radians(direction + 323. + GotoController.CONE_OFFSET + error)
        p = x + speed * ms / 1000 * math.sin(angle), z + speed * ms / 1000 * math.cos(angle)
        assert math.dist(p, STALL) > 5.
        route.append(p)
        clock.tick(ms / 1000)
        if bad == 'lost_gate':
            ui.nav_flight_clear_of_gates = lambda *args: False

    seen = 0

    def score(*args):
        nonlocal seen
        if math.dist(route[-1], target[:2]) < 1.:
            seen += 1
            if not bad or bad == 'one_score' and seen == 1:
                return 10
        return 9

    ui.minimap.update.side_effect = lambda *a, **k: _fix(route[-1])
    ui.loop.side_effect = frames
    original = ui.appear.side_effect
    ui.appear.side_effect = lambda btn: original(btn) or (
        btn == chick.POPUP_CONFIRM and bad == 'popup' and len(route) > 1)
    monkeypatch.setattr(chick, 'walk_pulse', pulse)
    monkeypatch.setattr(chick, '_score', score)
    result = chick._pick_up(ui, spec, target, 18, 9, 107.256, chick.Timer(120).start(), via=via,
                             remaining=remaining, previous_fix=_fix())
    assert result == (None if bad else 10)
    assert route[1][0] < START[0]
    if bad in ('popup', 'lost_gate'):
        assert len(route) == 2
    else:
        assert seen >= 2
    assert remaining == seeds[9:]
    ui.device.click.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('old', [False, True])
def test_10101_ninth_seed_selects_only_the_east_landing(monkeypatch, old):
    ui, spec, seeds = _session()
    order = iter((1, 4, 5, 6, 8, 9))
    current = _fix((-363.23, -353.42), 215.4)
    ui.minimap.update.side_effect = lambda *args, **kw: current
    legs = []

    def pick_up(_ui, _spec, target, total, collected, height, budget, **kw):
        nonlocal current
        if collected == 9:
            legs.append(kw['via'])
            return None
        result = next(order)
        current = _fix(target[:2], 215.4)
        if result == 9:
            current = _fix((-368.74, -338.04), 215.4) if old else _fix()
        return result

    monkeypatch.setattr(chick, '_pick_up', pick_up)
    monkeypatch.setattr(chick, '_can_change_target', Mock(return_value=False))
    chick._collect(ui, spec, seeds)
    assert len(legs) == 1 and len(legs[0]) == (0 if old else 3)
