"""Reproduce the west-side arrival without touching the parent, a guard, or an unknown prompt."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import altar, altar_guard as guard
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.explore.minigames.solvers_extra import child_playable_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED

PARENT = minigame_spec(10202)
CHILD = child_playable_spec(PARENT, 10213)
PILLAR = CHILD.object_world_pos(CHILD.objects_by_spawner(30100)[0])
START = (207.18, 279.8)


def _session(monkeypatch, bad=None):
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(click=Mock(), image=np.zeros((720, 1280, 3), np.uint8))
    ui.minimap = SimpleNamespace(position=START, plane=100000)
    ui.nav_walk = lambda *a: load_walk(100000)
    ui.nav_gates_closed = lambda _: []
    ui.nav_fly_has_stamina = False
    ui._nav_fly_plane_confirmed = {100000}
    ui.nav_height_set(189.98, START)
    ui.is_in_main = ui.is_hp_bar = lambda: True
    ui.appear = ui.is_auto_fighting = ui.is_field_combat = ui.is_field_locked_on = lambda *a, **k: False
    ui.is_flying = ui.is_mounted = ui.is_combo = lambda: False
    ui.hp_ratio = lambda: .97 if bad == 'hit' and ui.flew else 1.
    ui.field_special_kibo = lambda: ('shiny',) if bad == 'special' and ui.flew else None
    ui.field_kibo_plates = lambda: [object()] if bad == 'plate' and ui.flew else []
    ui.field_fight = Mock()
    ui._mg_dismount = Mock()
    ui._mg_move_to = Mock()
    ui._mg_claim_all_rewards = Mock()
    ui.joystick = SimpleNamespace()
    ui.camera = 170.
    ui.flew = False
    ui.step = 0
    ui.time = 0.
    ui.pulses = []

    def frames(skip_first, **kw):
        assert not skip_first
        for _ in range(1 if bad == 'one' else 5):
            ui.step += 1
            ui.time += .5 if bad != 'timeout' else 76.
            if bad != 'frozen':
                ui.device.image[120:280, 240:420] = ui.step * 40 % 256
            yield None

    def locate(*a, **kw):
        return SimpleNamespace(position=ui.minimap.position, local=bad != 'global', plane=100000,
                               similarity=.4 if bad == 'weak' else .94, inlier=.72, rotation=126.,
                               camera=None if bad == 'lost' else ui.camera)

    def fly(wp, end):
        assert end and wp.precise and wp.position == guard.WEST_PAD
        assert ui.FLY_DASH_REMAIN >= 72. and len(wp.expected_end) == 1
        assert not wp.expected_end[0]()
        ui.flew = True
        ui.camera = 142.
        if wp.expected_end[0]():
            return ['interrupted']
        if bad == 'stuck':
            return ['stuck']
        if bad == 'abort':
            raise RuntimeError('interrupted')
        ui.minimap.position = (253.93, 237.27) if bad == 'east' else wp.position
        ui.nav_height_set(192. if bad == 'low' else wp.height, ui.minimap.position)
        return ['arrive']

    def pulse(device, direction, ms):
        assert ui.flew and device is ui.device and 0 < ms <= 570
        ui.pulses.append(ms)
        a = math.radians(direction + ui.camera + guard.GotoController.CONE_OFFSET)
        d = (3. if bad == 'off_course' else 0. if bad == 'stall' else ms * .0013)
        x, z = ui.minimap.position
        ui.minimap.position = (x + d * math.sin(a), z + d * math.cos(a))
        ui.time += ms / 1000.

    def turn(delta):
        assert math.dist(ui.minimap.position, guard.STANCE) <= .35
        if bad != 'no_turn':
            ui.camera = (ui.camera + 1.35 * delta) % 360.

    ui.loop = frames
    ui.minimap.update = locate
    ui._goto_fly = Mock(side_effect=fly)
    ui.joystick.camera_turn = Mock(side_effect=turn)
    monkeypatch.setattr(guard, 'walk_pulse', pulse)
    monkeypatch.setattr(guard, 'time', SimpleNamespace(monotonic=lambda: ui.time))
    monkeypatch.setattr(guard, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(altar, '_active', lambda _: not (bad == 'objective' and ui.flew))
    monkeypatch.setattr(guard, 'enemy_bars', lambda _: [object()] if bad == 'bar' and ui.flew else [])
    monkeypatch.setattr(guard, '_close_plate', lambda _: (bad == 'nearby' and ui.flew) or
                        (bad == 'late_plate' and bool(ui.pulses)))
    monkeypatch.setattr(guard, 'boss_hp_ratio', lambda _: .5 if bad == 'boss' else None)
    monkeypatch.setattr(guard, 'boss_active_layer_ratio', lambda _: None)
    return ui


def test_western_route_is_direct_and_reaches_the_measured_investigation_view(monkeypatch):
    ui = _session(monkeypatch)
    assert guard.approach_guard(ui, CHILD, PILLAR) is True
    assert ui._goto_fly.call_count == 1 and len(ui.pulses) >= 4
    assert math.dist(ui.minimap.position, guard.STANCE) <= .35
    assert 1. <= math.dist(ui.minimap.position, PILLAR[:2]) <= 2.
    assert abs(ui.camera - 80.) <= 12.
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('bad', [
    'one', 'frozen', 'lost', 'global', 'weak', 'height', 'unknown', 'gate', 'wall', 'glider',
    'plate', 'special', 'nearby', 'late_plate', 'bar', 'boss', 'hit', 'objective', 'stuck',
    'low', 'east', 'stall', 'off_course', 'no_turn', 'timeout', 'abort', 'wrong_pillar',
])
def test_western_route_stops_on_bad_fixes_or_danger(monkeypatch, bad):
    ui = _session(monkeypatch, bad)
    if bad == 'height':
        ui.nav_height_set(133., START)
    if bad == 'unknown':
        ui._nav_fly_plane_confirmed.clear()
    if bad == 'gate':
        ui.nav_gate_at = lambda _, p: p == guard.WEST_PAD
    if bad == 'wall':
        ui.nav_flight_clear_of_gates = lambda *a: False
    if bad == 'glider':
        ui.nav_fly_has_stamina = True
    if bad == 'abort':
        with pytest.raises(RuntimeError):
            guard.approach_guard(ui, CHILD, PILLAR)
    else:
        pillar = (245., 238., 201.) if bad == 'wrong_pillar' else PILLAR
        assert guard.approach_guard(ui, CHILD, pillar) is False
    assert 'FLY_DASH_REMAIN' not in vars(ui)
    if bad != 'no_turn':
        assert len(ui.pulses) <= 1
        ui.joystick.camera_turn.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()


def test_other_boards_language_or_existing_close_arrival_preserve_the_normal_walk(monkeypatch):
    ui = _session(monkeypatch)
    other = child_playable_spec(PARENT, 10215)
    assert guard.approach_guard(ui, other, PILLAR) is None
    ui.minimap.position = guard.STANCE
    assert guard.approach_guard(ui, CHILD, PILLAR) is None
    ui._has_nav_context = lambda: False
    assert guard.approach_guard(ui, CHILD, PILLAR) is None
    ui.minimap.position = START
    assert guard.approach_guard(ui, CHILD, PILLAR) is False
    monkeypatch.setattr(guard, 'game_lang', lambda: 'jp')
    assert guard.approach_guard(ui, CHILD, PILLAR) is None
    ui._goto_fly.assert_not_called()


@pytest.mark.parametrize('arrival', [True, False, None])
def test_approach_cannot_credit_a_pillar_or_bypass_the_parent_recheck(monkeypatch, arrival):
    ui = _session(monkeypatch)
    walk = Mock(return_value=True)
    counts = Mock(return_value=0)
    child = Mock(return_value=FAILED)
    approach = Mock(return_value=arrival)
    monkeypatch.setattr(altar, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(altar, '_walk', walk)
    monkeypatch.setattr(altar, '_count', counts)
    monkeypatch.setattr(altar, '_child', child)
    monkeypatch.setattr(guard, 'approach_guard', approach)
    assert altar.altar(ui, PARENT) == FAILED
    approach.assert_called_once_with(ui, CHILD, PILLAR)
    assert walk.call_count == 1 + int(arrival is None)
    assert counts.call_count == 1 + int(arrival is not False)
    assert child.call_count == int(arrival is not False)
    ui._mg_claim_all_rewards.assert_not_called()
