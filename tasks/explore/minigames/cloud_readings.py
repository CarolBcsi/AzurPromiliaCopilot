"""Skip redundant OCR only for counters already confirmed twice on this rail."""
import re

import cv2
import numpy as np

from assets.explore.asset import MG_CLOUD_COUNTER, MG_CLOUD_PAUSED, MG_CLOUD_RUNNING
from module.base.button import get_button
from module.base.lang import game_lang, on_lang_change
from module.ocr.ocr import Ocr
from tasks.explore.minigames.data import minigame_spec

# 第1/4波 stands in the middle of the bar. 第1/4ウェーブ of JP is three letters longer, half of them on each side, and it
# is read ウェ- or ウェーブ
WAVE_X = (583, 706)
WAVE_WIDER_JP = 38
WAVE = r'第([1-9])/([1-9])(?:波|ウ[ェエ][-ー一]?ブ?)'
# The score beside it on one picture
SCORE_GAP, SCORE_WIDTH = 8, 73
OCR_CLOUD_WAVE = Ocr((583, 638, 706, 695), name='OCR_CLOUD_WAVE')
OCR_CLOUD_PAIR = Ocr((0, 0, 204, 57), name='OCR_T41_WAVE_SCORE')


def wave_x():
    """
    Returns:
        tuple[int, int]: Left and right of the text of the wave
    """
    wider = WAVE_WIDER_JP if game_lang() == 'jp' else 0
    return WAVE_X[0] - wider, WAVE_X[1] + wider


@on_lang_change
def _place(lang):
    left, right = wave_x()
    OCR_CLOUD_WAVE.area = (left, 638, right, 695)
    OCR_CLOUD_PAIR.area = (0, 0, right - left + SCORE_GAP + SCORE_WIDTH, 57)


_place(game_lang())


class StableDigits:
    """Keep the original image as a reference. A changed digit always needs two new OCR reads."""

    def __init__(self, *, wave=False):
        self.wave = wave
        self.clear()

    def clear(self):
        self.first = self.reference = self.value = None
        self.expires = 0.

    def _marks(self, image):
        if getattr(image, 'shape', None) != (720, 1280, 3) or image.dtype != np.uint8:
            return None
        # The wave number changes independently of the progress bar
        # running behind it. The score is on an opaque badge.
        x = wave_x()[0] + 32
        roi = image[648:684, x:x + 27] if self.wave else image[49:85, 1116:1180]
        ink = roi.min(axis=2)
        if ink.std() < 36.:
            return None
        white = cv2.inRange(ink, 181, 255)
        if not (55 if self.wave else 190) <= cv2.countNonZero(white) <= .65 * white.size:
            return None
        return ink, white

    def _same(self, reference, current):
        if reference is None or current is None:
            return False
        ink, white = current
        delta = cv2.countNonZero(cv2.absdiff(reference[1], white))
        if delta > (15 if self.wave else 24):
            return False
        return cv2.matchTemplate(ink, reference[0], cv2.TM_CCOEFF_NORMED)[0, 0] >= (.975 if self.wave else .993)

    def peek(self, image, stamp):
        """Check reuse without advancing either confirmation or expiry."""
        if stamp < self.expires and self.reference is not None and self._same(self.reference, self._marks(image)):
            return self.value
        return None

    def read(self, image, stamp, reader):
        current = self._marks(image)
        if stamp < self.expires and self._same(self.reference, current):
            return self.value
        value = reader()
        if current is None or value is None:
            self.clear()
            return value
        if (self.first is not None and value == self.value and self._same(self.first, current)
                and stamp < self.expires):
            self.reference = self.first
        else:
            self.reference = None
            self.first = current
            self.value = value
            self.expires = stamp + 7.
        return value


def read_cloud_pair(image, spec, total, wave, score, last_score, taps, *, confirmed, falling):
    """Only when both readers need OCR. Leave transitions, penalties and tier changes to the separate readers."""
    if (not confirmed or falling or spec.id not in (20403, 20406)
            or spec.type != 41 or spec.plane != 101000 or spec != minigame_spec(spec.id)
            or not all(type(v) is int for v in (total, wave, score, last_score, taps)) or last_score != score
            or not 1 <= wave <= total or not 0 <= score <= taps):
        return None
    expected, bronze, silver, gold = (4, 4, 7, 11) if spec.id == 20403 else (5, 7, 14, 21)
    if total != expected or score >= gold - 2 or score in (bronze - 1, silver - 1):
        return None
    if (StableDigits(wave=True)._marks(image) is None or StableDigits()._marks(image) is None
            or not get_button(MG_CLOUD_COUNTER).match(image) or not get_button(MG_CLOUD_RUNNING).match(image)
            or get_button(MG_CLOUD_PAUSED).match(image)):
        return None
    # Keep both labels at native resolution. 波 must separate the
    # denominator and the two-digit score, even when the score is 00.
    left, right = wave_x()
    width = right - left
    canvas = np.zeros((57, width + SCORE_GAP + SCORE_WIDTH, 3), np.uint8)
    canvas[:, :width] = image[638:695, left:right]
    canvas[6:50, width + SCORE_GAP:] = image[44:88, 1114:1187]
    text = OCR_CLOUD_PAIR.ocr_single_line(canvas).strip()
    match = re.fullmatch(WAVE + ' *([0-9]{2})', text)
    if not match:
        return None
    current, required, count = map(int, match.groups())
    return (current, count) if (current, required, count) == (wave, total, score) else None
