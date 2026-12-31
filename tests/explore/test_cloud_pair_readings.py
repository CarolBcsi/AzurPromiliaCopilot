"""A single recognition can confirm the same two labels. It cannot change a wave, score or tier."""
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from assets.explore.asset import MG_CLOUD_COUNTER, MG_CLOUD_PAUSED, MG_CLOUD_RUNNING
from module.base.button import get_button
from module.base.lang import set_game_lang
from tasks.explore.minigames import cloud_readings as read, count_cloud
from tasks.explore.minigames.data import minigame_spec


def _stamp(image, asset):
    template = get_button(asset).templates[0]
    x, y, x2, y2 = template.area
    image[y:y2, x:x2] = template.image


def _image(wave=1, score=0):
    image = np.zeros((720, 1280, 3), np.uint8)
    _stamp(image, MG_CLOUD_RUNNING)
    _stamp(image, MG_CLOUD_COUNTER)
    cv2.putText(image, str(wave), (616, 677), 0, .94, (251, 250, 245), 3)
    cv2.putText(image, f'{score:02}', (1119, 79), 0, 1., (251, 250, 245), 3)
    return image


@pytest.mark.parametrize('wave', [True, False])
def test_peek_is_read_only_even_between_two_confirmations(wave):
    cache = read.StableDigits(wave=wave)
    image, other = _image(), _image(3, 5)
    value = int(wave)
    ocr = Mock(return_value=value)
    assert cache.peek(image, 0.) is None
    assert cache.read(image, 1., ocr) == value
    for _ in range(3):
        assert cache.peek(image, 1.1) is None
    assert cache.peek(other, 1.2) is None
    assert cache.read(image, 1.3, ocr) == value
    assert ocr.call_count == 2
    assert cache.peek(image, 1.4) == value
    assert cache.peek(other, 1.4) is None
    assert cache.peek(image, 7.999) == value
    assert cache.peek(image, 8.) is None
    assert cache.expires == 8.
    cache.clear()
    assert cache.peek(image, 1.4) is None


@pytest.mark.parametrize('pl, wave, total, score, text', [
    (20403, 1, 4, 0, '第1/4波00'), (20403, 4, 4, 8, '第4/4波 08'),
    (20406, 3, 5, 10, '第3/5波10'), (20406, 5, 5, 18, '第5/5波18'),
])
def test_original_crops_side_by_side_with_independent_fields(monkeypatch, pl, wave, total, score, text):
    image = _image(wave, score)
    original = image.copy()
    ocr = Mock(return_value=text)
    monkeypatch.setattr(read.OCR_CLOUD_PAIR, 'ocr_single_line', ocr)
    assert read.read_cloud_pair(image, minigame_spec(pl), total, wave, score, score, score + 1,
                                confirmed=True, falling=False) == (wave, score)
    ocr.assert_called_once()
    canvas, = ocr.call_args.args
    assert canvas.shape == (57, 204, 3)
    assert np.array_equal(canvas[:, :123], original[638:695, 583:706])
    assert np.array_equal(canvas[6:50, 131:], original[44:88, 1114:1187])
    assert not canvas[:, 123:131].any()
    assert np.array_equal(image, original)


@pytest.mark.parametrize('text', [
    '第575波07', '第5/5波7', '第5/5波007', '第5/5波0 7', '第5/5波07x', '5/5波07', '第5/507',
    '第5/5波08', '第5/5波06', '第5/5波21', '第5/4波07', '第4/5波07', '第6/5波07', '第5/5波?', '',
])
def test_bad_separator_or_changed_digit_falls_back_to_separate_readers(monkeypatch, text):
    ocr = Mock(return_value=text)
    monkeypatch.setattr(read.OCR_CLOUD_PAIR, 'ocr_single_line', ocr)
    assert read.read_cloud_pair(_image(5, 7), minigame_spec(20406), 5, 5, 7, 7, 12,
                                confirmed=True, falling=False) is None
    ocr.assert_called_once()


