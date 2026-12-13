"""Reproduce the failed camp returns with measured positions and synthetic HUD changes."""
import time
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.chest.indicator import ChestIndicator
from tasks.explore.minigames import camp_chest, camps
from tasks.explore.minigames.data import minigame_spec
from tasks.map.keywords import WorldInteraction_23, WorldInteraction_24
from tasks.map.resource.resource import bearing
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED, SKIP

RETURNS = {
    20283: ((-86.08, 391.79), 303.2, (912, 505)),
    20313: ((63.23, 851.1), 292.8, (440, 526)),
    20291: ((286.93, 492.17), 317.5, (790, 453)),
}


def _session(monkeypatch, pid, bad=None):
    spec = minigame_spec(pid)
    reward = spec.object_world_pos(spec.objects_by_spawner(50030)[0])
    start, camera, point = RETURNS[pid]
    ui = Mock()
    ui.chest_count = 0
    ui.step = -1
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.minimap.position = spec.pos[:2] if pid == 20313 else start
    ui.nav_walk.return_value = load_walk(spec.plane)
    ui.nav_gate_at.return_value = False
    ui.nav_height_here.side_effect = lambda _: reward[2] - 4.65 if bad == 'cliff' else reward[2]
    ui.nav_riding = bad == 'riding'
    ui.mount_dash_ready.return_value = False
    ui.mount_satiety.return_value = None
    ui.is_in_main.return_value = ui._has_nav_context.return_value = True
    ui._mg_is_challenge_hud.return_value = ui.is_combo.return_value = False
    ui.is_auto_fighting.return_value = False
    ui.appear.side_effect = lambda *a, **k: bad == 'popup' and ui.step == 3
    ui.is_field_combat.side_effect = lambda: bad == 'combat' and ui.step == 3
    ui.is_mounted.side_effect = lambda: (pid == 20313 and ui.step in (0, 1)) or (bad == 'mount' and ui.step == 3)
    ui.is_flying.side_effect = lambda: bad == 'flying' and ui.step == 1
    ui.field_kibo_plates.side_effect = lambda: [1] if (bad, ui.step) in [('plate', 1), ('late_plate', 3)] else []
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad == 'rare' and ui.step == 3 else None
    ui.field_fight.return_value = 'avoid'
    ui.interact_until_gone.side_effect = lambda _, **kw: kw.get('taps') == 1 and bad != 'stays'

    def frames(**kw):
        if not kw['skip_first']:  # Ordinary _observe, including combat confirmation after a turn.
            if ui.step >= 0:
                ui.step = 4
            yield from range(2)
            return
        for i in range(3 if bad == 'one' else 4):
            ui.step = i
            if not (bad == 'frozen' and i == 3):
                ui.device.image[60:100, 150:190] = 45 * i
            yield None

    def move(plane, target, **kw):
        assert pid != 20283 and target == reward and not kw['allow_fly']
        ui.minimap.position = start
        return True

    def update(*a, **kw):
        last = ui.step == 3
        pos = ui.minimap.position
        if last and bad == 'drift':
            pos = (pos[0] + .4, pos[1])
        return SimpleNamespace(position=pos, local=not (last and bad == 'global'), similarity=.97, inlier=.56,
                               plane=100000 if last and bad == 'plane' else spec.plane,
                               camera=camera if ui.step < 2 or bad == 'delayed' else bearing(start, reward))

    def markers(_):
        if bad == 'lost' and ui.step == 3:
            return []
        disc = ChestIndicator(point if ui.step < 2 else (640, 436), 2 if bad == 'distance' else 1,
                              side='up' if bad == 'up' else '')
        return [disc] * (2 if bad == 'two' else 1)

    def rows(keyword):
        assert keyword == camps.CHEST_INTERACTIONS
        if (ui.step < 2 and bad != 'stuck') or bad in ('quiet', 'delayed'):
            return []
        last = ui.step == 3
        row = SimpleNamespace(ocr_text='开启' if last and bad == 'partial' else '开启宝箱',
                              matched_keyword=WorldInteraction_24 if last and bad == 'changed' else WorldInteraction_23,
                              center=(822, 365) if last and bad == 'shift' else (809, 365))
        return [row] * (2 if last and bad == 'ambiguous' else 1)

    ui.loop.side_effect = frames
    ui._mg_move_to.side_effect = move
    ui.minimap.update.side_effect = update
    ui.interact_rows.side_effect = rows
    monkeypatch.setattr(camps, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(camps, '_close_plate', lambda _: False)
    monkeypatch.setattr(camps, 'enemy_bars', lambda _: [1] if bad == 'bars' and ui.step == 4 else [])
    monkeypatch.setattr(camp_chest, '_close_plate', lambda _: bad == 'close' and ui.step == 3)
    monkeypatch.setattr(camp_chest, 'enemy_bars', lambda _: [1] if bad == 'bars' and ui.step == 3 else [])
    monkeypatch.setattr(camp_chest, 'chest_indicators', markers)
    return ui, spec, reward


@pytest.mark.parametrize('pid', RETURNS)
@pytest.mark.parametrize('bad', [None, 'stays', 'quiet', 'delayed', 'one', 'frozen'])
def test_1m_chest_needs_two_fresh_rows_and_confirmed_disappearance(monkeypatch, pid, bad):
    ui, spec, _ = _session(monkeypatch, pid, bad)
    assert camps.clear_camp(ui, spec) == (DONE if bad is None else FAILED)
    assert ui.chest_count == int(bad is None)
    assert ui._mg_move_to.call_count == int(pid != 20283)
    ui.field_fight.assert_not_called()
    ui.joystick.camera_turn.assert_called_once()
    angle, = ui.joystick.camera_turn.call_args.args
    assert 20. < abs(angle) <= 65. and (angle < 0) == (pid == 20313)
    retries = [c for c in ui.interact_until_gone.call_args_list if c.kwargs.get('taps') == 1]
    assert len(retries) == int(bad in (None, 'stays'))


@pytest.mark.parametrize('bad', [
    'plate', 'late_plate', 'rare', 'close', 'popup', 'combat', 'cliff', 'mount', 'flying', 'drift',
    'global', 'plane', 'lost', 'two', 'distance', 'up', 'partial', 'changed', 'ambiguous', 'shift', 'stuck',
])
def test_20283_on_the_first_quiet_read_never_leaves_the_ledge(monkeypatch, bad):
    ui, spec, _ = _session(monkeypatch, 20283, bad)
    assert camps.clear_camp(ui, spec) in (SKIP, FAILED)
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.interact_until_gone.assert_called_once_with(camps.CHEST_INTERACTIONS, wait=3., settle=.6)
    if bad in ('plate', 'cliff', 'flying', 'two', 'distance', 'up', 'stuck'):
        ui.joystick.camera_turn.assert_not_called()
    assert not ui.chest_count


def test_turned_camera_with_bars_returns_to_guarded_observation(monkeypatch):
    ui, spec, _ = _session(monkeypatch, 20283, 'bars')
    assert camps.clear_camp(ui, spec) == SKIP
    assert ui.step == 4
    ui.field_fight.assert_called_once()
    ui._mg_move_to.assert_not_called()
    assert not ui.chest_count


def test_riding_cannot_use_the_20313_yellow_background_recheck(monkeypatch):
    ui, spec, _ = _session(monkeypatch, 20313, 'riding')
    assert camps.clear_camp(ui, spec) == FAILED
    ui.joystick.camera_turn.assert_not_called()
    assert not ui.chest_count


def test_no_indicator_keeps_the_existing_camp_flow(monkeypatch):
    ui, spec, reward = _session(monkeypatch, 20283)
    monkeypatch.setattr(camp_chest, 'chest_indicators', lambda _: [])
    assert camp_chest.face_camp_chest(ui, spec, ui.minimap.position, reward, time.monotonic() + 10.) is None
    ui.joystick.camera_turn.assert_not_called()
    ui.interact_until_gone.assert_not_called()


def test_jp_skips_the_cn_chest_recheck(monkeypatch):
    ui, spec, _ = _session(monkeypatch, 20283, 'jp')
    ui._mg_move_to.side_effect = lambda *a, **k: False
    ui.field_special_kibo.side_effect = lambda: 'rare' if ui._mg_move_to.called else None
    recheck = Mock(side_effect=AssertionError('CN-only recheck'))
    monkeypatch.setattr(camp_chest, 'face_camp_chest', recheck)
    assert camps.clear_camp(ui, spec) in (SKIP, FAILED)
    recheck.assert_not_called()
