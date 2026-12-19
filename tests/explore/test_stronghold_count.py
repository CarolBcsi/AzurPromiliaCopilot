"""PL11021 green counter fallback, without embedding any live captures."""
from dataclasses import replace
from unittest.mock import Mock

import numpy as np
import pytest

from tasks.explore.minigames import stronghold
from tasks.explore.minigames import stronghold_count as count
from tasks.explore.minigames.data import minigame_spec
from tasks.map.world.world import DONE, FAILED, SKIP
from tests.explore.test_stronghold import _scene

GREEN = (40, 194, 138)


@pytest.mark.parametrize('bad', [
    None, 'no_tick', 'unread', 'vertical', 'no_digit', 'red', 'shift', 'extra', 'no_treasure', 'wrong_layout',
])
def test_11020_mixed_green_counter_requires_the_whole_fraction_and_both_labels(monkeypatch, bad):
    ui, spec, *_ = _scene(monkeypatch, 11020)
    image = ui.device.image
    patch = image[249:277, 164:207]
    patch[:] = (91, 83, 53)
    patch[10:20, 8:10] = GREEN
    patch[10:12, 6:10] = GREEN
    patch[10:20, 27:29] = (146, 191, 131)
    patch[10:12, 25:29] = (146, 191, 131)
    for y in range(10):
        x = 18 if bad == 'vertical' else 18 - y // 3
        patch[10+y, x:x+2] = GREEN
    if bad == 'no_tick':
        image[254:273, 35:53] = 0
    if bad == 'no_digit':
        patch[:, 24:] = 0
    if bad == 'red':
        patch[..., 0] = 225
    if bad == 'shift':
        patch[:] = np.roll(patch, 4, axis=1)
    if bad == 'extra':
        patch[10:20, 35:38] = GREEN
    if bad == 'no_treasure':
        ui.appear.side_effect = lambda button, **kw: button != stronghold.MG_STRONGHOLD_TREASURE
    if bad == 'wrong_layout':
        spec = replace(spec, objects=spec.objects[:-1])
    direct = '111' if bad == 'unread' else '1/1'
    read = Mock(side_effect=lambda _, direct_ocr=False: direct if direct_ocr else 'i')
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', read)
    assert stronghold._objectives(ui, spec, 1) == ((1, 0) if bad is None else None)
    assert sum(bool(c.kwargs) for c in read.call_args_list) == int(bad in (None, 'unread'))


@pytest.fixture
def cliff(monkeypatch):
    ui, spec, fix, row = _scene(monkeypatch, 11021)
    fix.position = (-490.04, 140.48)
    ui.nav_height_here.return_value = 160.37
    image = ui.device.image
    image[249:277, 164:207] = (192, 221, 225)
    image[258:270, 171:175] = GREEN
    image[259:270, 190:194] = GREEN
    for dy in range(11):
        x = 181 - dy // 4
        image[259 + dy, x:x + 4] = GREEN
    monkeypatch.setattr(count, 'game_lang', lambda: 'cn')
    monkeypatch.setattr(stronghold, 'game_lang', lambda: 'cn')
    return ui, spec, fix, row


@pytest.mark.parametrize('bad', [
    'other_single', 'other_multi', 'wrong_plane', 'missing', 'changed', 'jp', 'small', 'blank', 'white', 'dark',
    'no_check', 'no_first', 'no_slash', 'no_last', 'horizontal_cut', 'vertical', 'reverse', 'hollow',
    'extra', 'off_center', 'short',
])
def test_11021_missing_or_ambiguous_strokes_never_reach_ocr(monkeypatch, cliff, bad):
    ui, spec, *_ = cliff
    image = ui.device.image
    if bad == 'other_single':
        spec = minigame_spec(11015)
    if bad == 'other_multi':
        spec = minigame_spec(11017)
    if bad == 'wrong_plane':
        spec = replace(spec, plane=101000)
    if bad == 'missing':
        spec = None
    if bad == 'changed':
        spec = replace(spec, objects=spec.objects[:-1])
    if bad == 'jp':
        monkeypatch.setattr(count, 'game_lang', lambda: 'jp')
    if bad == 'small':
        image = image[::2, ::2]
    if bad == 'blank':
        image[249:277, 164:207] = 0
    if bad == 'white':
        image[249:277, 164:207] = 255
    if bad == 'dark':
        image[249:277, 164:207] //= 2
    if bad == 'no_check':
        image[254:273, 35:53] = 0
    if bad == 'no_first':
        image[249:277, 168:176] = 0
    if bad == 'no_slash':
        image[249:277, 177:186] = 0
    if bad == 'no_last':
        image[249:277, 187:197] = 0
    if bad == 'horizontal_cut':
        image[263:265, 164:207] = 0
    if bad == 'vertical':
        image[249:277, 177:186] = 0
        image[259:270, 180:184] = GREEN
    if bad == 'reverse':
        image[259:270, 177:186] = image[259:270, 177:186][::-1].copy()
    if bad == 'hollow':
        image[260:268, 172:174] = 0
    if bad == 'extra':
        image[258:268, 201:205] = GREEN
    if bad == 'off_center':
        image[249:277, 164:207] = np.roll(image[249:277, 164:207], 3, axis=1)
    if bad == 'short':
        image[259:263, 190:194] = 0
    ocr = Mock(return_value='111')
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', ocr)
    assert count.read_green_count(image, spec) == ''
    ocr.assert_not_called()


