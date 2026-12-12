from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from tasks.explore.minigames import runner, stronghold
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import DONE, FAILED, SKIP


@pytest.mark.parametrize('digits, total, expected', [
    ('313', 3, 3), ('012', 2, 0), ('1/1', 1, 1), ('1/3', 3, 1),
    ('1/3', 2, None), ('3/2', 2, None), ('13', 3, None), ('1/10', 1, None),
])
def test_t29_hud_uses_known_number_of_groups(digits, total, expected):
    assert stronghold._counter(digits, total) == expected


def _scene(monkeypatch, pid=11018):
    spec = minigame_spec(pid)
    target = spec.object_world_pos(spec.objects_by_spawner(6040908, 6040909)[0])
    ui = Mock()
    ui.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
    ui.device.image[254:273, 35:53] = (12, 168, 96)
    ui.is_in_main.return_value = True
    ui.appear.side_effect = lambda button, **kw: button != POPUP_CONFIRM
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.loop.side_effect = lambda **kw: range(5)
    ui._mg_move_to.return_value = True
    ui.is_field_combat.return_value = False
    ui.is_combo.return_value = False
    ui.nav_height_here.return_value = target[2]
    fix = SimpleNamespace(plane=spec.plane, position=target[:2], local=True, similarity=.94, inlier=.69)
    ui.minimap.update.return_value = fix
    row = SimpleNamespace(center=(811, 364), ocr_text='???', button='treasure')
    monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [row])
    monkeypatch.setattr(stronghold, 'enemy_bars', lambda _: [])
    n = len(spec.objects_by_tag('monster'))
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', lambda _: f'{n}/{n}')
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_TREASURE, 'ocr_single_line',
                        lambda img: '1/1' if img[291, 40, 1] else '0/1')
    return ui, spec, fix, row


def test_t29_single_action_after_verified_hud_clear(monkeypatch):
    ui, spec, *_ = _scene(monkeypatch)

    def complete(button):
        assert button == 'treasure'
        ui.device.image[282:301, 35:53] = (12, 168, 96)

    ui.device.click.side_effect = complete
    assert runner.WorldMinigames.solve_t29_guarded_cage(ui, spec) == DONE
    ui.field_fight.assert_not_called()
    ui.device.click.assert_called_once_with('treasure')
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('reason', [
    'wrong_layer', 'wrong_plane', 'missing_height', 'unknown_fix', 'competing_egg', 'wrong_row',
    'dialog', 'unconfirmed_clear', 'not_full', 'no_treasure_hud', 'extra_124', 'stale',
])
def test_t29_never_selects_an_ambiguous_interaction(monkeypatch, reason):
    pid = 11021 if reason == 'competing_egg' else 11018
    ui, spec, fix, row = _scene(monkeypatch, pid)
    if reason == 'wrong_layer':
        ui.nav_height_here.return_value += 6
    elif reason == 'wrong_plane':
        fix.plane = 101000
    elif reason == 'missing_height':
        ui.nav_height_here.return_value = None
    elif reason == 'unknown_fix':
        fix.position = None
    elif reason == 'wrong_row':
        row.center = (810, 388)
    elif reason == 'dialog':
        ui.appear.side_effect = lambda *a, **k: True
    elif reason == 'unconfirmed_clear':
        ui.device.image[:] = 0
    elif reason == 'not_full':
        monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', lambda _: '1/3')
    elif reason == 'no_treasure_hud':
        ui.appear.side_effect = lambda *a, **k: False
    elif reason == 'extra_124':
        monkeypatch.setattr(runner.OCR_MG_INTERACT, 'detect_and_ocr', lambda _: [row, row])
    elif reason == 'stale':
        fix.local = False
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


def test_t29_the_nearby_egg_requires_a_different_standing_point(monkeypatch):
    ui, spec, fix, row = _scene(monkeypatch, 11021)
    target = spec.object_world_pos(spec.objects[0])
    obstacles = stronghold._other_interactions(spec, target)
    assert obstacles and stronghold._position(ui, spec, target, obstacles) is None
    fix.position = stronghold.approach_point(target, obstacles)[:2]
    assert stronghold._position(ui, spec, target, obstacles) == fix.position


@pytest.mark.parametrize('after', ['unchanged', 'disappeared', 'dialog'])
def test_t29_no_credit_without_treasure_progress(monkeypatch, after):
    ui, spec, _, row = _scene(monkeypatch)
    row.ocr_text = '打开'

    def open_treasure(_):
        if after == 'disappeared':
            ui.appear.side_effect = lambda *a, **k: False
        elif after == 'dialog':
            ui.appear.side_effect = lambda *a, **k: True

    ui.device.click.side_effect = open_treasure
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui.device.click.assert_called_once_with('treasure')
    ui._mg_claim_all_rewards.assert_not_called()


@pytest.mark.parametrize('guard', ['special', 'plates'])
def test_t29_never_provokes_wild_kibo(monkeypatch, guard):
    ui, spec, *_ = _scene(monkeypatch)
    ui.is_field_combat.return_value = True
    if guard == 'special':
        ui.field_special_kibo.return_value = (1, 2)
    else:
        ui.field_kibo_plates.return_value = [object()]
    assert stronghold.clear_stronghold(ui, spec) == SKIP
    ui.field_fight.assert_not_called()
    ui.device.click.assert_not_called()


def test_pl11018_missing_hud_reapproaches_actual_nest_once_without_input(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 11018)
    fix.position = (429.87, -381.28)
    ui.nav_height_here.return_value = 102.
    ui.loop.side_effect = lambda **kw: range(14)
    monkeypatch.setattr(stronghold, 'progress', lambda *args: None)
    assert stronghold.clear_stronghold(ui, spec) == FAILED
    ui._mg_move_to.assert_called_once()
    assert not ui._mg_move_to.call_args.kwargs['allow_fly']
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


def test_pl11021_rechecks_guard_after_detour_before_last_walk(monkeypatch):
    ui, spec, fix, _ = _scene(monkeypatch, 11021)
    target = fix.position
    fix.position = spec.pos[:2]
    attempts = []

    def step(plane, point, **kw):
        attempts.append(kw['speed'])
        fix.position = (target[0] - 3., target[1] - 4.)
        ui.field_special_kibo.return_value = 'protected'
        return False

    ui._mg_move_to.side_effect = step
    assert stronghold.clear_stronghold(ui, spec) == SKIP
    assert attempts == ['run']
    ui.device.click.assert_not_called()
    ui.field_fight.assert_not_called()


@pytest.mark.parametrize('after, active, expected', [
    ([(3, 1), None], False, DONE),
    ([(3, 1), (3, 1)], True, DONE),
    ([(3, 1), (3, 0)], True, FAILED),
    ([(3, 1), None], True, FAILED),
    ([None, None], False, FAILED),
])
def test_pl11018_one_frame_green_completion_then_quest_tracker(monkeypatch, after, active, expected):
    ui, spec, *_ = _scene(monkeypatch)
    ui._mg_is_challenge_hud.return_value = active
    readings = iter(after)
    monkeypatch.setattr(stronghold, 'progress',
                        lambda *args: next(readings, None) if ui.device.click.called else (3, 0))
    assert stronghold.clear_stronghold(ui, spec) == expected
    ui.device.click.assert_called_once_with('treasure')
