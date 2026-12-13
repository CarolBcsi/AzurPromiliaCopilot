"""Reproduce the two T23 return clusters without changing the configured team."""
import math
from types import SimpleNamespace
from unittest.mock import Mock, call

import numpy as np
import pytest

from tasks.combat.controller import detect_attack_telegraph
from tasks.explore.minigames import scarecrow, scarecrow_pace
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_minigame_scarecrow import _scene


def _session(monkeypatch, pid):
    spec = minigame_spec(pid)
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    radius = min(math.dist(spec.object_world_pos(o)[:2], anchor[:2])
                 for o in spec.objects if o.expand_id == 23110) / 4.
    monkeypatch.setattr(scarecrow_pace, 'game_lang', lambda: 'cn')
    pace = scarecrow_pace.GuardPace(spec, anchor, radius)
    ui = SimpleNamespace(is_combo=lambda: True, is_hp_bar=lambda: True, hp_ratio=lambda: .81,
                         control_detect_telegraph=lambda: 'none')

    def fix(distance):
        return SimpleNamespace(position=(anchor[0], anchor[1] + distance), plane=spec.plane, local=True,
                               similarity=.952, inlier=.72, camera=10.)

    return ui, pace, fix


@pytest.mark.parametrize('pid,actions,before,after,when,limited', [
    (20396, [(17.811, 'ultimate')], 2.5, 3.2, 18.255, True),
    (20396, [(24.025, 'skill'), (24.64, 'followup')], 1.6, 1.6, 25.302, True),
    (20355, [(52.582, 'attack')], 3.8, 3.8, 53.645, True),
    (20355, [(74.1, 'attack')], 3.8, 4., 75.233, True),
    (20396, [(17.811, 'ultimate')], 3.2, 2.5, 18.255, False),
    (20396, [(17.811, 'ultimate')], 2.5, 3.2, 19.155, False),
    (20396, [(24.025, 'skill'), (24.64, 'followup')], 1.6, .9, 25.302, False),
    (20355, [(52.582, 'attack')], 3.8, 3.8, 53.111, False),
    (20355, [(52.582, 'attack')], 3.8, 4.3, 53.645, False),
    (20355, [(52.582, 'attack')], 3.9, 3.2, 53.645, False),
    (20355, [(24.025, 'skill'), (24.64, 'followup')], 1.6, 1.6, 25.8, False),
    (20351, [(17.811, 'ultimate')], 2.5, 3.2, 18.255, False),
])
def test_short_only_after_the_observed_sequences(monkeypatch, pid, actions, before, after, when, limited):
    ui, pace, fix = _session(monkeypatch, pid)
    for t, action in actions:
        pace.record(t, action)
    assert pace.limit(ui, (actions[-1][0], fix(before).position), when, fix(after), [1]) == limited
    if limited:
        pace.record(when, 'attack')
        assert not pace.limit(ui, (when, fix(3.8).position), when+1., fix(3.9), [1])
        pace.record(when+1., 'ultimate')
        assert not pace.limit(ui, (when+1., fix(2.5).position), when+1.6, fix(3.2), [1])


@pytest.mark.parametrize('bad', [
    'red', 'gold', 'low', 'no_hp', 'quiet', 'no_bar', 'interrupted', 'old', 'global', 'weak', 'plane',
    'rotation', 'different_frame', 'jp',
])
def test_pacing_never_replaces_defensive_responses_or_a_configured_rotation(monkeypatch, bad):
    ui, pace, fix = _session(monkeypatch, 20396)
    if bad == 'jp':
        monkeypatch.setattr(scarecrow_pace, 'game_lang', lambda: 'jp')
        pace = scarecrow_pace.GuardPace(minigame_spec(20396), pace.anchor, pace.radius)
    if bad in ('red', 'gold'):
        frame = np.zeros((720, 1280, 3), np.uint8)
        frame[245:280, 475:515] = (255, 45, 50) if bad == 'red' else (252, 217, 46)
        ui.control_detect_telegraph = lambda: detect_attack_telegraph(frame)
        assert ui.control_detect_telegraph() == bad
    ui.is_hp_bar = lambda: bad != 'no_hp'
    ui.is_combo = lambda: bad != 'quiet'
    ui.hp_ratio = lambda: .42 if bad == 'low' else 1.
    if bad == 'rotation':
        ui._control_rotation_runner = object()
    pace.record(17.811, 'ultimate')
    previous = None if bad == 'interrupted' else (17.7 if bad == 'different_frame' else 17.811, fix(2.5).position)
    here = fix(3.2)
    here.local = bad != 'global'
    if bad == 'weak':
        here.inlier = .36
    if bad == 'plane':
        here.plane = 100000
    assert not pace.limit(ui, previous, 20. if bad == 'old' else 18.255, here, [] if bad == 'no_bar' else [1])


@pytest.mark.parametrize('pid', [20355, 20396])
@pytest.mark.parametrize('bad', [None, 'telegraph', 'interrupted', 'rotation', 'wild', 'rare', 'boss', 'low'])
def test_real_scarecrow_loop_only_limits_one_existing_input_and_still_aborts(monkeypatch, pid, bad):
    spec = minigame_spec(pid)
    ui = _scene(monkeypatch, spec, ['prompt'] * 2 + ['wave'] * 6)
    monkeypatch.setattr(scarecrow_pace, 'game_lang', lambda: 'cn')
    ui.is_combo = lambda: ui.device.image == 'wave'
    ui.control_detect_telegraph = lambda: 'gold' if bad == 'telegraph' else 'none'
    ui._control_rotation_runner = object() if bad == 'rotation' else None
    ui.control_step = Mock(side_effect=['ultimate', 'attack', 'attack', 'attack'])
    ui.field_kibo_plates = lambda: [1] if bad == 'wild' and ui.now == 6 else []
    ui.field_special_kibo = lambda: 'special' if bad == 'rare' and ui.now == 6 else None
    ui.hp_ratio = lambda: .15 if bad == 'low' and ui.now == 6 else .91
    monkeypatch.setattr(scarecrow, 'boss_hp_ratio', lambda _: .5 if bad == 'boss' and ui.now == 6 else None)

    def update(*a, **k):
        distance = 2.5 if ui.now < 6 else 3.2
        return SimpleNamespace(position=(spec.pos[0], spec.pos[1]+distance), plane=spec.plane, similarity=.95,
                               local=not (bad == 'interrupted' and ui.now == 6), inlier=.78, camera=17.)

    ui.minimap.update = update
    status = ui.solve_t23_defense_wave(spec)
    assert status == (SKIP if bad in ('wild', 'rare', 'boss') else FAILED)
    if bad is None:
        assert ui.control_step.call_args_list == [call(['enemy']), call(['enemy'], throttle=True),
                                                  call(['enemy']), call(['enemy'])]
    else:
        assert all(not c.kwargs for c in ui.control_step.call_args_list)
    if bad in ('wild', 'rare', 'boss', 'low'):
        ui.control_step.assert_called_once_with(['enemy'])
    ui.control_reset.assert_called_once_with(keep_team=True, record_ocr=False)
    ui.control_end.assert_called_once()
    ui.field_fight.assert_not_called()
    assert ui.actions == ['repair']
    assert not ui.chest_count
