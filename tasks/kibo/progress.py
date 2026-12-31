"""
奇波星结进度: the first LIMIT star-link catches of a species each pay 星识经验 (pet.json iconographyreportreward,
100 for the first, 50 for the others), credited by the game itself at the catch. Where the screen shows the count:

- star-link mode, right of the crosshair while a kibo is locked: a card icon and 「3/5」 on a blue banner with a line
  under it as long as the count, on a gold banner without the line once all are done (lock_progress);
- the codex page of a species (tasks/codex/detail.py);
- the notice on the world HUD after the catch, 奇波星结进度 3/5 +50.

Read by the colour of the banner and the length of the line: the same in every language, no OCR.
"""
import cv2
import numpy as np

from alasio.base.image.color import rgb2luma

from assets.kibo.catch.asset import LOCK_BONUS
from module.base.button import get_button

# Star-link catches of a species that pay exp, and what they pay (pet.json iconographyreporttimes / ...reward)
LIMIT = 5
EXP = (100, 50, 50, 50, 50)

# A strip of the banner between the icon and the digits, at the two places the banner has: 14 px higher and 6 px more to
# the left when a third bonus line shows below it (累积星结加成)
STRIPS = ((746, 320, 756, 335), (740, 308, 750, 321))
# Share of the strip in the colour of the banner: solid at full opacity, none while it fades
STRIP_SHARE = 0.9
# Where the first bonus row (LOCK_BONUS) can be. The rows are ROW_STEP apart and stand around one middle: every row more
# moves the first one up by ROW_UP, a banner above them moves it down as much. Below a banner its top is at
# ROW_TOP - ROW_UP * rows, without one ROW_UP higher (140 pictures of 12-25 to 12-27, two and three rows)
ROW_AREA = (740, 312, 885, 384)
ROW_STEP = 25
ROW_UP = 12
ROW_TOP = 377
ROWS_MOST = 4
# The green arrow each row begins with: its columns, and the pixels in its colour. 18 to 70 in a row that shows, none
# where there is no row
ARROW = (720, 745)
ARROW_PIXELS = 12
# An arrow has 73 at most on 134 locks. A leaf as green as the arrows behind the rows had 185 to 269, two rows were
# taken for four (12-23)
ARROW_MOST = 110
# Bottom line of the blue banner at the two places: (its row, a row of the banner above it, x where the line of no
# catch would end), one catch is LINE_STEP longer. The banner is translucent, only the step in green against the row
# above tells the line (live 12-21: over a pink sky the line reads (90, 176, 219), over the dark (47, 197, 237))
LINES = ((338, 336, 736), (325, 323, 730))
LINE_STEP = 30.5
LINE_GREEN = 12


def lock_progress(image):
    """
    Args:
        image (np.ndarray): Screenshot of star-link mode

    Returns:
        int | None: Star-link catches of the locked species so far, 0 to LIMIT; None if no banner shows or it fades. A 0
            is a line not drawn yet or a blue scene, the game shows no number for a species never caught
    """
    for (x1, y1, x2, y2), (y, above, zero) in zip(STRIPS, LINES):
        hue, sat, val = cv2.split(cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_RGB2HSV))
        if ((hue >= 14) & (hue <= 24) & (sat > 130) & (val > 170)).mean() >= STRIP_SHARE:
            return LIMIT
        if ((hue >= 94) & (hue <= 107) & (sat > 140) & (val > 150)).mean() >= STRIP_SHARE:
            return _line_count(image, y, above, zero)
    return None


def is_numbered(image):
    """
    Args:
        image (np.ndarray): Screenshot of star-link mode, a kibo locked

    Returns:
        bool: If the bonus rows stand where they are below a banner: this species was star-linked before, whether the
            number can be read yet or not. The line under it grows for a moment (live 12-27: 1/5 read as none, and a
            second one of a kind took one of the last places)
    """
    x1, y1, x2, y2 = ROW_AREA
    luma = rgb2luma(np.ascontiguousarray(image[y1:y2, x1:x2]))
    best, top = 0, None
    for template in get_button(LOCK_BONUS).templates:
        _, similarity, _, (_, y) = cv2.minMaxLoc(cv2.matchTemplate(luma, template.image_luma, cv2.TM_CCOEFF_NORMED))
        if similarity >= template.similarity and similarity > best:
            best, top = similarity, y1 + y
    if top is None:
        return False
    return top > ROW_TOP - ROW_UP * _row_count(image, top) - ROW_UP / 2


def _row_count(image, top):
    """
    Args:
        top (int): Top of the first bonus row

    Returns:
        int: Bonus rows, 1 to ROWS_MOST. Two, as most have, while the arrow of the first one does not show itself
    """
    x1, x2 = ARROW
    hue, sat, val = cv2.split(cv2.cvtColor(image[top:top + ROW_STEP * ROWS_MOST, x1:x2], cv2.COLOR_RGB2HSV))
    green = (hue >= 60) & (hue <= 80) & (sat > 120) & (val > 170)
    count = 0
    while count < ROWS_MOST and ARROW_PIXELS <= green[ROW_STEP * count:ROW_STEP * count + 16].sum() <= ARROW_MOST:
        count += 1
    return count or 2


def _line_count(image, y, above, zero):
    """
    Returns:
        int: Catches the line under the blue banner stands for, 0 without a line
    """
    green = image[:, zero:zero + int(LIMIT * LINE_STEP), 1].astype(np.int16)
    line = green[y] - green[above] > LINE_GREEN
    count = 0
    for k in range(1, LIMIT):
        # The last LINE_STEP of the line of k catches
        part = line[int((k - 1) * LINE_STEP) + 8:int(k * LINE_STEP) - 6]
        if part.mean() < 0.6:
            break
        count = k
    return count
