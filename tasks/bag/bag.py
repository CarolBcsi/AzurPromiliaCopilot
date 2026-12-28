"""
开礼盒: open the boxes of the bag by plan (tasks/bag/plan.py decides, this reads and clicks).

背包 > 道具, sub tab 1 holds the boxes (and the potions, cards ...), sub tab 2 the 源金果. A cell is read by tapping it:
the panel at the right names it. Boxes that only differ in quality share one picture (the four 星赐启辉礼盒 and the
首领 ones are the same suitcase), so the name decides, never the icon alone.
"""
import time

import numpy as np
from alasio.base.scheduler.task_entry import alasio_task
from alasio.base.timer import Timer, getnow
from alasio.ext.cache import cached_property
from alasio.logger import logger

from assets.bag.asset import (
    BAG_BOX_OPEN, BOX_EXCHANGE_CHECK, BOX_EXCHANGE_CLOSE, BOX_EXCHANGE_CONFIRM, COMPOSE_CHECK, COMPOSE_CONFIRM,
    RUNE_COMPOSE_SOURCE)
from assets.base.page.asset import MENU_CLOSE
from assets.base.popup.asset import GET_REWARD
from assets.combat.potion.asset import USE_CHECK, USE_CLOSE
from module.base.button import ClickButton
from module.base.server_day import server_day
from module.config.config_file import ConfigFile
from module.ocr.ocr import Digit, DigitCounter, Ocr, TotalCounter
from module.ui.draggable_list import DragList
from tasks.combat.potion import OCR_USE_NAME, OCR_USE_QUANTITY
from tasks.grow.keywords import RuneRecipe
from tasks.item.icon import SCALE_BAG, ItemIcon
from tasks.bag.keywords import GiftBox
from tasks.bag.plan import (
    HELD_BAG, HELD_PLAN, Want, describe, egg_boxes_left, egg_wants, held_text, kibo_wants, open_all,
    picks_without_crafts, plan_crafted, plan_opened, plan_stock, plan_wants, serve, star_boxes_left)
from tasks.base.page import page_bag
from tasks.codex.codex import KiboCodex
from tasks.codex.record import CodexRecord
from tasks.item.keywords import Item
from tasks.planner.model import AVATAR, Targets, character_bill, held_covers, item_text, plan_load, plan_save
from tasks.planner.planner import Planner
from tasks.planner.report import held_lines, percent
from tasks.planner.scan import ABSENT_DAYS, unread_pieces
from tasks.planner.stock import (
    BAG_GRID, BAG_LIST, BAG_SUB_TAB, OCR_BAG_DETAIL_TITLE, is_cell_visible, stock_scan_items)

# The 道具 grid: 8 columns of cells 88 x 98 px every 99.4 px, rows every 110.7 px from wherever the list was dragged
# to; the viewport is y=128..666
GRID_X = tuple(round(155 + 99.4 * i) for i in range(8))
GRID_TOP = 128
GRID_BOTTOM = 666
# A cell holds an item when its picture is light (the quality colour) over a dark count bar; an empty cell is grey
CELL_TOP_BRIGHT = 140
CELL_BAR_DARK = 75
# From the centre of a cell: its count bar starts 31 px below
CELL_BAR_TOP = 31
# A plan older than this is not trusted for a choice that cannot be undone
PLAN_MAX_AGE = 36 * 3600
# 源金果, on sub tab 2
FRUIT_BOX = 1799901
SUB_TAB_MATERIAL = 32

# 礼包兑换, the page of a select box: its title, the options (two columns of cards that scroll, a tap picks one more),
# the quantity of the picked card between - and +, 已选 N/M at the top right
OCR_BOX_TITLE = Ocr((440, 138, 760, 172), name='OCR_BOX_TITLE')
OCR_BOX_TITLE_AREA = ClickButton((440, 138, 760, 172), name='OCR_BOX_TITLE_AREA')
OCR_BOX_OPTIONS = Ocr((585, 222, 1135, 512), name='OCR_BOX_OPTIONS')
# Dragged in the gap between the two columns, half a view at a time: a card is fully in view for 186 px of the way, a
# longer drag could carry a row past it
OPTION_LIST = DragList('BOX_OPTIONS', area=(470, 222, 1140, 512), direction='down', drag_vector=(0.45, 0.55),
                       drag_area=(798, 240, 812, 500))
