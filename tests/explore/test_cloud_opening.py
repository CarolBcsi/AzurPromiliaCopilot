"""Reproduce the two same-line fragments at the PL20403 NPC."""
from types import SimpleNamespace

import pytest

from tasks.explore.minigames import count_cloud as cloud
from tasks.story.story import STORY_SCENE_LINE


@pytest.mark.parametrize('bad', [
    None, 'left_first', 'space', 'extra', 'weak', 'gap', 'different_row', 'moved', 'jp', 'accepted', 'other',
])
def test_only_join_the_complete_opening_on_one_line(monkeypatch, bad):
    a = SimpleNamespace(ocr_text='呱 呱' if bad == 'space' else '呱呱,', score=.994,
                        box=(555, 504, 611, 532), center=(583, 518))
    b = SimpleNamespace(ocr_text='你怎么了?', score=.999, box=(610, 501, 715, 534), center=(662, 517))
    if bad == 'weak':
        a.score = .7
    if bad == 'gap':
        b.box = (618, 501, 710, 534)
    if bad == 'different_row':
        b.center = (662, 523)
    if bad == 'moved':
        a.center = (608, 518)
    if bad == 'other':
        b.ocr_text = '有什么事?'
    rows = [a, b] if bad == 'left_first' else [b, a]
    if bad == 'extra':
        rows.append(SimpleNamespace(ocr_text='确认'))
    monkeypatch.setattr(cloud, 'game_lang', lambda: 'jp' if bad == 'jp' else 'cn')
    monkeypatch.setattr(cloud.OCR_CLOUD_LINE, 'detect_and_ocr', lambda _: rows)
    result = cloud._conversation(SimpleNamespace(device=SimpleNamespace(image=None)), bad == 'accepted')
    assert result == (('呱呱你怎么了', STORY_SCENE_LINE) if bad in (None, 'left_first', 'space') else None)
