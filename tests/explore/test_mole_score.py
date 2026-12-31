"""Use the opaque counters while searching. Neither a strike nor a point can be inferred from them."""
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import mole


def _frame():
    image = np.full((720, 1280, 3), 232, np.uint8)
    for x in (570, 594, 657, 681):
        image[118:145, x:x + 20] = (230, 160, 40)
        image[122:141, x+4:x+16] = 224
    return image


@pytest.mark.parametrize('case', [
    'separator', 'same', 'compression', 'digit', 'total', 'missing', 'expired', 'strike', 'shape',
])
def test_search_reuses_only_an_unchanged_counter(monkeypatch, case):
    reader = Mock(return_value=(0, 10, 10))
    monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', reader)
    counter = mole._MoleScore()
    image = _frame()
    for t in (1., 1.5):
        assert counter.current(image, t, 0, 10, False) == (0, 10, 10)
    assert reader.call_count == 2
    if case == 'separator':
        image[111:152, 628:649] = 0
    elif case == 'compression':
        image[111:152, 566:710] -= 2
    elif case in ('digit', 'total'):
        x = 594 if case == 'digit' else 681
        image[125:135, x:x+5] = 254
    elif case == 'missing':
        image[111:152, 651:710] = 255
    elif case == 'shape':
        image = image[:-1]
    reader.return_value = (1, 9, 10)
    value = counter.current(image, 8. if case == 'expired' else 2., 0, 10, case == 'strike')
    reuse = case in ('same', 'compression', 'separator')
    assert value == ((0, 10, 10) if reuse else (1, 9, 10))
    assert reader.call_count == (2 if reuse else 3)


@pytest.mark.parametrize('lang', ['cn', 'jp'])
@pytest.mark.parametrize('text,score', [
    ('001110', (0, 10, 10)), ('021110', (2, 8, 10)), ('011115', (1, 14, 15)), ('02115', (2, 13, 15)),
    ('00/08', (0, 8, 8)), ('10/10', (10, 0, 10)), ('111110', (11, -1, 10)), ('0110', (0, 0, 0)),
])
def test_the_slash_before_the_world_reads_as_ones_in_every_language(monkeypatch, lang, text, score):
    """The slash has no panel behind it. JP 12-31, three rounds: 192 of 192 pictures gave no score."""
    monkeypatch.setattr(mole, 'game_lang', lambda: lang)
    assert mole.OCR_MOLE_GOAL.format_result(text) == (score if score[1] >= 0 else (0, 0, 0))


@pytest.mark.parametrize('result', [(0, 0, 0), (1, 9, 10), (0, 8, 8), (0, 8, 10)])
def test_unconfirmed_score_never_becomes_a_reference(monkeypatch, result):
    reader = Mock(return_value=result)
    monkeypatch.setattr(mole.OCR_MOLE_GOAL, 'ocr_single_line', reader)
    image = _frame()
    counter = mole._MoleScore()
    for t in (1., 1.5, 2.):
        assert counter.current(image, t, 0, 10, False) == result
    assert reader.call_count == 3
    assert counter.peek(image, 2.1) is None


@pytest.mark.parametrize('panel', [True, False])
def test_counter_panel_stands_for_a_hidden_goal_line(panel):
    """12055 15:27: goal line .758 and 挑战目标 .760 behind a villager and a brazier, clock .996, counter clear."""
    from types import SimpleNamespace

    from assets.explore.mole.asset import MG_MOLE_TIMER

    image = _frame() if panel else np.full((720, 1280, 3), 232, np.uint8)
    ui = Mock()
    ui.device = SimpleNamespace(image=image)
    ui.appear.side_effect = lambda asset, **kw: asset == MG_MOLE_TIMER
    assert mole._counter_panel(image) == panel
    assert mole._round_hud(ui, SimpleNamespace(id=12055)) == panel
