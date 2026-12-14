"""PL20393: a wild plate crossing the meadow vetoes the first 调查."""
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import runner, scarecrow as sc, scarecrow_plate as plate
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import SKIP


@pytest.mark.parametrize('point,score', [((998, 239), .686), ((1019, 238), .66), ((1042, 241), .711)])
def test_20393_meadow_plate_vetoes_even_the_first_two_weaker_frames(monkeypatch, point, score):
    spec = minigame_spec(20393)
    ui = Mock()
    ui.device.image = image = np.full((720, 1280, 3), (159, 126, 54), np.uint8)
    x, y = point
    image[y-2:y+2, x-2:x+3] = 217
    image[y:y+5, x-36:x-31] = 183
    ui.is_in_main.return_value = ui._mg_move_to.return_value = True
    ui.appear.return_value = ui.is_combo.return_value = ui.is_auto_fighting.return_value = False
    ui.field_special_kibo.return_value = None
    ui.field_kibo_plates.return_value = []
    ui.is_field_combat.return_value = False
    ui.loop.side_effect = lambda **kwargs: range(2)
    pos = spec.object_world_pos(spec.objects_by_tag('dummy')[0])
    ui.minimap.position = pos[:2]
    monkeypatch.setattr(sc, '_position', lambda _: pos[:2])
    monkeypatch.setattr(sc, '_active', lambda _: False)
    monkeypatch.setattr(sc, '_close_plate', lambda _: False)
    monkeypatch.setattr(sc, 'enemy_bars', lambda _: [])
    monkeypatch.setattr(runner, 'find_safe_interact_row', Mock(return_value=('调查', 'button')))

    def weak(frame, *, area, similarity):
        assert frame is image and area == (960, 208, 1082, 274) and similarity == .6
        return [SimpleNamespace(icon=point, similarity=score)]

    monkeypatch.setattr(plate, 'kibo_plates', weak)
    assert sc._start(ui, spec, pos) == SKIP
    runner.find_safe_interact_row.assert_not_called()
    ui.device.click.assert_not_called()
    ui.control_step.assert_not_called()
