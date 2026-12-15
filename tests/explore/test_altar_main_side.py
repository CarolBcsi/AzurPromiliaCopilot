"""Reproduce the two successful PL10202 stances and the later landing inside the pedestal."""
import math
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from module.ocr.ocr import BoxedResult
from tasks.explore.minigames import altar, altar_main_side as side, runner
from tasks.explore.minigames.data import minigame_spec
from tasks.map.control.waypoint import GotoController, MotionModel
from tasks.map.resource.resource import angle_diff, bearing
from tasks.map.route.walk import load_walk


@pytest.fixture
def field(monkeypatch):
    ui = Mock()
    spec = minigame_spec(10202)
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = 189.97
    ui.nav_flight_clear_of_gates.return_value = ui._has_nav_context.return_value = ui.is_hp_bar.return_value = True
    ui.hp_ratio.return_value = 1.
    for fn in (ui.appear, ui.is_world_dead, ui.is_field_locked_on, ui.is_fly_up_visible, ui.nav_gate_at,
               ui.is_mounted, ui.is_flying, ui.is_field_combat, ui.is_auto_fighting, ui.is_combo):
        fn.return_value = False
    ui.joystick.is_down = False
    ui.is_in_main.return_value = True
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.minimap.position = side.SOUTH
    ui.camera = 156.
    ui.rotation = 151.
    ui.ok = True
    ui.clock = 0.
    ui.offsets = []
    ui.delta = 120
    ui.frames = 3
    ui.change = lambda i: None
    ui.row = BoxedResult((789, 353, 827, 376), '开启', .99)
    ui.interaction = lambda: [ui.row] if len(ui.offsets) == 2 else []

    def frames(skip_first, **kw):
        assert not skip_first
        for i in range(ui.frames):
            ui.clock += .55
            ui.device.image = np.zeros((720, 1280, 3), np.uint8)
            ui.device.image[335:420, 494:598] = (i % 2) * ui.delta
            ui.change(i)
            yield None

    def move(device, angle, ms):
        assert device is ui.device
        heading = (angle + ui.camera + GotoController.CONE_OFFSET) % 360.
        before = ui.minimap.position
        travel = MotionModel.WALK_SPEED * ms / 1000.
        rad = math.radians(heading)
        ui.minimap.position = before[0] + travel * math.sin(rad), before[1] + travel * math.cos(rad)
        ui.rotation = heading
        ui.offsets.append((heading, travel))

    ui.loop.side_effect = frames
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position=ui.minimap.position, local=ui.ok, plane=100000, camera=ui.camera, rotation=ui.rotation,
        similarity=.96, inlier=.61)
    monkeypatch.setattr(altar, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(side, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(side, 'time', SimpleNamespace(monotonic=lambda: ui.clock))
    monkeypatch.setattr(side, '_saddle_colour', lambda _: 'white')
    monkeypatch.setattr(side, 'walk_pulse', move)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: ui.interaction())
    yield ui, spec
    ui.camera_set.assert_not_called()
    ui._mg_face_nearby.assert_not_called()
    ui._mg_move_to.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
    ui.field_fight.assert_not_called()


def test_152059_back_to_the_pillar_steps_to_the_known_east_side(field):
    ui, spec = field
    assert altar._interact_at_pillar(ui, spec, side.MAIN, altar.START_ALTAR)
    assert len(ui.offsets) == 2
    assert ui.offsets[0][1] == pytest.approx(1.75, abs=.002)
    assert ui.offsets[1][1] == pytest.approx(.18, abs=.002)
    assert abs(angle_diff(ui.offsets[0][0], bearing(side.SOUTH, side.EAST))) < .2
    assert math.dist(ui.minimap.position, side.ACTIVATE) < .22
    assert math.dist(ui.minimap.position, side.MAIN[:2]) > 1.5
    ui.device.click.assert_called_once()
    assert ui.device.click.call_args.args[0].area == ui.row.box


@pytest.mark.parametrize('bad', [
    None, 'angle', 'camera', 'too_close', 'further', 'lateral', 'trigger', 'ambiguous', 'single', 'paused',
    'plate', 'wild', 'height', 'turn_stalled', 'drift',
])
def test_165853_too_close_with_the_arrow_already_pointing_north(field, bad):
    ui, spec = field
    ui.minimap.position = (207.82, 277.58)
    ui.camera, ui.rotation = 158., 339.
    if bad == 'angle':
        ui.rotation = 320.
    if bad == 'camera':
        ui.camera = 149.
    if bad == 'too_close':
        ui.minimap.position = (207.82, 277.65)
    if bad == 'further':
        ui.minimap.position = (207.82, 277.49)
    if bad == 'lateral':
        ui.minimap.position = (207.7, 277.58)
    if bad == 'trigger':
        ui.interaction = lambda: [ui.row]
    if bad == 'ambiguous':
        ui.interaction = lambda: [BoxedResult((787, 353, 827, 375), '调查', .99)]
    if bad == 'single':
        ui.frames = 1
    if bad == 'paused':
        ui.appear.return_value = True
    if bad == 'height':
        ui.nav_height_here.return_value = 187.4

    def changes(i):
        if bad == 'plate' and i:
            ui.field_special_kibo.return_value = 'special'
        if bad == 'wild' and i:
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'turn_stalled' and ui.offsets:
            ui.minimap.position = (207.82, 277.58)
        if bad == 'drift' and i:
            ui.minimap.position = (207.74, 277.71)

    ui.change = changes
    # 10:49 wave 7b: a refusal here no longer ends the visit (the east stand follows in altar.py),
    # so the south routine's own answer is checked.
    assert bool(side.open_from_south(ui, spec, side.MAIN)) is (not bad)
    if bad:
        ui.device.click.assert_not_called()
        assert len(ui.offsets) == int(bad == 'turn_stalled')
    else:
        ui.device.click.assert_called_once()
        assert len(ui.offsets) == 2
        assert math.dist(ui.minimap.position, side.ACTIVATE) <= .25


@pytest.mark.parametrize('bad', [None, 'only_one_empty', 'action_strip', 'high_score'])
def test_square_hud_interruption_discards_the_prior_empty_read(field, bad):
    ui, _ = field
    ui.frames = 3 if bad == 'only_one_empty' else 4
    box = (779, 333, 839, 394) if bad == 'action_strip' else (867, 441, 927, 502)
    icon = BoxedResult(box, '?', .96 if bad == 'high_score' else .61)
    ui.interaction = Mock(side_effect=[[], [icon], [], []])
    reading = side._pair(ui, load_walk(100000), 'south')
    assert bool(reading) == (bad is None)
    assert ui.interaction.call_count == (2 if bad in ('action_strip', 'high_score') else ui.frames)
    ui.device.click.assert_not_called()
    assert not ui.offsets


def _stamp_skill(image, hero, dx=0):
    template = side.skill_icons().templates[hero][-1]
    h, w = template.shape
    x, y = 895 - w//2 + dx, 474 - h//2
    image[y:y+h, x:x+w] = ((template > 130).astype(np.uint8)*255)[:, :, None]


@pytest.mark.parametrize('bad', [
    None, 'another_skill', 'missing', 'single', 'mixed', 'changed', 'ambiguous', 'shift', 'extra_action',
    'upper_row', 'late', 'stale', 'plate', 'rare', 'unknown', 'high_score', 'frozen', 'lost', 'low_hp',
])
def test_152059_same_verified_skill_permits_only_a_lateral_step(field, monkeypatch, bad):
    ui, spec = field
    icon = BoxedResult((867, 441, 927, 502), '?' if bad == 'unknown' else 'X', .8 if bad == 'high_score' else .61)
    ui.frames = 1 if bad == 'single' else 2
    if bad == 'frozen':
        ui.delta = 0
    if bad == 'ambiguous':
        icons = side.skill_icons()
        monkeypatch.setattr(icons, 'match', lambda *args: {102001: (.89, .78), 101010: (.83, .78)})

    def changes(i):
        ui.i = i
        if bad != 'missing':
            hero = 101010 if bad == 'another_skill' or (bad == 'changed' and i) else 102001
            _stamp_skill(ui.device.image, hero, dx=6 if bad == 'shift' else 0)
        if i and bad == 'plate':
            ui.field_special_kibo.return_value = 'special'
        if i and bad == 'rare':
            ui.field_special_kibo.return_value = 'rare'
        if i and bad == 'lost':
            ui.ok = False
        if i and bad == 'low_hp':
            ui.hp_ratio.return_value = .97

    def actions():
        if ui.offsets:
            return [icon]
        if bad == 'extra_action':
            return [icon, ui.row]
        if bad == 'mixed' and ui.i:
            return []
        return [icon]

    def strip(image):
        if bad == 'late':
            ui.clock += 1.1
        if bad == 'stale':
            ui.device.image = image.copy()
        return [ui.row] if bad == 'upper_row' else []

    ui.change, ui.interaction = changes, actions
    monkeypatch.setattr(side.OCR_ALTAR_MAIN_ACTION, 'detect_and_ocr', strip)
    assert side.open_from_south(ui, spec, side.MAIN) is False
    # mg-altar7: a still view is settled (the pet and light change the view; the stance is the fix).
    if bad in (None, 'another_skill', 'frozen'):
        assert len(ui.offsets) == 1
        assert ui.offsets[0][1] == pytest.approx(1.75, abs=.002)
        assert abs(angle_diff(ui.offsets[0][0], bearing(side.SOUTH, side.EAST))) < .2
    else:
        assert not ui.offsets
    ui.device.click.assert_not_called()


def test_152059_new_east_side_must_still_confirm_the_actual_activation_twice(field, monkeypatch):
    ui, spec = field
    icon = BoxedResult((867, 441, 927, 502), 'X', .61)
    ui.change = lambda i: _stamp_skill(ui.device.image, 102001)
    ui.interaction = Mock(side_effect=[[icon], [icon], [], [], [ui.row], [ui.row]])
    monkeypatch.setattr(side.OCR_ALTAR_MAIN_ACTION, 'detect_and_ocr', lambda image: [])
    assert altar._interact_at_pillar(ui, spec, side.MAIN, altar.START_ALTAR)
    assert len(ui.offsets) == 2 and ui.interaction.call_count == 6
    ui.device.click.assert_called_once()
    assert ui.device.click.call_args.args[0].area == ui.row.box


@pytest.mark.parametrize('bad', [
    'one', 'late', 'plate', 'rare', 'close', 'after', 'combat', 'auto', 'low_hp',
    'world', 'mounted', 'flying', 'died', 'lock', 'held', 'gate', 'wall', 'height', 'no_mesh', 'off_stand',
    'global', 'camera', 'no_facing', 'shift', 'too_close', 'early', 'wrong_row', 'other_row', 'late_click',
    'no_row', 'one_row', 'duplicate', 'weak', 'off_centre', 'off_after', 'lost_after', 'unknown',
])
def test_ambiguous_stances_or_rows_never_reach_the_old_centre_walk(field, monkeypatch, bad):
    ui, spec = field
    if bad == 'one':
        ui.frames = 1
    if bad == 'frozen':
        ui.delta = 0
    if bad == 'close':
        monkeypatch.setattr('tasks.explore.minigames.camps._close_plate', lambda _: True)
    if bad == 'wall':
        ui.nav_flight_clear_of_gates.return_value = False
    if bad == 'no_mesh':
        ui.nav_walk.side_effect = lambda _: None

    def changes(i):
        if bad == 'falling':
            ui.device.image[108:552, 250:1020] = (i % 2) * 145
        if i and bad == 'late':
            ui.clock += 2.
        if bad == 'after' and ui.offsets:
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'lost_after' and len(ui.offsets) == 2:
            ui.ok = False
        if bad == 'off_after' and len(ui.offsets) == 2:
            ui.minimap.position = (207.74, 278.31)
        if not i or ui.offsets:
            return
        if bad == 'plate':
            ui.field_special_kibo.return_value = 'special'
        if bad == 'rare':
            ui.field_special_kibo.return_value = 'rare'
        if bad == 'combat':
            ui.is_field_combat.return_value = True
        if bad == 'auto':
            ui.is_auto_fighting.return_value = True
        if bad == 'low_hp':
            ui.hp_ratio.return_value = .7
        if bad == 'world':
            ui.is_in_main.return_value = False
        if bad == 'mounted':
            ui.is_mounted.return_value = True
        if bad == 'flying':
            ui.is_flying.return_value = True
        if bad == 'died':
            ui.is_world_dead.return_value = True
        if bad == 'lock':
            ui.is_field_locked_on.return_value = True
        if bad == 'held':
            ui.joystick.is_down = True
        if bad == 'gate':
            ui.nav_gate_at.return_value = True
        if bad == 'height':
            ui.nav_height_here.return_value = 192.
        if bad == 'off_stand':
            ui.minimap.position = (208.1, 277.6)
        if bad == 'global':
            ui.ok = False
        if bad == 'camera':
            ui.camera = 332.
        if bad == 'no_facing':
            ui.rotation = None
        if bad == 'shift':
            ui.rotation = 125. if i == 1 else 151.
        if bad == 'too_close':
            ui.minimap.position = (207.8, 277.85)

    ui.change = changes
    if bad == 'early':
        ui.interaction = lambda: [ui.row]
    if bad == 'wrong_row':
        ui.row.ocr_text = '调查'
    if bad == 'other_row':
        ui.row.ocr_text = '修复'
    if bad == 'late_click':
        ui.interaction = lambda: (setattr(ui, 'clock', ui.clock + 1.5) or [ui.row]) if len(ui.offsets) == 2 else []
    if bad == 'no_row':
        ui.interaction = lambda: []
    if bad == 'one_row':
        ui.interaction = Mock(side_effect=[[], [], [], [], [ui.row], [], []])
    if bad == 'duplicate':
        ui.interaction = lambda: [ui.row, ui.row] if len(ui.offsets) == 2 else []
    if bad == 'weak':
        ui.row.score = .7
    if bad == 'off_centre':
        ui.row = BoxedResult((826, 350, 864, 375), '开启', .99)
    if bad == 'unknown':
        ui.interaction = lambda: [BoxedResult((867, 441, 927, 502), '?', .61)]
    assert not side.open_from_south(ui, spec, side.MAIN)
    ui.device.click.assert_not_called()
    assert len(ui.offsets) <= 2


@pytest.mark.parametrize('position', [side.ACTIVATE, (207.18, 279.79)])
def test_both_original_activation_positions_retain_their_first_prompt(field, monkeypatch, position):
    ui, spec = field
    ui.minimap.position = position
    press = Mock(return_value=True)
    monkeypatch.setattr(altar, '_press', press)
    assert altar._interact_at_pillar(ui, spec, side.MAIN, altar.START_ALTAR)
    press.assert_called_once()
    assert not ui.offsets


@pytest.mark.parametrize('bad', ['jp', 'other', 'stale', 'position', 'no_nav'])
def test_unrelated_sites_keep_the_normal_entry(field, monkeypatch, bad):
    ui, spec = field
    if bad == 'jp':
        monkeypatch.setattr(side, 'game_lang', lambda: 'jp')
    if bad == 'other':
        spec = minigame_spec(10200)
    if bad == 'stale':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'no_nav':
        ui._has_nav_context.return_value = False
    assert side.open_from_south(ui, spec, spec.pos if bad == 'position' else side.MAIN) is None
    assert not ui.offsets
