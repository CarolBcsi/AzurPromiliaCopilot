"""Face the correct pillar and require the actual prompt after arriving back to front."""
import math
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import altar, altar_entry as entry, altar_shelf as shelf
from tasks.explore.minigames.data import minigame_spec
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.route.walk import load_walk
from tasks.map.world.world import FAILED, SKIP
from tests.explore.test_altar_shelf import CHILD, GOALS, _row, _session


@pytest.mark.parametrize('bad', [
    None, 'arrow', 'away', 'low', 'gate', 'stale', 'frozen', 'delayed', 'one', 'hp', 'wrong_row',
    'held', 'pin', 'no_turn', 'still_away', 'drift', 'second', 'wild', 'special', 'enemy', 'lock', 'popup',
    'no_action', 'one_action', 'old_marker', 'no_cone', 'height', 'late_wild', 'late_popup',
])
def test_10194_only_a_fresh_investigation_pair_can_follow_the_camera_and_facing_checks(monkeypatch, bad):
    ui = _session(monkeypatch, 'quiet')
    ui.joystick = SimpleNamespace(is_down=bad == 'held', camera_turn=Mock())
    ui.fix.rotation = None
    ui.fix.camera = 276.1
    ui.fix.position = (247.57, -313.78)
    ui.is_world_dead = ui.is_fly_up_visible = lambda: False
    ui.is_field_locked_on = lambda: bad == 'lock' and ui.i == 3
    ui.field_kibo_plates = lambda: [1] if (bad == 'wild' and ui.i == 3) or (bad == 'late_wild' and ui.i == 5) else []
    ui.field_special_kibo = lambda: 'special' if bad == 'special' and ui.i == 3 else None
    ui.hp_ratio = lambda: .85 if bad == 'hp' else 1.
    ui.nav_height_here = lambda p: 139.42 if bad == 'height' else 275.87
    ui.nav_gate_at = lambda *a: bad == 'gate'
    ui.fix.inlier = .56 if bad == 'low' else .71
    ui.appear = lambda a, **kw: a == shelf.MG_SUBMAP_CHALLENGE_CHECK or (
        a == shelf.POPUP_CONFIRM and ((bad == 'popup' and ui.i == 3) or (bad == 'late_popup' and ui.i == 5)))
    monkeypatch.setattr(shelf, 'enemy_bars', lambda _: [1] if bad == 'enemy' and ui.i == 3 else [])
    monkeypatch.setattr(shelf, '_arrow', lambda *args: None if bad == 'arrow' else 128. if bad == 'away' else 270.7)
    monkeypatch.setattr(shelf, '_cones', lambda *a: (None if bad == 'no_cone' else ui.fix.camera - 1., None))
    monkeypatch.setattr(shelf, 'walk_pulse', Mock())

    def frames(**kw):
        for ui.i in range(1 if bad == 'one' else 6):
            ui.clock += .75
            ui.device.image[270:344, 288:369] = 50 if bad == 'frozen' else 40 * ui.i
            if ui.joystick.camera_turn.called and bad != 'no_turn':
                ui.fix.camera = 263.1
            if ui.i == 3 and bad == 'drift':
                ui.fix.position = (247.75, -313.55)
            if shelf.walk_pulse.called and bad != 'still_away':
                ui.fix.rotation = 141.
                ui.fix.position = shelf.INVESTIGATION
            yield

    def rows(image):
        mark = (966, 528) if not ui.joystick.camera_turn.called or bad == 'old_marker' else (954, 535)
        pin = _row('111m' if bad == 'pin' else '109m', mark)
        pin.score = .99
        if bad == 'stale':
            ui.device.image = image.copy()
        if bad == 'delayed':
            ui.clock += 3.
        if bad == 'wrong_row' or (bad == 'second' and ui.i == 3):
            return [_row('开启宝箱'), pin]
        if not shelf.walk_pulse.called or bad == 'no_action' or (bad == 'one_action' and ui.i == 5):
            return [pin]
        action = _row('调查', (808, 364))
        action.score = .99
        return [action, pin]

    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    ui.loop = frames
    result = shelf.shelf_guard(ui, CHILD, 0, GOALS)
    assert result in (FAILED, SKIP)
    pan = bad not in ('arrow', 'away', 'low', 'gate', 'stale', 'frozen', 'delayed', 'one', 'hp', 'wrong_row',
                      'held', 'pin', 'no_cone', 'height')
    step = bad in (None, 'still_away', 'no_action', 'one_action', 'late_wild', 'late_popup')
    assert ui.joystick.camera_turn.call_count == int(pan)
    if pan:
        assert ui.joystick.camera_turn.call_args.args[0] == pytest.approx(-9.1)
    assert shelf.walk_pulse.call_count == int(step)
    if step:
        device, heading, duration = shelf.walk_pulse.call_args.args
        assert device is ui.device and heading == pytest.approx(-136., abs=.3) and duration == 85
    assert ui.clicks == (['调查'] if bad is None else [])
    ui.field_fight.assert_not_called()
    assert not ui.moves