@pytest.mark.parametrize('bad', [
    'other', 'stale', 'paused', 'no_running', 'no_counter', 'blank_wave', 'blank_score', 'small', 'type',
    'first', 'falling', 'different', 'taps', 'total', 'zero_wave', 'extra_wave', 'missing', 'boolean',
    'bronze_edge', 'silver_edge', 'gold_edge', 'gold', 'last_board',
])
def test_unknown_or_sensitive_frames_do_not_even_request_joint_ocr(monkeypatch, bad):
    ocr = Mock()
    monkeypatch.setattr(read.OCR_CLOUD_PAIR, 'ocr_single_line', ocr)
    pl = 20403 if bad == 'last_board' else 20406
    spec = minigame_spec(pl)
    total, wave = (4, 1) if pl == 20403 else (5, 1)
    score = {'bronze_edge': 6, 'silver_edge': 13, 'gold_edge': 19, 'gold': 21, 'last_board': 9}.get(bad, 4)
    last_score, taps = score, score + 1
    image = _image(wave, score)
    if bad == 'other':
        spec = minigame_spec(20404)
    if bad == 'stale':
        spec = replace(spec, int_param='')
    if bad == 'paused':
        _stamp(image, MG_CLOUD_PAUSED)
    if bad == 'no_running':
        image[:77, :80] = 0
    if bad == 'no_counter':
        image[:108, 970:1090] = 0
    if bad == 'blank_wave':
        image[638:695, 583:706] = 0
    if bad == 'blank_score':
        image[44:88, 1114:1187] = 0
    if bad == 'small':
        image = image[:600]
    if bad == 'type':
        image = image.astype(np.float32)
    if bad == 'different':
        last_score += 1
    if bad == 'taps':
        taps = score - 1
    if bad == 'total':
        total = 4
    if bad == 'zero_wave':
        wave = 0
    if bad == 'extra_wave':
        wave = 6
    if bad == 'missing':
        last_score = None
    if bad == 'boolean':
        wave = True
    assert read.read_cloud_pair(image, spec, total, wave, score, last_score, taps,
                                confirmed=bad != 'first', falling=bad == 'falling') is None
    ocr.assert_not_called()


@pytest.mark.parametrize('case', ['same', 'change', 'score', 'pause', 'unreadable'])
def test_rail_keeps_independent_reads_for_transitions_and_penalties(monkeypatch, case):
    from tasks.explore.minigames import count_cloud, solvers_extra
    from tests.explore.test_minigame_count_cloud import _rail

    ui = _rail(monkeypatch, [])
    scenes = ['running', 'running', 'running', 'world']
    if case == 'pause':
        scenes.insert(2, 'pause')

    def frames(**kw):
        for scene in scenes:
            ui.page = scene
            ui.now += 3.
            ui.device.image = _image()
            yield None

    ui.loop = frames
    wave = Mock(side_effect=['第1/5波', '第1/5波', '第2/5波' if case == 'change' else '第1/5波'])
    score = Mock(side_effect=['00', '00', '01' if case == 'score' else '00'])
    pair = Mock(return_value={'change': '第2/5波00', 'score': '第1/5波01', 'unreadable': ''}.get(case, '第1/5波00'))
    monkeypatch.setattr(count_cloud.OCR_CLOUD_WAVE, 'ocr_single_line', wave)
    monkeypatch.setattr(solvers_extra.OCR_T41_SCORE, 'ocr_single_line', score)
    monkeypatch.setattr(read.OCR_CLOUD_PAIR, 'ocr_single_line', pair)
    monkeypatch.setattr(count_cloud, 'cloud_targets', lambda *a, **k: [])
    result = count_cloud._count(ui, minigame_spec(20406), 5, 21, 32)
    assert result == (2 if case == 'change' else 1, 0, 0)
    assert wave.call_count == score.call_count == (2 if case == 'same' else 3)
    assert pair.call_count == (0 if case == 'pause' else 1)
    ui.device.click.assert_not_called()


@pytest.fixture
def jp():
    set_game_lang('jp')
    yield
    set_game_lang('cn')


@pytest.mark.parametrize('text, wave', [
    ('第1/4ウェーブ', 1), ('第4/4ウェ-', 4), ('第3/4ウェー', 3), ('4/4ウェ-', None), ('第1/5ウェーブ', None),
])
def test_the_wave_of_jp_is_longer(monkeypatch, jp, text, wave):
    """20403 12-31: the area of 第1/4波 cut 第 off, four waves without a tap and then the stuck timer."""
    monkeypatch.setattr(read.OCR_CLOUD_WAVE, 'ocr_single_line', lambda _: text)
    assert read.OCR_CLOUD_WAVE.area == (545, 638, 744, 695)
    assert count_cloud._read_wave(SimpleNamespace(device=SimpleNamespace(image=None)), 4) == wave
    left, right = read.wave_x()
    ocr = Mock(return_value='第4/4ウェーブ08')
    monkeypatch.setattr(read.OCR_CLOUD_PAIR, 'ocr_single_line', ocr)
    image = np.zeros((720, 1280, 3), np.uint8)
    cv2.putText(image, '4', (578, 677), 0, .94, (251, 250, 245), 3)
    assert read.StableDigits(wave=True)._marks(image) is not None
    assert right - left == 199 and read.OCR_CLOUD_PAIR.area == (0, 0, 280, 57)


def test_the_place_of_the_wave_goes_back_to_cn():
    assert read.OCR_CLOUD_WAVE.area == (583, 638, 706, 695) and read.OCR_CLOUD_PAIR.area == (0, 0, 204, 57)
