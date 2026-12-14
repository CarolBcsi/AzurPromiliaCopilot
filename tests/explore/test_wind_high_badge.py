"""Replay a clipped challenge tent without importing any player screenshots."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from assets.explore.totem_entry.asset import MG_MEADOW_TENT
from module.base.button import get_button
from tasks.explore.minigames import wind_chime as chime, wind_high_badge as high, wind_melody as melody
from tasks.explore.minigames.data import minigame_spec
from tests.explore.test_wind_melody import _session


def _tent(a, x=560):
    a[:146, x-64:x+65] = 15
    textile = get_button(MG_MEADOW_TENT).templates[0].image
    a[25:97, x-51:x+51] = cv2.resize(textile, (102, 104))[32:]
    a[:20, x-26:x+26] = (230, 60, 53)
    for top, bottom, half in ((97, 107, 50), (107, 119, 51), (119, 131, 31), (131, 143, 10)):
        a[top:bottom, x-half:x+half] = 242
    a[119:129, x-3:x+4] = 10
    return a


@pytest.mark.parametrize('bad', [
    None, 'left', 'right', 'large', 'small', 'flat', 'missing', 'partial', 'no_red', 'cutout', 'duplicate',
    'clipped', 'float', 'gray',
])
def test_005451_top_clipped_tent_requires_fabric_and_the_white_base(bad):
    x = {'left': 453, 'right': 821}.get(bad, 560)
    frame = _tent(np.zeros((720, 1280, 3), np.uint8), x)
    if bad == 'large':
        frame[97:146] = 224
    if bad == 'small':
        frame[131:143] = 0
    if bad == 'flat':
        frame[25:97, x-51:x+51] = (213, 55, 33)
    if bad == 'missing':
        frame[:99] = 0
    if bad == 'partial':
        frame[118:131, x-16:x-5] = 0
    if bad == 'no_red':
        frame[:20] = 0
    if bad == 'cutout':
        frame[119:129, x-3:x+4] = 243
    if bad == 'duplicate':
        _tent(frame, 757)
    if bad == 'clipped':
        frame = frame[:645]
    if bad == 'float':
        frame = frame.astype(float)
    if bad == 'gray':
        frame = frame[:, :, 0]
    success = bad in (None, 'left', 'right')
    assert high.high_badge(frame) == ((x, 97) if success else None)
    if success:
        assert not chime._sprite_badge(frame)


@pytest.mark.parametrize('bad', [
    None, 'single', 'mixed', 'moved_icon', 'frozen', 'stale', 'missing_plane', 'weak', 'camera', 'drift',
    'gate', 'wall', 'low', 'no_height', 'other_floor', 'plate', 'rare', 'close', 'enemy', 'active', 'combat',
    'reward', 'stick', 'interrupted', 'post_turn_missing', 'post_turn_weak', 'layout',
])
def test_10114_reaim_then_read_the_regular_investigation_pair(monkeypatch, bad):
    ui, spec = _session(monkeypatch)
    ui.minimap.position = (10.81, 713.10)
    ui.camera = 109.
    ui.nav_height_here.return_value = None if bad == 'no_height' else 112. if bad == 'other_floor' else 105.64
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    ui.nav_interrupted.return_value = bad == 'interrupted'
    ui.hp_ratio.return_value = .82 if bad == 'low' else 1.
    ui.joystick.is_down = bad == 'stick'
    ui.is_field_combat.return_value = bad == 'combat'
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad == 'rare' and ui.number > 1 else None
    ui.field_kibo_plates.side_effect = lambda: [1] if bad == 'plate' and ui.number > 1 else []
    ui.appear.side_effect = lambda button, **kw: button == high.GET_REWARD and bad == 'reward'
    ui._mg_is_challenge_hud.return_value = bad == 'active'
    if bad == 'layout':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'post_turn_weak':
        ui.row.score = .7
    clock = SimpleNamespace(now=0.)
    for obj in (high, chime):
        monkeypatch.setattr(obj, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr('tasks.explore.minigames.wind_contact._close_plate', lambda _: bad == 'close')
    monkeypatch.setattr('tasks.explore.minigames.wind_contact.enemy_bars', lambda _: [1] if bad == 'enemy' else [])
    original = ui.loop.side_effect
    locate = ui.minimap.update.side_effect
    ui.runs = 0

    def update(*args, **kw):
        fix = locate(*args, **kw)
        if ui.runs == 1 and ui.number == 2:
            if bad == 'weak':
                fix.inlier = .55
            if bad == 'missing_plane':
                fix.plane = 101000
            if bad == 'camera':
                fix.camera = 135.
            if bad == 'drift':
                fix.position = (11.24, 713.10)
        return fix

    def frames(**kw):
        ui.runs += 1
        if ui.runs > 1:
            if bad != 'post_turn_missing':
                yield from original(**kw)
            return
        for ui.number in range(1, 2 if bad == 'single' else 3):
            clock.now += 2.4 if bad == 'stale' else .72
            image = np.zeros((720, 1280, 3), np.uint8)
            if bad != 'mixed' or ui.number == 1:
                _tent(image, 578 if bad == 'moved_icon' and ui.number == 2 else 560)
            image[250:320, 420:520] = 30 if bad == 'frozen' else ui.number * 70
            ui.device.image = image
            yield

    prepare = Mock(wraps=melody.prepare)
    monkeypatch.setattr(melody, 'prepare', prepare)
    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = update
    result = chime._read_entry(ui, spec, spec.pos, 2.5)
    if bad is None:
        assert result is True and ui._wind_melody.spec == spec
        assert ui.joystick.camera_turn.call_args_list[0].args[0] == -82.
        ui.device.click.assert_called_once_with('reread')
        prepare.assert_called_once()
    else:
        assert result is not True
        ui.device.click.assert_not_called()
        if bad not in ('post_turn_missing', 'post_turn_weak'):
            prepare.assert_not_called()
            ui.joystick.camera_turn.assert_not_called()
    ui.follower_set.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    assert not ui.steps


def test_a_different_challenge_does_not_inherit_the_clipped_badge(monkeypatch):
    ui, _ = _session(monkeypatch)
    assert not high.high_pair(ui, minigame_spec(12062), (0., 0., 0.), (0, 0, 0, 0), None, None, (560, 97), 1.)
