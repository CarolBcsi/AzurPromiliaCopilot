"""
集中 (MainInput/MainScanning) on the world HUD: the eye button at the top, next to the minimap.

A tap scans SCAN_RANGE = 100 m around the character (game table `game`): an expanding wave from her feet, the scene
darkened for about 2 s with the scanned objects lit. It works walking and riding and can be used again at once
(live 12-04: two taps 2 s apart while riding both scanned; game.SCAN_CD 30000 is not a cooldown of the button). The
button turns into a glowing cyan disc for about 0.2-0.8 s after a tap: that is how a scan is told to have fired.
The homestead has no button.

    if self.appear(STROLL_SCAN):
        self.joystick.tap(SCAN_BUTTON)
    ...
    if is_scan_fired(self.device.image): ...
"""
from functools import lru_cache

import cv2
import numpy as np

from assets.stroll.asset import STROLL_SCAN
from module.base.button import get_button, least_channel

# Centre of the eye button, and the radius of its disc
SCAN_BUTTON = (303, 50)
SCAN_DISC = 20
# Cyan pixels of the glow in the disc: 145-344 in the frames 0.2-0.8 s after a tap, 0-26 otherwise (live 12-04: on
# foot, running, riding, sky and forest behind)
SCAN_GLOW = 80
# Red of the white icon in it: the glow takes it, 49-161, and leaves it on water and sky, 203-233. They have as many
# cyan pixels as the glow, 20-425
ICON_WHITE = 182


@lru_cache(maxsize=None)
def _icon():
    """
    Returns:
        np.ndarray: Mask of the inner parts of the icon, of the size of the disc
    """
    template = get_button(STROLL_SCAN).templates[0]
    x1, y1, x2, y2 = template.area
    size = 2 * SCAN_DISC + 1
    left, top = x1 - SCAN_BUTTON[0] + SCAN_DISC, y1 - SCAN_BUTTON[1] + SCAN_DISC
    mask = np.zeros((size, size), np.uint8)
    mask[top:top + y2 - y1, left:left + x2 - x1] = least_channel(template.image) > 200
    return cv2.erode(mask, np.ones((3, 3), np.uint8)) > 0


def scan_glow(image):
    """
    Returns:
        int: Pixels of the cyan glow in the disc of the button
    """
    x, y = SCAN_BUTTON
    r = SCAN_DISC
    crop = image[y - r:y + r + 1, x - r:x + r + 1].astype(np.int16)
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
    disc = xx * xx + yy * yy <= r * r
    red, green, blue = crop[..., 0], crop[..., 1], crop[..., 2]
    if np.median(red[_icon()]) >= ICON_WHITE:
        return 0
    return int(np.count_nonzero(disc & (blue > 180) & (green > 170) & (red < 140)))


def is_scan_fired(image):
    """
    Returns:
        bool: If the button glows: 集中 was used a moment ago
    """
    return scan_glow(image) >= SCAN_GLOW
