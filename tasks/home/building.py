import re
import time

from alasio.base.timer import Timer
from alasio.logger import logger

from assets.home.produce.asset import BUILDING_COLLECT
from module.base.button import ClickButton
from module.config.config_file import ConfigFile
from module.ocr.ocr import Ocr
from module.ui.draggable_list import DragList
from tasks.base.page import page_home_building
from tasks.home.base import HomeUI
from tasks.home.keywords import HomeBuilding

# Tiles of 建筑管理, tab 生产建筑: 3 columns, dragged ~1.5-1.8 rows per swipe without skipping a row
BUILDING_LIST = (60, 85, 1040, 660)
OCR_BUILDING_LIST = Ocr(BUILDING_LIST, name='OCR_BUILDING_LIST')
BUILDING_LIST_DRAG = DragList('BUILDING_LIST', BUILDING_LIST, drag_vector=(0.65, 0.78))

LIST_COLUMNS = 3
LIST_COLUMN_DX, LIST_ROW_DY = 289, 255
LABEL_NUMBER = re.compile(r'^N[OU0]\.?(\d+)$')
LAYOUT_RESCAN_TTL = 6 * 3600


class BuildingLayoutRecord:
    """
    Cached NO.x -> HomeBuilding.id layout on page_home_building (`config/<name>.buildings.json`).

    Lets HomeBuildingList resolve tiles whose NO.x/name text is covered by a floating production
    bubble from neighboring NO.x grid anchors, and skip buildings known unbuilt since the last full scan.
    """

    def __init__(self, file, readonly=False):
        self.file = file
        self.readonly = readonly
        data = file.load() if (not readonly and file.exists()) else {}
        self.slots = {}
        for k, v in (data.get('slots') or {}).items():
            try:
                self.slots[int(k)] = int(v)
            except (TypeError, ValueError):
                continue
        self.time = int(data.get('time', 0) or 0)
        self.scan_time = int(data.get('scan_time', 0) or 0)

    @classmethod
    def for_config(cls, config, folder=None):
        readonly = folder is None and bool(getattr(config, 'is_template_config', False))
        return cls(ConfigFile(config, 'buildings', folder=folder), readonly=readonly)

    def slots_of(self, building_id):
        """Return sorted NO.x slot indices recorded for `building_id`."""
        return sorted(no for no, bid in self.slots.items() if bid == building_id)

    def update_slots(self, mapping, now=None):
        """Merge newly observed `{slot_no: building_id}` entries."""
        if not mapping:
            return
        for no, bid in mapping.items():
            self.slots[int(no)] = int(bid)
        self.time = int(time.time() if now is None else now)

    def mark_scanned(self, seen_slots, max_seen=0, now=None):
        """Record completion of a full top-to-bottom scan, pruning slots past `max_seen`."""
        ts = int(time.time() if now is None else now)
        self.update_slots(seen_slots, now=ts)
        if max_seen > 0:
            self.slots = {no: bid for no, bid in self.slots.items() if no <= max_seen}
        self.scan_time = ts
        self.time = ts

    def known_absent(self, building_id, now=None, ttl=LAYOUT_RESCAN_TTL):
        """True if a recent full scan found no copy of `building_id` on the homestead."""
        if not self.scan_time:
            return False
        ts = time.time() if now is None else now
        return (ts - self.scan_time) < ttl and not self.slots_of(building_id)

    def invalidate(self):
        self.scan_time = 0

    def save(self):
        if self.readonly:
            return
        self.file.save({
            'time': self.time,
            'scan_time': self.scan_time,
            'slots': {str(k): v for k, v in sorted(self.slots.items())},
        })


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
        Drag the building list by about two rows of tiles.

        Returns:
            bool: If the list moved, False at its end

        Pages:
            in: page_home_building
        """
        return BUILDING_LIST_DRAG.drag(self, forward=down)

    def building_list_enter(self):
        """
        Pages:
            in: Any
            out: page_home_building, the list at its top
        """
        if self.ui_get_current_page() == page_home_building:
            # left open, maybe dragged
            BUILDING_LIST_DRAG.drag_to_start(self)
        else:
            # the list opens at its top
            self.ui_goto(page_home_building)
            self.wait_until_stable(BUILDING_LIST_DRAG.button)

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
        found = {}

        def read():
            for result in OCR_BUILDING_LIST.matched_ocr(self.device.image, HomeBuilding):
                found[result.matched_keyword.id] = result.matched_keyword
            # on to the end of the list
            return None

        BUILDING_LIST_DRAG.insight(self, find=read)
        self.building_list_enter()
        logger.attr('Buildings', [b.cn for b in found.values()])
        return list(found.values())

    _building_layout = None

    def building_layout(self):
        """Session-cached BuildingLayoutRecord for the current config."""
        if self._building_layout is None:
            self._building_layout = BuildingLayoutRecord.for_config(self.config)
        return self._building_layout

    def building_view_scan(self, targets=None, layout=None):
        """
        Inspect the current page_home_building viewport in a single OCR pass.

        Matches every readable `HomeBuilding` label, binds it to its `NO.x` slot when visible
        to update `layout`, and resolves any requested `targets` whose label is currently hidden
        under a production bubble via neighboring `NO.x` grid anchors.

        Args:
            targets (list[HomeBuilding] | None): Buildings sought in this view (None matches all)
            layout (BuildingLayoutRecord | None): Layout cache override

        Returns:
            tuple[list[tuple[HomeBuilding, ClickButton, int]], list[tuple[int, tuple[int, int]]]]:
                ([(building, tile_button, slot_no), ...] sorted by slot/position, visible NO.x anchors)
        """
        if layout is None:
            layout = self.building_layout()
        ocr_results = OCR_BUILDING_LIST.detect_and_ocr(self.device.image)

        anchors = []
        raw_names = []
        for result in ocr_results:
            found_num = LABEL_NUMBER.match(result.ocr_text.replace(' ', ''))
            if found_num:
                anchors.append((int(found_num.group(1)), tuple(result.box[:2])))
                continue
            kw = OCR_BUILDING_LIST._match_result(result.ocr_text, [HomeBuilding])
            if kw is not None:
                raw_names.append((kw, tuple(result.box)))

        seen_slots = {}
        matched = []
        matched_ids = set()
        for kw, box in raw_names:
            tile = building_tile(box)
            if tile.area[3] > BUILDING_LIST[3]:
                continue
            slot_no = 0
            bx, by = box[:2]
            for num, (ax, ay) in anchors:
                if abs(bx - ax) <= 45 and 0 <= by - ay <= 45:
                    slot_no = num
                    seen_slots[num] = kw.id
                    break
            matched.append((kw, tile, slot_no))
            matched_ids.add(kw.id)

        if seen_slots:
            layout.update_slots(seen_slots)

        if targets is not None:
            target_by_id = {b.id: b for b in targets}
            wanted = [item for item in matched if item[0].id in target_by_id]
            # Anchor fallback for targets hidden by a bubble (text unreadable in OCR)
            if anchors:
                ax_no, (ax, ay) = anchors[0]
                for b in targets:
                    if b.id in matched_ids:
                        continue
                    for slot_no in list(layout.slots_of(b.id)):
                        dcol = (slot_no - 1) % LIST_COLUMNS - (ax_no - 1) % LIST_COLUMNS
                        drow = (slot_no - 1) // LIST_COLUMNS - (ax_no - 1) // LIST_COLUMNS
                        nx = ax + dcol * LIST_COLUMN_DX
                        ny = ay + drow * LIST_ROW_DY
                        tile = ClickButton((nx - 12, ny + 67, nx + 178, ny + 157), name='BUILDING_TILE')
                        if (ny < BUILDING_LIST[1] or tile.area[3] > BUILDING_LIST[3]
                                or tile.area[0] < BUILDING_LIST[0] or tile.area[2] > BUILDING_LIST[2]):
                            continue
                        # If a different readable building is at that exact grid slot, layout shifted
                        conflict = any(
                            other.id != b.id
                            and abs(t.area[0] - tile.area[0]) <= 30
                            and abs(t.area[1] - tile.area[1]) <= 30
                            for other, t, _ in matched
                        )
                        if conflict:
                            layout.slots.pop(slot_no, None)
                            continue
                        logger.info(f'Resolved bubbled {b.cn} at NO.{slot_no} from anchor NO.{ax_no}')
                        wanted.append((b, tile, slot_no))
                        break
            wanted.sort(key=lambda item: (item[2] or 999, item[1].area[1], item[1].area[0]))
            return wanted, anchors

        matched.sort(key=lambda item: (item[2] or 999, item[1].area[1], item[1].area[0]))
        return matched, anchors

    def building_find(self, building):
        """
        Drag the list down until the tile of a building shows (via text match or NO.x anchor cache).

        Args:
            building (HomeBuilding):

        Returns:
            ClickButton | None: Its tile, None if it is not in the list or hidden without cache

        Pages:
            in: page_home_building, the list at its top or above the building
        """
        layout = self.building_layout()

        def find():
            found, _ = self.building_view_scan(targets=[building], layout=layout)
            return found[0][1] if found else None

        tile = BUILDING_LIST_DRAG.insight(self, find=find)
        layout.save()
        if tile is None:
            logger.info(f'No tile of {building.cn} in the building list')
        return tile

    def building_scroll_down_to_next(self):
        """
        Drag down once, tolerating one brief unmoved hitch before concluding the bottom is reached.

        Returns:
            bool: True if the list moved down, False at bottom
        """
        for _ in range(2):
            if self.building_scroll(down=True):
                return True
        return False
