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
    # Without a readable sign the ordinary arrival may step onto the sign itself, on foot.
    for call in ui._mg_move_to.call_args_list:
        assert call.args[1] == spec.pos and call.kwargs['allow_fly'] is False and call.kwargs['speed'] == 'walk'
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
            ui.field_special_kibo.return_value = ('special',)
        if bad == 'no_nav':
            ui._has_nav_context.return_value = False

    ui.change = change
    starter, = spec.objects_by_spawner(6021220)
    result = wind.start_trail(ui, spec, starter)
    assert (result is True) == (bad is None)
    assert prep.call_count == int(bad is None)
    ui.joystick.camera_turn.assert_called_once_with(-82.)
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'arrival_first', 'frozen', 'one', 'late', 'drift', 'away', 'side', 'weak', 'floor', 'gate', 'wall',
    'no_badge', 'column', 'wild', 'special', 'locked', 'hp', 'combat', 'held', 'popup', 'lost', 'no_cone',
    'different_cone', 'wrong_row', 'double', 'weak_row', 'stale', 'no_row', 'after', 'one_new', 'changed',
])
def test_050752_already_in_range_after_release_needs_fresh_prompts_before_and_after_handoff(field, monkeypatch, bad):
    ui, spec = field
    ui.minimap.position = (10.72, 713.57)
    ui.fix.camera, ui.fix.rotation = 109.1, None
    ui.fix.similarity, ui.fix.inlier = .933, .857
    ui.nav_height_here.return_value = 105.732
    ui.turn_frames = 1 if bad == 'one' else 3 if bad == 'arrival_first' else 2
    ui.prompt_frames = 1 if bad == 'one_new' else 2
    prompt = SimpleNamespace(ocr_text='调查', score=.9999, center=(808, 364), button='old')
    prepare = Mock(return_value=object())
    monkeypatch.setattr(melody, 'prepare', prepare)
    monkeypatch.setattr(forest, '_cones', lambda *args: (None if bad == 'no_cone' else
                                                        94. if bad == 'different_cone' else 104.4, None))

    def rows(image):
        if bad == 'stale':
            ui.device.image = image.copy()
        if bad == 'late':
            ui.time += 1.2
        if bad == 'no_row':
            return []
        if bad == 'weak_row':
            prompt.score = .8
        if bad == 'wrong_row':
            prompt.ocr_text = '调查记录'
        return [prompt] * (2 if bad == 'double' else 1)

    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', rows)
    monkeypatch.setattr(runner, 'find_safe_interact_row',
                        lambda *a, **k: ('风铃草' if bad == 'changed' else '调查', 'new'))

    def change(i):
        if not ui.turn:
            if bad == 'after':
                ui.field_special_kibo.return_value = ('special',)
            return
        if bad == 'arrival_first' and not i:
            ui.fix.position = (10.71, 713.57)
            ui.device.image = _image(i, badge=False)
            return
        ui.fix.position = (10.07, 713.60) if i else (10.06, 713.61)
        if not i:
            return
        if bad == 'drift':
            ui.fix.position = (9.89, 713.61)
        if bad == 'away':
            ui.fix.position = (11.4, 713.6)
        if bad == 'side':
            ui.fix.position = (10.04, 713.29)
        if bad == 'frozen':
            ui.device.image = _image(0, badge=True)
        if bad == 'no_badge':
            ui.device.image = _image(i, badge=False)
        if bad == 'column':
            ui.device.image = _image(i, x=750, badge=True)
        if bad == 'weak':
            ui.fix.inlier = .59
        if bad == 'floor':
            ui.nav_height_here.return_value = 110.
        if bad == 'lost':
            ui.fix.local = False
        ui.nav_gate_at.return_value = bad == 'gate'
        ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
        ui.field_kibo_plates.return_value = [1] if bad == 'wild' else []
        ui.field_special_kibo.return_value = 'rare' if bad == 'special' else None
        ui.is_field_locked_on.return_value = bad == 'locked'
        ui.hp_ratio.return_value = .7 if bad == 'hp' else 1.
        ui.is_field_combat.return_value = bad == 'combat'
        ui.joystick.is_down = bad == 'held'
        ui.appear.return_value = bad == 'popup'

    ui.change = change
    starter, = spec.objects_by_spawner(6021220)
    result = wind.start_trail(ui, spec, starter)
    ok = bad in (None, 'arrival_first')
    if ok:
        assert result is True and prepare.call_count == 1
    else:
        # 08:11:26: a refused coast check no longer leaves a readable sign. The ordinary
        # arrival read takes over with its own two exact rows; it never turns or taps here.
        assert prepare.call_count == int(result is True)
    ui.joystick.camera_turn.assert_not_called()
    ui.device.click.assert_not_called()
