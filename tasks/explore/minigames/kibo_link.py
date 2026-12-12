"""Recognise a complete 奇波好伙伴 deal and check each pair against the next frame."""
from dataclasses import dataclass

import cv2
import numpy as np

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.button import ClickButton
from tasks.map.world.world import FAILED


def _layout(image, width, height, disabled, roi):
    """Fit the white card faces to the actual grid. PL20280 has a fully empty middle column."""
    if not isinstance(image, np.ndarray) or image.ndim != 3 or image.shape[2] != 3:
        return None
    left, top, right, bottom = roi
    if image.shape[0] < bottom or image.shape[1] < right:
        return None
    mask = cv2.inRange(image[top:bottom, left:right], (225, 225, 225), (255, 255, 255))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    faces = [(int(left + x + w // 2), int(top + y + h // 2))
             for x, y, w, h, area in stats[1:]
             if 44 <= w <= 67 and 44 <= h <= 67 and abs(w - h) <= 3 and area > w * h * 0.30]
    if not faces or len(faces) != width * height - len(disabled):
        return None
    # All five layouts have cards at both ends of each axis. Interpolate through gaps,
    # but take each observed face's centre directly to avoid one-pixel sampling errors.
    xs, ys = zip(*faces)
    dx = (max(xs) - min(xs)) / (width - 1)
    dy = (max(ys) - min(ys)) / (height - 1)
    if not (48 <= dx <= 70 and 48 <= dy <= 70 and abs(dx - dy) <= 3):
        return None
    x0, y0 = min(xs), min(ys)
    centers = {(r, c): (round(x0 + c * dx), round(y0 + r * dy)) for r in range(height) for c in range(width)}
    holes = set(centers)
    for x, y in faces:
        cell = round((y - y0) / dy), round((x - x0) / dx)
        if cell not in holes or any(abs(a - b) > 2 for a, b in zip(centers[cell], (x, y))):
            return None
        centers[cell] = (x, y)
        holes.remove(cell)
    if holes != disabled and holes != {(height - 1 - r, c) for r, c in disabled}:
        return None
    return centers, holes, round(min(dx, dy) * 0.40)


def _features(image, centers, radius):
    if not isinstance(image, np.ndarray) or image.ndim != 3 or image.shape[2] != 3:
        return None
    patches = []
    for x, y in centers.values():
        crop = image[y - radius:y + radius, x - radius:x + radius]
        if crop.shape[:2] != (radius * 2, radius * 2):
            return None
        patches.append(cv2.resize(crop, (12, 12), interpolation=cv2.INTER_AREA))
    data = np.asarray(patches, np.float32).reshape(len(patches), -1, 3)
    colors = data.mean(axis=1)
    texture = (data - colors[:, None, :]).reshape(len(patches), -1)
    contrast = texture.std(axis=1)
    texture /= np.maximum(np.linalg.norm(texture, axis=1, keepdims=True), 1.)
    return colors, texture, contrast


@dataclass
class LinkBoard:
    grid: list
    centers: dict
    radius: int
    features: tuple
    holes: set

    def matches(self, image, removed=(), selected=None):
        """Check the green selection on exactly the first pick, then two empty card slots."""
        features = _features(image, self.centers, self.radius)
        if features is None:
            return False
        colors, texture, _ = features
        original, icons, _ = self.features
        correlation = (texture * icons).sum(axis=1)
        similar = (correlation >= 0.85) & (np.abs(colors - original).max(axis=1) <= 15.)
        # A dimmed board under a popup or an unrelated flat screen is not a cleared pair.
        background = original[[cell in self.holes for cell in self.centers]].mean(axis=0)
        for i, cell in enumerate(self.centers):
            r, c = cell
            if cell == selected:
                # PL20275: the selected face changes from ivory to green. Wait for the
                # video stream to acknowledge the tap before touching its partner.
                x, y = self.centers[cell]
                d = self.radius
                card = image[y - d:y + d, x - d:x + d]
                rim = np.concatenate((card[:4], card[-4:])).astype(np.int16)
                red, green, blue = cv2.split(rim)
                highlighted = (green > 150) & (green - red > 36) & (green - blue > 7)
                if highlighted.mean() < 0.6 or correlation[i] < 0.60:
                    return False
                continue
            if self.grid[r][c] and cell not in removed:
                if not similar[i]:
                    return False
            else:
                # The selected card's glow overlaps the edge of the adjacent empty slot.
                x, y = self.centers[cell]
                middle = image[y - 10:y + 10, x - 10:x + 10]
                if np.mean(np.abs(middle - background)) > 15.:
                    return False
        return True


def read_board(image, width, height, disabled, roi, amounts=None):
    """Use the observed grid and the deal's exact disabled cells and multiplicities.

    A picture belongs to a species only when every other member agrees. An unmatched,
    ambiguous or missing picture invalidates this frame instead of creating an extra pair.
    """
    if not (2 <= width <= 12 and 2 <= height <= 10):
        return None
    if not disabled or any(not (0 <= r < height and 0 <= c < width) for r, c in disabled):
        return None
    layout = _layout(image, width, height, disabled, roi)
    if layout is None:
        return None
    centers, holes, radius = layout
    features = _features(image, centers, radius)
    if features is None:
        return None
    colors, texture, contrast = features
    # PL20275: minimum within-species correlation 0.911, maximum across species 0.806.
    similar = (texture @ texture.T >= 0.85) & (np.abs(colors[:, None, :] - colors).max(axis=2) <= 15.)
    active = [i for i, cell in enumerate(centers) if cell not in holes]
    if len(active) % 2 or np.any(contrast[active] < 16.):
        return None
    if any(similar[r * width + c, active].any() for r, c in holes):
        return None
    labels = np.zeros(width * height, dtype=int)
    sizes = []
    for i in active:
        if labels[i]:
            continue
        group = np.flatnonzero(similar[i])
        if not len(group) or len(group) % 2 or not (similar[group] == similar[i]).all():
            return None
        sizes.append(len(group))
        labels[group] = len(sizes)
    if len(sizes) < 2 or (amounts is not None and sorted(sizes) != sorted(amounts)):
        return None
    return LinkBoard(labels.reshape(height, width).tolist(), centers, radius, features, holes)


def _click(ui, board, cell):
    x, y = board.centers[cell]
    ui.device.click(ClickButton((x - 6, y - 6, x + 6, y + 6), name=f'T35_{cell[0]}_{cell[1]}'))


def play_board(ui, spec, roi):
    from tasks.explore.minigames.solvers_extra import parse_t35_disabled_cells, solve_lianliankan_pair

    params = spec.parsed_params()
    try:
        width, height = int(params['boardWidth']), int(params['boardHeight'])
        amounts = [int(n) for n in params['cardAmountsStr'].split(',') if int(n)]
        disabled = parse_t35_disabled_cells(params['disabledCells'])
        limit = int(params['timeLimit'])
    except (KeyError, ValueError):
        return FAILED
    if not amounts or any(n <= 0 or n % 2 for n in amounts) or sum(amounts) + len(disabled) != width * height:
        return FAILED
    budget = Timer(limit).start()
    board = None
    for _ in ui.loop(skip_first=False, timeout=8.):
        if ui.appear(POPUP_CONFIRM):
            return FAILED
        if ui.is_in_main():
            board = None
            continue
        if board and board.matches(ui.device.image):
            break
        board = read_board(ui.device.image, width, height, disabled, roi, amounts)
    else:
        logger.warning(f'T35 pl={spec.id}: no verified {width}x{height} deal')
        return FAILED

    for index in range(sum(amounts) // 2):
        pair = solve_lianliankan_pair(board.grid)
        if not pair or budget.reached():
            return FAILED
        _click(ui, board, pair[0])
        for _ in ui.loop(skip_first=False, timeout=2.):
            if ui.is_in_main() or ui.appear(POPUP_CONFIRM):
                return FAILED
            if board.matches(ui.device.image, selected=pair[0]):
                _click(ui, board, pair[1])
                break
        else:
            return FAILED
        last = index + 1 == sum(amounts) // 2
        confirmed = 0
        for _ in ui.loop(skip_first=False, timeout=5.):
            if ui.appear(POPUP_CONFIRM):
                return FAILED
            if ui.is_in_main():
                return ui._mg_claim_all_rewards(spec, require_chest=True) if last else FAILED
            confirmed = confirmed + 1 if board.matches(ui.device.image, removed=pair) else 0
            if confirmed >= 2:
                for r, c in pair:
                    board.grid[r][c] = 0
                logger.info(f'T35 pl={spec.id}: pair {index + 1} cleared {pair}')
                break
        else:
            logger.warning(f'T35 pl={spec.id}: pair {pair} did not clear')
            return FAILED
    # Returning to the world alone never proves a three-star result. Verify the actual gold reward.
    for _ in ui.loop(skip_first=False, timeout=8.):
        if ui.is_in_main():
            return ui._mg_claim_all_rewards(spec, require_chest=True)
    return FAILED
