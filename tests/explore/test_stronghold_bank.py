"""Verify the high island and the dry bank without assuming either group is cleared."""
import math
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.combat.enemy import EnemyBar
from tasks.explore.minigames import stronghold
from tasks.explore.minigames import stronghold_bank as bank
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_stronghold import _scene

SHORE = (-73.43, 559.01)


def _session(monkeypatch, pid):
    ui, spec, fix, _ = _scene(monkeypatch, pid)
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_auto_fighting.return_value = False
    ui._mg_is_challenge_hud.return_value = False
    ui._has_nav_context.return_value = True
    ui.interact_rows.return_value = []
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.appear.side_effect = lambda *a, **k: False
    ui._mg_move_to.side_effect = AssertionError('no walking towards an off-mesh group')
    ui.camera_set.return_value = True
    ui.nav_height_here.return_value = 266.84 if pid == 11025 else 159.96
    fix.position = SHORE if pid == 11025 else bank.ISLAND
    fix.camera = 0. if pid == 11025 else 119.
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.tick = 0

    def frames(**kw):
        for i in range(2 if kw.get('skip_first') is False and kw.get('timeout') != 220. else 7):
            ui.tick += 1
            ui.device.image[120:240, 240:420] = 50 + 140 * (ui.tick % 2)
            yield i

    def pulse(device, heading, duration):
        assert 160 <= duration <= 850
        x, z = fix.position
        angle = math.radians(heading + fix.camera + bank.GotoController.CONE_OFFSET)
        stride = 1.3 * duration / 1000.
        fix.position = x + stride * math.sin(angle), z + stride * math.cos(angle)

    ui.loop.side_effect = frames
    monkeypatch.setattr(bank, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(stronghold, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(stronghold, 'progress', lambda *a: (0, 0))
    monkeypatch.setattr(bank, 'walk_pulse', Mock(side_effect=pulse))
    return ui, spec, fix


@pytest.mark.parametrize('bad', ['jp', 'unsafe', 'hazard', 'other', 'obstacle', None])
def test_11024_approaches_the_upper_island_without_moving_the_nest_or_key(monkeypatch, bad):
    spec = minigame_spec(11024 if bad != 'other' else 11025)
    old = spec.to_route_target()
    if bad == 'jp':
        monkeypatch.setattr(bank, 'game_lang', lambda: 'jp')
        monkeypatch.setattr(stronghold, 'game_lang', lambda: 'jp')
    if bad == 'unsafe':
        monkeypatch.setattr(bank, '_clear_pad', lambda *a: False)
    if bad == 'hazard':
        monkeypatch.setattr(bank, 'select_targets', lambda *a, **k: [SimpleNamespace(position=(390., -131.))])
    if bad == 'obstacle':
        monkeypatch.setattr(stronghold, '_other_interactions', lambda *a: [((391., -130.), 1.3)])
    target = stronghold.stronghold_route_target(old)
    assert target.key == old.key
    if bad:
        assert target is old
        return
    assert target.position == bank.ISLAND and target.height == pytest.approx(159.96, abs=.05)
    assert stronghold.stronghold_route_target(target) is target
    mesh = load_walk(spec.plane).mesh
    assert bank._surface(mesh, 11024, (384.61, -149.98)) is None
    nest = spec.object_world_pos(spec.objects_by_spawner(6040909)[0])
    assert math.dist((384.61, -149.98), nest[:2]) > 28.
    assert math.dist(target.position, nest[:2]) > 14.


@pytest.mark.parametrize('case', ['unmarked', 'active', 'old', 'unknown', 'frozen', 'lost'])
def test_11024_reentry_only_requests_a_new_observation(monkeypatch, case):
    ui, spec, fix = _session(monkeypatch, 11024)
    target = spec.object_world_pos(spec.objects_by_spawner(6040909)[0])
    if case == 'old':
        fix.position = (384.61, -149.98)
    if case == 'unknown':
        ui.nav_height_here.return_value = None
    if case == 'frozen':
        ui.loop.side_effect = lambda **kw: range(5)
    if case == 'lost':
        fix.local = False
    if case != 'active':
        monkeypatch.setattr(stronghold, 'progress', lambda *a: None)
    assert stronghold._reenter(ui, spec, target) == (case in ('unmarked', 'active'))
    assert bool(bank.walk_pulse.call_count) == (case == 'unmarked')
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pid', [11024, 11025])
@pytest.mark.parametrize('bad', [
    'cave', 'untracked', 'stale', 'wrong_plane', 'wrong_group', 'stuck', 'drift', 'no_goal', 'progress', 'egg',
    'combat', 'bar', 'ordinary', 'special', 'close', 'locked', 'flight', 'gate', 'stale_landing', 'boss',
    'timeout', 'failed_turn', None,
])
def test_upper_guard_only_uses_the_verified_walk_without_engaging_or_claiming(monkeypatch, pid, bad):
    ui, spec, fix = _session(monkeypatch, pid)
    guard = spec.object_world_pos(spec.objects_by_tag('monster')[0 if bad == 'wrong_group' else 1])
    if bad == 'cave':
        ui.nav_height_here.return_value = 101.17
    if bad == 'untracked':
        ui.nav_height_here.return_value = None
    if bad == 'stale':
        fix.local = False
    if bad == 'wrong_plane':
        fix.plane = 101000
    if bad == 'stuck':
        bank.walk_pulse.side_effect = lambda *a: None
    if bad == 'drift':
        bank.walk_pulse.side_effect = lambda *a: setattr(fix, 'position', (fix.position[0] + 2.5, fix.position[1]))
    if bad in ('no_goal', 'progress'):
        monkeypatch.setattr(stronghold, 'progress', lambda *a: None if bad == 'no_goal' else (1, 0))
    if bad == 'egg':
        ui.interact_rows.return_value = [object()]
    if bad == 'bar':
        monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: [1])
    if bad == 'combat':
        ui.is_combo.return_value = True
    if bad == 'ordinary':
        ui.field_kibo_plates.return_value = [object()]
    if bad == 'special':
        ui.field_special_kibo.return_value = (1, 2)
    if bad == 'close':
        monkeypatch.setattr(bank, '_close_plate', lambda _: True)
    if bad == 'locked':
        ui.appear.side_effect = lambda *a, **kw: True
    if bad == 'flight':
        ui.is_flying.return_value = True
    if bad == 'gate':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'stale_landing':
        fix.position = (-69.38, 553.99) if pid == 11025 else (384.61, -149.98)
    if bad == 'boss':
        monkeypatch.setattr(bank, 'boss_hp_ratio', lambda _: .7)
    if bad == 'failed_turn':
        ui.camera_set.return_value = False
    deadline = 0. if bad == 'timeout' else time.monotonic() + 40.
    result = bank.observe_upper_guard(ui, spec, fix.position, guard, (0, 0), deadline)
    assert result == ('watch' if bad is None else SKIP if bad in ('ordinary', 'special', 'close') else FAILED)
    if bad not in ('drift', 'stuck', 'failed_turn', None):
        bank.walk_pulse.assert_not_called()
    if bad is None:
        assert math.dist(fix.position, bank.LOOKOUT[pid]) <= .85
        assert 1 <= bank.walk_pulse.call_count <= 5
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('pid', [11024, 11025])
def test_empty_upper_bank_does_not_send_the_player_after_the_lower_group(monkeypatch, pid):
    ui, spec, _ = _session(monkeypatch, pid)
    monkeypatch.setattr(stronghold, '_claim', Mock(side_effect=AssertionError))
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    assert bank.walk_pulse.called and ui.camera_set.call_count == 1
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', [
    'one', 'frozen', 'replay', 'shift', 'camera', 'stale', 'cave', 'wild', 'special', 'close', 'bar',
    'combo', 'auto', 'lost', 'progress', 'egg', 'gate', 'popup', 'flight', 'boss', 'timeout', None,
])
def test_11024_impact_requires_two_more_fresh_quiet_views_before_a_step(monkeypatch, bad):
    ui, spec, fix = _session(monkeypatch, 11024)
    guard = spec.object_world_pos(spec.objects_by_tag('monster')[1])
    start = (390.97, -130.30)
    fix.position, fix.camera = start, 225.7
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(bank, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    pulses = []
    move = bank.walk_pulse.side_effect

    def pulse(*args):
        pulses.append(ui.tick)
        move(*args)

    def frames(**kw):
        for _ in range(2):
            ui.tick += 1
            image = ui.device.image
            image[120:240, 240:420] = ui.tick * 40 % 255
            if ui.tick == 1:
                fix.position, fix.camera = (391.66, -130.52), 223.6
            if ui.tick == 2:
                fix.position, fix.camera = (391.81, -130.65), 225.2
            if ui.tick in (3, 4):
                bank.walk_pulse.assert_not_called()
                ui.camera_set.assert_not_called()
                fix.position = (391.79, -130.62)
                if bad == 'frozen':
                    image[120:240, 240:420] = 170
                if bad == 'replay' and ui.tick == 3:
                    image[120:240, 240:420] = 80
                if bad == 'shift':
                    fix.position = (392.45, -130.65)
                if bad == 'camera':
                    fix.camera = 246.
            if ui.tick == 4:
                if bad == 'one':
                    return
                if bad == 'stale':
                    fix.local = False
                if bad == 'cave':
                    ui.nav_height_here.return_value = 138.
                if bad == 'wild':
                    ui.field_kibo_plates.return_value = [object()]
                if bad == 'special':
                    ui.field_special_kibo.return_value = 'special'
                if bad == 'close':
                    monkeypatch.setattr(bank, '_close_plate', lambda _: True)
                if bad == 'bar':
                    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: [EnemyBar(1046, 17, 94, 5)])
                if bad == 'combo':
                    ui.is_combo.return_value = True
                if bad == 'auto':
                    ui.is_auto_fighting.return_value = True
                if bad in ('lost', 'progress'):
                    monkeypatch.setattr(stronghold, 'progress', lambda *a: None if bad == 'lost' else (1, 0))
                if bad == 'egg':
                    ui.interact_rows.return_value = [1]
                if bad == 'gate':
                    ui.nav_flight_clear_of_gates.return_value = False
                if bad == 'popup':
                    ui.appear.side_effect = lambda *a, **k: True
                if bad == 'flight':
                    ui.is_flying.return_value = True
                if bad == 'boss':
                    monkeypatch.setattr(bank, 'boss_hp_ratio', lambda _: .8)
                if bad == 'timeout':
                    clock.now = 40.
            yield

    ui.loop.side_effect = frames
    bank.walk_pulse.side_effect = pulse
    result = bank.observe_upper_guard(ui, spec, start, guard, (0, 0), 30.)
    assert result == ('watch' if bad is None else SKIP if bad in ('wild', 'special', 'close') else FAILED)
    if bad is None:
        assert pulses[0] == 4 and len(pulses) <= 5
        assert math.dist(fix.position, bank.LOOKOUT[11024]) <= .85
    else:
        bank.walk_pulse.assert_not_called()
        ui.camera_set.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', ['reentry', 'far', 'other_bank', 'water', 'detour', 'gate', 'hole'])
