"""Verify that a T23 entry animation cannot set the bearing of the first return."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import scarecrow as sc, scarecrow_pace
from tasks.explore.minigames.data import minigame_spec, minigame_specs
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_scarecrow_return import _session


@pytest.mark.parametrize('pl,first,next_view', [
    (20394, (484.53, 330.22, 228.9), (488.54, 332.02, 242.3)),
    (20351, (703.29, 605.58, 285.), (700.83, 606.28, 287.)),
    (20395, (417.24, 603.07, 23.1), (418.15, 603.97, 1.1)),
    (20396, (595.65, 731.66, 21.), (597.21, 729.96, 3.5)),
])
def test_switch_displacement_needs_new_bearing_and_position(pl, first, next_view):
    spec = minigame_spec(pl)
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    pace = scarecrow_pace.GuardPace(spec, anchor, 4.196)
    pace.record(1., 'switch')
    image = np.zeros((720, 1280, 3), np.uint8)
    for i, point in enumerate((first, next_view, next_view)):
        assert math.dist(point[:2], anchor[:2]) > pace.radius
        image[120:240, 240:420] = 50 * i
        fix = SimpleNamespace(position=point[:2], camera=point[2], similarity=.95, inlier=.65)
        assert pace.returning(fix, image, 2. + .8 * i) is (i == 2)


@pytest.mark.parametrize('spec', minigame_specs(types=[23]), ids=lambda spec: str(spec.id))
@pytest.mark.parametrize('action', ['switch', 'skill', 'attack'])
def test_entry_or_skill_survives_two_light_actions_but_expires(spec, action):
    anchor = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    pace = scarecrow_pace.GuardPace(spec, anchor, 4.196)
    fix = SimpleNamespace(position=(anchor[0], anchor[1] + 5.2), camera=30., similarity=.95, inlier=.7)
    image = np.zeros((720, 1280, 3), np.uint8)
    pace.record(1., action)
    pace.record(1.5, 'followup')
    pace.record(2., 'attack')
    assert pace.returning(fix, image, 2.5) is (action == 'attack')
    pace.reset_return()
    assert pace.returning(fix, image, 4.)


@pytest.mark.parametrize('bad', [
    None, 'duplicate', 'missing', 'global', 'weak', 'camera', 'invalid', 'cutaway', 'hud', 'hp', 'timeout',
    'rare', 'wild', 'boss', 'popup',
])
def test_only_the_second_clean_return_view_can_move_and_never_attack(monkeypatch, bad):
    ui, spec, anchor = _session(monkeypatch, 20395)
    ui.now = 0.
    ui.hit = False
    ui.control_step.return_value = 'switch'
    ui.is_combo.return_value = False
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad == 'rare' and ui.step == 6 else None
    ui.is_in_main.side_effect = lambda: bad != 'cutaway' or ui.step != 6
    ui.is_hp_bar.side_effect = lambda: bad != 'hp' or ui.step != 6
    ui.appear.side_effect = lambda button: bad == 'popup' and ui.step == 6
    monkeypatch.setattr(sc, '_start', lambda *args: 'triggered')
    monkeypatch.setattr(sc, '_active', lambda _: bad != 'hud' or ui.step != 6)
    monkeypatch.setattr(sc, '_wave_bars', lambda _: ['bar'])
    monkeypatch.setattr(sc, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(sc, 'boss_hp_ratio', lambda _: .5 if bad == 'boss' and ui.step == 6 else None)
    move = Mock()
    monkeypatch.setattr(sc, '_return_step', move)

    def frames(**kw):
        for i in range(1, 8):
            ui.step = i
            ui.now += 3.6 if bad == 'timeout' and i == 6 else .5
            ui.hit = bad == 'wild' and i == 6
            ui.fix.position = anchor[:2] if i <= 3 else (417.24, 603.07) if i == 4 else (418.15, 603.97)
            ui.fix.camera = 23.1 if i <= 4 else 1.1
            ui.fix.local = True
            ui.fix.similarity = .97
            if i == 6:
                if bad == 'missing':
                    ui.fix.position = None
                if bad == 'global':
                    ui.fix.local = False
                if bad == 'weak':
                    ui.fix.similarity = .81
                if bad == 'camera':
                    ui.fix.camera = None
                if bad == 'invalid':
                    ui.fix.camera = math.nan
            if bad != 'duplicate' or i <= 5:
                ui.device.image[120:240, 460:540] = i * 32
            yield
            if move.called:
                assert i == 6 and bad is None
                break

    ui.loop.side_effect = frames
    assert sc.defend_scarecrow(ui, spec) == (SKIP if bad in ('rare', 'wild', 'boss') else FAILED)
    ui.control_step.assert_called_once_with(['bar'])
    ui.control_release.assert_called()
    ui.control_end.assert_called_once()
    assert move.call_count == int(bad is None)
    ui.device.click.assert_not_called()
    ui.joystick.camera_turn.assert_not_called()
    ui.field_fight.assert_not_called()
