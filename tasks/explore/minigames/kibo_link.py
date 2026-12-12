"""Recognise a complete 奇波好伙伴 deal and check each pair against the next frame."""
from dataclasses import dataclass

import cv2
import numpy as np

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.base.popup.asset import POPUP_CONFIRM
from module.base.button import ClickButton
from tasks.map.world.world import FAILED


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
        """Only the selected pair may disappear. A highlight on the first pick can cover its icon."""
        features = _features(image, self.centers, self.radius)
        if features is None:
            return False
        colors, texture, contrast = features
        original, icons, _ = self.features
        similar = ((texture * icons).sum(axis=1) >= 0.80) & (np.abs(colors - original).max(axis=1) <= 25.)
        for i, cell in enumerate(self.centers):
            r, c = cell
            if cell in self.holes or cell == selected:
                continue
            if self.grid[r][c] and cell not in removed:
                if not similar[i]:
                    return False
            elif similar[i] or contrast[i] > 18.:
                return False
        return True


def read_board(image, width, height, disabled, roi, amounts=None):
    """Use the prefab grid and the deal's exact disabled cells and multiplicities.

    A picture belongs to a species only when every other member agrees. An unmatched,
    ambiguous or missing picture invalidates this frame instead of creating an extra pair.
    """
    if not (2 <= width <= 12 and 2 <= height <= 10):
        return None
    if any(not (0 <= r < height and 0 <= c < width) for r, c in disabled):
        return None
    x1, y1, x2, y2 = roi
    dx, dy = (x2 - x1) / width, (y2 - y1) / height
    radius = round(min(dx, dy) * 0.30)
    if radius < 8:
        return None
    centers = {(r, c): (round(x1 + (c + 0.5) * dx), round(y1 + (r + 0.5) * dy))
               for r in range(height) for c in range(width)}
    features = _features(image, centers, radius)
    if features is None:
        return None
    colors, texture, contrast = features
    similar = (texture @ texture.T >= 0.85) & (np.abs(colors[:, None, :] - colors).max(axis=2) <= 20.)
    layout = set(centers)
    for holes in (disabled, {(height - 1 - r, c) for r, c in disabled}):
        active = sorted(r * width + c for r, c in layout - holes)
        if not active or len(active) % 2 or np.any(contrast[active] < 16.):
            continue
        if any(similar[r * width + c, active].any() for r, c in holes):
            continue
        labels = np.zeros(width * height, dtype=int)
        sizes = []
        for i in active:
            if labels[i]:
                continue
            group = np.flatnonzero(similar[i])
            if not len(group) or len(group) % 2 or not (similar[group] == similar[i]).all():
                break
            sizes.append(len(group))
            labels[group] = len(sizes)
        else:
            if len(sizes) < 2 or (amounts is not None and sorted(sizes) != sorted(amounts)):
                continue
            return LinkBoard(labels.reshape(height, width).tolist(), centers, radius, features, holes)
    return None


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