@pytest.mark.parametrize('bad', [
    None, 'first', 'other_floor', 'water', 'locked', 'hp', 'gate', 'wall', 'mounted', 'frozen', 'stale',
    'weak', 'camera', 'no_heading', 'wrong_heading', 'popup', 'wild', 'rare', 'second', 'enemy', 'one',
    'no_row', 'not_facing', 'drift', 'low_confidence', 'other_action', 'late_plate', 'late_popup',
])
def test_10200_turn_only_on_the_lower_bank_and_never_repeat_the_nudge(monkeypatch, bad):
    spec = minigame_spec(10200)
    pillar, _ = entry._ENTRIES[10200]
    ui = Mock()
    ui._has_nav_context.return_value = ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    ui.is_world_dead.return_value = ui.joystick.is_down = ui.is_fly_up_visible.return_value = False
    ui.is_auto_fighting.return_value = ui.is_field_combat.return_value = ui.is_combo.return_value = False
    ui.is_flying.return_value = False
    ui.is_mounted.return_value = bad == 'mounted'
    ui.is_field_locked_on.return_value = bad == 'locked'
    ui.hp_ratio.return_value = .97 if bad == 'hp' else 1.
    ui.nav_height_here.return_value = 293.08 if bad == 'other_floor' else 161.58
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    ui.nav_walk.side_effect = load_walk
    ui.clock = 0.
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    fix = SimpleNamespace(plane=100000, position=(-530.49, -27.41), camera=150., rotation=163., local=True,
                          similarity=.96, inlier=.56 if bad == 'weak' else .63)
    ui.minimap.update.return_value = fix
    ui.appear.side_effect = lambda a, **k: a == shelf.POPUP_CONFIRM and (
        bad == 'popup' or (bad == 'late_popup' and ui.loop.call_count == 3))
    # A plain plate no longer stops a pillar press; the plate cases are now a special kibo.
    ui.field_special_kibo.side_effect = lambda: 'special' if bad in ('rare', 'wild') or (
        bad == 'late_plate' and ui.loop.call_count == 3) else None
    ui.field_kibo_plates.return_value = []
    monkeypatch.setattr('tasks.combat.enemy.enemy_bars', lambda _: [1] if bad == 'enemy' else [])
    monkeypatch.setattr('tasks.explore.minigames.camps._close_plate', lambda _: False)
    monkeypatch.setattr(entry, 'time', SimpleNamespace(monotonic=lambda: ui.clock))
    monkeypatch.setattr(entry, '_saddle_colour', lambda _: 'white')
    monkeypatch.setattr(entry, '_cones', lambda *a: (295. if bad == 'camera' else 151., None))
    monkeypatch.setattr(entry, '_arrow', lambda *a: None if bad == 'no_heading' else
                        270. if bad == 'wrong_heading' else fix.rotation)
    if bad == 'water':
        monkeypatch.setattr(load_walk(100000), 'line', lambda *a: SimpleNamespace(water=True))

    def frames(**kw):
        for ui.i in range(1 if bad == 'one' else 5):
            ui.clock += .6
            ui.device.image[270:344, 288:369] = 50 if bad == 'frozen' else 40 * ui.i
            yield

    def step(device, direction, ms):
        assert device is ui.device and ms == 85 and direction == pytest.approx(97., abs=.3)
        if bad != 'not_facing':
            fix.rotation = 245.
        fix.position = (-528.44, -28.14) if bad == 'drift' else (-530.59, -27.46)

    def rows(image):
        if bad == 'stale':
            ui.device.image = image.copy()
        if bad == 'first' or entry.walk_pulse.called:
            if bad == 'no_row':
                return []
            if bad == 'second':
                return [_row('开启'), _row('其他')]
            word = '调查' if bad == 'other_action' and ui.loop.call_count == 3 else '开启'
            row = _row(word, (808, 364))
            row.score = .90 if bad == 'low_confidence' else .99
            return [row]
        return []

    ui.loop.side_effect = frames
    monkeypatch.setattr(entry, 'walk_pulse', Mock(side_effect=step))
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    assert altar._interact_at_pillar(ui, spec, pillar, altar.START_ALTAR) is (bad in (None, 'first'))
    assert ui.device.click.call_count == int(bad in (None, 'first'))
    assert entry.walk_pulse.call_count == int(bad in (
        None, 'second', 'no_row', 'not_facing', 'drift', 'low_confidence', 'other_action', 'late_plate', 'late_popup'))
    assert math.dist(fix.position, pillar[:2]) > 1.25
    ui._mg_move_to.assert_not_called()
    ui._mg_face_nearby.assert_not_called()
    ui.camera_set.assert_not_called()
    ui.field_fight.assert_not_called()