# A name is taken when its card is fully in view: the card is 35 px above and 69 px below the name's centre
OPTION_TOP = 222 + 35
OPTION_BOTTOM = 512 - 69
OCR_BOX_QUANTITY = Digit((700, 540, 910, 566), name='OCR_BOX_QUANTITY')
OCR_BOX_PICKED = DigitCounter((1100, 162, 1168, 190), name='OCR_BOX_PICKED')
BOX_PLUS = ClickButton((979, 541, 1003, 565), name='BOX_PLUS')
BOX_MINUS = ClickButton((596, 541, 620, 565), name='BOX_MINUS')
# MAX of the quantity bar of a random box on 礼包兑换 (MIN − n + MAX, JP 12-18: 未開封の貴重な記憶)
BOX_MAX = ClickButton((1013, 541, 1037, 565), name='BOX_MAX')
# The use dialog of an item (tasks/combat/potion.py): MAX right of +, the button under the quantity is 打开 here
USE_MAX = ClickButton((816, 468, 840, 492), name='USE_MAX')
USE_OPEN = ClickButton((872, 460, 1085, 500), name='USE_OPEN')
USE_NAME_AREA = ClickButton((522, 214, 800, 246), name='USE_NAME_AREA')

# 星赐合成: the rune made (title of the left page), its material "39/6" (owned / one rune) at the upper left, the
# quantity between - and +
OCR_COMPOSE_TITLE = Ocr((200, 112, 380, 150), name='OCR_COMPOSE_TITLE')
OCR_COMPOSE_TITLE_AREA = ClickButton((200, 112, 380, 150), name='OCR_COMPOSE_TITLE_AREA')
OCR_COMPOSE_MATERIAL = Ocr((250, 256, 305, 278), name='OCR_COMPOSE_MATERIAL')
OCR_COMPOSE_QUANTITY = Digit((345, 572, 450, 602), name='OCR_COMPOSE_QUANTITY')
COMPOSE_PLUS = ClickButton((461, 574, 485, 598), name='COMPOSE_PLUS')
COMPOSE_MINUS = ClickButton((305, 574, 329, 598), name='COMPOSE_MINUS')


def grid_rows(image):
    """
    Returns:
        list[int]: Centre y of the rows of the grid in view, from the first column: a light picture above a dark bar,
            placed exactly by the edge where the picture meets the bar
    """
    column = image[:, GRID_X[0] - 30:GRID_X[0] + 30].mean(axis=(1, 2))
    groups = []
    for y in range(GRID_TOP + 49, GRID_BOTTOM - 49):
        if column[y - 40:y - 30].mean() > CELL_TOP_BRIGHT and column[y + 33:y + 48].mean() < CELL_BAR_DARK:
            if groups and y - groups[-1][-1] <= 2:
                groups[-1].append(y)
            else:
                groups.append([y])
    rows = []
    for group in groups:
        guess = (group[0] + group[-1]) // 2
        edge = guess + 15 + int(np.argmin(np.diff(column[guess + 15:guess + 45])))
        y = edge - CELL_BAR_TOP
        if y - 49 >= GRID_TOP and y + 49 <= GRID_BOTTOM and all(abs(y - r) > 20 for r in rows):
            rows.append(y)
    return rows


def grid_cells(image):
    """
    Returns:
        list[ClickButton]: The cells of the grid that hold an item and are fully in view, row by row
    """
    cells = []
    for row, y in enumerate(grid_rows(image)):
        for col, x in enumerate(GRID_X):
            top = image[y - 40:y - 30, x - 35:x + 35]
            bar = image[y + 33:y + 48, x - 30:x + 30]
            if top.mean() > CELL_TOP_BRIGHT and bar.mean() < CELL_BAR_DARK:
                cells.append(ClickButton((x - 44, y - 49, x + 44, y + 49), name=f'BAG_CELL_{row}_{col}'))
    return cells


def is_selected(image, cell):
    """True when a cell of grid_cells() has the warm-white frame of the selected item just above its top edge"""
    x1, y1, x2, _ = cell.area
    strip = image[max(0, y1 - 3):max(0, y1 - 1), x1 + 10:x2 - 10]
    return strip.size > 0 and float(strip.mean()) > 140


def cell_count_area(cell):
    """The count on the dark bar at the bottom of a cell of grid_cells()"""
    x1, _, x2, y2 = cell.area
    return x1 + 4, y2 - 21, x2 - 4, y2 - 1


def parse_material(text, each):
    """
    Args:
        text (str): The material count of 星赐合成, "39/6"; drawn over the material's picture, the slash is read as a
            digit at times ('3916', '916' live 12-17)
        each (int): Materials one rune takes, from the recipe

    Returns:
        int: Materials owned, 0 if the text is not "<owned>/<each>"
    """
    text = text.replace(' ', '').replace('\\', '/').replace('|', '/')
    tail = f'/{each}'
    if not text.endswith(tail):
        if not text.endswith((f'1{each}', f'7{each}')):
            return 0
        text = text[:-len(tail)] + tail
    owned = text[:-len(tail)]
    return int(owned) if owned.isdigit() else 0


def content_keyword(item):
    """
    Args:
        item (tuple): (table, id) of a box's contents

    Returns:
        Keyword | None: The keyword its option is named by (Item, KiboEgg)
    """
    if item[0] == 'common_item':
        return Item.find_or_none(item[1])
    if item[0] == 'pet_egg':
        from tasks.kibo.keywords import KiboEgg
        return KiboEgg.instances.get(item[1])
    return None


