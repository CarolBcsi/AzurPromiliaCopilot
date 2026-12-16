"""
开礼盒: open the boxes of the bag by plan (tasks/bag/plan.py decides, this reads and clicks).

背包 > 道具, sub tab 1 holds the boxes (and the potions, cards ...), sub tab 2 the 源金果. A cell is read by tapping it:
the panel at the right names it. Boxes that only differ in quality share one picture (the four 星赐启辉礼盒 and the
首领 ones are the same suitcase), so the name decides, never the icon alone.
"""
import time

from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer
from alasio.logger import logger

from module.base.button import ClickButton
from module.config.config_file import ConfigFile
from module.ocr.ocr import Digit
from tasks.bag.keywords import GiftBox
from tasks.bag.plan import (
    Want, describe, kibo_wants, open_all, plan_crafted, plan_opened, plan_stock, plan_wants, serve)
from tasks.base.page import page_bag
from tasks.item.keywords import Item
from tasks.planner.model import AVATAR, Targets, character_bill, plan_load, plan_save
from tasks.planner.planner import Planner
from tasks.planner.stock import (
    BAG_GRID, BAG_LIST, BAG_SUB_TAB, OCR_BAG_DETAIL_TITLE, count_area, is_cell_selected)

# The 道具 grid: 8 columns of cells 88 px wide every 99.4 px, rows every 110.7 px; the viewport ends at y=666, a row
# whose count bar is cut is read after a drag
GRID_X = tuple(round(155 + 99.4 * i) for i in range(8))
GRID_Y0 = 190
GRID_DY = 110.7
GRID_BOTTOM = 660
# A cell holds an item when its picture is light (the quality colour) over a dark count bar; an empty cell is grey
CELL_TOP_BRIGHT = 140
CELL_BAR_DARK = 75
# A plan older than this is not trusted for a choice that cannot be undone
PLAN_MAX_AGE = 36 * 3600
# 源金果, on sub tab 2
FRUIT_BOX = 1799901


def grid_cells(image):
    """
    Returns:
        list[ClickButton]: The cells of the grid that hold an item and are fully in view, row by row
    """
    cells = []
    row = 0
    while True:
        y = round(GRID_Y0 + GRID_DY * row)
        if y + 50 > GRID_BOTTOM:
            break
        for col, x in enumerate(GRID_X):
            top = image[y - 40:y - 30, x - 35:x + 35]
            bar = image[y + 33:y + 48, x - 30:x + 30]
            if top.size and bar.size and top.mean() > CELL_TOP_BRIGHT and bar.mean() < CELL_BAR_DARK:
                cells.append(ClickButton((x - 44, y - 49, x + 44, y + 49), name=f'BAG_CELL_{row}_{col}'))
        row += 1
    return cells


def box_of(title, candidates=None):
    """
    Args:
        title (str): Name on the item panel
        candidates (list[GiftBox]):

    Returns:
        GiftBox | None:
    """
    if not title:
        return None
    return GiftBox.find_or_none(title) or GiftBox.find_ocr(title, candidates=candidates)


