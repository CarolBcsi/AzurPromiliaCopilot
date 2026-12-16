"""Verify the low tracking distance separately from the 12062 pillar interaction."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from module.ocr.ocr import BoxedResult
from tasks.explore.minigames import altar, altar_marker as marker, runner
from tasks.map.route.walk import load_walk

PILLAR = (-465.56, 414.179, 120.043)
NEAR = (-464.39, 413.36)
FAR = (-462.99, 412.04)


def _scene(tick):
    a = np.full((720, 1280, 3), 50, np.uint8)
    a[310:366, 570:632] = tick
    badge = a[476:524, 897:945]
    badge[7:36, 8:39] = (34, 157, 238)
    badge[10:22, 21:27] = 241
    badge[24:31, 12:36] = 241
    return a


def _rows():
    return [BoxedResult((782, 349, 830, 379), '开启', .999), BoxedResult((897, 522, 946, 544), '1271m', .999)]


@pytest.mark.parametrize('bad', [
    None, 'missing_pin', 'missing_stem', 'no_base', 'only_pin', 'another_action', 'second_action',
    'shift', 'different_distance', 'weak_action', 'weak_distance', 'wrong_units', 'disagree', 'jp', 'shape',
])
def test_114537_distance_requires_a_complete_pin_and_an_independent_read(monkeypatch, bad):
    image = _scene(50)
    rows = _rows()
    monkeypatch.setattr(marker, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(marker.OCR_ALTAR_LOWER_DISTANCE, 'ocr_single_line',
                        lambda _: '1272m' if bad == 'disagree' else '1271m')
    if bad == 'missing_pin':
        image[476:524, 897:945] = 50
    elif bad == 'missing_stem':
        image[486:498, 918:924] = (34, 157, 238)
    elif bad == 'no_base':
        image[500:507, 909:933] = (34, 157, 238)
    elif bad == 'only_pin':
        rows.pop(0)
    elif bad == 'another_action':
        rows[0].ocr_text = '开启宝箱'
    elif bad == 'second_action':
        rows.append(BoxedResult((782, 399, 830, 429), '调查', .999))
    elif bad == 'shift':
        rows[1] = BoxedResult((909, 522, 958, 544), '1271m', .999)
    elif bad == 'different_distance':
        rows[1].ocr_text = '1281m'
    elif bad == 'weak_action':
        rows[0].score = .89
    elif bad == 'weak_distance':
        rows[1].score = .94
    elif bad == 'wrong_units':
        rows[1].ocr_text = '1271'
    elif bad == 'shape':
        image = image[:510]
    result = marker.lower_marker(image, rows[::-1])
    assert result == (None if bad else tuple(rows))


@pytest.mark.parametrize('bad', [None, 'split', 'wrong_distance', 'missing', 'wrong_location', 'extra_action'])
def test_221607_recovers_the_stair_pin_when_the_symbol_has_no_ocr_box(monkeypatch, bad):
    image = np.full((720, 1280, 3), 50, np.uint8)
    badge = image[462:510, 920:968]
    badge[11:39, 15:30] = (34, 157, 238)
    badge[19:22, 11:37] = (34, 157, 238)
    badge[11:23, 21:25] = 240
    badge[25:28, 12:37] = 240
    badge[28:31, 35:37] = 240
    badge[23:31, 11:13] = (34, 157, 238)
    badge[23:25, 11:17] = (34, 157, 238)
    badge[29:31, 11:17] = (34, 157, 238)
    badge[0:4, 0:4] = 240
    if bad == 'split':
        badge[19:24] = 50
    if bad == 'missing':
        badge[:] = 50
    rows = [_rows()[0], BoxedResult((917, 507, 971, 532), '1271m' if bad == 'wrong_distance' else '1273m', .999)]
    if bad == 'wrong_location':
        rows[1] = BoxedResult((909, 507, 963, 532), '1273m', .999)
    if bad == 'extra_action':
        rows.append(BoxedResult((782, 399, 830, 429), '调查', .999))
    monkeypatch.setattr(marker, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(marker.OCR_ALTAR_STAIR_DISTANCE, 'ocr_single_line', lambda _: '1273m')
    assert marker.lower_marker(image, rows) == (None if bad else tuple(rows))


@pytest.mark.parametrize('bad', [
    None, 'one', 'frozen', 'late', 'slow', 'changed', 'far', 'pillar', 'unstable', 'wrong_angle',
    'lost', 'other_plane', 'wrong_floor', 'unknown_floor', 'combat', 'wild', 'rare', 'lock', 'gate', 'wall',
    'reward', 'mounted', 'low_hp', 'no_hp', 'fly_control', 'stick', 'other_site', 'mixed', 'changed_distance',
])
def test_12062_marker_cannot_replace_the_actual_verified_nearby_row(monkeypatch, bad):
    clock = SimpleNamespace(now=0.)
    monkeypatch.setattr(altar, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(marker, 'time', SimpleNamespace(monotonic=lambda: clock.now))
    monkeypatch.setattr(marker, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(marker, '_saddle_colour', lambda _: 'white')
    ui = Mock()
    ui.device = SimpleNamespace(image=None, click=Mock())
    ui.nav_walk.side_effect = load_walk
    ui.is_in_main.return_value = True
    ui.is_hp_bar.return_value = bad != 'no_hp'
    ui.hp_ratio.return_value = .88 if bad == 'low_hp' else 1.
    ui.is_world_dead.return_value = ui.is_flying.return_value = ui.is_combo.return_value = False
    ui.is_mounted.return_value = bad == 'mounted'
    ui.is_auto_fighting.return_value = False
    ui.is_field_combat.return_value = bad == 'combat'
    ui.is_field_locked_on.return_value = bad == 'lock'
    ui.is_fly_up_visible.return_value = bad == 'fly_control'
    ui.appear.side_effect = lambda button, **kw: button == marker.GET_REWARD and bad == 'reward'
    # A plain plate no longer stops a pillar press; 'wild' is now a special kibo arriving.
    ui.field_special_kibo.side_effect = lambda: 'rare' if bad in ('rare', 'wild') and ui.i else None
    ui.field_kibo_plates.return_value = []
    ui.joystick.is_down = bad == 'stick'
    ui.nav_gate_at.return_value = bad == 'gate'
    ui.nav_flight_clear_of_gates.return_value = bad != 'wall'
    ui.nav_height_here.return_value = {'unknown_floor': None, 'wrong_floor': 118.}.get(bad, 120.25)
    ui.minimap.update.side_effect = lambda *a, **k: SimpleNamespace(
        position={'far': FAR, 'pillar': (-464.84, 413.53),
                  'unstable': NEAR if not ui.i else (-464.14, 413.31)}.get(bad, NEAR),
        plane=101000 if bad == 'other_plane' else 100000, local=bad != 'lost',
        camera=310. if bad == 'wrong_angle' else 315., similarity=.965, inlier=.78)

    def frames(**kw):
        for ui.i in range(1 if bad == 'one' else 2):
            clock.now += 2.2 if bad == 'late' else .65
            ui.device.image = _scene(50 if bad == 'frozen' or not ui.i else 132)
            ui.rows = _rows()
            if ui.i and bad == 'mixed':
                ui.rows.pop()
            if ui.i and bad == 'changed_distance':
                ui.rows[1].ocr_text = '1272m'
            yield

    def distance(image):
        if bad == 'slow':
            clock.now += 1.4
        if bad == 'changed':
            ui.device.image = image.copy()
        return ui.rows[1].ocr_text

    ui.loop.side_effect = frames
    monkeypatch.setattr(marker.OCR_ALTAR_LOWER_DISTANCE, 'ocr_single_line', distance)
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda image: ui.rows)
    entrance = 10199 if bad == 'other_site' else 12062
    # Wave 9: off-slot distance labels are dropped for any entrance but 12062's own checks.
    # mg-altar7: a still view is a settled view (frozen).
    opened = bad in (None, 'other_site', 'frozen')
    assert altar._press(ui, PILLAR, altar.START_ALTAR, entrance=entrance) is opened
    if not opened:
        ui.device.click.assert_not_called()
    else:
        ui.device.click.assert_called_once()
        assert ui.device.click.call_args.args[0].area == ui.rows[0].box
    ui._mg_move_to.assert_not_called()
    ui.field_fight.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