def option_card(button):
    """The card of an option of 礼包兑换 from its name: 116 px left of the name, 35 px above its centre"""
    x1, y1, x2, y2 = button.area
    y = (y1 + y2) // 2
    return x1 - 116, y - 35, x1 + 204, y + 69


def is_option_picked(image, card):
    """A picked card shows a dark bar with its count along its top"""
    x1, y1, x2, _ = card
    strip = image[y1 + 6:y1 + 18, x1 + 60:x2 - 20]
    return strip.size > 0 and float(strip.mean()) < 150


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
    # What had to be read for the select boxes: the bag, and each character that is counted here
    to_read = 1
    # GiftBox -> boxes in the bag, less those opened in this run
    owned = {}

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
            if not is_selected(self.device.image, cell):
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
        return box, Digit(cell_count_area(cell), name='BagBoxCount').ocr_single_line(self.device.image)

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
            if not BAG_LIST.next_view(self):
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
        found, _ = self.bag_scan([fruit])
        if found.get(fruit):
            boxes[GiftBox.find(FRUIT_BOX)] = found[fruit]
        logger.attr('BagBoxes', {box.cn: n for box, n in boxes.items()})
        return boxes

    """
    The wants
    """

    @cached_property
    def held(self):
        """
        Returns:
            list[tuple[str, str]]: What was not read and keeps select boxes closed: who and which words of it, see
                plan.held_text()
        """
        return []

    @cached_property
    def held_boxes(self):
        """
        Returns:
            set[str]: Who of `held` keeps only boxes closed, runes are made all the same, see member_waits()
        """
        return set()

    def select_dashboard(self):
        """
        SelectBoxHeld: what keeps select boxes closed, its progress is the share that was read
        """
        record = self.config.SelectBoxHeld
        read = max(self.to_read - len(self.held), 0)
        with self.config.batch_set():
            record.Progress = percent(read, self.to_read)
            record.Value = read
            record.Total = self.to_read
            record.Eta = held_text(self.held)
            record.Time = getnow()

    def next_team_wants(self, plan):
        """
        The runes and materials the squads TeamSet planned lack, for the members the Planner does not raise: their
        state is read from 角色 like the Planner does, their bill is the 星赐 ranks and gear their level allows.

        Returns:
            tuple[list[Want], bool, bool]: In their order; if a box may be opened for what ranks after them, False
                after a member that was not read: what it needs comes first and is not known; if runes may be made, see
                member_waits()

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
        plan.missed = {name: days for name, days in plan.missed.items() if name in names}
        if not names:
            return [], True, True
        logger.hr('Next team', level=2)
        logger.attr('NextTeam', [n for n in names if n != AVATAR])
        self.character_enter()
        rows = {}
        scrolled = False
        wants = []
        boxes = star = spare = True
        for name in names:
            self.to_read += 1
            state, scrolled = self.planner_find_character(name, rows, reset_scroll=scrolled)
            if state is None:
                if self.is_absent(name):
                    continue
                if self.member_waits(plan, name, ''):
                    return wants, False, False
                boxes = False
                continue
            # The 星赐 comes after the gear, and after the 星赐 of those before
            star = star and not state.gear_unread
            # What they can take now: the ranks and gear of their own level, not the account's cap
            targets = Targets(level=max(state.level, 1), soul=False, kibo=False, next_cap=False)
            bill = character_bill(state, targets, plan.player_level)
            for part, items in bill.items():
                for item, amount in items:
                    wants.append(Want(item=item, amount=amount, owner=f'{state.name} {part} (next team)',
                                      boxes=boxes and (star or part != 'star')))
            if state.gear_unread:
                if self.member_waits(plan, name, unread_pieces(state.gear)):
                    return wants, False, False
                boxes = False
            elif state.star is None:
                spare = not self.member_waits(plan, name, '星赐') and spare
                star = False
            else:
                plan.missed.pop(name, None)
        return wants, boxes, spare

    def member_waits(self, plan, name, words):
        """
        A member of the next team was not read, or not all of it. No box is opened for what ranks after it until it is.
        Runes are made again after ABSENT_DAYS days, without what is not known of it: they can be farmed again, and what
        is not read may be a piece of gear the game data does not have.

        Args:
            plan (Plan): Its `missed` gets the day
            name (str): CharacterKit cn
            words (str): What was not read, as in Plan.unread

        Returns:
            bool: If the runes wait as well
        """
        self.held.append((name, words))
        # One a day, however often it is looked for: a bad evening is not three looks
        days = plan.missed.setdefault(name, [])
        if len(days) < ABSENT_DAYS and server_day() not in days:
            days.append(server_day())
        waits = len(days) < ABSENT_DAYS
        if not waits:
            self.held_boxes.add(name)
        logger.warning(f'{name} {words}'.strip() + ' of the next team was not read, no select box is opened for what '
                       'ranks after it. ' + (f'No rune is made either, day {len(days)} of {ABSENT_DAYS}' if waits else
                                             f'Not read on {days}, runes are made all the same'))
        return waits

    def left_why(self, plan, failed, item, ways):
        """
        Args:
            plan (Plan): With what was opened and made
            failed (set[tuple]): The items of boxes that did not open and of runes that were not made
            item (tuple): A rune still short
            ways (list): What the bag has for it, see held_covers()

        Returns:
            str: Why it is still in there, for the log
        """
        conf = self.config.BagBox
        if conf.Select != 'plan':
            return 'BagBox leaves them, see its setting Select'
        if item in failed:
            return 'It did not work, see above'
        if not any(GiftBox.find_or_none(way[1]) for way, _, _ in ways):
            if not conf.RuneCraft:
                return 'BagBox does not make it, see its setting RuneCraft'
            if not plan.stock.get(item, 0):
                return 'Only a rune the bag shows can be made'
        waits = [(who, what) for who, what in self.held if who not in self.held_boxes]
        if waits:
            return f'They wait for what was not read: {held_text(waits)}'
        return 'They are needed as they are, by this team or the next one'

    def select_plan(self, plan, select):
        """
        What the select boxes become by the plans.

        Args:
            plan (Plan): The growth plan
            select (dict[GiftBox, int]): Select boxes in the bag

        Returns:
            tuple[list[Choice], dict[tuple, int]]: Boxes to open, runes to make (item -> count)

        Pages:
            in: page_bag
            out: Any
        """
        from tasks.kibo_planner.model import kibo_plan_load
        conf = self.config.BagBox
        self.to_read += len({state.name for state in plan.characters} | set(plan.unread))
        if not plan.stock_full:
            self.held.append((HELD_BAG, ''))
            logger.warning('The Planner could not read the whole bag, select boxes are kept: what they would give may '
                           'be in it')
            return [], {}
        if plan.unread:
            self.held.extend(plan.unread.items())
            logger.warning(f'The Planner could not read all of {plan.unread}, select boxes are kept until it has')
            return [], {}
        if not conf.SelectEgg:
            select = egg_boxes_left(select)
        craft = conf.RuneCraft
        unread = [state.name for state, target in zip(plan.characters, plan.targets)
                  if target.star and state.star is None]
        if unread:
            self.held.extend((name, '星赐') for name in unread)
            logger.warning(f'The Planner could not read the 星赐 of {unread}, no 星赐 box is opened until it has')
            select, craft = star_boxes_left(select), False
        stock = plan_stock(plan.stock)
        team = plan_wants(plan)
        served = picked, crafts, _ = serve(team, stock, select, craft=craft)
        # A rune is made only of runes nobody needs: the next team is asked first, what one not read needs is not known
        more, known, spare = [], True, True
        if conf.NextTeam and (crafts or any(
                n > sum(c.count for c in picked if c.box == b) for b, n in select.items())):
            more, known, spare = self.next_team_wants(plan)
        if known:
            kibo_plan = kibo_plan_load(self.config)
            if time.time() - kibo_plan.time <= PLAN_MAX_AGE:
                more += kibo_wants(kibo_plan)
            else:
                logger.info('No kibo plan of today, no select box is opened for its goals')
                kibo_plan = None
            more += self.select_egg_wants(select, kibo_plan)
        if more:
            served = serve(team + more, stock, select, craft=craft)
            if served[:2] != (picked, crafts):
                if self.stock_look(stock, team, more):
                    served = serve(team + more, stock, select, craft=craft)
                else:
                    self.held.append((HELD_BAG, ''))
                    logger.warning('The bag was not read to its end, select boxes are opened for the current team only')
                    served = picked, crafts, {}
                    spare = False
        if served[1] and not spare:
            logger.warning('No rune is made: not all of the next team or the bag was read, and it may need the smaller '
                           'ones')
            return picks_without_crafts(served[0], serve(team + more, stock, select, craft=False)[0]), {}
        return served[:2]

    @cached_property
    def select_egg_record(self):
        """
        Returns:
            ConfigFile: {'opened': {'<KiboEgg id>': server day}}, the eggs taken from 恒光之蛋·自选
        """
        return ConfigFile(self.config, 'select_egg')

    def select_egg_wants(self, select, kibo_plan):
        """
        Args:
            select (dict[GiftBox, int]): Select boxes in the bag that may be opened
            kibo_plan (KiboPlan | None): The kibo plan of today

        Returns:
            list[Want]: What 恒光之蛋·自选 is opened for, with a line in the log for the boxes that stay closed
        """
        boxes = {box: n for box, n in select.items() if box not in egg_boxes_left(select)}
        if not boxes:
            return []
        name, count = next(iter(boxes)).cn, sum(boxes.values())
        opened = {int(egg) for egg in self.select_egg_record.load().get('opened', {})}
        wants, left = egg_wants(CodexRecord.for_config(self.config), opened, kibo_plan)
        if wants:
            # The pick is for good and KiboCodex reads once a week: what came in since then is owned
            wants, left = egg_wants(KiboCodex(self.config, device=self.device).codex_read(), opened, kibo_plan)
        if len(wants) < count:
            why = '; '.join(f'{", ".join(names)}: {why}' for why, names in left.items())
            logger.info(f'{name} x{count - len(wants)} stays closed. {why}')
        return wants

    def stock_look(self, stock, team, more):
        """
        Look in the bag for what the Planner did not look for, the items of `more` it has no reason to know. An item
        missing in its stock is one the bag lacks only if it was looked for, and what is there may be from a box only.

        Args:
            stock (dict[tuple, int]): plan_stock(), gets the counts of the bag
            team (list[Want]): The wants of the plan, looked for by the Planner
            more (list[Want]): The wants beyond it

        Returns:
            bool: If the bag was read to its end

        Pages:
            in: Any
            out: page_bag, if there is something to look for
        """
        looked, wanted = ({item.id: item for item in stock_scan_items([{'': [(w.item, w.amount) for w in wants]}])}
                          for wants in (team, more))
        items = [item for ident, item in wanted.items() if ident not in looked]
        if not items:
            return True
        logger.info(f'Not looked for by the Planner: {[item.cn for item in items]}')
        self.ui_ensure(page_bag)
        BAG_SUB_TAB.set('material', main=self)
        BAG_LIST.drag_to_start(self)
        self.wait_until_stable(BAG_GRID)
        found, full = self.bag_scan(items)
        logger.attr('BagCounts', {item.cn: n for item, n in found.items()})
        stock.update({('common_item', item.id): found.get(item, 0) for item in items})
        return full

    """
    Open
    """

    def box_enter(self, box):
        """
        Select the cell of a box and press 打开.

        Returns:
            str: 'select' on 礼包兑换, 'use' on the use dialog, 'reward' if it opened at once, '' if the box is not
                in the bag

        Pages:
            in: Any
            out: the page the box opens
        """
        self.box_dialog_close()
        self.ui_ensure(page_bag)
        BAG_SUB_TAB.set('material' if box.sub_tab == SUB_TAB_MATERIAL else 'special', main=self)
        if box.sub_tab == SUB_TAB_MATERIAL:
            cell = self.icon_cell(box)
        else:
            cell = self.box_sweep(want=box)
        if cell is None:
            logger.warning(f'{box.cn} not found in the bag')
            return ''
        for _ in self.loop(timeout=20):
            if self.appear(BOX_EXCHANGE_CHECK):
                return 'select'
            if self.appear(USE_CHECK):
                return 'use'
            if self.appear(GET_REWARD):
                return 'reward'
            if self.appear_then_click(BAG_BOX_OPEN, interval=3):
                continue
        logger.warning(f'{box.cn} did not open')
        return ''

    def box_dialog_close(self):
        """Close 礼包兑换 or the use dialog left open by a run cut short"""
        for _ in self.loop(timeout=15):
            if self.appear(BOX_EXCHANGE_CHECK):
                self.appear_then_click(BOX_EXCHANGE_CLOSE, interval=2)
                continue
            if self.appear(USE_CHECK):
                self.appear_then_click(USE_CLOSE, interval=2)
                continue
            break

    def icon_cell(self, box):
        """
        Find a box by its picture on the current sub tab and select it, for a box among many items (源金果).

        Returns:
            ClickButton | None: Its cell, selected
        """
        icon = ItemIcon(Item.find(box.id))
        BAG_LIST.drag_to_start(self)
        for _ in range(30):
            self.wait_until_stable(BAG_GRID)
            for button in icon.find_all(self.device.image, tuple(BAG_GRID.area), SCALE_BAG):
                x, y = (button.area[0] + button.area[2]) // 2, (button.area[1] + button.area[3]) // 2
                cell = next((c for c in grid_cells(self.device.image)
                             if c.area[0] <= x <= c.area[2] and c.area[1] <= y <= c.area[3]), None)
                if cell is not None and self.cell_read(cell)[0] == box:
                    return cell
            if not BAG_LIST.next_view(self):
                break
        return None

    def option_find(self, choice):
        """
        Drag the options of 礼包兑换 to the one of the choice.

        Returns:
            ClickButton | None: Its name, its card fully in view

        Pages:
            in: BOX_EXCHANGE_CHECK
        """
        target = content_keyword(choice.item)
        candidates = [k for k in (content_keyword(c[:2]) for c in choice.box.contents) if k is not None]
        classes = list({type(k) for k in candidates})

        def find():
            for result in OCR_BOX_OPTIONS.matched_ocr(self.device.image, classes, candidates=candidates):
                y = (result.box[1] + result.box[3]) // 2
                if result.matched_keyword == target and OPTION_TOP <= y <= OPTION_BOTTOM:
                    return result.button
            return None

        self.wait_until_stable(OPTION_LIST.button)
        button = OPTION_LIST.insight(self, find)
        if button is None:
            # Opened elsewhere than at the top
            button = OPTION_LIST.insight(self, find, forward=False)
        if button is None:
            logger.warning(f'Option {target} not found')
        return button

    def box_select(self, choice):
        """
        On 礼包兑换: pick the option of the choice, as many as the choice opens, and exchange.

        Returns:
            int: Boxes opened

        Pages:
            in: BOX_EXCHANGE_CHECK of the choice's box
            out: page_bag
        """
        # The page slides in, its title names the box
        self.wait_until_stable(OCR_BOX_TITLE_AREA)
        title = OCR_BOX_TITLE.ocr_single_line(self.device.image)
        if box_of(title, [choice.box]) != choice.box:
            logger.warning(f'礼包兑换 of {title!r}, not {choice.box.cn}')
            self.box_select_close()
            return 0
        button = self.option_find(choice)
        if button is None:
            self.box_select_close()
            return 0
        card = option_card(button)
        # A tap picks one: the card shows a dark bar with its count, the quantity is the card's
        for _ in self.loop(timeout=10):
            if is_option_picked(self.device.image, card):
                break
            self.click_interval(button, interval=2)
        else:
            self.box_select_close()
            return 0
        self.ui_ensure_index(choice.count, letter=OCR_BOX_QUANTITY, next_button=BOX_PLUS, prev_button=BOX_MINUS,
                             skip_first_screenshot=True)
        quantity, owned = self.box_picked(choice, card)
        if not quantity:
            self.box_select_close()
            return 0
        logger.info(f'Exchange {choice.box.cn} x{quantity} -> {item_text(choice.item)} (owned boxes {owned})')
        if choice.item[0] == 'pet_egg':
            # Before the exchange: if its end is not seen, no second box may be opened for the same egg tomorrow
            data = self.select_egg_record.load()
            data.setdefault('opened', {})[str(choice.item[1])] = server_day()
            self.select_egg_record.save(data)
        done = False
        for _ in self.loop(timeout=30):
            if self.handle_reward():
                done = True
                continue
            if done and self.ui_page_appear(page_bag):
                break
            if self.appear_then_click(BOX_EXCHANGE_CONFIRM, interval=3):
                continue
        if not done:
            logger.warning(f'{choice.box.cn}: no reward showed, counted as not opened')
            self.box_select_close()
            return 0
        return quantity

    def box_picked(self, choice, card):
        """
        Wait until the quantity of the picked card and 已选 N/M at the top say the same: nothing else is picked.

        Returns:
            tuple[int, int]: Boxes the exchange takes, boxes owned; (0, 0) if the two do not agree in time

        Pages:
            in: BOX_EXCHANGE_CHECK, the option of the choice picked
        """
        # "2/6" came as "216", live 12-25: M is known from the bag
        counter = TotalCounter(OCR_BOX_PICKED.area, totals=[self.owned.get(choice.box, 0)], name='OCR_BOX_PICKED')
        picked = quantity = 0
        for _ in self.loop(timeout=4):
            picked, _, owned = counter.ocr_single_line(self.device.image)
            quantity = OCR_BOX_QUANTITY.ocr_single_line(self.device.image)
            if 0 < quantity <= choice.count and picked == quantity and is_option_picked(self.device.image, card):
                return quantity, owned
        logger.warning(f'Picked {picked}, quantity {quantity}, wanted {choice.count}: exchange nothing')
        return 0, 0

    def box_random_exchange(self, choice, count):
        """
        A random box that opens on 礼包兑换 (JP 12-18: 未開封の貴重な記憶 on パック交換, 以下の報酬の中からランダムで
        1つ獲得, no option to pick): the quantity, then 兑换.

        Args:
            choice (Choice):
            count (int): Boxes to open, the exchange takes 10 at most (JP 12-18)

        Returns:
            int: Boxes opened

        Pages:
            in: BOX_EXCHANGE_CHECK of the choice's box
            out: page_bag
        """
        self.wait_until_stable(OCR_BOX_TITLE_AREA)
        title = OCR_BOX_TITLE.ocr_single_line(self.device.image)
        if box_of(title, [choice.box]) != choice.box:
            logger.warning(f'礼包兑换 of {title!r}, not {choice.box.cn}')
            self.box_select_close()
            return 0
        maxed = False
        for _ in self.loop(timeout=10):
            quantity = OCR_BOX_QUANTITY.ocr_single_line(self.device.image)
            # MAX stops at the most an exchange takes
            if quantity >= count or (maxed and quantity > 1):
                break
            if self.click_interval(BOX_MAX, interval=2):
                maxed = True
        quantity = OCR_BOX_QUANTITY.ocr_single_line(self.device.image)
        if quantity > count:
            self.ui_ensure_index(count, letter=OCR_BOX_QUANTITY, next_button=BOX_PLUS, prev_button=BOX_MINUS,
                                 skip_first_screenshot=True)
            quantity = OCR_BOX_QUANTITY.ocr_single_line(self.device.image)
        if not 0 < quantity <= count:
            logger.warning(f'Quantity {quantity} of {count}, open nothing')
            self.box_select_close()
            return 0
        logger.info(f'Open {choice.box.cn} x{quantity} on 礼包兑换')
        done = False
        for _ in self.loop(timeout=30):
            if self.handle_reward():
                done = True
                continue
            if done and self.ui_page_appear(page_bag):
                break
            if self.appear_then_click(BOX_EXCHANGE_CONFIRM, interval=3):
                continue
        if not done:
            logger.warning(f'{choice.box.cn}: no reward showed, counted as not opened')
            self.box_select_close()
            return 0
        return quantity

    def box_select_close(self):
        for _ in self.loop(timeout=15):
            if self.ui_page_appear(page_bag):
                break
            if self.appear_then_click(BOX_EXCHANGE_CLOSE, interval=2):
                continue

    def box_use(self, choice):
        """
        On the use dialog of a random or fixed box: all of them.

        Returns:
            int: Boxes opened

        Pages:
            in: USE_CHECK
            out: page_bag
        """
        self.wait_until_stable(USE_NAME_AREA)
        name = OCR_USE_NAME.ocr_single_line(self.device.image)
        if box_of(name, [choice.box]) != choice.box:
            logger.warning(f'Use dialog of {name!r}, not {choice.box.cn}')
            self.box_use_close()
            return 0
        for _ in self.loop(timeout=10):
            quantity = OCR_USE_QUANTITY.ocr_single_line(self.device.image)
            if quantity >= choice.count:
                break
            self.click_interval(USE_MAX, interval=2)
        quantity = OCR_USE_QUANTITY.ocr_single_line(self.device.image)
        if not 0 < quantity <= choice.count:
            logger.warning(f'Quantity {quantity} of {choice.count}, open nothing')
            self.box_use_close()
            return 0
        logger.info(f'Open {choice.box.cn} x{quantity}')
        done = False
        for _ in self.loop(timeout=30):
            if self.handle_reward():
                done = True
                continue
            if done and self.ui_page_appear(page_bag):
                break
            if self.appear(USE_CHECK):
                self.click_interval(USE_OPEN, interval=3)
                continue
        if not done:
            logger.warning(f'{choice.box.cn}: no reward showed, counted as not opened')
            self.box_use_close()
            return 0
        return quantity

    def box_use_close(self):
        for _ in self.loop(timeout=15):
            if self.ui_page_appear(page_bag):
                break
            if self.appear_then_click(USE_CLOSE, interval=2):
                continue

    def box_open(self, choice):
        """
        Open the boxes of one choice.

        Returns:
            int: Boxes opened

        Pages:
            in: Any
            out: page_bag
        """
        logger.hr(f'Open {choice.box.cn}', level=3)
        logger.info(choice.text)
        state = self.box_enter(choice.box)
        if state == 'select':
            if choice.item is None:
                if choice.box.kind == 'random':
                    # at most 10 an exchange: entered again for the rest
                    opened = 0
                    while 1:
                        done = self.box_random_exchange(choice, choice.count - opened)
                        opened += done
                        if not done or opened >= choice.count or self.box_enter(choice.box) != 'select':
                            return opened
                self.box_select_close()
                return 0
            return self.box_select(choice)
        if state == 'use':
            if choice.item is not None:
                self.box_use_close()
                return 0
            return self.box_use(choice)
        if state == 'reward':
            # A single box opens without a dialog
            for _ in self.loop(timeout=15):
                if self.handle_reward():
                    continue
                if self.ui_page_appear(page_bag):
                    break
            return 1
        return 0

    """
    星赐合成
    """

    def rune_cell(self, item):
        """
        Find a rune on sub tab 2 and select it. Runes of one name share the picture over the tiers: the panel decides.

        Returns:
            ClickButton | None:
        """
        target = Item.find(item[1])
        icon = ItemIcon(target)
        BAG_SUB_TAB.set('material', main=self)
        BAG_LIST.drag_to_start(self)
        for _ in range(30):
            self.wait_until_stable(BAG_GRID)
            for button in icon.find_all(self.device.image, tuple(BAG_GRID.area), SCALE_BAG):
                if not is_cell_visible(button):
                    continue
                for _ in self.loop(timeout=5):
                    self.click_interval(button, interval=2)
                    if self.ui_page_appear(page_bag) and Item.find_ocr(
                            OCR_BAG_DETAIL_TITLE.ocr_single_line(self.device.image), candidates=[target]) == target:
                        return button
            if not BAG_LIST.next_view(self):
                break
        return None

    def rune_craft(self, item, count):
        """
        星赐合成: make `count` of a rune, from the 星赐合成 way of the rune's item panel.

        Returns:
            int: Runes made

        Pages:
            in: Any
            out: page_bag
        """
        logger.hr(f'星赐合成 {item_text(item)} x{count}', level=3)
        self.ui_ensure(page_bag)
        if self.rune_cell(item) is None:
            logger.warning(f'{item_text(item)} not in the bag, it cannot be made from here')
            return 0
        for _ in self.loop(timeout=20):
            if self.appear(COMPOSE_CHECK):
                break
            if self.appear_then_click(RUNE_COMPOSE_SOURCE, interval=3):
                continue
        else:
            logger.warning(f'星赐合成 of {item_text(item)} did not open')
            return 0
        self.wait_until_stable(OCR_COMPOSE_TITLE_AREA)
        recipe = RuneRecipe.find(item[1])
        title = OCR_COMPOSE_TITLE.ocr_single_line(self.device.image)
        # One material for the runes of the plan: never let the game make the material from the tier below
        mat_each = recipe.materials[0][2]
        have = parse_material(OCR_COMPOSE_MATERIAL.ocr_single_line(self.device.image), mat_each)
        can = have // mat_each
        if RuneRecipe.find_ocr(title, candidates=[recipe]) != recipe or not can:
            logger.warning(f'星赐合成 of {title!r}, material {have}/{mat_each}: make nothing')
            self.compose_close()
            return 0
        count = min(count, can)
        self.ui_ensure_index(count, letter=OCR_COMPOSE_QUANTITY, next_button=COMPOSE_PLUS, prev_button=COMPOSE_MINUS,
                             skip_first_screenshot=True)
        quantity = OCR_COMPOSE_QUANTITY.ocr_single_line(self.device.image)
        if not 0 < quantity <= count:
            logger.warning(f'Quantity {quantity} of {count}, make nothing')
            self.compose_close()
            return 0
        logger.info(f'Make {item_text(item)} x{quantity} from {have} materials')
        done = False
        for _ in self.loop(timeout=30):
            if self.handle_reward():
                done = True
                continue
            if done and self.appear(COMPOSE_CHECK):
                break
            if not done and self.appear_then_click(COMPOSE_CONFIRM, interval=3):
                continue
        self.compose_close()
        if not done:
            logger.warning(f'{item_text(item)}: no reward showed, counted as not made')
            return 0
        return quantity

    def compose_close(self):
        for _ in self.loop(timeout=15):
            if self.ui_page_appear(page_bag):
                break
            if self.handle_reward():
                continue
            if self.appear_then_click(MENU_CLOSE, interval=2):
                continue

    @alasio_task('BagBox')
    def run(self):
        conf = self.config.BagBox
        boxes = self.box_scan()
        self.owned = dict(boxes)
        choices = open_all(boxes) if conf.Random else []
        crafts = {}
        plan = plan_load(self.config)
        if plan is not None and time.time() - plan.time > PLAN_MAX_AGE:
            plan = None
        short = plan.shortfall() if plan is not None else {}
        select = {b: n for b, n in boxes.items() if b.kind == 'select'}
        # 星赐合成 needs no box
        if conf.Select == 'plan' and (select or conf.RuneCraft):
            if plan is None:
                logger.warning('No growth plan of today, no select box is opened and no rune made until the Planner '
                               'has run')
                self.held.append((HELD_PLAN, ''))
            else:
                picked, crafts = self.select_plan(plan, select)
                choices += picked
                # Who of the next team was not on the roster, or not read
                plan.absent = self.absent
                plan_save(self.config, plan)
            if not select and (plan is None or not held_covers(plan.needs, plan.stock)):
                # Nothing in the bag waits for what was not read: as if it was not looked at
                self.held.clear()
                self.to_read = type(self).to_read
        # Also once they are not opened by the plan any more: the line of the last time would stay
        if conf.Select == 'plan' or self.config.SelectBoxHeld.Eta:
            self.select_dashboard()
        logger.hr('Bag plan', level=2)
        opens, makes = describe(choices, crafts)
        logger.attr('BoxOpen', opens or 'nothing')
        logger.attr('RuneCraft', makes or 'nothing')

        # The plan's stock follows each box and each rune at once: a run cut short and run again does not open the
        # same boxes twice
        failed = set()
        for choice in choices:
            opened = self.box_open(choice)
            self.owned[choice.box] -= opened
            if opened < choice.count:
                failed.add(choice.item)
            if opened and plan is not None:
                choice.amount = choice.amount * opened // choice.count
                choice.count = opened
                plan_opened(plan, choice)
                plan_save(self.config, plan)
        for item, count in crafts.items():
            made = self.rune_craft(item, count)
            if made < count:
                failed.add(item)
            if made and plan is not None:
                plan_crafted(plan, item, made)
                plan_save(self.config, plan)
        if plan is not None:
            if plan.shortfall() != short:
                # The Planner counted the runes of the boxes as short
                self.planner_farm(plan)
                logger.attr('PlanShort', {item_text(item): n for item, n in plan.shortfall().items()})
            for line in held_lines(plan, lambda item, ways: self.left_why(plan, failed, item, ways)):
                logger.info(line)
        self.ui_goto_main()
        self.config.task_delay(server_update=True)