def test_11024_displacement_never_reanchors_at_an_unverified_position(monkeypatch, bad):
    ui, spec, fix = _session(monkeypatch, 11024)
    start = (390.97, -130.30)
    fix.position, fix.camera = (391.81, -130.65), 225.2
    if bad == 'far':
        start = (390., -131.2)
    if bad == 'other_bank':
        start, fix.position = (391., -130.), (391., -129.)
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: 391.2 <= p[0] <= 391.5
    walk = ui.nav_walk(spec.plane)
    if bad == 'water':
        line = walk.line
        monkeypatch.setattr(walk, 'line', lambda a, b: SimpleNamespace(water=True) if a == start
                            and b == fix.position else line(a, b))
    if bad == 'detour':
        route = walk.mesh.route
        monkeypatch.setattr(walk.mesh, 'route', lambda a, b, **kw: SimpleNamespace(status='mesh', points=[a, b])
                            if a == start and b == fix.position else route(a, b, **kw))
    if bad == 'hole':
        floor = bank._surface
        monkeypatch.setattr(bank, '_surface', lambda mesh, pid, p: None if 391.2 <= p[0] <= 391.5
                            and p[1] < -130.3 else floor(mesh, pid, p))
    assert bank._approach(ui, spec, start, None if bad == 'reentry' else (0, 0), time.monotonic() + 30.) == FAILED
    assert ui.loop.call_count == 1
    bank.walk_pulse.assert_not_called()
    ui.camera_set.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


