"""The eastern PL10114 approach permits only a measured camera turn before two new investigation reads."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import runner, wind_chime as wind, wind_forest as forest, wind_melody as melody
from tasks.map.world.world import SKIP
from tests.explore.test_wind_melody import _image, _session


@pytest.fixture
def field(monkeypatch):
    ui, spec = _session(monkeypatch)
    ui.minimap.position = forest.LANDING
    ui.fix = SimpleNamespace(plane=spec.plane, position=forest.LANDING, local=True, camera=115.4, rotation=113.,
                             similarity=.98, inlier=.83)
    ui.minimap.update.side_effect = lambda *a, **k: ui.fix
    ui.nav_height_here.return_value = 105.67
    ui.joystick.camera_turn = Mock()
    ui.time = 0.
    ui.change = lambda i: None
    ui.turn_frames = 2
    ui.prompt_frames = 2
    ui.row = None
    ui.device.click.side_effect = None

    def frames(skip_first, **kw):
        assert not skip_first
        ui.turn = ui.loop.call_count == 1
        for i in range(ui.turn_frames if ui.turn else ui.prompt_frames):
            ui.time += .65
            ui.device.image = _image(i, badge=True)
            ui.change(i)
            yield None

    ui.loop.side_effect = frames
    ui.field_kibo_plates.return_value = []
    monkeypatch.setattr(forest, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(forest, 'time', SimpleNamespace(monotonic=lambda: ui.time))
    monkeypatch.setattr(forest, '_rows', lambda _: [ui.row] if ui.row else [])
    monkeypatch.setattr(forest, 'entry_risk',
                        lambda obj: bool(obj.field_special_kibo() or obj.field_kibo_plates()))
    yield ui, spec
    ui.follower_set.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui._aim_at_puzzle_target.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    melody.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'away', 'already_prompted', 'one', 'frozen', 'heading', 'drift', 'global', 'weak', 'floor', 'gate',
    'no_badge', 'column', 'wild', 'special', 'locked', 'hp', 'combat', 'held', 'popup', 'lost', 'late', 'jp',
])
def test_facing_away_from_the_investigation_only_turns_once(field, monkeypatch, bad):
    ui, spec = field
    if bad == 'away':
        ui.minimap.position = (9.92, 713.6)
    if bad == 'jp':
        monkeypatch.setattr(forest, 'game_lang', lambda: 'jp')
    if bad == 'one':
        ui.turn_frames = 1
    if bad == 'already_prompted':
        ui.row = object()
    if bad == 'late':
        monkeypatch.setattr(forest, '_rows', lambda _: setattr(ui, 'time', ui.time + 1.1) or [])

    def change(i):
        if i == 0:
            return
        if bad == 'frozen':
            ui.device.image = _image(0, badge=True)
        if bad == 'heading':
            ui.fix.rotation = 278.
        if bad == 'drift':
            ui.fix.position = (10.55, 713.84)
        if bad == 'global':
            ui.fix.local = False
        if bad == 'weak':
            ui.fix.inlier = .52
        if bad == 'floor':
            ui.nav_height_here.return_value = 107.8
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad == 'no_badge':
            ui.device.image = _image(i)
        if bad == 'column':
            ui.device.image = _image(i, x=750, badge=True)
        if bad == 'wild':
            ui.field_kibo_plates.return_value = ['wild']
        if bad == 'special':
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'locked':
            ui.is_field_locked_on.return_value = True
        if bad == 'hp':
            ui.hp_ratio.return_value = .7
        if bad == 'combat':
            ui.is_field_combat.return_value = True
        if bad == 'held':
            ui.joystick.is_down = True
        if bad == 'popup':
            ui.appear.return_value = True
        if bad == 'lost':
            ui.fix.camera = None

    ui.change = change
    result = forest.face_first(ui, spec, spec.pos)
    if bad is None:
        assert result is True
        ui.joystick.camera_turn.assert_called_once_with(-82.)
    else:
        assert result is (None if bad in ('away', 'already_prompted', 'jp') else SKIP)
        ui.joystick.camera_turn.assert_not_called()
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [None, 'only_one', 'unknown', 'no_row', 'badge_lost', 'danger', 'no_nav'])
def test_after_camera_turn_reread_the_prompt_or_leave_the_sprite_alone(field, monkeypatch, bad):
    ui, spec = field
    if bad == 'only_one':
        ui.prompt_frames = 1
    if bad == 'no_row':
        monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: None)
    if bad == 'unknown':
        monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: ('风铃草', 'stale'))
    prep = Mock(return_value=object())
    monkeypatch.setattr(melody, 'prepare', prep)

    def change(_):
        if ui.turn:
            return
        if bad == 'badge_lost':
            ui.device.image = np.zeros_like(ui.device.image)
        if bad == 'danger':
            ui.field_kibo_plates.return_value = ['wild']
        if bad == 'no_nav':
            ui._has_nav_context.return_value = False

    ui.change = change
    starter, = spec.objects_by_spawner(6021220)
    result = wind.start_trail(ui, spec, starter)
    assert (result is True) == (bad is None)
    assert prep.call_count == int(bad is None)
    ui.joystick.camera_turn.assert_called_once_with(-82.)
    ui.device.click.assert_not_called()
