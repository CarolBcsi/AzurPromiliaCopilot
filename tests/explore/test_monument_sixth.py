"""Verify the PL20388 sixth landing without pressing either of the two offers."""
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from assets.explore.monument.asset import MG_TABLET_FRONT
from module.base.button import get_button
from tasks.explore.minigames import monument, monument_sixth as sixth, runner
from tasks.explore.minigames.data import minigame_spec, solve_t13_monument_square
from tasks.map.route.walk import load_walk


def _scene():
    image = np.zeros((720, 1280, 3), np.uint8)
    stamp = get_button(MG_TABLET_FRONT).templates[0].image
    symbol = cv2.resize(stamp, None, fx=.95, fy=.95, interpolation=cv2.INTER_AREA)
    h, w = symbol.shape[:2]
    image[192:192+h, 856:856+w] = symbol
    orange = (251, 181, 120)
    tile = image[308:518, 283:648]
    tile[38:52, 124:244] = orange
    tile[50:171, 183:201] = orange
    tile[170:179, 22:320] = orange
    tile[17:22, 38:280] = 241
    return image


@pytest.mark.parametrize('bad', [
    None, 'no_colour', 'shift', 'no_stem', 'no_front', 'no_white', 'solid', 'different_colour', 'no_top',
])
def test_023019_both_the_blue_rune_and_the_raised_orange_switch_must_be_visible(bad):
    a = _scene()
    if bad == 'no_colour':
        a = cv2.cvtColor(cv2.cvtColor(a, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
    if bad == 'shift':
        a = np.roll(a, 21, axis=1)
    if bad == 'no_stem':
        a[384:449, 445:506] = 0
    if bad == 'no_front':
        a[472:502] = 0
    if bad == 'no_white':
        a[310:343] = 0
    if bad == 'solid':
        a[346:479, 310:590] = (251, 181, 120)
    if bad == 'different_colour':
        a[343:500, 300:610, 0] = 208
    if bad == 'no_top':
        a[342:370] = 0
    assert bool(sixth._rune(a) and sixth._raised(a)) is (bad is None)


def _board(monkeypatch, clock, bad):
    spec = minigame_spec(20388)
    plan = solve_t13_monument_square(spec)
    ui = Mock()
    board = monument.MonumentSquare(ui, spec)
    board.tablets = [plan[5]['to_pos'], plan[3]['to_pos']]
    ui._has_nav_context.return_value = ui.is_in_main.return_value = ui.is_hp_bar.return_value = True
    ui.is_mounted.return_value = ui.is_flying.return_value = ui.is_field_combat.return_value = False
    ui.is_world_dead.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.appear.return_value = ui.is_field_locked_on.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = 245.23
    ui.nav_gate_at.return_value = False
    ui.nav_flight_clear_of_gates.return_value = True
    ui.joystick.is_down = False
    ui.hp_ratio.return_value = 1.
    ui.minimap.position = sixth.STOP
    board._active = Mock(return_value=True)
    monkeypatch.setattr(sixth, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(monument, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(sixth, 'time', SimpleNamespace(monotonic=clock.perf_counter))
    monkeypatch.setattr(sixth.monument_corner, 'enemy_bars', lambda _: [1] if bad == 'enemy' else [])
    monkeypatch.setattr(sixth.monument_corner, '_close_plate', lambda _: bad == 'close')
    monkeypatch.setattr(monument.OCR_MONUMENT_PROGRESS, 'ocr_single_line',
                        lambda _: '1/2' if bad == 'progress' else '完成遗碑方阵修复石柱0/2')

    def frames(**kw):
        for i in range(1 if bad == 'single' else 2):
            clock.tick(2.6 if bad == 'gap' else .6)
            image = ui.device.image = _scene()
            image[150:215, 690:810] = 50 if bad == 'stale' else i * 95
            if bad == 'missing':
                image[190:291, 826:957] = 0
            if bad == 'blue':
                image[344:511, 285:615] = (84, 146, 252)
            if bad == 'drift' and i:
                ui.minimap.position = (907.29, -16.28)
            if bad == 'height':
                ui.nav_height_here.return_value = 234.9
            if bad == 'inactive' and i:
                board._active.return_value = False
            if bad == 'special' and i:
                ui.field_special_kibo.return_value = 'rare'
            if bad == 'wild' and i:
                ui.field_kibo_plates.return_value = [object()]
            if bad == 'gate':
                ui.nav_gate_at.side_effect = lambda plane, p: p == sixth.TARGET[:2]
            if bad == 'wall':
                ui.nav_flight_clear_of_gates.return_value = False
            if bad == 'hp':
                ui.hp_ratio.return_value = .7
            if bad == 'moving':
                ui.joystick.is_down = True
            if bad == 'popup':
                ui.appear.return_value = True
            if bad == 'lock':
                ui.is_field_locked_on.return_value = True
            ui.minimap.update.return_value = SimpleNamespace(
                position=ui.minimap.position, local=bad != 'global', plane=101000 if bad != 'plane' else 100000,
                similarity=.978, inlier=.67, camera=317.6 if bad == 'camera' else 261.9)
            yield

    def read(image):
        press = SimpleNamespace(ocr_text='按压', center=(808, 340), score=.99)
        push = SimpleNamespace(ocr_text='推动', center=(808, 389), score=.99)
        if bad == 'other':
            press.ocr_text = '调查'
        if bad == 'weak':
            push.score = .88
        if bad == 'swapped':
            press.center, push.center = push.center, press.center
        if bad == 'late':
            clock.tick(1.3)
        if bad == 'new_image':
            ui.device.image = image.copy()
        return [press] if bad == 'one_row' else [press, push, push] if bad == 'extra' else [push, press]

    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', read)
    ui.loop.side_effect = frames
    return ui, board, plan


@pytest.mark.parametrize('bad', [
    None, 'single', 'gap', 'stale', 'missing', 'blue', 'drift', 'height', 'inactive', 'special', 'wild',
    'wall', 'gate', 'hp', 'moving', 'popup', 'lock', 'global', 'camera', 'plane', 'progress', 'other', 'weak',
    'swapped', 'late', 'new_image', 'one_row', 'extra', 'close', 'enemy',
])
def test_023020_no_interaction_or_progress_from_the_landing_read(monkeypatch, clock, bad):
    ui, board, plan = _board(monkeypatch, clock, bad)
    board._walk = Mock(return_value=False)
    board._step_closer = Mock(return_value=False)
    board._inspect_object = Mock(return_value=False)
    board._row = Mock(side_effect=AssertionError)
    ui.camera_set.return_value = True
    ui.minimap.result.position = (906.64, -16.17)
    assert board._pose(plan[7], monument.PUSH, click=False) is (bad is None)
    assert not board.solved
    assert board.tablets == [sixth.TARGET, sixth.OTHER]
    assert board.raised == {sixth.SWITCH, (895.854, -18.089, 245.22)}
    ui.device.click.assert_not_called()
    # 02:30:10: the first inspection still faced 156°. Let the normal
    # turn to 262° finish before the read-only check at the second scale.
    ui.camera_set.assert_called_once()
    assert board._walk.call_count == board._inspect_object.call_count == 2
    ui.field_fight.assert_not_called()
    ui._mg_move_to.assert_not_called()


@pytest.mark.parametrize('bad', ['jp', 'other', 'earlier', 'solved', 'missing', 'raised', 'top', 'old', 'last'])
def test_023010_original_landing_and_final_push_paths_are_separate(monkeypatch, clock, bad):
    ui, board, plan = _board(monkeypatch, clock, bad)
    step = plan[7]
    if bad == 'jp':
        monkeypatch.setattr(sixth, 'game_lang', lambda: 'jp')
    if bad == 'other':
        board.spec = minigame_spec(20386)
    if bad == 'earlier':
        step = plan[6]
    if bad == 'solved':
        board.solved = 1
    if bad == 'missing':
        board.tablets.pop()
    if bad == 'raised':
        board.raised.clear()
    if bad == 'top':
        ui.minimap.position = (904.67, -13.92)
    if bad == 'old':
        board.tablets[0] = plan[5]['box_pos']
    if bad == 'last':
        board.tablets[1] = plan[6]['to_pos']
    assert sixth.verify_sixth(board, step) is None
    ui.loop.assert_not_called()
    ui.device.click.assert_not_called()