@pytest.mark.parametrize('raw', ['111', '1/1', '1 ／ 1', '1', '11', '211', '011', '1/0', '动', '小', ''])
def test_11021_only_unambiguous_re_read_text_is_returned(monkeypatch, cliff, raw):
    ui, spec, *_ = cliff
    ocr = Mock(return_value=raw)
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', ocr)
    assert count.read_green_count(ui.device.image, spec) == (raw if raw in ('111', '1/1', '1 ／ 1') else '')
    ocr.assert_called_once()
    patch = ocr.call_args.args[0]
    assert ocr.call_args.kwargs == {'direct_ocr': True}
    assert patch.shape == (42, 64, 3) and np.all(patch[..., 0] == patch[..., 2])
    assert patch[21, 12, 0] < 30 and patch[21, 55, 0] > 225


@pytest.mark.parametrize('reason', [
    'raw_full', 'raw_zero', 'no_title', 'no_treasure', 'treasure_conflict', 'missing_found', 'no_spec',
    'other', 'missing_tick', 'unreadable', 'good',
])
def test_11021_progress_preserves_original_counts_and_checks(monkeypatch, cliff, reason):
    ui, spec, *_ = cliff
    raw = {'raw_full': '1/1', 'raw_zero': '0/1'}.get(reason, '小')
    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', lambda _: raw)
    reader = Mock(return_value='' if reason == 'unreadable' else '111')
    monkeypatch.setattr(count, 'read_green_count', reader)
    if reason == 'other':
        spec = minigame_spec(11015)
    if reason == 'no_title':
        ui.appear.side_effect = lambda b, **k: b != stronghold.MG_SUBMAP_CHALLENGE_CHECK
        ui.match_white.return_value = False
    if reason == 'no_treasure':
        ui.appear.side_effect = lambda b, **k: b != stronghold.MG_STRONGHOLD_TREASURE
    if reason in ('treasure_conflict', 'missing_found'):
        found = '' if reason == 'missing_found' else '1/1'
        monkeypatch.setattr(stronghold.OCR_STRONGHOLD_TREASURE, 'ocr_single_line', lambda _: found)
    if reason == 'missing_tick':
        ui.device.image[254:273, 35:53] = 0
    result = stronghold.progress(ui, 1) if reason == 'no_spec' else stronghold._objectives(ui, spec, 1)
    # PL20094 12-19 06:47: without the heading the counts still read
    assert result == ((1, 0) if reason in ('raw_full', 'good', 'no_title') else None)
    assert reader.call_count == int(reason in ('good', 'unreadable', 'treasure_conflict', 'no_title'))


@pytest.mark.parametrize('event', ['clear', 'no_reward', 'single', 'egg', 'wrong_layer', 'wild', 'other_action'])
def test_11021_green_count_still_needs_two_views_and_the_treasure_transition(monkeypatch, cliff, event):
    ui, spec, fix, row = cliff
    if event == 'egg':
        fix.position = (-488.58, 139.54)
    if event == 'wrong_layer':
        ui.nav_height_here.return_value = 139.36
    if event == 'wild':
        ui.field_kibo_plates.side_effect = lambda: [1] if ui._mg_move_to.called else []
    if event == 'other_action':
        row.ocr_text = '神秘的蛋？？'
    if event == 'clear':
        ui.device.click.side_effect = lambda _: ui.device.image.__setitem__(
            (slice(282, 301), slice(35, 53)), GREEN)
    reads = []

    def groups(image, direct_ocr=False):
        if not direct_ocr:
            return '动'
        reads.append(1)
        return '11' if event == 'single' and len(reads) > 1 else '111'

    monkeypatch.setattr(stronghold.OCR_STRONGHOLD_GROUPS, 'ocr_single_line', groups)
    assert stronghold.clear_stronghold(ui, spec) == {'clear': DONE, 'wild': SKIP}.get(event, FAILED)
    # 12-19 20:07:37: a stale tracked height ('wrong_layer') does not refuse a claim whose treasure row shows
    assert ui.device.click.call_count == int(event in ('clear', 'no_reward', 'wrong_layer'))
    ui.field_fight.assert_not_called()
