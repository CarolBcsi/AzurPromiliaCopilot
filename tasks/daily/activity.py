import re
from dataclasses import dataclass, replace

import numpy as np
from alasio.base.timer import Timer
from alasio.logger import logger

from assets.daily.asset import (
    ACTIVITY_CHECK, ACTIVITY_DAILY_ON, ACTIVITY_WEEKLY_ON, ROW_CLAIM, ROW_CLAIMED, ROW_GOTO, ROW_PROGRESS)
from module.base.button import ClickButton
from module.ocr.ocr import Digit, Ocr
from module.ui.scroll import Scroll
from module.ui.switch import Switch
from tasks.base.page import page_activity
from tasks.base.ui import UI
from tasks.daily.keywords import ActivityQuest

ACTIVITY_TAB = Switch('ActivityTab', is_selector=True)
ACTIVITY_TAB.add_state('daily', check_button=ACTIVITY_DAILY_ON)
ACTIVITY_TAB.add_state('weekly', check_button=ACTIVITY_WEEKLY_ON)

# Activity points, the big number at the bottom left, e.g. "60" of "60/100"
OCR_POINTS = Digit((238, 606, 340, 662), name='OCR_ACTIVITY_POINTS')
# Chests and the points they need, same on both tabs
CHESTS = {20: 428, 40: 603, 60: 778, 80: 953, 100: 1129}
# The quest list, rows are 101 px high with a pitch of ~113 px
LIST_AREA = ClickButton((650, 125, 1000, 550), name='ACTIVITY_LIST')
# Rows whose status is outside of this range are cut by the edge of the list
ROW_Y_RANGE = (150, 525)


class ActivityScroll(Scroll):
    # A row is 0.14 of the position on the daily tab, 0.19 on the weekly one: about a row off is near enough to read on
    drag_threshold = 0.2


# The scrollbar right of the list, a white line of 2 px that can not be held: the list is dragged on the column
# of the titles. A page of 0.7 is ~290 px, the list goes 260-275 px of it, less than the 375 px of ROW_Y_RANGE, so every
# row is read
ACTIVITY_SCROLL = ActivityScroll((1252, 133, 1258, 541), color=(255, 255, 255), name='ACTIVITY_SCROLL',
                                 drag_area=(880, 180, 920, 500))
ACTIVITY_PAGE = 0.7

ROW_STATES = (
    ('claimable', ROW_CLAIM),
    ('claimed', ROW_CLAIMED),
    ('goto', ROW_GOTO),
    ('in_progress', ROW_PROGRESS),
)


def red_count(image, area):
    """
    Number of pixels of a red notice dot, (230, 104, 103) on average
    """
    x1, y1, x2, y2 = area
    pixels = image[y1:y2, x1:x2].reshape(-1, 3).astype(np.int16)
    r, g, b = pixels[:, 0], pixels[:, 1], pixels[:, 2]
    return int(((r > 180) & (r - g > 60) & (r - b > 50)).sum())


def parse_progress(text, target=0):
    """
    Args:
        text (str): OCR result of the progress, e.g. "2/3"
        target (int): Total of the quest from the game data, 0 if unknown

    Returns:
        tuple[int, int]: current, total
    """
    text = text.replace(' ', '').replace('O', '0').replace('o', '0').replace('l', '1').replace('I', '1')
    res = re.search(r'(\d+)/(\d+)', text)
    if res:
        return int(res.group(1)), int(res.group(2))
    # The slash is sometimes read as "1": "2/3" -> "213"
    res = re.search(r'(\d+)', text)
    if res and target:
        digits, total = res.group(1), str(target)
        if digits.endswith(total) and len(digits) > len(total) + 1 and digits[-len(total) - 1] in '17':
            return int(digits[:-len(total) - 1]), target
    if text:
        logger.warning(f'No progress found in {text!r}')
    return 0, target


@dataclass
class QuestRow:
    title: str
    current: int
    total: int
    # claimable, claimed, goto, in_progress
    state: str
    button: ClickButton
    # The quest in the game data, None if the title is unreadable
    quest: 'ActivityQuest | None' = None

    def __str__(self):
        name = self.quest.name if self.quest is not None else 'unknown'
        return f'{self.title} {self.current}/{self.total} {self.state} ({name})'


