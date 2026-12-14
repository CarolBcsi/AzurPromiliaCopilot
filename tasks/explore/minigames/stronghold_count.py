"""Re-read a checked group counter over leaves and bright cliff edges."""
import cv2
import numpy as np

from module.base.lang import game_lang
from tasks.explore.minigames.data import minigame_spec


def _single_pair(ink):
    """Two thin numerals and a slash sloping down to the left, all on the same baseline."""
    mask = (ink > 60).astype(np.uint8)
    stats = cv2.connectedComponentsWithStats(mask)[2][1:]
    if len(stats) != 3:
        return False
    for i, (x, y, width, height, area) in enumerate(sorted(stats.tolist())):
        if (not 3 <= width <= 6 or not 9 <= height <= 13 or not 24 <= area <= 55
                or abs(x + width / 2 - (9, 18, 28)[i]) > 1. or abs(y + height / 2 - 15) > 1.5):
            return False
        glyph = mask[y:y + height, x:x + width]
        # A vertical stroke in place of the slash must not make OCR's
        # common "111" reading look like 1/1. Reject split or hollow digits.
        starts = np.diff(glyph.astype(np.int16), axis=1, prepend=0) > 0
        if np.any(starts.sum(axis=1) != 1) or np.any(glyph[1:-1].sum(axis=1) < 2):
            return False
        lean = np.nonzero(glyph[:4])[1].mean() - np.nonzero(glyph[-4:])[1].mean()
        if not (1.2 <= lean <= 3.5 if i == 1 else abs(lean) <= 1.1):
            return False
    return True


def read_green_count(image, spec):
    """Supply raw text only. The caller still checks both counters, ticks and challenge labels."""
    from tasks.explore.minigames.stronghold import OCR_STRONGHOLD_GROUPS, _checked

    if (game_lang() != 'cn' or not spec or spec.id not in (11020, 11021) or spec.plane != 100000 or spec.type != 29
            or spec != minigame_spec(spec.id) or len(spec.objects_by_spawner(6040909)) != 1
            or [o.expand_id for o in spec.objects_by_tag('monster')] != [5359]
            or getattr(image, 'shape', None) != (720, 1280, 3) or not _checked(image, 263)):
        return ''
    x1, y1, x2, y2 = OCR_STRONGHOLD_GROUPS.area
    r, g, b = np.moveaxis(image[y1:y2, x1:x2].astype(np.int16), 2, 0)
    if spec.id == 11020:
        # 03:37:34–40: red grass behind the denominator. Preserve
        # green highlights and recover one pixel of stroke width lost
        # to compression. Require an actual diagonal before OCR.
        mask = (g >= 96) & (g-r >= 18) & (g-b >= 7)
        ink = np.where(mask, np.clip((g-68)*2.5, 0, 255), 0).astype(np.uint8)
        ink = cv2.dilate(ink, np.ones((1, 2), np.uint8))
    else:
        # 05:05:02–07: the pale leaf overlaps the slash. Keep the two
        # independent green contrasts and the antialiasing of the thin strokes.
        ink = np.clip(np.minimum(g - r - 32, 3 * (g - b) - 14) * 4, 0, 255).astype(np.uint8)
    if np.count_nonzero((g > 120) & (ink > 60)) < 60 or not _single_pair(ink):
        return ''
    enlarged = cv2.resize(255 - ink, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    raw = OCR_STRONGHOLD_GROUPS.ocr_single_line(cv2.cvtColor(enlarged, cv2.COLOR_GRAY2RGB), direct_ocr=True)
    if spec.id == 11020:
        return raw if raw.replace(' ', '') in ('1/1', '1／1') else ''
    return raw if raw.replace(' ', '') in ('1/1', '1／1', '111') else ''
