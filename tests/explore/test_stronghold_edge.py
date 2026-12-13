"""PL20094 upper encounter and the observed fall towards a separate river camp."""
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


def _session(monkeypatch, start=ARRIVAL):
    ui = Mock()
    spec = minigame_spec(20094)
    ui._mg_camp_pursuit = None
    ui.minimap.observer = None
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.appear.side_effect = lambda button, **kw: button != POPUP_CONFIRM
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_walk.side_effect = load_walk
    ui.nav_gate_at.return_value = ui.is_flying.return_value = ui.is_mounted.return_value = False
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


@pytest.mark.parametrize('pid', [20091, 20322, 20094])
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
