from typing import NamedTuple

import cv2

# Bars float over the enemies' heads, never this low on the screen: below is the character and the HUD
ENEMY_BAR_BOTTOM = 540
# HUD areas that are never an enemy bar: objectives and 1P row, side portraits, the skill cluster,
# the HP bar, the top right icons, the dungeon timer, the joystick
ENEMY_BAR_MASKS = [
    (0, 0, 330, 320), (1080, 160, 1280, 320), (800, 340, 1280, 720), (430, 600, 800, 720),
    (1140, 0, 1280, 80), (540, 100, 740, 150), (0, 600, 120, 720),
]


class EnemyBar(NamedTuple):
    # The red fill, the bar's frame and track are not part of it
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2


def enemy_bars(image):
    """
    HP bars over enemies: a horizontal red fill in a dark frame with the white "Lv.35" above it. Bars float
    over the enemies in the scene, their size changes with the distance; elites and bosses have theirs at
    the top of the screen. Red particles of skills have no text above them.

    Args:
        image (np.ndarray): Screenshot in RGB

    Returns:
        list[EnemyBar]: Widest first
    """
    # Above the HUD only, uint8 channels with saturating subtraction: a look of the fight by hand has ~50 ms for
    # everything (int16 copies of the whole screen took 46 ms)
    top = image[:ENEMY_BAR_BOTTOM]
    r, g, b = top[..., 0], top[..., 1], top[..., 2]
    red = cv2.bitwise_and(
        cv2.bitwise_and(cv2.compare(r, 170, cv2.CMP_GT), cv2.compare(cv2.subtract(r, g), 90, cv2.CMP_GT)),
        cv2.compare(cv2.subtract(r, b), 90, cv2.CMP_GT))
    for x1, y1, x2, y2 in ENEMY_BAR_MASKS:
        red[y1:y2, x1:x2] = 0
    red = cv2.morphologyEx(red, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 1)))
    n, _, stats, _ = cv2.connectedComponentsWithStats(red)
    bars = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if not (2 <= h <= 9 and w >= 20 and w >= 5 * h and area >= 0.6 * w * h):
            continue
        # The level text sits over the left part of the bar
        text = image[max(y - 20, 0):max(y - 2, 0), x:x + max(w * 3 // 4, 30)]
        if int((text.min(axis=2) > 200).sum()) < 8:
            continue
        # A dark frame around the fill (40-190 darker), a streak of a red aura fades into more red
        fill = image[y:y + h, x:x + w].max(axis=2).mean()
        edge = min(image[max(y - 2, 0), x:x + w].max(axis=1).mean(),
                   image[min(y + h + 1, image.shape[0] - 1), x:x + w].max(axis=1).mean())
        if edge > fill - 40:
            continue
        bars.append(EnemyBar(x, y, w, h))
    bars.sort(key=lambda bar: -bar.w)
    return bars
