"""
The ground around the character in 建造模式 and 耕作模式, read from the screen.

Both modes look along the grid of the homestead from behind and above the character, the same camera (live captures
of 2026-12-03 23:12, the four of a 元素星楔 placement and the ones of the farm mode): the grid lines that run away
from the camera meet at the vanishing point, about (583, 191); the others are rows. With metres X to the right of the
camera's axis and Z in front of it, a ground point is on the screen at

    x = vx + 703 * X / Z,   y = vy + 2637 / Z

(1 m cells, 106.5 px apart on row 590; the rows 517 and 563 of a capture one metre apart). The feet of the character
are at (636, 470): 9.45 m in front of the camera, 0.7 m to the right of its axis. Seen from there, a cell is red where
something stands (the footprints that light up in 建造模式), green grid where it is free; most of the ground in front
of the character is hidden by what stands there, the free ground behind it (towards the camera) is in view.
"""
import cv2
import numpy as np

# The camera of the two modes
VANISH = (583, 191)
FOCAL = 703
ROW = 2637
FEET = (636, 470)
# The screen the ground is read on: above the 快捷栏 and the soil cards, left of the skill buttons
GROUND_AREA = (0, 300, 880, 595)


def grid_mask(image):
    """
    Args:
        image (np.ndarray): RGB screenshot

    Returns:
        np.ndarray: uint8, 255 on the lines of the grid: thin lines a little greener than the grass around them; the
            grid is drawn on the building areas only
    """
    image = image.astype(np.float32)
    r, g, b = image[..., 0], image[..., 1], image[..., 2]
    mask = (((g - cv2.blur(g, (9, 9))) > 10) & ((g - r) > 35) & ((g - b) > 55)).astype(np.uint8) * 255
    x1, y1, x2, y2 = GROUND_AREA
    area = np.zeros_like(mask)
    area[y1:y2, x1:x2] = mask[y1:y2, x1:x2]
    return area


def grid_vanish(image, mask=None):
    """
    The vanishing point of the grid lines that run away from the camera, the camera turns a little on its way.

    Args:
        image (np.ndarray): RGB screenshot
        mask (np.ndarray): grid_mask() of it, if made already

    Returns:
        tuple[float, float]: (x, y), VANISH if too few lines are in view
    """
    mask = grid_mask(image) if mask is None else mask
    lines = cv2.HoughLinesP(mask, 1, np.pi / 720, threshold=35, minLineLength=50, maxLineGap=10)
    if lines is None:
        return VANISH
    rows, values = [], []
    for lx1, ly1, lx2, ly2 in lines.reshape(-1, 4).astype(float):
        if abs(ly2 - ly1) < 0.3 * abs(lx2 - lx1):
            # a row
            continue
        a, b = ly2 - ly1, lx1 - lx2
        n = np.hypot(a, b)
        rows.append([a / n, b / n])
        values.append((a * lx1 + b * ly1) / n)
    if len(rows) < 3:
        return VANISH
    point = np.linalg.lstsq(np.array(rows), np.array(values), rcond=None)[0]
    # far off: lines of something else
    if abs(point[1] - VANISH[1]) > 30 or abs(point[0] - VANISH[0]) > 200:
        return VANISH
    return float(point[0]), float(point[1])


def ground_to_screen(dx, dz, vanish=VANISH):
    """
    Args:
        dx (float): Metres to the right of the character, as the camera looks
        dz (float): Metres in front of it, negative towards the camera
        vanish (tuple[float, float]): See grid_vanish()

    Returns:
        tuple[float, float]: (x, y) on the screen
    """
    vx, vy = vanish
    z = ROW / (FEET[1] - vy) + dz
    x = (FEET[0] - vx) * (ROW / (FEET[1] - vy)) / FOCAL + dx
    return vx + FOCAL * x / z, vy + ROW / z


def cell_state(image, dx, dz, vanish=VANISH):
    """
    Args:
        image (np.ndarray): RGB screenshot of 建造模式 or 耕作模式
        dx, dz (float): Middle of a cell, see ground_to_screen()
        vanish (tuple[float, float]): See grid_vanish()

    Returns:
        bool | None: True if grass (free, if it is in a building area), False if something stands there (red), None
            if hidden or off view
    """
    x, y = (int(round(v)) for v in ground_to_screen(dx, dz, vanish))
    x1, y1, x2, y2 = GROUND_AREA
    if not (x1 + 5 <= x < x2 - 5 and y1 + 4 <= y < y2 - 4):
        return None
    patch = image[y - 3:y + 4, x - 4:x + 5].reshape(-1, 3).astype(int)
    r, g, b = patch[:, 0], patch[:, 1], patch[:, 2]
    if ((r > g + 25) & (r > 120)).mean() > 0.5:
        return False
    if ((g > r + 12) & (g > b + 30)).mean() > 0.6:
        return True
    return None


def ground_cells(image, inside=None, reach=6):
    """
    Args:
        image (np.ndarray): RGB screenshot of 建造模式 or 耕作模式
        inside (callable): inside(dx, dz) -> bool, if a cell is in a building area (from HomeBlock and where the
            character stands), None to take every grass cell
        reach (int): Metres in front of and behind the character, twice that sideways

    Returns:
        dict[tuple[int, int], bool]: (dx, dz) of the cells around the character in view -> free; the cells hidden,
            off the screen, or grass out of the building areas, are left out
    """
    vanish = grid_vanish(image)
    out = {}
    for dz in range(-reach, reach + 1):
        for dx in range(-reach * 2, reach * 2 + 1):
            state = cell_state(image, dx, dz, vanish)
            if state is None or (state and inside is not None and not inside(dx, dz)):
                continue
            out[(dx, dz)] = state
    return out


def free_block(cells, size):
    """
    The nearest place where a footprint of `size` has free cells all over, from what is in view.

    Args:
        cells (dict[tuple[int, int], bool]): See ground_cells()
        size (tuple[int, int]): Footprint, its long side is used both ways

    Returns:
        tuple[int, int] | None: (dx, dz) of the middle of the block, the character's own place left out
    """
    side = max(size)
    half = side // 2
    best = None
    for (dx, dz), free in cells.items():
        if not free or (dx, dz) == (0, 0):
            continue
        block = [(dx + i, dz + j) for i in range(-half, side - half) for j in range(-half, side - half)]
        if all(cells.get(cell) for cell in block):
            distance = abs(dx) + abs(dz)
            if best is None or distance < best[0]:
                best = (distance, (dx, dz))
    return None if best is None else best[1]
