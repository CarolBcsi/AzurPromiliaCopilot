"""Surveyed T29 approaches and the observed falls towards separate camps."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.combat.enemy import EnemyBar
from tasks.combat.field import FIELD_ENGAGE
from tasks.explore.minigames import runner, stronghold
from tasks.explore.minigames import stronghold_edge as edge
from tasks.explore.minigames.data import minigame_spec
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED, SKIP

ARRIVAL = (677.52, 1317.87)
STEPS = ((677.52, 1317.87), (676.83, 1317.91), (677.69, 1323.82))
UNSAFE = (
    (681.79, 1327.87),  # Overlapping water and shelf
    (685.07, 1322.27),  # Lost floor
    (671.62, 1315.35),  # Edge, before dropping to the second group
    (662.01, 1311.4),   # 245.88m lower trail
    (663.55, 1316.97),  # Water
    (654.47, 1321.99),  # 0.69m from the unrelated fixed group
    (662.74, 1307.01),  # Final observation on the lower trail
    (680.25, 1313.87),  # Dry, but already 8.89m from the upper guard
)


def _session(monkeypatch, start=ARRIVAL, *, pid=20094):
    ui = Mock()
    spec = minigame_spec(pid)
    ui._mg_camp_pursuit = None
    ui.minimap.observer = None
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.appear.side_effect = lambda button, **kw: button != POPUP_CONFIRM
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = ui.is_flying.return_value = ui.is_mounted.return_value = False
    ui.nav_height_here.return_value = None
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.is_field_combat.return_value = False
    ui.is_combo.return_value = False
    ui.current = SimpleNamespace(plane=spec.plane, position=start, local=True, camera=192.4,
                                 similarity=.96, inlier=.72)

    def frames(**kw):
        for i in range(3):
            ui.device.image[120:240, 240:420] = i * 75
            yield None

    def update(image, rotation):
        if ui.minimap.observer:
            ui.minimap.observer(image, ui.current)
        return ui.current

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = update
    monkeypatch.setattr(edge, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(stronghold, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(edge, 'boss_hp_ratio', lambda _: None)
    monkeypatch.setattr(edge, 'boss_active_layer_ratio', lambda _: None)
    monkeypatch.setattr(edge, '_close_plate', lambda _: False)
    return ui, spec


@pytest.mark.parametrize('point', UNSAFE)
def test_20094_invalid_arrivals_never_get_an_input(monkeypatch, point):
    ui, spec = _session(monkeypatch, point)
    assert stronghold.clear_stronghold(ui, spec) == SKIP
    ui._mg_dismount.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


def test_20094_two_fresh_fixes_and_only_the_upper_approach(monkeypatch):
    ui, spec = _session(monkeypatch)
    assert edge.upper_arrival(ui, spec)
    lower, upper = [spec.object_world_pos(o) for o in spec.objects_by_tag('monster')]
    assert edge.upper_approach(ui, spec, ui.current, upper)
    assert not edge.upper_approach(ui, spec, ui.current, lower)
    ui.nav_flight_clear_of_gates.return_value = False
    assert not edge.upper_approach(ui, spec, ui.current, upper)
    ui.loop.side_effect = lambda **kw: range(4)
    assert not edge.upper_arrival(ui, spec)


@pytest.mark.parametrize('bad', [
    'rare', 'plate', 'large', 'wrong_plane', 'global', 'weak', 'floor', 'gate', 'lost', 'boss',
    'mounted', 'flying', 'popup', 'unknown', 'bar_lost', 'unsafe_step', 'exception', None,
])
def test_20094_active_bout_checks_every_controller_step_and_restores_hooks(monkeypatch, bad):
    ui, spec = _session(monkeypatch)
    previous = ui.minimap.observer = Mock()
    state = SimpleNamespace(now=0.)
    monkeypatch.setattr(edge, 'time', SimpleNamespace(monotonic=lambda: state.now))
    bars = [EnemyBar(760, 120, 110, 6)]
    allowed = []

    def fight(**kw):
        assert kw == dict(provoke=False, timeout=FIELD_ENGAGE-1., shiny_action='abort')
        assert ui._mg_camp_pursuit is not None
        ui.current.position = STEPS[1]
        assert not runner.WorldMinigames.field_far_walk(ui, bars)
        allowed.append('ordinary')
        if bad == 'rare':
            ui.field_special_kibo.return_value = ('special',)
        elif bad == 'plate':
            ui.field_kibo_plates.return_value = [object()]
        elif bad == 'large':
            monkeypatch.setattr(edge, '_close_plate', lambda _: True)
        elif bad == 'wrong_plane':
            ui.current.plane = 100000
        elif bad == 'global':
            ui.current.local = False
        elif bad == 'weak':
            ui.current.inlier = .3
        elif bad == 'floor':
            ui.current.position = UNSAFE[2]
        elif bad == 'lost':
            ui.current.position = None
        elif bad == 'gate':
            ui.nav_gate_at.return_value = True
        elif bad == 'boss':
            monkeypatch.setattr(edge, 'boss_active_layer_ratio', lambda _: .8)
        elif bad == 'mounted':
            ui.is_mounted.return_value = True
        elif bad == 'flying':
            ui.is_flying.return_value = True
        elif bad == 'popup':
            ui.appear.side_effect = lambda button: button == POPUP_CONFIRM
        elif bad == 'unknown':
            ui.device.image = None
        elif bad == 'bar_lost':
            assert runner.WorldMinigames.field_far_walk(ui, [])
            state.now = 2.6
            bars.clear()
        elif bad == 'unsafe_step':
            bars[:] = [EnemyBar(620, 150, 40, 2)]
            ui.current.camera = 183.
        elif bad == 'exception':
            raise RuntimeError('interrupted')
        assert not runner.WorldMinigames.field_far_walk(ui, bars)
        allowed.append('second')
        return 'win'

    # A concrete WorldMinigames instance is required by the super() in
    # field_far_walk. Keep all device methods mocked.
    ui.__class__ = runner.WorldMinigames
    ui.field_fight.side_effect = fight
    if bad == 'exception':
        with pytest.raises(RuntimeError):
            edge.guard_bout(ui, spec, 24.)
    else:
        result = edge.guard_bout(ui, spec, 24.)
        assert result == ('win' if bad is None else 'avoid' if bad in ('rare', 'plate', 'large') else FAILED)
    assert allowed == (['ordinary', 'second'] if bad is None else ['ordinary'])
    assert ui.minimap.observer is previous and ui._mg_camp_pursuit is None
    assert previous.called
    ui.joystick_hold.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pid', [20090, 20322, 20094])
def test_other_groups_and_jp_keep_the_original_budget(monkeypatch, pid):
    ui, _ = _session(monkeypatch)
    if pid == 20094:
        monkeypatch.setattr(edge, 'game_lang', lambda: 'jp')
    spec = minigame_spec(pid)
    ui.field_fight.return_value = 'timeout'
    assert edge.guard_bout(ui, spec, timeout=24.) == 'timeout'
    ui.field_fight.assert_called_once_with(provoke=False, timeout=24., shiny_action='abort')
    assert edge.upper_approach(ui, spec, ui.current, (0., 0., 0.))
    ui.minimap.update.assert_not_called()


@pytest.mark.parametrize('pid,entry,late', [
    (20091, (652.03, 1082.42), (675.98, 1058.35)),  # 9.52m from group 6030
    (20091, (656., 1083.21), (683.49, 1063.2)),  # 3.05m from 6030 at 1/3
    (20091, (654.31, 1083.3), (686.77, 1073.17)),
    (20091, (653.5, 1084.28), (635.69, 1067.11)),  # 285.23m roof
    (20093, (885.8, 1117.25), (897.31, 1124.87)),  # fell to 186.56m
    (20093, (884.11, 1121.48), (900.73, 1128.86)),
    (20093, (888.42, 1119.73), (882.54, 1147.08)),
    (20093, (884.11, 1121.48), (883.24, 1145.52)),  # final off-mesh fix
])
def test_20091_and_20093_stop_before_foreign_groups_and_loss_of_floor(monkeypatch, pid, entry, late):
    ui, spec = _session(monkeypatch, entry, pid=pid)
    assert edge.upper_arrival(ui, spec)
    ui.device.has_cached_screenshot.return_value = True
    ui.is_combo.return_value = True

    def fight(**kw):
        ui.current.position = late
        ui._mg_camp_pursuit.hold(ui, [EnemyBar(660, 200, 80, 5)])
        pytest.fail('A displaced combo must not continue the encounter')

    ui.field_fight.side_effect = fight
    assert edge.guard_bout(ui, spec, 24.) == FAILED
    ui.field_fight.assert_called_once_with(provoke=False, timeout=24., shiny_action='abort')
    assert ui.minimap.observer is None and ui._mg_camp_pursuit is None
    assert stronghold.clear_stronghold(ui, spec) == SKIP
    ui._mg_dismount.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()


def test_20093_upper_group_only_and_no_grid_jump_to_the_lower_coordinate(monkeypatch):
    ui, spec = _session(monkeypatch, (885.8, 1117.25), pid=20093)
    lower, upper = [spec.object_world_pos(o) for o in spec.objects_by_tag('monster')]
    assert edge.upper_approach(ui, spec, ui.current, upper)
    assert not edge.upper_approach(ui, spec, ui.current, lower)
    assert edge.guard_destination(spec, upper) == (upper, 3.)
    assert edge.guard_destination(spec, lower) == (lower, 3.)
    ui.device.has_cached_screenshot.return_value = False
    ui.field_fight.return_value = 'none'
    assert edge.guard_bout(ui, spec, 24.) == 'none'
    ui.field_fight.assert_called_once_with(provoke=False, timeout=FIELD_ENGAGE - 1., shiny_action='abort')


@pytest.mark.parametrize('start', [(652.03, 1082.42), (653.5, 1084.28), (656.74, 1080.79), (657.686, 1080.645)])
def test_20091_west_stand_uses_the_actual_approach_and_preserves_spawn(monkeypatch, start):
    ui, spec = _session(monkeypatch, start, pid=20091)
    guards = [spec.object_world_pos(o) for o in spec.objects_by_tag('monster')]
    ui.nav_height_here.return_value = edge._floor(ui.nav_walk(spec.plane).mesh, start)
    for guard in guards[:2]:
        assert edge.guard_destination(spec, guard) == (guard, 3.)
        assert edge.upper_approach(ui, spec, ui.current, guard)
    west = guards[-1]
    target, radius = edge.guard_destination(spec, west)
    assert west[:2] == (635.69, 1067.11) and target == edge.WEST_STAND
    assert math.dist(target[:2], west[:2]) + radius < 3.
    assert edge._floor(ui.nav_walk(spec.plane).mesh, target[:2]) == pytest.approx(target[2], abs=.05)
    assert edge.upper_approach(ui, spec, ui.current, west)
    assert not edge.upper_approach(ui, spec, ui.current, target)
    ui.nav_height_here.return_value += 4.
    assert not edge.upper_approach(ui, spec, ui.current, west)
    monkeypatch.setattr(edge, 'game_lang', lambda: 'jp')
    assert edge.guard_destination(spec, west) == (west, 3.)


@pytest.mark.parametrize('bad', ['blocked', 'gap', 'gate', 'stale', 'plate', 'special', 'different_guard'])
def test_20091_no_shortcut_across_an_unverified_west_leg(monkeypatch, bad):
    ui, spec = _session(monkeypatch, (652.77, 1082.53), pid=20091)
    west = spec.object_world_pos(spec.objects_by_tag('monster')[-1])
    assert edge.upper_approach(ui, spec, ui.current, west)
    if bad == 'blocked':
        ui.nav_flight_clear_of_gates.side_effect = lambda _, a, b: b[0] > 643.
    if bad == 'gap':
        floor = edge._floor
        monkeypatch.setattr(edge, '_floor', lambda m, p: None if 642. < p[0] < 643. else floor(m, p))
    if bad == 'gate':
        ui.nav_gate_at.side_effect = lambda plane, p: p == edge.WEST_STAND[:2]
    if bad == 'stale':
        ui.current.local = False
    if bad == 'plate':
        ui.field_kibo_plates.return_value = [1]
    if bad == 'special':
        ui.field_special_kibo.return_value = ('rare',)
    if bad == 'different_guard':
        west = (*west[:2], 285.23)
    assert not edge.upper_approach(ui, spec, ui.current, west)
    ui._mg_move_to.assert_not_called()


def test_20091_uses_the_west_stand_only_for_the_original_west_guard(monkeypatch):
    ui, spec = _session(monkeypatch, (639., 1069.2), pid=20091)
    # The site's checks for when the squad can take its Lv.60 迅狼 (_team_short skips it until then)
    monkeypatch.setattr(stronghold, '_team_short', lambda *a: '')
    monkeypatch.setattr(stronghold, 'progress', lambda *args: (1, 0))
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: [])
    ui._mg_move_to.return_value = False
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui._mg_move_to.assert_called_once_with(101000, edge.WEST_STAND, threshold=.4, allow_fly=False, timeout=20.)
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


def test_20091_far_pack_beyond_the_room_holds_instead_of_stopping(monkeypatch):
    # 12-16 16:32:51: the Lv.60 pack was going down when its bars read far, 10 m out from the spawns, and the
    # encounter was stopped. On the upper floor the hold stands still: no step after the pack, no stop.
    ui, spec = _session(monkeypatch, (654.31, 1083.3), pid=20091)
    assert edge.upper_arrival(ui, spec)
    ui.device.has_cached_screenshot.return_value = True
    ui.is_combo.return_value = True
    held = []

    def fight(**kw):
        ui.current.position = (652., 1089.5)
        held.append(ui._mg_camp_pursuit.hold(ui, [EnemyBar(857, 236, 56, 2)]))
        return 'timeout'

    ui.field_fight.side_effect = fight
    assert edge.guard_bout(ui, spec, 24.) == 'timeout'
    assert held == [True]
    ui.joystick_hold.assert_not_called()
    ui.control_release.assert_called()