class BagBox(Planner):
    def cell_read(self, cell):
        """
        Tap a cell until it is the selected one and read the box it holds.

        Returns:
            tuple[GiftBox | None, int]: The box (None for anything else) and the count under it, read twice the same

        Pages:
            in: page_bag
        """
        candidates = [b for b in GiftBox.instances.values() if b.in_bag]
        self.interval_clear(cell)
        last = None
        stable = Timer(0.4, count=2).start()
        for _ in self.loop(timeout=6):
            if not is_cell_selected(self.device.image, cell):
                last = None
                stable.reset()
                self.click_interval(cell, interval=1.5)
                continue
            title = OCR_BAG_DETAIL_TITLE.ocr_single_line(self.device.image)
            box = box_of(title, candidates)
            key = box.id if box is not None else title
            if key != last:
                last = key
                stable.reset()
                continue
            if stable.reached():
                break
        else:
            return None, 0
        if box is None:
            return None, 0
        return box, Digit(count_area(cell), name='BagBoxCount').ocr_single_line(self.device.image)

    def box_sweep(self, want=None):
        """
        Read every cell of the current sub tab from the top, dragging down to the end.

        Args:
            want (GiftBox): Stop at the first cell of this box, None to read them all

        Returns:
            dict[GiftBox, int] | ClickButton: The boxes and their counts; with `want`, its cell (selected), or None

        Pages:
            in: page_bag
        """
        BAG_LIST.drag_to_start(self)
        counts = {}
        seen = set()
        for _ in range(20):
            self.wait_until_stable(BAG_GRID)
            for cell in grid_cells(self.device.image):
                box, count = self.cell_read(cell)
                if box is None:
                    continue
                if want is not None and box == want:
                    return cell
                # The rows of the last screen come again after a drag
                if (box, count) in seen:
                    continue
                seen.add((box, count))
                counts[box] = counts.get(box, 0) + count
            if not BAG_LIST.drag(self):
                break
        return None if want is not None else counts

    def box_scan(self):
        """
        Returns:
            dict[GiftBox, int]: Boxes in the bag and their counts

        Pages:
            in: Any
            out: page_bag
        """
        logger.hr('Bag boxes', level=2)
        self.ui_ensure(page_bag)
        BAG_SUB_TAB.set('special', main=self)
        boxes = self.box_sweep()
        # 源金果 is on the second sub tab among a hundred materials: found by its picture
        BAG_SUB_TAB.set('material', main=self)
        fruit = Item.find(FRUIT_BOX)
        found = self.bag_scan([fruit])
        if found.get(fruit):
            boxes[GiftBox.find(FRUIT_BOX)] = found[fruit]
        logger.attr('BagBoxes', {box.cn: n for box, n in boxes.items()})
        return boxes

    """
    The wants
    """

    def next_team_wants(self, plan, boxes):
        """
        The runes and materials the squads TeamSet planned lack, for the members the Planner does not raise: their
        state is read from 角色 like the Planner does, their bill is the levels, gear and 星赐 to the account's cap.

        Returns:
            list[Want]:

        Pages:
            out: page_character, or untouched if there is no one to read
        """
        planned = ConfigFile(self.config, 'team').load().get('planned') or []
        known = {c.name for c in plan.characters}
        names = []
        for squad in planned:
            for name in squad:
                if name not in known and name not in names:
                    names.append(name)
        if not names:
            return []
        logger.hr('Next team', level=2)
        logger.attr('NextTeam', [n for n in names if n != AVATAR])
        self.character_enter()
        rows = {}
        scrolled = False
        wants = []
        for name in names:
            state, scrolled = self.planner_find_character(name, rows, reset_scroll=scrolled)
            if state is None:
                continue
            bill = character_bill(state, Targets(soul=False, kibo=False, next_cap=False), plan.player_level)
            for part, items in bill.items():
                for item, amount in items:
                    wants.append(Want(item=item, amount=amount, owner=f'{state.name} {part} (next team)'))
        return wants

    """
    Open
    """

    def box_open(self, choice):
        """
        Open boxes of one choice.

        Returns:
            int: Boxes opened

        Pages:
            in: page_bag
            out: page_bag
        """
        raise NotImplementedError

    def rune_craft(self, item, count):
        """
        星赐合成: make `count` of a rune from its recipe.

        Returns:
            int: Runes made
        """
        raise NotImplementedError

    @alasio_task('BagBox')
    def run(self):
        conf = self.config.BagBox
        boxes = self.box_scan()
        choices = open_all(boxes) if conf.Random else []
        crafts = {}
        plan = plan_load(self.config)
        select = {b: n for b, n in boxes.items() if b.kind == 'select'}
        if conf.Select == 'plan' and select:
            if plan is None or time.time() - plan.time > PLAN_MAX_AGE:
                logger.warning('No growth plan of today, select boxes are kept until the Planner has run')
                plan = None
            else:
                from tasks.kibo_planner.catalog import selectable_egg_ids
                from tasks.kibo_planner.model import kibo_plan_load
                stock = plan_stock(plan.stock)
                wants = plan_wants(plan)
                picked, crafts, rest = serve(wants, stock, select, craft=conf.RuneCraft)
                if conf.NextTeam and any(n > sum(c.count for c in picked if c.box == b) for b, n in select.items()):
                    wants += self.next_team_wants(plan, select)
                wants += kibo_wants(kibo_plan_load(self.config), selectable_egg_ids())
                picked, crafts, rest = serve(wants, stock, select, craft=conf.RuneCraft)
                choices += picked
        logger.hr('Bag plan', level=2)
        opens, makes = describe(choices, crafts)
        logger.attr('BoxOpen', opens or 'nothing')
        logger.attr('RuneCraft', makes or 'nothing')

        self.ui_ensure(page_bag)
        for choice in choices:
            opened = self.box_open(choice)
            if opened and plan is not None:
                choice.count = opened
                plan_opened(plan.stock, choice)
        for item, count in crafts.items():
            made = self.rune_craft(item, count)
            if made and plan is not None:
                plan_crafted(plan.stock, item, made)
        if plan is not None:
            plan_save(self.config, plan)
        self.ui_goto_main()
        self.config.task_delay(server_update=True)
