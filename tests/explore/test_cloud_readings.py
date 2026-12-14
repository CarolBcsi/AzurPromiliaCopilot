"""Caching an unchanged digit cannot establish a second, independent OCR confirmation."""
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

from tasks.explore.minigames.cloud_readings import StableDigits


def _counter(wave, digit):
    a = np.zeros((720, 1280, 3), np.uint8)
    if wave:
        cv2.putText(a, str(digit), (616, 677), 0, .94, (251, 250, 245), 3)
    else:
        cv2.putText(a, f'{digit:02}', (1119, 79), 0, 1., (251, 250, 245), 3)
    return a


@pytest.mark.parametrize('wave', [True, False])
@pytest.mark.parametrize('case', ['reused', 'changed', 'noise', 'flat', 'invalid', 'expired', 'clear', 'small'])
def test_only_two_matching_reads_on_the_same_digit_can_skip_ocr(wave, case):
    cache = StableDigits(wave=wave)
    image = _counter(wave, 3)
    ocr = Mock(return_value=3)
    assert cache.read(image, 0., ocr) == 3
    assert cache.read(image, 1., ocr) == 3
    assert ocr.call_count == 2
    next_image = image.copy()
    if case == 'changed':
        next_image = _counter(wave, 8)
    if case == 'invalid':
        cache.clear()
        assert cache.read(next_image, 1.5, lambda: None) is None
    if case == 'noise':
        next_image = np.clip(next_image.astype(int) + 2, 0, 255).astype(np.uint8)
    if case == 'flat':
        next_image.fill(213)
    if case == 'small':
        next_image = next_image[:600]
    if case == 'clear':
        cache.clear()
    ocr.return_value = 8
    use = case in ('reused', 'noise')
    assert cache.read(next_image, 9. if case == 'expired' else 2., ocr) == (3 if use else 8)
    assert ocr.call_count == (2 if use else 3)


@pytest.mark.parametrize('wave', [True, False])
def test_unstable_ocr_and_overlapping_digits_always_recheck(wave):
    cache = StableDigits(wave=wave)
    ocr = Mock(side_effect=[1, 7, 1, None, 1, 1])
    image = _counter(wave, 1)
    assert [cache.read(image, i, ocr) for i in range(7)] == [1, 7, 1, None, 1, 1, 1]
    assert ocr.call_count == 6
