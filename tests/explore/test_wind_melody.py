"""T06: an investigation row cannot substitute for the sprite visiting the flowers."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import runner, wind_chime as wind, wind_melody as melody
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import bearing
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED

ORIGINS = {10114: (9.92, 713.6), 20215: (1110.34, 1238.34), 20219: (-472.47, -255.89)}


def _image(n, x=None, *, sprite=True, badge=False, short=False):
    a = np.full((720, 1280, 3), (55, 110, 54), np.uint8)
    a[160:200, 300:340] = 60 if n % 2 else 162
    if badge:
        a[160:200, 590:610] = (195, 55, 45)
        a[160:200, 610:630] = (235, 230, 215)
    if x is not None:
        a[120:180 if short else 235, x-3:x+3] = (106, 145, 224)
        if sprite:
            a[196:201, x+12:x+18] = (185, 241, 97)
            a[182:189, x-18:x-12] = (244, 249, 121)
    return a


def test_columns_separate_the_sprite_from_a_later_unoccupied_stop():
    lit, = melody._columns(_image(0, 795))
    empty, = melody._columns(_image(0, 594, sprite=False))
    assert lit[0] == 795 and lit[2]
    assert empty[0] == 594 and not empty[2]
    assert not melody._columns(_image(0, 969, short=True))
    assert not melody._columns(_image(0, badge=True))
    assert not melody._columns(np.zeros((360, 640, 3), np.uint8))


def _session(monkeypatch, pl=10114):
    ui = Mock()
    spec = minigame_spec(pl)
    ui.minimap.plane = spec.plane
    ui.minimap.position = ORIGINS[pl]
    ui.walk = load_walk(spec.plane)
    ui.nav_walk.return_value = ui.walk
    ui._has_nav_context.return_value = ui.nav_flight_clear_of_gates.return_value = True
    ui.nav_gate_at.return_value = ui.nav_height_here.return_value = None
    ui.nav_interrupted.return_value = ui.is_world_dead.return_value = ui.joystick.is_down = False
    ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    ui.is_field_combat.return_value = ui.is_auto_fighting.return_value = ui.is_combo.return_value = False
    ui.is_flying.return_value = ui.is_mounted.return_value = ui.is_field_locked_on.return_value = False
    ui.appear.return_value = ui.match_white.return_value = ui._mg_is_challenge_hud.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.hp_ratio.return_value = 1.
    ui.device.image = _image(0, badge=True)
    ui.camera = {10114: 110., 20215: 288., 20219: 236.}[pl]
    ui.number = 0
    ui.pause = False
    ui.following = False
    ui.steps = []
    ui.path = wind.flowers(spec)

    def update(*a, **kw):
        return SimpleNamespace(plane=ui.minimap.plane, position=ui.minimap.position,
                               local=True, camera=ui.camera, inlier=.75, similarity=.95)

    def turn(degree):
        ui.camera = (ui.camera + degree) % 360.

    def walk(device, heading, duration):
        assert device is ui.device and 0 < duration <= 1231
        x, z = ui.minimap.position
        angle = math.radians(heading + ui.camera + GotoController.CONE_OFFSET)
        dist = duration * MotionModel.WALK_SPEED / 1000.
        ui.minimap.position = x + dist * math.sin(angle), z + dist * math.cos(angle)
        ui.steps.append(ui.minimap.position)

    def frames(skip_first, **kw):
        assert not skip_first
        for _ in range(12):
            ui.number += 1
            if not ui.pause:
                x = None
                if ui.following and not ui.steps:
                    x = round(melody._screen_x(update(), ui.path[0]))
                ui.device.image = _image(ui.number, x, badge=not ui.following)
            yield None

    def click(button):
        assert button == 'reread'
        ui.following = True

    ui.minimap.update.side_effect = update
    ui.joystick.camera_turn.side_effect = turn
    ui.device.click.side_effect = click
    ui.loop.side_effect = frames
    ui.row = SimpleNamespace(ocr_text='调查', score=.99, center=(808, 365), button='reread')
    monkeypatch.setattr(melody, 'walk_pulse', Mock(side_effect=walk))
    monkeypatch.setattr(melody, 'entry_risk', lambda obj: bool(obj.field_special_kibo() or obj.field_kibo_plates()))
    monkeypatch.setattr(wind, '_close_plate', lambda _: False)
    monkeypatch.setattr(wind, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(runner, 'find_safe_interact_row', lambda *a, **k: ('调查', 'stale'))
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [] if ui.following else [ui.row])
    return ui, spec


@pytest.mark.parametrize('pl', [10114, 20215, 20219])
def test_investigation_reorients_before_click_and_walks_only_to_a_verified_stop(monkeypatch, pl):
    ui, spec = _session(monkeypatch, pl)
    monkeypatch.setattr(melody, 'chest_indicators', lambda _: [])
    starter, = spec.objects_by_spawner(6021220)
    assert wind.start_trail(ui, spec, starter) is True
    ui.device.click.assert_called_once_with('reread')
    assert ui.joystick.camera_turn.called == (pl != 20215)
    assert not ui.steps
    assert wind.run_trail(ui, spec, spec.pos, ui.path) == FAILED
    assert '_wind_melody' not in vars(ui)
    if pl == 20215:
        # A registered wild group at the flower must stop the approach.
        assert not ui.steps
    else:
        # The first stop needs its own beam. After touching it, a later beam missed
        # from a quiet stop is followed in the board order, and only the chest counts.
        first = next(i for i, p in enumerate(ui.steps) if math.dist(p, ui.path[0][:2]) <= .95)
        assert min(math.dist(p, ui.path[1][:2]) for p in ui.steps[:first + 1]) > 4.
        assert min(math.dist(p, ui.path[1][:2]) for p in ui.steps[first:]) <= .95
    ui._mg_move_to.assert_not_called()
    ui.follower_set.assert_not_called()
    ui.interact_until_gone.assert_not_called()
    assert ui.device.click.call_count == 1


@pytest.mark.parametrize('bad', [
    'frozen', 'gate', 'stale_origin', 'far', 'wild', 'special', 'locked', 'hp_drop', 'duplicate',
    'popup', 'unknown', 'preexisting_beam', 'wrong_row', 'weak', 'hud', 'wrong_plane', 'no_turn',
])
def test_uncertain_investigation_never_uses_an_old_button(monkeypatch, bad):
    ui, spec = _session(monkeypatch)
    p = ui.minimap.position
    if bad == 'frozen':
        ui.pause = True
    if bad == 'gate':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'stale_origin':
        ui.minimap.position = (10.6, 713.6)
    if bad == 'far':
        p = ui.minimap.position = (13., 713.6)
    if bad == 'wild':
        ui.field_kibo_plates.return_value = ['wild']
    if bad == 'special':
        ui.field_special_kibo.return_value = 'rare'
    if bad == 'locked':
        ui.is_field_locked_on.return_value = True
    if bad == 'hp_drop':
        ui.hp_ratio.side_effect = [1., 1., .94, .94]
    if bad == 'duplicate':
        monkeypatch.setattr(melody, '_rows', lambda _: [ui.row, ui.row])
    if bad == 'popup':
        ui.appear.return_value = True
    if bad == 'unknown':
        ui.camera = None
    if bad == 'preexisting_beam':
        monkeypatch.setattr(melody, '_columns', lambda _: [(600, 240, True)])
    if bad == 'wrong_row':
        ui.row.ocr_text = '调查记录'
    if bad == 'weak':
        ui.row.score = .8
    if bad == 'hud':
        ui._mg_is_challenge_hud.return_value = True
    if bad == 'wrong_plane':
        ui.minimap.plane = 101000
    if bad == 'no_turn':
        ui.joystick.camera_turn.side_effect = None
    assert melody.prepare(ui, spec, spec.pos, p, ui.path) is None
    ui.device.click.assert_not_called()
    melody.walk_pulse.assert_not_called()


@pytest.mark.parametrize('bad', [
    'badge', 'one', 'frozen', 'no_sprite', 'wrong_ray', 'duplicate', 'shift', 'row', 'drift',
    'stale', 'late_wild', 'battle', 'other_header', 'gate', 'empty',
])
def test_only_projected_sprite_and_beam_pair_can_start_the_walk(monkeypatch, bad):
    ui, spec = _session(monkeypatch, 20215)
    ui.following = True
    obs = melody.Melody(ui, spec, ui.walk, ui.path)

    def frames(**kw):
        for i in range(1 if bad == 'one' else 2):
            x = 420 if bad == 'wrong_ray' else (830 if bad == 'shift' and i else 795)
            ui.device.image = _image(0 if bad == 'frozen' else i, None if bad == 'empty' else x,
                                     sprite=bad != 'no_sprite', badge=bad == 'badge')
            if i:
                if bad == 'late_wild':
                    ui.field_kibo_plates.return_value = ['wild']
                if bad == 'other_header':
                    ui._mg_is_challenge_hud.return_value = True
                if bad == 'battle':
                    ui.is_field_combat.return_value = True
                if bad == 'gate':
                    ui.nav_gate_at.return_value = True
                if bad == 'drift':
                    ui.minimap.position = (1111., 1238.34)
                if bad == 'stale':
                    ui.minimap.update.side_effect = lambda *a, **kw: SimpleNamespace(
                        plane=spec.plane, position=ORIGINS[20215], local=False)
            yield None

    ui.loop.side_effect = frames
    if bad == 'duplicate':
        monkeypatch.setattr(melody, '_columns', lambda _: [(795, 195, True), (829, 195, True)])
    if bad == 'row':
        monkeypatch.setattr(melody, '_rows', lambda _: [ui.row])
    assert obs._lit(ORIGINS[20215], 0) is None
    melody.walk_pulse.assert_not_called()
    ui.device.click.assert_not_called()


def test_legacy_22m_chest_at_the_start_never_authorises_a_reward(monkeypatch):
    ui, spec = _session(monkeypatch, 20219)
    obs = melody.Melody(ui, spec, ui.walk, ui.path)
    icon = SimpleNamespace(side='', point=(600, 186), distance=22)
    monkeypatch.setattr(melody, 'chest_indicators', lambda _: [icon])
    assert not obs._chest(ui.minimap.position)
    melody.walk_pulse.assert_not_called()
    ui.interact_until_gone.assert_not_called()


@pytest.mark.parametrize('result', [DONE, FAILED, False])
def test_only_the_original_verified_chest_result_counts(monkeypatch, result):
    ui, spec = _session(monkeypatch)
    obs = melody.Melody(ui, spec, ui.walk, ui.path)
    obs.follow = Mock(return_value=result)
    ui._wind_melody = obs
    assert wind.run_trail(ui, spec, spec.pos, ui.path) == (DONE if result == DONE else FAILED)
    assert '_wind_melody' not in vars(ui)
    obs.follow.assert_called_once_with()


def test_verified_first_stop_cannot_be_reused_for_another_turn(monkeypatch):
    ui, spec = _session(monkeypatch)
    starter, = spec.objects_by_spawner(6021220)
    assert wind.start_trail(ui, spec, starter) is True
    first = ui._wind_melody
    assert abs(bearing(ui.minimap.position, ui.path[0]) - ui.camera) < 30.
    assert wind.run_trail(ui, spec, spec.pos, list(reversed(ui.path))) == FAILED
    assert '_wind_melody' not in vars(ui)
    first.clicked -= 8.
    assert first.follow() is False
    melody.walk_pulse.assert_not_called()


@pytest.mark.parametrize('rows, steady, reached', [([], True, 3), (['row'], True, 1), ([], False, 1)])
def test_a_missed_later_beam_follows_the_board_order_from_a_quiet_stop(monkeypatch, rows, steady, reached):
    """10114 03:05:23: flower 1 was touched, the camera met flower 2 after its beam had gone."""
    spec = minigame_spec(10114)
    path = wind.flowers(spec)[:3]
    ui = Mock()
    ui.device.image = _image(0)
    run = melody.Melody(ui, spec, None, path)
    run.clicked, run.origin = __import__('time').monotonic(), ORIGINS[10114]
    fix = lambda p: SimpleNamespace(position=p[:2], camera=0.)  # noqa: E731
    settles = []

    def settled(anchor, radius, *, face=None):
        settles.append(face)
        # The check before observing, then the recheck after the missed beam.
        return fix(anchor) if steady or len(settles) % 2 else None

    run._settled = settled
    run._lit = lambda anchor, index: fix(anchor) if index == 0 else None
    reached_at = []
    run._approach = lambda f, point: reached_at.append(point) or fix(point)
    run._chest = lambda anchor: True
    monkeypatch.setattr(melody, '_rows', lambda image: rows)
    monkeypatch.setattr(melody, 'select_targets', lambda *a, **k: [])
    assert run.follow() is (reached == 3)
    assert reached_at == path[:reached]
