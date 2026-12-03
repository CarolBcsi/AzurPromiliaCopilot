"""
Item cells of the level-up panels: a row of experience items, each with its count at the bottom, a line of its
quality colour above the count, and the number given at the top right once some are given (with a - at the top left).
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np

from alasio.base.image.imfile import crop
from module.base.button import ClickButton
from module.ocr.ocr import Digit, Ocr
from tasks.grow.keywords import ExpItem

# Colour of the quality line of an item cell, by item quality: 普通 grey, 清莹 green, 纯澈 blue, 纯粹 purple
QUALITY_COLORS = {
    0: (151, 171, 176),
    1: (50, 211, 145),
    2: (65, 177, 243),
    3: (155, 102, 240),
}


def quality_of(color, threshold=60):
    """
    Args:
        color (tuple): Average RGB of the quality line
        threshold (int): Largest distance to a quality colour

    Returns:
        int | None: Item quality, None if the line has none of the colours
    """
    best, best_dist = None, threshold
    for quality, ref in QUALITY_COLORS.items():
        dist = float(np.linalg.norm(np.array(color, dtype=float) - np.array(ref, dtype=float)))
        if dist < best_dist:
            best, best_dist = quality, dist
    return best


@dataclass
class Cell:
    """An item cell on the screen"""
    item: ExpItem
    # Owned count
    count: int
    # Given count
    given: int
    button: ClickButton
    # Where its given count is read, and where its - shows once some are given
    given_area: Tuple[int, int, int, int] = (0, 0, 0, 0)
    minus_area: Tuple[int, int, int, int] = (0, 0, 0, 0)


@dataclass(frozen=True)
class CellRow:
    """Where the cells of a panel are"""
    # (x1, x2) of each cell
    columns: Tuple[Tuple[int, int], ...]
    # y1, y2 of a cell
    top: int
    bottom: int
    # y of the quality line
    line_y: int
    # y1, y2 of the count at the bottom
    count_y: Tuple[int, int]
    # y1, y2 of the given count at the top right
    given_y: Tuple[int, int]

    def cells(self, image, minus_buttons, target='hero_soul') -> List[Cell]:
        """
        Read the cells.

        Args:
            image: Screenshot
            minus_buttons (list[ClickButton]): The - badges found on the screen, one per cell with items given
            target (str): Experience items of characters and 灵子 'hero_soul' or of kibo 'kibo'

        Returns:
            list[Cell]: The cells that are experience items, left to right. A cell of anything else (a 灵子 in the
                material picker shows LV and its level) is left out
        """
        items = {item.quality: item for item in ExpItem.of(target)}
        out = []
        for x1, x2 in self.columns:
            line = crop(image, (x1 + 15, self.line_y, x2 - 15, self.line_y + 1), copy=False)
            if line.size == 0:
                continue
            quality = quality_of(tuple(line.reshape(-1, 3).mean(axis=0)))
            if quality is None or quality not in items:
                continue
            text = Ocr((x1 + 8, self.count_y[0], x2 - 8, self.count_y[1]), name='OCR_CELL_COUNT').ocr_single_line(
                image).replace(' ', '')
            # A 灵子 shows LV30, an experience item its count
            if not text.isdigit():
                continue
            given_area = (x2 - 45, self.given_y[0], x2 - 4, self.given_y[1])
            given = 0
            if any(x1 - 12 <= (b.area[0] + b.area[2]) // 2 <= x1 + 30 for b in minus_buttons):
                given = Digit(given_area, name='OCR_CELL_GIVEN').ocr_single_line(image)
            button = ClickButton((x1 + 15, self.top + 15, x2 - 15, self.count_y[0] - 8),
                                 name=f'CELL_{items[quality].name}')
            out.append(Cell(item=items[quality], count=int(text), given=given, button=button, given_area=given_area,
                            minus_area=(x1 - 24, self.top - 14, x1 + 40, self.top + 30)))
        return out


def stock_of(cells) -> Dict[ExpItem, int]:
    return {cell.item: cell.count for cell in cells}


def cell_of(cells, item) -> Optional[Cell]:
    for cell in cells:
        if cell.item == item:
            return cell
    return None


# 升级 of a character: four cells at the bottom right
LEVEL_CELLS = CellRow(
    columns=((830, 912), (935, 1020), (1040, 1127), (1145, 1233)),
    top=462, bottom=566, line_y=544, count_y=(548, 566), given_y=(463, 482),
)
# Material picker of a 灵子: the first row, the experience items come before the 灵子
SOUL_CELLS = CellRow(
    columns=((63, 152), (176, 265), (289, 378), (402, 491)),
    top=122, bottom=221, line_y=200, count_y=(203, 220), given_y=(122, 140),
)