FAR = EnemyBar(423, 146, 83, 2)
CLOSE = EnemyBar(611, 266, 61, 5)
FIRST_STEP = (-73.44, 558.31)


def _upper_frames(ui, fix, monkeypatch, states, bad=None):
    ui.seen = 'far'
    ui.is_combo.side_effect = lambda: ui.seen in ('active', 'combo', 'active_far', 'mixed')
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: {
        'active': [CLOSE], 'close': [CLOSE], 'far': [FAR], 'active_far': [FAR], 'mixed': [FAR, CLOSE],
    }.get(ui.seen, []))

    def frames(**kw):
        for i, ui.seen in enumerate(states):
            ui.device.image[120:240, 240:420] = 50 if bad == 'frozen' else 140 * (i % 2)
            if i:
                if bad == 'drift':
                    fix.position = (-72.45, 558.16)
                if bad == 'plate':
                    ui.field_kibo_plates.return_value = [object()]
                if bad == 'special':
                    ui.field_special_kibo.return_value = 'special'
                if bad == 'close_plate':
                    monkeypatch.setattr(bank, '_close_plate', lambda _: True)
                if bad == 'lost':
                    fix.local = False
                if bad == 'lost_timer':
                    monkeypatch.setattr(stronghold, 'progress', lambda *a: None)
                if bad == 'egg':
                    ui.interact_rows.return_value = [object()]
                if bad == 'after':
                    monkeypatch.setattr(stronghold, 'progress', lambda *a: (1, 0))
                if bad == 'cave':
                    ui.nav_height_here.return_value = 101.
                if bad == 'gate':
                    ui.nav_flight_clear_of_gates.return_value = False
                if bad == 'boss':
                    monkeypatch.setattr(bank, 'boss_hp_ratio', lambda _: .5)
            yield None

    ui.loop.side_effect = frames


