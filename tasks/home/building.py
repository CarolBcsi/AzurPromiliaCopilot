import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.produce.asset import BUILDING_COLLECT
from module.base.button import ClickButton
from module.ocr.keyword import normalize
from module.ocr.ocr import Ocr
from tasks.base.page import page_home_building
from tasks.home.base import HomeUI
from tasks.home.keywords import HomeBuilding

# Tiles of 建筑管理, tab 生产建筑
BUILDING_LIST = (60, 85, 1040, 660)
OCR_BUILDING_LIST = Ocr(BUILDING_LIST, name='OCR_BUILDING_LIST')


def building_tile(box):
    """
    Args:
        box (tuple): (x1, y1, x2, y2) of the name of a building in the list, "烹饪锅" under "NO.5"

    Returns:
        ClickButton: The tile of the building, drawn under its name
    """
    x1, y1 = box[:2]
    return ClickButton((x1 - 12, y1 + 42, x1 + 178, y1 + 132), name='BUILDING_TILE')


class HomeBuildingList(HomeUI):
    def building_scroll(self, down=True):
        """
        Drag the building list by about one row of tiles.

        Returns:
            bool: If the list moved, False at its end

        Pages:
            in: page_home_building
        """
        before = self.image_crop(BUILDING_LIST)
        # the list is dragged up and down by every search, the drags are no two buttons stuck on each other
        self.device.click_record_clear()
        if down:
            self.device.drag((560, 560), (560, 300), name='BUILDING_LIST_DOWN')
        else:
            self.device.drag((560, 300), (560, 560), name='BUILDING_LIST_UP')
        self.wait_until_stable(ClickButton(BUILDING_LIST, name='BUILDING_LIST'))
        diff = float(np.abs(before.astype(int) - self.image_crop(BUILDING_LIST).astype(int)).mean())
        moved = diff > 5
        logger.attr('BuildingListMoved', f'{moved} (diff {diff:.1f})')
        return moved

    def building_list_enter(self):
        """
        Pages:
            in: Any
            out: page_home_building, the list at its top
        """
        if self.ui_get_current_page() == page_home_building:
            # left open, maybe dragged
            for _ in range(10):
                if not self.building_scroll(down=False):
                    break
        else:
            # the list opens at its top
            self.ui_goto(page_home_building)
            self.wait_until_stable(ClickButton(BUILDING_LIST, name='BUILDING_LIST'))

    def building_collect(self):
        """
        Take the goods of every building at once with 一键收取, a bubble of finished goods hides the
        name of its building.

        Returns:
            bool: If anything was collected

        Pages:
            in: page_home_building
            out: page_home_building
        """
        if not self.appear(BUILDING_COLLECT):
            return False
        logger.hr('Building collect', level=2)
        # Click once: goods still in production bring the label back every few seconds.
        # The receipt comes a moment after the click, a level up popup may follow it.
        clicked = False
        collected = False
        receipt = Timer(3, count=6)
        confirm = Timer(1.5, count=3)
        for _ in self.loop(skip_first=False):
            if self.handle_home_popup():
                collected = True
                confirm.clear()
                continue
            if not self.ui_page_appear(page_home_building):
                confirm.clear()
                continue
            if not clicked:
                if not self.appear_then_click(BUILDING_COLLECT):
                    break
                clicked = True
                receipt.start()
                continue
            if not collected and not receipt.reached():
                continue
            if not confirm.started():
                confirm.start()
            if confirm.reached():
                break
        logger.attr('BuildingCollected', collected)
        return collected

    def building_names(self):
        """
        Returns:
            list[BoxedResult]: The texts of the list in view, names of buildings among them.
                A bubble of finished goods hides the name of its building.
        """
        return OCR_BUILDING_LIST.detect_and_ocr(self.device.image)

    def building_inventory(self):
        """
        Every building of the list, read from its top to its end.

        Returns:
            list[HomeBuilding]:

        Pages:
            in: Any
            out: page_home_building, the list at its top
        """
        self.building_list_enter()
        # a bubble of finished goods hides the name of its building
        self.building_collect()
        names = {normalize(b.cn): b for b in HomeBuilding.instances.values()}
        found = {}
        for _ in range(12):
            for result in self.building_names():
                building = names.get(normalize(result.ocr_text))
                if building is not None:
                    found[building.id] = building
            if not self.building_scroll(down=True):
                break
        self.building_list_enter()
        # the drags down and back up are no clicks between two buttons stuck on each other
        self.device.click_record_clear()
        logger.attr('Buildings', [b.cn for b in found.values()])
        return list(found.values())

    def building_find(self, building):
        """
        Drag the list down until the tile of a building shows.

        Args:
            building (HomeBuilding):

        Returns:
            ClickButton | None: Its tile, None if it is not in the list or its name is hidden

        Pages:
            in: page_home_building, the list at its top or above the building
        """
        target = normalize(building.cn)
        for _ in range(12):
            for result in self.building_names():
                if normalize(result.ocr_text) == target:
                    tile = building_tile(result.box)
                    if tile.area[3] <= BUILDING_LIST[3]:
                        return tile
            if not self.building_scroll(down=True):
                break
        logger.info(f'No tile of {building.cn} in view of the building list')
        return None
