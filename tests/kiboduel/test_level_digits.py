from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from alasio.base.image.imfile import image_load

from module.base.lang import set_game_lang
from tasks.kiboduel import duel, level_digits
from tasks.kiboduel.kiboduel import KiboDuel
from tasks.kiboduel.level_digits import FINE, LEVELS, LV_WIDTH, MIDDLES, SIDE, TOP, _text, level_fits, prep_level
from tests.home.test_sale import collection

# Colours of cards, by element
CARDS = (205, 92, 98), (138, 108, 88), (212, 170, 92), (100, 112, 190), (62, 140, 150), (120, 160, 92), (30, 30, 34)


def card(level, index, color, noise=3., slope=12., seed=0):
    """A prep page with a level under one card, in white on a colour that changes along the card"""
    strip = level_digits.imread(level_digits.DIGITS, cv2.IMREAD_GRAYSCALE).astype(np.float32)
    text = (strip - strip.min()) / (strip.max() - strip.min())
    width = LV_WIDTH + sum(level_digits.ADVANCE[int(c)] for c in str(level))
    x = round(MIDDLES[index])
    left = round((MIDDLES[index] - x + SIDE + .5) * FINE - width / 2)
    share = np.clip(_text(text, level, left) - .25, 0, 1)[..., None] * 1.2
    area = np.zeros((*share.shape[:2], 3), np.float32) + color
    area += np.linspace(-slope, slope, share.shape[1])[None, :, None]
    area += (255 - area) * np.clip(share, 0, 1)
    area += np.random.RandomState(seed).normal(0, noise, area.shape)
    page = np.zeros((720, 1280, 3), np.uint8)
    page[TOP:TOP + share.shape[0], x - SIDE:x + SIDE + 1] = np.clip(area, 0, 255)
    return page


@pytest.mark.parametrize('file, levels', [
    ('prep_ready.webp', [20, 20, 20, 20, 20, 20, 50, 50]), ('prep_team_short.webp', [20, 20, 20, 20, 20, 20, 0, 0])])
def test_cards(file, levels):
    image = image_load(collection(f'kiboduel/{file}'))
    assert [prep_level(image, i) for i in range(8)] == levels
    # Darker, with the noise of a stream, a little out of focus: right or not read
    noise = np.random.RandomState(0).normal(0, 4, image.shape)
    for changed in ((image * .8).astype(np.uint8), np.clip(image + noise, 0, 255).astype(np.uint8),
                    cv2.GaussianBlur(image, (3, 3), .45)):
        assert all(prep_level(changed, i) in (0, level) for i, level in enumerate(levels))


def test_every_level():
    # A level read too high would take a kibo of the deck out of what 自动放生 leaves alone
    read = 0
    for level in LEVELS:
        for index in range(8):
            found = prep_level(card(level, index, CARDS[(level + index) % len(CARDS)], seed=level), index)
            assert found in (0, level), (level, index, found)
            read += found == level
    assert read > .9 * len(LEVELS) * 8


def test_no_level():
    random = np.random.RandomState(0)
    blank = np.zeros((720, 1280, 3), np.uint8)
    for page in (blank, blank + 255, random.randint(0, 255, blank.shape, np.uint8),
                 cv2.GaussianBlur(random.randint(0, 255, blank.shape, np.uint8), (5, 5), 0)):
        assert [prep_level(page, i) for i in range(8)] == [0] * 8


def test_a_close_call_is_not_read(monkeypatch):
    page = card(59, 1, CARDS[0], noise=0)
    fits = level_fits(page, 1)
    assert prep_level(page, 1) == 59
    monkeypatch.setattr(level_digits, 'AHEAD', float(fits[58] - np.sort(fits)[-2]) + .001)
    assert prep_level(page, 1) == 0


@pytest.mark.parametrize('lang, levels', [('cn', [20] * 6 + [50, 50]), ('jp', [34] * 8)])
def test_jp_by_ocr(lang, levels, monkeypatch):
    # Its font is another one: on the pages there are (Lv.20, private) these digits tell nothing
    main = KiboDuel.__new__(KiboDuel)
    main.device = SimpleNamespace(image=image_load(collection('kiboduel/prep_ready.webp')))
    monkeypatch.setattr(duel, 'OCR_DUEL_PREP', SimpleNamespace(ocr_multi_lines=lambda crops: [('Lv.34', 1)] * 8))
    set_game_lang(lang)
    try:
        assert main.duel_prep_levels() == levels
    finally:
        set_game_lang('cn')