@pytest.mark.parametrize('bad', [
    None, 'short', 'frozen', 'drift', 'plate', 'special', 'close_plate', 'lost', 'lost_timer', 'egg', 'after',
    'cave', 'gate', 'boss', 'combat', 'two', 'thick', 'lower', 'auto', 'persists',
])
def test_11024_overhead_bar_interrupts_the_quiet_pair_and_never_grants_a_step(monkeypatch, bad):
    ui, spec, fix = _session(monkeypatch, 11024)
    fix.position = (390.19, -131.14)
    fix.camera = 247.4
    states = ['quiet', 'bird', 'quiet', 'bird' if bad == 'persists' else 'quiet']
    if bad == 'short':
        states.pop()
    _upper_frames(ui, fix, monkeypatch, states, bad)
    bar = EnemyBar(785, 146 if bad == 'lower' else 26, 137, 5 if bad == 'thick' else 3)
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: [bar] * (2 if bad == 'two' else 1)
                        if ui.seen == 'bird' else [])
    ui.is_field_combat.side_effect = lambda: bad == 'combat' and ui.seen == 'bird'
    ui.is_auto_fighting.side_effect = lambda: bad == 'auto' and ui.seen == 'bird'
    result = bank._view(ui, spec, load_walk(spec.plane), (0, 0))
    if bad:
        assert result in (FAILED, SKIP)
    else:
        assert result == (fix, (0, 0))
    bank.walk_pulse.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    'frozen', 'drift', 'plate', 'special', 'close_plate', 'lost', 'lost_timer', 'egg', 'after', 'cave', 'gate',
    'boss', 'timeout', 'wrong_bank', None,
])
def test_11025_contact_needs_two_fresh_active_views_of_the_upper_group(monkeypatch, bad):
    ui, spec, fix = _session(monkeypatch, 11025)
    fix.position = (-69.38, 553.99) if bad == 'wrong_bank' else FIRST_STEP
    _upper_frames(ui, fix, monkeypatch, ['far', 'active', 'active'], bad)
    deadline = 0. if bad == 'timeout' else time.monotonic() + 30.
    result = bank.upper_contact(ui, spec, fix.position, (0, 0), deadline)
    assert result == ('engaged' if bad is None else SKIP if bad in ('special', 'close_plate', 'plate') else FAILED)
    bank.walk_pulse.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.camera_set.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('states, outcome', [
    (['quiet', 'far', 'quiet'], FAILED), (['far', 'far', 'far'], FAILED),
    (['combo', 'combo'], FAILED), (['active_far', 'active_far'], FAILED),
    (['mixed', 'mixed'], FAILED), (['close', 'close'], FAILED),
    (['active', 'quiet'], FAILED), (['far', 'active', 'active'], 'watch'),
    (['quiet', 'far', 'quiet', 'quiet'], 'quiet'),
])
def test_11025_single_distant_bar_does_not_authorise_a_pursuit_or_a_step(monkeypatch, states, outcome):
    ui, spec, fix = _session(monkeypatch, 11025)
    fix.position = FIRST_STEP
    _upper_frames(ui, fix, monkeypatch, states)
    result = bank._view(ui, spec, load_walk(spec.plane), (0, 0))
    if outcome == 'quiet':
        assert result == (fix, (0, 0))
    else:
        assert result == outcome
    bank.walk_pulse.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('initial,active', [(True, False), (False, False), (True, True), (False, True)])
