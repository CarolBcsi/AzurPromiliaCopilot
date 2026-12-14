"""PL20354 investigation stays off when the wheat weakens the wild nameplate contrast."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from assets.kibo.plate.asset import KIBO_PLATE_ICON
from module.base.button import get_button
from tasks.explore.minigames import runner, scarecrow, scarecrow_plate
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import SKIP


@pytest.mark.parametrize('point', [(574, 345), (532, 332), (490, 324), (477, 333)])
def test_20354_search_covers_the_observed_path_with_the_original_icon(point):
    frame = np.full((720, 1280, 3), (135, 131, 75), np.uint8)
    assert not scarecrow_plate.wheat_plate(frame)
    x, y = point
    frame[y-8:y+8, x-8:x+8] = get_button(KIBO_PLATE_ICON).templates[0].image
    assert scarecrow_plate.wheat_plate(frame)


@pytest.mark.parametrize('case', ['wheat', 'card', 'level', 'strong', 'second'])
def test_20354_either_a_white_card_or_a_level_can_veto_entry(monkeypatch, case):
    frame = np.full((720, 1280, 3), (135, 131, 75), np.uint8)
    hits = [SimpleNamespace(icon=(574, 345), similarity=.70 if case == 'strong' else .531)]
    if case == 'card':
        frame[345, 574] = 196
    if case == 'level':
        frame[345, 543] = 196
    if case == 'second':
        hits.append(SimpleNamespace(icon=(477, 333), similarity=.53))
        frame[333, 477] = 196
    monkeypatch.setattr(scarecrow_plate, 'kibo_plates', lambda *args, **kw: hits)
    assert scarecrow_plate.wheat_plate(frame) == (case != 'wheat')


@pytest.mark.parametrize('event', [
    'weak_first', 'weak_second', 'weak_empty', 'wild', 'large', 'special', 'different', 'jp', 'active', 'clear',
])
def test_only_the_20354_startup_adds_a_veto_without_moving_or_starting_combat(monkeypatch, event):
    spec = minigame_spec(20355 if event == 'different' else 20354)
    dummy = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    ui = Mock()
    ui.is_in_main.return_value = ui._mg_move_to.return_value = True
    ui.is_combo.return_value = ui.is_auto_fighting.return_value = ui.is_field_combat.return_value = False
    ui.appear.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.minimap.position = (dummy[0] + 1., dummy[1])
    ui.minimap.update.return_value = SimpleNamespace(position=ui.minimap.position, similarity=.98, inlier=.65)
    ui.device.image = np.zeros((720, 1280, 3), np.uint8)
    monkeypatch.setattr(scarecrow, 'game_lang', lambda: 'jp' if event == 'jp' else 'cn')
    monkeypatch.setattr(scarecrow, '_active', lambda _: event == 'active')
    monkeypatch.setattr(scarecrow, '_close_plate', lambda _: event == 'large' and ui.index == 1)
    monkeypatch.setattr(scarecrow, 'enemy_bars', lambda _: [])
    reader = Mock(return_value=None if event == 'weak_empty' else ('调查', 'investigate'))
    monkeypatch.setattr(runner, 'find_safe_interact_row', reader)

    def frames(**kw):
        for ui.index in range(2):
            if event == 'wild' and ui.index == 1:
                ui.field_kibo_plates.return_value = [object()]
            if event == 'special' and ui.index == 1:
                ui.field_special_kibo.return_value = 'rare'
            yield

    def plates(image, *, area, similarity):
        assert image is ui.device.image and area == (452, 300, 608, 372) and similarity == .52
        if event == 'clear' or (event in ('weak_second', 'special', 'wild', 'large') and not ui.index):
            return []
        image[345, 574] = 196
        return [SimpleNamespace(icon=(574, 345), similarity=.531)]

    ui.loop.side_effect = frames
    detect = Mock(side_effect=plates)
    monkeypatch.setattr(scarecrow_plate, 'kibo_plates', detect)
    result = scarecrow._start(ui, spec, dummy)
    if event in ('different', 'jp', 'clear'):
        assert result == 'triggered'
        ui.device.click.assert_called_once_with('investigate')
    else:
        assert result == ('active' if event == 'active' else SKIP)
        ui.device.click.assert_not_called()
    if event in ('different', 'jp', 'active'):
        detect.assert_not_called()
    if event in ('weak_empty', 'weak_first'):
        reader.assert_not_called()
    if event in ('wild', 'special', 'large'):
        assert detect.call_count == 1
    ui._mg_face_nearby.assert_not_called()
    ui.field_fight.assert_not_called()
    ui.control_step.assert_not_called()
