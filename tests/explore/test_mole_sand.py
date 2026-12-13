"""PL20015: only the camera may move while the sand resembles a lock and a saddle."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.base.popup.asset import GET_REWARD, POPUP_CONFIRM
from assets.explore.asset import MG_SUBMAP_CHALLENGE_CHECK
from assets.explore.mole.asset import MG_MOLE_GOAL, MG_MOLE_TIMER, MG_MOLE_UNLOCKED
from module.base.button import get_button
from tasks.explore.minigames import mole
from tasks.explore.minigames import mole_sand as sand
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import WorldMinigames
from tasks.map.world.world import SKIP


def _sunlit():
    image = np.full((720, 1280, 3), 80, np.uint8)
    image[536:596, 38:98] = (231, 194, 96)
    image[551:581, 53:83] = 255
    glyph = image[501:561, 801:861]
    glyph[:] = get_button(MG_MOLE_UNLOCKED).templates[0].image
    glyph[glyph.min(axis=2) < 215] = (239, 210, 152)
    glyph[mole._RIM] = (230, 229, 210)
    return image


def test_white_saddle_and_bright_rim_must_both_be_present():
    ui = WorldMinigames.__new__(WorldMinigames)
    image = _sunlit()
    ui.device = SimpleNamespace(image=image)
    assert ui.is_mounted() and ui.is_field_locked_on() and mole._locked(ui)
    assert sand._white_icons(image)
    image[559, 56] = (231, 194, 96)
    assert not sand._white_icons(image)
    image[559, 56] = 255
    glyph = image[501:561, 801:861]
    glyph[mole._RIM] = (55, 51, 42)
    assert not sand._white_icons(image)
    glyph[:] = 255
    assert not sand._white_icons(image)
    assert not sand._white_icons(None)


@pytest.fixture
def scene(monkeypatch):
    spec = minigame_spec(20015)
    holes = [spec.object_world_pos(o) for o in spec.objects_by_spawner(6040770)]
    ui = WorldMinigames.__new__(WorldMinigames)
    ui.device = SimpleNamespace(image=None, click=Mock())
    ui.joystick = SimpleNamespace(camera_turn=Mock())
    ui.field_attack = Mock()
    ui._mg_move_to = Mock()
    ui._mg_settle = Mock()
    ui._mole_sign_read = spec.id
    ui.nav_walk = lambda _: SimpleNamespace(mesh=SimpleNamespace(vertex_y=True, tags=True))
    ui.nav_gate_at = lambda *a: False
    ui.nav_flying = ui.nav_riding = False
    ui.is_field_combat = ui.is_auto_fighting = ui.is_combo = lambda: False
    ui.is_flying = ui.is_fly_up_visible = ui.mount_dash_ready = lambda: False
    ui.mount_satiety = ui.flight_stamina = ui.field_special_kibo = lambda: None
    ui.field_kibo_plates = lambda: []
    ui.is_hp_bar = lambda: True
    ui.hp_ratio = lambda: 1.
    ui.hud = {MG_MOLE_GOAL, MG_MOLE_TIMER, MG_SUBMAP_CHALLENGE_CHECK}
    ui.appear = lambda b, **kw: b in ui.hud
    ui.now = 0.
    ui.fix = SimpleNamespace(position=sand.SIGN_STANCE, local=True, camera=264.5, plane=spec.plane,
                             similarity=.96, inlier=.58)
    ui.minimap = SimpleNamespace(update=lambda *a, **kw: ui.fix)
    ui.before = ('sand', 'sand')
    ui.after = ('clear', 'clear')

    def frames(skip_first, timeout):
        states = ('sand', 'sand') if isinstance(timeout, int) else ui.before if skip_first else ui.after
        for state in states:
            ui.now += .6
            ui.fix.camera = 252.5 if ui.joystick.camera_turn.called else 264.5
            image = ui.device.image = _sunlit()
            if state != 'frozen':
                image[200:250, 400:450] = round(50 * ui.now) % 256
            if state in ('clear', 'lock'):
                image[536:596, 38:98] = 80
            if state in ('clear', 'mount'):
                image[501:561, 801:861] = 80
            if state == 'missing':
                ui.hud.discard(MG_MOLE_GOAL)
            yield None
            if state == 'missing':
                ui.hud.add(MG_MOLE_GOAL)

    ui.loop = frames
    monkeypatch.setattr(sand, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(mole, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(sand, 'time', SimpleNamespace(monotonic=lambda: ui.now))
    monkeypatch.setattr(sand, '_floor', lambda *a: 220.9)
    monkeypatch.setattr(sand, 'boss_hp_ratio', lambda _: None)
    monkeypatch.setattr(sand, 'boss_active_layer_ratio', lambda _: None)
    monkeypatch.setattr(sand, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(mole, '_close_plate', lambda _: False)
    monkeypatch.setattr(mole, '_clock_sample', lambda *a: 68. - ui.now)
    monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: (0, 10, 10))
    monkeypatch.setattr(mole, 'walk_pulse', Mock())
    yield ui, spec, holes
    assert ui.joystick.camera_turn.call_count <= 1
    ui.field_attack.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui.device.click.assert_not_called()
    mole.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [
    'other', 'plane', 'jp', 'sign', 'holes', 'floor', 'gate', 'lost', 'drift', 'clock', 'score', 'hp',
    'special', 'plate', 'enemy', 'boss', 'flight', 'riding', 'dialog', 'reward', 'timer', 'title',
])
def test_sand_review_rejects_unsafe_entry(scene, monkeypatch, bad):
    ui, spec, holes = scene
    if bad == 'other':
        spec = minigame_spec(20016)
    elif bad == 'plane':
        spec = replace(spec, plane=1)
    elif bad == 'jp':
        monkeypatch.setattr(sand, 'game_lang', lambda: 'jp')
    elif bad == 'sign':
        ui._mole_sign_read = None
    elif bad == 'holes':
        holes.pop()
    elif bad == 'floor':
        monkeypatch.setattr(sand, '_floor', lambda *a: None)
    elif bad == 'gate':
        ui.nav_gate_at = lambda *a: True
    elif bad == 'lost':
        ui.fix.local = False
    elif bad == 'drift':
        ui.fix.position = (478.5, 633.71)
    elif bad == 'clock':
        monkeypatch.setattr(mole, '_clock_sample', lambda *a: 65.)
    elif bad == 'score':
        monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', lambda _: (1, 9, 10))
    elif bad == 'hp':
        ui.hp_ratio = lambda: .94
    elif bad == 'special':
        ui.field_special_kibo = Mock(side_effect=[None, ('shiny',)])
    elif bad == 'plate':
        ui.field_kibo_plates = Mock(side_effect=[[], [object()]])
    elif bad == 'enemy':
        monkeypatch.setattr(sand, 'enemy_bars', lambda _: [object()])
    elif bad == 'boss':
        monkeypatch.setattr(sand, 'boss_hp_ratio', lambda _: .9)
    elif bad == 'flight':
        ui.flight_stamina = lambda: .5
    elif bad == 'riding':
        ui.mount_satiety = lambda: .5
    elif bad in ('dialog', 'reward'):
        ui.hud.add(POPUP_CONFIRM if bad == 'dialog' else GET_REWARD)
    elif bad in ('timer', 'title'):
        ui.hud.remove(MG_MOLE_TIMER if bad == 'timer' else MG_SUBMAP_CHALLENGE_CHECK)
    assert not sand.review_sand_view(ui, spec, holes)
    ui.joystick.camera_turn.assert_not_called()


@pytest.mark.parametrize('states,expected', [
    (('sand',), False), (('frozen', 'frozen'), False), (('sand', 'missing', 'sand'), False),
    (('mount', 'mount'), False), (('lock', 'lock'), False), (('sand', 'missing', 'sand', 'sand'), True),
])
def test_missing_goal_breaks_the_pair(scene, states, expected):
    ui, spec, holes = scene
    ui.before = states
    assert sand.review_sand_view(ui, spec, holes) is expected
    assert ui.joystick.camera_turn.called == expected


@pytest.mark.parametrize('states,expected', [
    (('clear',), False), (('sand', 'sand'), False), (('clear', 'lock'), False),
    (('clear', 'mount'), False), (('clear', 'lock', 'clear'), False), (('clear', 'clear'), True),
])
def test_pan_can_only_resume_on_two_clear_frames(scene, states, expected):
    ui, spec, holes = scene
    ui.after = states
    assert sand.review_sand_view(ui, spec, holes) is expected
    ui.joystick.camera_turn.assert_called_once_with(pytest.approx(-11.9, abs=.2))


@pytest.mark.parametrize('bad', ['camera', 'drift', 'clock', 'special', 'hp', 'enemy'])
def test_changed_round_or_unsafe_post_pan_state_cannot_resume(scene, monkeypatch, bad):
    ui, spec, holes = scene
    if bad == 'camera':
        ui.minimap.update = lambda *a, **kw: SimpleNamespace(**(vars(ui.fix) | {'camera': 264.5}))
    elif bad == 'drift':
        ui._mg_settle.side_effect = lambda _: setattr(ui.fix, 'position', (478.05, 633.71))
    elif bad == 'clock':
        monkeypatch.setattr(mole, '_clock_sample', lambda *a: (70. if ui.joystick.camera_turn.called else 68.) - ui.now)
    elif bad == 'special':
        ui.field_special_kibo = lambda: ('shiny',) if ui.joystick.camera_turn.called else None
    elif bad == 'hp':
        ui.hp_ratio = lambda: .75 if ui.joystick.camera_turn.called else 1.
    else:
        monkeypatch.setattr(sand, 'enemy_bars', lambda _: [object()] if ui.joystick.camera_turn.called else [])
    assert not sand.review_sand_view(ui, spec, holes)
    ui.joystick.camera_turn.assert_called_once()


def test_play_stops_on_next_lock_without_another_review(scene, monkeypatch):
    ui, spec, holes = scene
    review = Mock(wraps=sand.review_sand_view)
    monkeypatch.setattr(sand, 'review_sand_view', review)
    assert mole._play(ui, spec, holes) == SKIP
    review.assert_called_once_with(ui, spec, holes)
    assert ui.now == pytest.approx(3.6)
    ui.joystick.camera_turn.assert_called_once()
