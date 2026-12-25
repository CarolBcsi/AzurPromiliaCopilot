"""
Where the sky shows between the ground, the trees and the rocks of a dungeon tells where she stands.

    from tasks.combat.skyline import sky_view
    line = StageRoute.of(3003).skyline             # None if the scene has none
    view = sky_view(image, marker=(724, 271))      # None without a sky
    line.misfit(view, x, z, height, camera, pitch) # share of the view that is wrong for each place, nan if not known

The marker of 前往调查 tells how far she is, but not from which side she comes: on 12-24 she thought she was 16 m
further round the third place of 10402 than she was, and ran off the root there. On 17 pictures of that day, with her
place worked out from the marker and the big tree, the sky is 0.4 to 2.4 % wrong at that place and more than 6 % where
she thought she was.

`assets/combat/route/<scene>_sky.npz` comes from dev_tools/combat_skyline_extract.py: what of the view the scene fills,
in cells of 2 x 2 degrees, seen from points 2 m apart round a way beside a drop. The scene there are the colliders, so
leaves are missing.
"""
import cv2
import numpy as np

from tasks.kibo.kibo import FOCAL_PX as FOCAL

# Degrees of the columns from the middle of the view, where they are, and the rows that are looked at
COLUMNS = np.arange(-44, 45, 2)
ACROSS = np.round(640 + FOCAL * np.tan(np.radians(COLUMNS))).astype(int).clip(0, 1279)
ROWS = np.arange(4, 592, 8)
# Degrees over the horizon of the lowest cell, of one cell, and the cells of a column: a bit each
LOW, CELL, CELLS = -20, 2, 32
# What of the view is not the scene: goals and names, the clock, the team, the buttons, she and her kibo. The marker,
# that much to the left, up, right and down
HUD = (
    (0, 0, 300, 340), (0, 0, 400, 95), (570, 100, 710, 155), (1075, 160, 1280, 312), (790, 325, 1280, 600),
    (440, 270, 840, 600))
HUD_MARKER = 45, 30, 45, 45
# The sky is the bluest of a picture at any hour, at noon (253 of 255, the rest 105) as in the evening (195 and 52):
# times it is bluer than the rest, the share of its blue a pixel has. The least share of the view: in a thicket (12-24,
# 1 to 6 %) there is none because of the leaves, that tells nothing; 9 % beside the big tree were right
SKY_BLUER, SKY_BLUE, SKY_LEAST = 1.5, 0.78, 0.08
# A cell is sky from that share of its pixels on, and none up to the rest
CLEAR = 0.8
# Metres the camera is behind her and its eye above the ground she stands on
BACK, EYE = 6., 1.8
# How much something counts where the table has sky: leaves do that
LEAVES = 0.6


def scene_part(marker=None):
    """
    Args:
        marker (tuple | None): Where the marker of the place stands

    Returns:
        np.ndarray: (ROWS, COLUMNS) if that is the scene, not something that is drawn over it
    """
    out = np.ones((len(ROWS), len(COLUMNS)), bool)
    boxes = list(HUD)
    if marker is not None:
        left, up, right, down = HUD_MARKER
        boxes.append((marker[0] - left, marker[1] - up, marker[0] + right, marker[1] + down))
    for left, top, right, bottom in boxes:
        out[np.ix_((ROWS >= top) & (ROWS < bottom), (ACROSS >= left) & (ACROSS < right))] = False
    return out