class ActivityUI(UI):
    def activity_tab_set(self, tab):
        """
        Args:
            tab (str): daily, weekly

        Pages:
            in: page_activity
        """
        self.ui_ensure(page_activity)
        if ACTIVITY_TAB.set(tab, main=self):
            # The list of the other tab loads in
            self.wait_until_stable(LIST_AREA)

    def activity_points(self):
        """
        Returns:
            int: 0 to 100
        """
        points = OCR_POINTS.ocr_single_line(self.device.image)
        if not 0 <= points <= 100:
            logger.warning(f'Invalid activity points: {points}')
            points = 0
        return points

    def activity_rows(self, ocr=True, tab=None):
        """
        Rows of the quest list visible on screen, from top to bottom.
        Each row is found by its status button, title and progress are read beside it.

        Args:
            ocr (bool): False to skip reading title and progress
            tab (str): daily, weekly, to match the titles among the quests of the tab only

        Returns:
            list[QuestRow]:
        """
        found = []
        for state, asset in ROW_STATES:
            for button in self.match_multi(asset, search=None):
                y = (button.area[1] + button.area[3]) // 2
                if not ROW_Y_RANGE[0] <= y <= ROW_Y_RANGE[1]:
                    continue
                # Two templates of one asset may hit the same row
                if any(abs(y - y2) < 30 for y2, _, _ in found):
                    continue
                found.append((y, state, button))
        found.sort(key=lambda row: row[0])

        rows = []
        for y, state, button in found:
            button = ClickButton((1130, y - 22, 1230, y + 22), name=f'ROW_{state.upper()}')
            if ocr:
                title = Ocr((650, y - 21, 1090, y + 1), name='OCR_QUEST_TITLE').ocr_single_line(self.device.image)
                progress = Ocr((655, y + 4, 745, y + 23), name='OCR_QUEST_PROGRESS').ocr_single_line(
                    self.device.image)
                if '/' not in progress:
                    # a long JP title wraps to a second line, the counter is under it
                    progress = Ocr((655, y + 16, 745, y + 38), name='OCR_QUEST_PROGRESS').ocr_single_line(
                        self.device.image)
            else:
                title, progress = '', ''
            quest = None
            if title:
                candidates = [q for q in ActivityQuest.all() if q.tab == tab] if tab else None
                quest = ActivityQuest.find_ocr(title, candidates=candidates)
            current, total = parse_progress(progress, quest.target if quest is not None else 0)
            rows.append(QuestRow(title=title, current=current, total=total, state=state, button=button,
                                 quest=quest))
        return rows

    def is_list_top(self):
        return ACTIVITY_SCROLL.at_top(main=self)

    def is_list_bottom(self):
        return ACTIVITY_SCROLL.at_bottom(main=self)

    def activity_list_scroll(self, direction):
        """
        Move the list by most of a page, then wait until it stands still.

        Args:
            direction (str): up to see the rows above, down to see the rows below

        Returns:
            bool: If the list moved that way, False if it did not: at its end, no scrollbar, or it takes no drag
        """
        before = ACTIVITY_SCROLL.cal_position(self)
        if direction == 'down':
            dragged = ACTIVITY_SCROLL.next_page(main=self, page=ACTIVITY_PAGE)
        else:
            dragged = ACTIVITY_SCROLL.prev_page(main=self, page=ACTIVITY_PAGE)
        if dragged:
            self.wait_until_stable(LIST_AREA)
        # Where it stands now: it may have sprung back from where the drag got it
        position = ACTIVITY_SCROLL.cal_position(self)
        if not dragged or not ACTIVITY_SCROLL.length:
            return False
        if direction == 'down':
            return position - before > 0.03 or position > 1 - ACTIVITY_SCROLL.edge_threshold
        return before - position > 0.03 or position < ACTIVITY_SCROLL.edge_threshold

    def activity_list_top(self):
        """
        Returns:
            bool: If the list is at its top
        """
        if ACTIVITY_SCROLL.set_top(main=self):
            self.wait_until_stable(LIST_AREA)
        return ACTIVITY_SCROLL.reached

    def activity_list_last(self):
        """
        One more drag at the end of the list. Its bar counts as at the bottom from 0.95 on, and at 0.96 the last row was
        still under the view (CN 12-25 04:28).
        """
        position = ACTIVITY_SCROLL.cal_position(self)
        ACTIVITY_SCROLL.drag(self, position, 1., random_range=ACTIVITY_SCROLL.edge_add)
        self.wait_until_stable(LIST_AREA)

    def activity_claim_row(self, row):
        """
        Click 领取 of a row until it is gone. The claimed row moves to the bottom of the list.

        Pages:
            in: page_activity
            out: page_activity
        """
        logger.info(f'Claim quest: {row}')
        y = row.button.area[1]
        self.interval_clear(row.button)
        confirm = Timer(1, count=2)
        for _ in self.loop():
            if self.handle_reward():
                confirm.clear()
                continue
            if not self.appear(ACTIVITY_CHECK):
                confirm.clear()
                continue
            here = [r for r in self.activity_rows(ocr=False)
                    if r.state == 'claimable' and abs(r.button.area[1] - y) < 30]
            if here:
                confirm.clear()
                self.click_interval(row.button, interval=2)
                continue
            confirm.start()
            if confirm.reached():
                break

    def activity_sweep(self, tab):
        """
        Claim every claimable row of the tab and read the whole quest list. Of a list that does not move it is the rows
        in view.

        Returns:
            list[QuestRow]: Every quest of the tab, read after the claims

        Pages:
            in: page_activity, tab selected
            out: page_activity, list at the bottom
        """
        logger.hr(f'Activity sweep {tab}', level=3)
        top = self.activity_list_top()
        every = {quest.name for quest in ActivityQuest.all() if quest.tab == tab}
        quests = {}
        claimed = {}
        claims = 0
        last = False
        for _ in self.loop():
            rows = self.activity_rows(tab=tab)
            claimable = [row for row in rows if row.state == 'claimable']
            if claimable and claims < 15:
                self.activity_claim_row(claimable[0])
                claims += 1
                last = False
                # The claimed row went to the bottom, a list that does not move does not show it again
                if claimable[0].quest is not None:
                    claimed[claimable[0].quest.name] = replace(claimable[0], state='claimed')
                    # Read as open before, on a list that is not read again
                    quests.pop(claimable[0].quest.name, None)
                # The list re-sorts after a claim, read it again from the top. If it does not go there, go on from here
                top = top and self.activity_list_top()
                if top:
                    quests = {}
                continue
            for row in rows:
                quests.setdefault(row.quest.name if row.quest is not None else row.title, row)
            if self.is_list_bottom():
                if last or every <= set(quests):
                    break
                last = True
                self.activity_list_last()
                continue
            if not self.activity_list_scroll('down'):
                logger.warning(f'Activity list does not move any further, {len({**claimed, **quests})} of {len(every)} '
                               f'quests read')
                break
        return list({**claimed, **quests}.values())

    def activity_claim_chests(self, points):
        """
        Open every chest with a red notice that the points reach.

        Args:
            points (int): Activity points

        Returns:
            int: Chests opened

        Pages:
            in: page_activity
            out: page_activity
        """
        opened = 0
        confirm = Timer(1.5, count=3)
        for _ in self.loop():
            if self.handle_reward():
                confirm.clear()
                continue
            if not self.appear(ACTIVITY_CHECK):
                confirm.clear()
                continue
            chest = self.activity_claimable_chest(points)
            if chest is not None:
                confirm.clear()
                if self.click_interval(chest, interval=3):
                    opened += 1
                continue
            confirm.start()
            if confirm.reached():
                break
        return opened

    def activity_claimable_chest(self, points):
        """
        Returns:
            ClickButton | None: The first chest that can be opened.
                It glows and has a red "!" bubble at its upper right.
        """
        for need, x in CHESTS.items():
            if need > points:
                break
            if red_count(self.device.image, (x + 15, 612, x + 37, 640)) >= 40:
                return ClickButton((x - 22, 620, x + 22, 660), name=f'ACTIVITY_CHEST_{need}')
        return None
