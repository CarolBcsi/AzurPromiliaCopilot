import cv2
import numpy as np


def red_dots(image, area):
    """
    Red notice dots in an area, the small red diamonds with a white "!" at the corner of a tab.
    Same colour rule as `tasks.daily.activity.red_count()`. A dot is a compact blob of 10-17 px;
    the red italic NEW tags beside it are 30 px wide, banners and highlighted text are larger.

    Args:
        image (np.ndarray): Screenshot
        area (tuple[int, int, int, int]):

    Returns:
        list[tuple[int, int]]: Centres of the dots on the screenshot, from top to bottom
    """
    x1, y1, x2, y2 = area
    pixels = image[y1:y2, x1:x2].astype(np.int16)
    r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
    mask = ((r > 180) & (r - g > 60) & (r - b > 50)).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    dots = []
    for x, y, w, h, n in stats[1:]:
        if 10 <= w <= 17 and 10 <= h <= 17 and abs(int(w) - int(h)) <= 3 and n >= 60:
            dots.append((int(x + x1 + w // 2), int(y + y1 + h // 2)))
    dots.sort(key=lambda dot: dot[1])
    return dots