def sky_view(image, marker=None):
    """
    Args:
        image (np.ndarray): RGB, 1280x720
        marker (tuple | None): Where the marker of the place stands

    Returns:
        tuple[np.ndarray, np.ndarray] | None: (ROWS, COLUMNS) if that is sky, and scene_part(). None without enough of
            it in the view
    """
    red, green, blue = np.moveaxis(cv2.blur(image, (9, 5))[ROWS][:, ACROSS].astype(int), -1, 0)
    seen = scene_part(marker)
    values = blue[seen & (ROWS[:, None] < 420)].astype(np.uint8)
    limit, _ = cv2.threshold(values.reshape(-1, 1), 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    above, rest = values[values > limit], values[values <= limit]
    if not len(above) or not len(rest) or np.median(above) < SKY_BLUER * np.median(rest):
        return None
    sky = (blue > max(limit, SKY_BLUE * np.median(above))) & (blue >= green - 6) & (blue >= red - 6)
    return None if sky[seen].mean() < SKY_LEAST else (sky, seen)


def view_cells(view, pitch):
    """
    Args:
        view: sky_view()
        pitch (np.ndarray): Degrees the camera looks down

    Returns:
        tuple[np.ndarray, np.ndarray]: (pitch, COLUMNS) uint32, a bit for each cell that is sky, and for each that is
            something else
    """
    sky, seen = view
    up, side = ((360 - ROWS) / FOCAL)[None, :, None], np.tan(np.radians(COLUMNS))
    sin, cos = np.sin(np.radians(pitch))[:, None, None], np.cos(np.radians(pitch))[:, None, None]
    over = np.degrees(np.arctan2(up * cos - sin, np.hypot(cos + up * sin, side)))
    cell = np.floor((over - LOW) / CELL).astype(int)
    k, row, column = np.nonzero(seen & (cell >= 0) & (cell < CELLS))
    size = len(pitch), len(COLUMNS), CELLS
    at = np.ravel_multi_index((k, column, cell[k, row, column]), size)
    pixels = np.bincount(at, minlength=np.prod(size)).reshape(size)
    clear = np.bincount(at, weights=sky[row, column], minlength=np.prod(size)).reshape(size)
    bit = 1 << np.arange(CELLS, dtype=np.uint64)
    known = pixels >= 3
    return (((known & (clear >= CLEAR * pixels)) @ bit).astype(np.uint32),
            ((known & (clear <= (1 - CLEAR) * pixels)) @ bit).astype(np.uint32))


class Skyline:
    def __init__(self, file):
        with np.load(file) as data:
            # Corner of the first square and the metres of one, the height of the ground there, nan where the view is
            # not known, and the two eyes above it
            self.x, self.z, self.size = data['corner'].tolist()
            self.ground = data['ground']
            self.low, self.high = data['eyes'].tolist()
            # (byte, z, x, eye, direction), a bit for each cell the scene fills
            self.scene = np.ascontiguousarray(np.moveaxis(data['scene'], 0, -1)).view('<u4')[..., 0]

    def _square(self, x, z):
        """
        Returns:
            tuple: Row, column, if the view from there is known
        """
        rows, columns = self.ground.shape
        i, j = np.floor((z - self.z) / self.size).astype(int), np.floor((x - self.x) / self.size).astype(int)
        inside = (i >= 0) & (i < rows) & (j >= 0) & (j < columns)
        i, j = i.clip(0, rows - 1), j.clip(0, columns - 1)
        return i, j, inside & np.isfinite(self.ground[i, j])

    def known(self, x, z):
        """
        Returns:
            np.ndarray: If the view from these places is known
        """
        return self._square(x, z)[2]

    def misfit(self, view, x, z, height, camera, pitch):
        """
        Args:
            view: sky_view()
            x, z, height (np.ndarray): Places she may stand at
            camera (np.ndarray): Degrees the camera looks to from there
            pitch (np.ndarray): Degrees it looks down

        Returns:
            np.ndarray: Share of the view that is not as the scene is there, nan where that is not known
        """
        way, down = np.radians(camera), np.radians(pitch)
        behind = BACK * np.cos(down)
        i, j, known = self._square(x - np.sin(way) * behind, z - np.cos(way) * behind)
        eye = height + EYE + BACK * np.sin(down) - self.ground[i, j]
        share = np.where(known, (eye - self.low) / (self.high - self.low), 0).clip(0, 1)[:, None]
        directions = self.scene.shape[-1]
        k = np.floor((camera[:, None] + COLUMNS) % 360 * directions / 360).astype(int) % directions
        # Half a degree of pitch is one view for all
        pitches, same = np.unique(np.round(pitch * 2), return_inverse=True)
        sky, other = (cells[same] for cells in view_cells(view, pitches / 2))
        wrong = 0
        for eye, part in ((0, 1 - share), (1, share)):
            scene = self.scene[i[:, None], j[:, None], eye, k]
            wrong = wrong + part * (np.bitwise_count(scene & sky) + LEAVES * np.bitwise_count(~scene & other))
        cells = (np.bitwise_count(sky) + np.bitwise_count(other)).sum(axis=1)
        return np.where(known, wrong.sum(axis=1) / np.maximum(cells, 1), np.nan)
