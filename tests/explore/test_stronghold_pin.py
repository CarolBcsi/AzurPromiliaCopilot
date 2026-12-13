"""D at 04:53:55: 3/3, 0/1 and a distant 788m tag, not a second interaction."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.explore.nest_pin.asset import MG_NEST_DISTANCE_STAR
from assets.explore.stronghold.asset import MG_NEST_QUESTION
from module.base.button import get_button
from tasks.explore.minigames import stronghold
from tasks.explore.minigames import stronghold_pin as pin
from tasks.explore.minigames.runner import OCR_MG_INTERACT
from tasks.map.route.walk import load_walk
from tasks.map.world.world import DONE, FAILED
from tests.explore.test_stronghold import _scene

HERE = (-42.08, 1193.71)


def _session(monkeypatch, case=None, pl=20090):
    ui, spec, fix, _ = _scene(monkeypatch, pl)
    target = spec.object_world_pos(spec.objects_by_spawner(6040908)[0])
    ui.is_auto_fighting.return_value = ui.is_mounted.return_value = ui.is_flying.return_value = False
    ui._mg_is_challenge_hud.return_value = True
    ui._has_nav_context.return_value = True
    ui.nav_gate_at.return_value = case == 'gate'
    ui.nav_flight_clear_of_gates.return_value = case != 'wall'
    ui.nav_walk.side_effect = load_walk
    ui.nav_height_here.return_value = 240.8 if case == 'layer' else 241.95
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    ui.chest_count = 0
    ui.turn = 0
    if case != 'no_label':
        ui.device.image[353:376, 787:839] = get_button(MG_NEST_QUESTION).templates[0].image
    if case not in ('no_star', 'one_row'):
        x, y = (964, 181) if pl == 20322 else (965, 472)
        ui.device.image[y-16:y+16, x-16:x+16] = get_button(MG_NEST_DISTANCE_STAR).templates[0].image
    fix.position = (-43.05, 1194.36) if case == 'far' else HERE
    if pl == 20322:
        ui.nav_height_here.return_value = 233.3 if case == 'layer' else 236.28
        fix.position = (681.19, -58.48) if case == 'far' else (681., -58.48)
    ui.field_kibo_plates.side_effect = lambda: [1] if case == 'wild' else []
    ui.field_special_kibo.side_effect = lambda: 'special' if case == 'special' else None
    ui.is_mounted.return_value = case == 'mounted'
    ui.is_combo.return_value = case == 'combo'
    monkeypatch.setattr(pin, 'game_lang', lambda: 'jp' if case == 'jp' else 'cn')
    monkeypatch.setattr(stronghold, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(pin, '_close_plate', lambda _: case == 'close')
    if case == 'egg_object':
        monkeypatch.setattr(pin, 'load_objects', lambda _: SimpleNamespace(
            objects={'kibo_egg': [[-42.15, 1193.4, 241.9, 17, 550001]]}))

    def frames(**kw):
        for i in range(1 if case == 'single' else 6):
            ui.turn = i
            ui.device.image[120:280, 240:420] = 15 if case == 'frozen' else i * 40
            yield None

    def rows(_):
        action = SimpleNamespace(ocr_text='???', center=(813, 364), box=(788, 353, 839, 376), score=.69,
                                 button='treasure')
        marker = SimpleNamespace(ocr_text='788m', center=(965, 506), box=(941, 495, 990, 517), score=.99,
                                 button='pin')
        if pl == 20322 and case != 'wrong_side':
            marker = SimpleNamespace(ocr_text='1117m', center=(964, 214), box=(938, 200, 991, 228), score=.999,
                                     button='pin')
            if case == 'too_short':
                marker.ocr_text = '117m'
            if case == 'drift':
                marker.ocr_text = f'{1117 + ui.turn}m'
        if case == 'egg':
            action.ocr_text = '神秘的蛋？？'
        if case == 'extra':
            return [action, marker, SimpleNamespace(ocr_text='调查', center=(895, 476))]
        if case == 'wide':
            action.box = (780, 352, 892, 375)
        if case == 'wrong_centre':
            action.center = (813, 380)
        if case == 'weak':
            action.score = .32
        if case == 'dialogue':
            marker.ocr_text = '调查'
        if case == 'weak_pin':
            marker.score = .6
        if case == 'near_pin':
            marker.ocr_text = '1m'
        if case == 'action_position':
            marker.center = (815, 380)
        if case == 'pin_shift':
            marker.center = (960 if ui.turn % 2 else 970, 506)
        if case == 'action_shift':
            action.center = (809 if ui.turn % 2 else 817, 364)
        if case == 'nearby':
            marker.ocr_text = '神秘的蛋？？'
        if case == 'pin_box':
            marker.box = (920, 402, 990, 517)
        if case == 'changing':
            marker.ocr_text = f'{788 + ui.turn}m'
        if case == 'one_row':
            return [action]
        return [marker, action]

    ui.loop.side_effect = frames
    monkeypatch.setattr(OCR_MG_INTERACT, 'detect_and_ocr', rows)
    return ui, spec, target, fix


@pytest.mark.parametrize('bad', [
    'no_label', 'egg', 'egg_object', 'extra', 'wide', 'wrong_centre', 'weak', 'dialogue', 'weak_pin', 'near_pin',
    'action_position', 'changing', 'pin_shift', 'action_shift', 'nearby', 'pin_box', 'frozen', 'single', 'gate',
    'wall', 'layer', 'far', 'mounted', 'combo',
    'close', 'wild', 'special', 'jp', 'no_star', None,
])
def test_20090_tag_needs_a_verified_isolated_treasure(monkeypatch, bad):
    ui, spec, target, fix = _session(monkeypatch, bad)
    reader = pin.NestPin()
    seen = [reader.read(ui, spec, fix.position, target) for _ in ui.loop()]
    assert seen[0] is None
    if bad:
        assert not any(seen)
    else:
        assert seen[1:] == [(124, 'treasure')] * 5
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('bad', [
    None, 'wrong_side', 'too_short', 'drift', 'egg', 'extra', 'weak_pin', 'no_label', 'special',
    'wall', 'far', 'layer', 'close', 'wild', 'frozen', 'jp', 'mounted', 'combo', 'gate', 'weak', 'no_star',
])
def test_20322_upper_pin_needs_an_isolated_nest_and_stable_four_digit_distance(monkeypatch, bad):
    ui, spec, target, fix = _session(monkeypatch, bad, pl=20322)
    reader = pin.NestPin()
    seen = [reader.read(ui, spec, fix.position, target) for _ in ui.loop()]
    expected = [None] * 6 if bad else [None] + [(124, 'treasure')] * 5
    assert seen == expected
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl', [20090, 20322])
@pytest.mark.parametrize('case', ['aligned', 'shifted', 'opposite', 'covered', 'dim', 'label_shift', 'both_shift'])
def test_distance_star_is_bound_to_both_its_site_and_its_text(monkeypatch, pl, case):
    ui, spec, *_ = _session(monkeypatch, 'no_star', pl)
    image = ui.device.image
    rows = OCR_MG_INTERACT.detect_and_ocr(image)
    marker = rows[0]
    x, y = (964, 181) if pl == 20322 else (965, 472)
    if case == 'shifted':
        x += 2
        y -= 1
    if case == 'opposite':
        x, y = (965, 472) if pl == 20322 else (964, 181)
    if case in ('label_shift', 'both_shift'):
        marker.center = marker.center[0] + 5, marker.center[1]
        a, b, c, d = marker.box
        marker.box = a + 5, b, c + 5, d
        if case == 'both_shift':
            x += 5
    image[y-16:y+16, x-16:x+16] = get_button(MG_NEST_DISTANCE_STAR).templates[0].image
    if case == 'covered':
        image[y-6:y+6, x-6:x+6] = 0
    if case == 'dim':
        image[y-16:y+16, x-16:x+16] //= 2
    matched = pin._pin_row(image, rows, spec)
    assert bool(matched) == (case in ('aligned', 'shifted'))
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl', [20090, 20322])
def test_a_missing_marker_resets_the_confirmation_pair(monkeypatch, pl):
    ui, spec, target, fix = _session(monkeypatch, pl=pl)
    x, y = (964, 181) if pl == 20322 else (965, 472)
    reader = pin.NestPin()
    seen = []
    for _ in ui.loop():
        ui.device.image[y-16:y+16, x-16:x+16] = (
            0 if ui.turn == 1 else get_button(MG_NEST_DISTANCE_STAR).templates[0].image)
        seen.append(reader.read(ui, spec, fix.position, target))
    assert seen == [None, None, None] + [(124, 'treasure')] * 3
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('point', [HERE, (-42.18, 1194.25), (-42.88, 1194.36)])
@pytest.mark.parametrize('bad', ['wall', 'water', 'detour', 'gap', 'layer', None])
def test_20090_same_nest_requires_dry_ground_over_the_whole_short_path(monkeypatch, point, bad):
    ui, spec, target, _ = _session(monkeypatch)
    walk = ui.nav_walk(spec.plane)
    if bad == 'wall':
        ui.nav_gate_at.side_effect = lambda _, pos: pos not in (point, target[:2])
    if bad == 'water':
        monkeypatch.setattr(walk, 'line', lambda *a: SimpleNamespace(water=True))
    if bad == 'detour':
        monkeypatch.setattr(walk.mesh, 'route', lambda *a, **k: SimpleNamespace(status='mesh', points=[point]))
    if bad in ('gap', 'layer'):
        real = stronghold._dry_height
        monkeypatch.setattr(stronghold, '_dry_height', lambda mesh, p: (
            real(mesh, p) if p in (point, target[:2]) else None if bad == 'gap' else 241.5))
    assert pin._level_nest(ui, spec, point, target) is (bad is None)


@pytest.mark.parametrize('bad', ['drift', 'nan', 'gap', 'occluded', 'no_ground'])
def test_20090_reading_is_stateful_and_cannot_bridge_a_lost_view(monkeypatch, bad):
    ui, spec, target, _ = _session(monkeypatch)
    reader = pin.NestPin()
    frames = ui.loop()
    next(frames)
    assert reader.read(ui, spec, (-42.23, 1193.71), target) is None
    next(frames)
    if bad == 'occluded':
        ui.device.image[353:376, 787:839] = 0
    if bad == 'no_ground':
        ui.nav_height_here.return_value = None
    here = {'nan': (float('nan'), 1193.71), 'gap': None, 'drift': (-41.93, 1193.71)}.get(bad, HERE)
    assert reader.read(ui, spec, here, target) is None
    if bad != 'drift':
        ui.nav_height_here.return_value = 241.95
        ui.device.image[353:376, 787:839] = get_button(MG_NEST_QUESTION).templates[0].image
        next(frames)
        assert reader.read(ui, spec, HERE, target) is None
    ui.device.click.assert_not_called()


@pytest.mark.parametrize('pl', [20090, 20322])
@pytest.mark.parametrize('case', ['unconfirmed', 'partial', 'no_label', 'no_star', 'extra', 'one_row', 'confirmed'])
def test_no_treasure_credit_from_the_distance_or_a_click_alone(monkeypatch, pl, case):
    ui, spec, target, _ = _session(monkeypatch, case, pl)

    def progress(ui, groups):
        assert groups == 3
        if case == 'partial':
            return 2, 0
        return 3, int(ui.device.click.called and case in ('one_row', 'confirmed'))

    monkeypatch.setattr(stronghold, 'progress', progress)
    ui._mg_claim_all_rewards = Mock(side_effect=AssertionError)
    assert stronghold._claim(ui, spec, target, 3) == (DONE if case in ('one_row', 'confirmed') else FAILED)
    if case in ('one_row', 'unconfirmed', 'confirmed'):
        ui.device.click.assert_called_once_with('treasure')
    else:
        ui.device.click.assert_not_called()
    assert not ui.chest_count
    ui._mg_claim_all_rewards.assert_not_called()
    ui.field_fight.assert_not_called()
