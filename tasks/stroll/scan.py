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
import numpy as np

# Centre of the eye button, and the radius of its disc
SCAN_BUTTON = (303, 50)
SCAN_DISC = 20
# Cyan pixels of the glow in the disc: 145-344 in the frames 0.2-0.8 s after a tap, 0-26 otherwise (live 12-04: on
# foot, running, riding, sky and forest behind)
SCAN_GLOW = 80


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
    return int(np.count_nonzero(disc & (blue > 180) & (green > 170) & (red < 140)))


def is_scan_fired(image):
    """
    Returns:
        bool: If the button glows: 集中 was used a moment ago
    """
    return scan_glow(image) >= SCAN_GLOW
