"""
The nickname and the account of the player: blacked out on kept frames and kept out of the log. Players attach both
to issues.

The nickname is on the pages after a won 危机讨伐, whoever the MVP is, and on the card of the protagonist in 快捷编队.
What was read there is known until APC ends and is never written anywhere. The banner of the login SDK has digits of
the phone number of the account.
"""
import re
from functools import lru_cache

import cv2
from alasio.base.image.color import rgb2luma
from alasio.base.image.imfile import crop

# Where the pages after 危机讨伐 have it, (x1, y1, x2, y2) at 1280x720: under the big MVP, under the small one
RESULT_PLATES = (
    (830, 388, 1170, 428),
    (60, 270, 330, 302),
)
# Lower than for a click: a page taken for one of them by mistake loses two plates of its frame, a missed one a name
PLATE_SIMILARITY = 0.6
# "<phone number, its middle hidden> 欢迎回来" and the yellow 切换账号, over the first pages of the game after a start
LOGIN_BANNER = (110, 0, 1170, 124)
# The yellow button in it, and the white left of the button. From the top edge: it may be on its way in or out
LOGIN_BANNER_BUTTON = (940, 0, 1110, 124)
LOGIN_BANNER_WHITE = (720, 0, 900, 124)
HIDDEN = '***'
# A phone number as the banner has it, 123****4567
PHONE = r'(?<!\d)\d{2,4}\*{3,}\d{2,4}(?!\d)'
# Nicknames read since APC started
_names = set()


@lru_cache(maxsize=None)
def _plate_templates():
    """
    Kept while APC runs, unlike those of get_button(): an error is packed whatever was released before

    Returns:
        list[tuple[np.ndarray, tuple, tuple]]: Luma of the letters MVP, where to look for them, the plate under them
    """
    from assets.combat.finish.asset import CRISIS_MVP, CRISIS_MVP_SMALL
    from module.base.button import get_button
    return [(get_button(asset).templates[0].image_luma.copy(), tuple(asset.search), plate)
            for asset, plate in zip((CRISIS_MVP, CRISIS_MVP_SMALL), RESULT_PLATES)]


def result_plate(image):
    """
    Args:
        image (np.ndarray):

    Returns:
        tuple[int, int, int, int] | None: The plate with the nickname if this is a page after 危机讨伐
    """
    for template, search, plate in _plate_templates():
        look = rgb2luma(crop(image, search, copy=False))
        if look.shape[0] < template.shape[0] or look.shape[1] < template.shape[1]:
            continue
        if cv2.matchTemplate(look, template, cv2.TM_CCOEFF_NORMED).max() > PLATE_SIMILARITY:
            return plate
    return None


def mask_result_plates(image):
    """
    Black out both plates, the two pages fade into each other

    Args:
        image (np.ndarray): Changed in place
    """
    for x1, y1, x2, y2 in RESULT_PLATES:
        image[y1:y2, x1:x2] = 0


def is_login_banner(image):
    """
    Told by its colours: there is no text on it that is there on every start

    Args:
        image (np.ndarray):

    Returns:
        bool: If the banner of the login SDK is on the screenshot
    """
    if image.shape[:2] != (720, 1280):
        return False
    button = crop(image, LOGIN_BANNER_BUTTON, copy=False)
    yellow = (button[..., 0] > 215) & (button[..., 1] > 195) & (button[..., 2] < 150)
    white = crop(image, LOGIN_BANNER_WHITE, copy=False).min(axis=2) > 225
    rows = (yellow.mean(axis=1) > 0.5) & (white.mean(axis=1) > 0.9)
    return int(rows.sum()) >= 12


def mask_login_banner(image):
    """
    Args:
        image (np.ndarray): Changed in place
    """
    x1, y1, x2, y2 = LOGIN_BANNER
    image[y1:y2, x1:x2] = 0


def mask_private_pages(image):
    """
    Black out what only some pages show: the nickname after 危机讨伐, the phone number on the login banner

    Args:
        image (np.ndarray): Changed in place
    """
    if result_plate(image) is not None:
        mask_result_plates(image)
    if is_login_banner(image):
        mask_login_banner(image)


def learn_name(text):
    """
    Args:
        text (str): A nickname as it was read, "Lv.51 <nickname>" on the result page
    """
    text = re.sub(r'^\s*[Ll][Vv]\s*\.?\s*\d+\s*', '', text or '').strip()
    # One character or a number is also in every other line
    if len(text) > 1 and not text.isdigit():
        _names.add(text)


def learn_from_plate(image):
    """
    Read the nickname on a page after 危机讨伐, without a line in the log

    Args:
        image (np.ndarray):

    Returns:
        bool: If this is such a page
    """
    from module.ocr.models import OCR_MODEL
    plate = result_plate(image)
    if plate is None:
        return False
    text, _ = OCR_MODEL.rec(crop(image, plate))
    learn_name(text)
    return True


def hide_names(text):
    """
    Args:
        text (str | bytes): Text for the log, or a log in UTF-8

    Returns:
        str | bytes: Without the nicknames known so far, and without the phone number of the login banner
    """
    if isinstance(text, bytes):
        text = re.sub(PHONE.encode(), HIDDEN.encode(), text)
    else:
        text = re.sub(PHONE, HIDDEN, text)
    for name in sorted(_names, key=len, reverse=True):
        pattern = re.escape(name)
        # Latin letters are part of other words too
        if name[0].isascii() and name[0].isalnum():
            pattern = r'(?<![A-Za-z0-9])' + pattern
        if name[-1].isascii() and name[-1].isalnum():
            pattern += r'(?![A-Za-z0-9])'
        if isinstance(text, bytes):
            text = re.sub(pattern.encode(), HIDDEN.encode(), text)
        else:
            text = re.sub(pattern, HIDDEN, text)
    return text
