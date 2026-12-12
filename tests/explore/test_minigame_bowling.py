from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from assets.base.popup.asset import POPUP_CONFIRM
from assets.explore.asset import MG_BOWLING_ROLL
from tasks.explore.minigames import bowling
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import FAILED


def test_pl12036_uses_ten_barrels_instead_of_eleven_rails():
    spec = minigame_spec(12036)
    assert len(spec.objects_by_tag('Rebound0')) == 11
    assert len(spec.objects_by_tag('blq')) == 10
    lanes = bowling.bowling_lanes(spec)
    assert lanes[0][0] == pytest.approx(22.35, abs=0.1)
    assert lanes[0][2] == 4
    no_rails = tuple(o for o in spec.objects if o.tag != 'Rebound0')
    assert bowling.bowling_lanes(replace(spec, objects=no_rails)) == lanes
    assert not bowling.bowling_lanes(replace(spec, objects=tuple(o for o in spec.objects if o.tag != 'blq')))


@pytest.mark.parametrize('text, rolls', [('313', 3), ('2/3', 2), ('3/8', None), ('13', None), ('4/3', None)])
def test_bowling_validates_both_hud_counters(monkeypatch, text, rolls):
    monkeypatch.setattr(bowling.OCR_BARRELS, 'ocr_single_line', lambda _: (0, 10, 10))
    monkeypatch.setattr(bowling.OCR_ROLLS, 'ocr_single_line', lambda _: text)
    assert bowling.read_rolls(None, 10) == ((0, rolls) if rolls is not None else None)
    assert bowling.read_rolls(None, 6) is None


def test_bowling_new_roll_requires_actual_attempt_consumption_and_active_hud(monkeypatch):
    ui = SimpleNamespace(loop=lambda **kw: range(4), device=SimpleNamespace(image=None))
    ui.appear = lambda asset: asset == MG_BOWLING_ROLL
    ui._mg_is_challenge_hud = lambda: True
    monkeypatch.setattr(bowling, 'read_rolls', lambda *args: (3, 2))
    assert bowling.wait_for_roll(ui, 10, 2, 1) == (3, 2)
    assert bowling.wait_for_roll(ui, 10, 1, 1) is None
    assert bowling.wait_for_roll(ui, 10, 2, 4) is None
    ui.appear = lambda asset: asset in (POPUP_CONFIRM, MG_BOWLING_ROLL)
    assert bowling.wait_for_roll(ui, 10, 2, 1) is None


def test_missing_transformation_never_sends_touch():
    ui = Mock()
    ui._mg_trigger_prompt.return_value = '奇波变身'
    ui.loop.return_value = range(4)
    ui.appear.return_value = False
    assert bowling.play_bowling(ui, minigame_spec(12036)) == FAILED
    ui.device.touch.down.assert_not_called()
    ui._mg_claim_all_rewards.assert_not_called()