def test_11025_check_initial_and_returning_contacts_in_the_normal_loop(monkeypatch, initial, active):
    ui, spec, fix = _session(monkeypatch, 11025)
    fix.position = FIRST_STEP
    ui.seen = 'far' if initial else 'quiet'
    ui.is_combo.side_effect = lambda: ui.seen == 'active'
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: {
        'active': [CLOSE], 'far': [FAR], 'quiet': [],
    }[ui.seen])

    def frames(**kw):
        if kw.get('timeout') == 220.:
            for i in range(5):
                if i == 2:
                    ui.seen = 'far'
                yield None
            return
        ui.seen = 'active' if active else 'far'
        for i in range(2):
            ui.device.image[120:240, 240:420] = i * 75
            yield None

    ui.loop.side_effect = frames
    ui.field_fight.return_value = 'avoid'
    monkeypatch.setattr(stronghold, '_claim', Mock(side_effect=AssertionError))
    result = stronghold.clear_stronghold(ui, spec)
    # 12-16 18:20:36: the group's bird attacked on the bank and the old recheck refused the fight. A visible group
    # is fought in the normal bout, its protections ('avoid' here) still end the visit
    assert result == SKIP
    # 12-20 04:45: with the combo on screen the bout from the bank takes the engaged budget
    ui.field_fight.assert_called_once_with(provoke=False, timeout=24. if active else 7., shiny_action='abort')
    ui.device.click.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'cleared', 'brief', 'alone', 'frozen', 'lost_lock', 'smaller', 'thicker', 'lower', 'offscreen',
    'combo', 'auto', 'other_bar', 'shift', 'camera', 'stale', 'hurt', 'plate', 'wild', 'special', 'gate', 'progress',
])
def test_11024_locked_overhead_bar_returns_to_observation_only(monkeypatch, bad):
    ui, spec, fix = _session(monkeypatch, 11024)
    fix.position, fix.camera = (390.99, -130.50), 326.9
    guard = spec.object_world_pos(spec.objects_by_tag('monster')[1])
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.is_field_locked_on.return_value = True
    bar = EnemyBar(1140 if bad == 'offscreen' else 809, 115 if bad == 'lower' else 70, 91,
                   {'smaller': 3, 'thicker': 5}.get(bad, 4))
    ui.bars = []
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: ui.bars)

    def frames(**kw):
        for i in range(4 if bad == 'cleared' else 3):
            if i == 2 and bad == 'alone':
                return
            ui.device.image[120:240, 240:420] = 50 if bad == 'frozen' else 140 * (i % 2)
            if i == 1:
                ui.bars = [bar]
            if i == 2:
                if bad in ('cleared', 'brief'):
                    ui.bars = []
                if bad == 'lost_lock':
                    ui.is_field_locked_on.return_value = False
                if bad == 'combo':
                    ui.is_combo.return_value = True
                if bad == 'auto':
                    ui.is_auto_fighting.return_value = True
                if bad == 'other_bar':
                    ui.bars.append(FAR)
                if bad == 'shift':
                    fix.position = (390.99, -129.8)
                if bad == 'camera':
                    fix.camera = 347.
                if bad == 'stale':
                    fix.local = False
                if bad == 'hurt':
                    ui.hp_ratio.return_value = .95
                if bad == 'plate':
                    monkeypatch.setattr(bank, '_close_plate', lambda _: True)
                if bad == 'wild':
                    ui.field_kibo_plates.return_value = [1]
                if bad == 'special':
                    ui.field_special_kibo.return_value = 'special'
                if bad == 'gate':
                    ui.nav_gate_at.return_value = True
                if bad == 'progress':
                    monkeypatch.setattr(stronghold, 'progress', lambda *a: (1, 0))
            yield

    ui.loop.side_effect = frames
    result = bank.observe_upper_guard(ui, spec, fix.position, guard, (0, 0), time.monotonic() + 30.)
    if bad in (None, 'cleared'):
        assert result == 'watch'
    else:
        assert result == (SKIP if bad in ('plate', 'wild', 'special') else FAILED)
    ui.camera_set.assert_not_called()
    bank.walk_pulse.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'locked', 'first', 'short', 'frozen', 'twice', 'other', 'counter', 'tick', 'groups', 'title', 'treasure',
    'egg', 'drift', 'camera', 'weak', 'hp', 'gate', 'wild', 'special', 'near', 'new_bar', 'combo', 'after', 'contact',
])
def test_11025_discard_one_damaged_slash_only_before_a_new_complete_pair(monkeypatch, bad):
    progress = stronghold.progress
    ui, spec, fix = _session(monkeypatch, 11025)
    fix.position, fix.camera = (-73.52, 558.23), 358.7
    ui.device.image[254:273, 35:53] = 0
    ui.is_field_locked_on.return_value = bad == 'locked'
    ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = 1.
    ui.labels = [stronghold.MG_SUBMAP_CHALLENGE_CHECK, stronghold.MG_STRONGHOLD_TREASURE]
    ui.appear.side_effect = lambda button, **kw: button in ui.labels
    monkeypatch.setattr(stronghold, 'progress', progress)
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', lambda _: ui.groups)
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_TREASURE, 'ocr_single_line', lambda _: ui.chest)
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: [FAR] if bad == 'new_bar' and ui.tick == 3 else [])

    def frames(**kw):
        for i in range(3 if bad == 'short' else 4):
            ui.tick = i
            ui.groups, ui.chest = '012', '0/1'
            ui.device.image[120:240, 240:420] = 50 if bad == 'frozen' else 140 * (i % 2)
            if i == 1 or (not i and bad == 'first') or (i == 3 and bad == 'twice'):
                ui.chest = {'other': '161', 'counter': '1/1'}.get(bad, '061')
                if bad == 'tick':
                    ui.device.image[282:301, 35:53] = (12, 168, 96)
                if bad == 'groups':
                    ui.groups = '112'
                if bad == 'title':
                    ui.labels = ui.labels[1:]
                if bad == 'treasure':
                    ui.labels = ui.labels[:1]
            if i == 3:
                if bad == 'egg':
                    ui.interact_rows.return_value = [1]
                if bad == 'drift':
                    fix.position = (-72.78, 558.2)
                if bad == 'camera':
                    fix.camera = 12.
                if bad == 'weak':
                    fix.inlier = .3
                if bad == 'hp':
                    ui.hp_ratio.return_value = .8
                if bad == 'gate':
                    ui.nav_gate_at.return_value = True
                if bad == 'wild':
                    ui.field_kibo_plates.return_value = [1]
                if bad == 'special':
                    ui.field_special_kibo.return_value = 'special'
                if bad == 'near':
                    monkeypatch.setattr(bank, '_close_plate', lambda _: True)
                if bad == 'combo':
                    ui.is_combo.return_value = True
                if bad == 'after':
                    ui.groups = '112'
            yield

    ui.loop.side_effect = frames
    result = bank._view(ui, spec, load_walk(spec.plane), (0, 0), contact=fix.position if bad == 'contact' else None)
    if bad in (None, 'locked'):
        assert ui.tick == 3 and result == ('watch' if bad else (fix, (0, 0)))
    else:
        assert result == (SKIP if bad in ('near', 'wild', 'special') else FAILED)
    bank.walk_pulse.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()
